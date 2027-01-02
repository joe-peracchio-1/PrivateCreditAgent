import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from private_credit.evaluation.scenarios import SCENARIOS, portfolio, stored
from private_credit.ingest.holdings import Holding
from private_credit.matching.loans import changed_terms
from private_credit.matching.review import review
from private_credit.store.database import build, by_quarter, open_quarters
from private_credit.store.portfolio import Portfolio


class DatabaseTest(unittest.TestCase):
    def test_reviews_read_from_the_database_match_the_ones_worked_in_memory(self):
        for s in json.loads(SCENARIOS.read_text()):
            now, before = portfolio(s, "now"), portfolio(s, "prior")
            with tempfile.TemporaryDirectory() as folder:
                saved = stored(s, folder)
                for cik in {h.cik for h in now.holdings}:
                    self.assertEqual(review(*saved, cik), review(now, before, cik), s["name"])

    def test_a_changed_loan_is_linked_only_when_there_is_one_candidate(self):
        def quarter(period, *loans):
            holdings = [
                Holding(
                    "1",
                    "Fund",
                    f"a{period}",
                    "10-Q",
                    period,
                    period,
                    f"{name}, LLC, First Lien Term Loan",
                    value,
                    100.0,
                    100.0,
                    spread,
                    None,
                    None,
                    maturity,
                    "url",
                )
                for name, spread, maturity, value in loans
            ]
            return Portfolio(holdings, {})

        before = quarter(
            date(2026, 6, 30),
            ("Repriced", 0.06, "2029-06-30", 99.0),
            ("Twins", 0.05, "2029-06-30", 99.0),
            ("Twins", 0.055, "2029-06-30", 99.0),
            ("Gone", 0.05, "2029-06-30", 91.0),
        )
        now = quarter(
            date(2026, 9, 30),
            ("Repriced", 0.05, "2030-06-30", 90.0),
            ("Twins", 0.06, "2029-06-30", 80.0),
            ("Twins", 0.065, "2029-06-30", 80.0),
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.duckdb"
            build(path, [("2026Q2", before), ("2026Q3", now)])
            current, prior = open_quarters(path)
            [flag] = review(current, prior, "1")["flags"]
            self.assertEqual((flag["prior_mark"], flag["change"]), (99.0, -9.0))
            self.assertEqual([c["field"] for c in flag["terms_changed"]], ["spread", "maturity"])
            self.assertEqual(review(current, prior, "1"), review(now, before, "1"))

            [loan] = current.loan_history("1", "repriced")["loans"]
            self.assertEqual([q["mark"] for q in loan["quarters"]], [99.0, 90.0])
            self.assertEqual(len(current.loan_history("1", "twins")["loans"]), 4)
            gone = current.loan_history("1", "gone")["loans"][0]["quarters"][-1]
            self.assertEqual(gone["not_reported"], "the fund lists nothing in this company")
            found = current.find_company("gone")
            self.assertEqual(found["only_in_earlier_quarters"][0]["last_listed"], "2026Q2")

    def test_lookups_go_back_eight_quarters_of_all_those_kept(self):
        def quarter(period, name):
            label = f"{name}, LLC, First Lien Term Loan"
            holding = Holding(
                "1", "Fund", f"a{period}", "10-Q", period, period, label,
                99.0, 100.0, 100.0, 0.05, None, None, "2029-06-30", "url",
            )  # fmt: skip
            return Portfolio([holding], {})

        ends = [date(y, m, 28) for y in (2024, 2025, 2026) for m in (3, 6, 9, 12)][:10]
        quarters = by_quarter([quarter(d, "Old" if d == ends[0] else "Kept") for d in ends])
        self.assertEqual(len(quarters), 10)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.duckdb"
            build(path, quarters)
            current, _ = open_quarters(path)
            [loan] = current.loan_history("1", "kept")["loans"]
            self.assertEqual(
                [q["quarter"] for q in loan["quarters"]], [q for q, _ in quarters[-8:]]
            )
            # Held only before the quarters shown.
            self.assertNotIn("only_in_earlier_quarters", current.find_company("old"))

    def test_stray_reports_for_long_past_quarters_are_left_out(self):
        def filing(fund, period):
            return Holding(
                str(fund), "Fund", f"{fund}-{period}", "10-Q", period, period, "Acme, LLC",
                99.0, 100.0, 100.0, 0.05, None, None, None, "url",
            )  # fmt: skip

        stray = [filing(0, date(2022, 9, 30))]
        full = [filing(n, date(2026, 9, 30)) for n in range(11)]
        found = by_quarter([Portfolio(stray + full, {})])
        self.assertEqual([q for q, _ in found], ["2026Q3"])

    def test_a_company_no_longer_held_is_spelled_as_it_was_last_listed(self):
        def quarter(period, *names):
            holdings = [
                Holding(
                    "1",
                    "Fund",
                    f"a{period}",
                    "10-Q",
                    period,
                    period,
                    f"{name}, First Lien Term Loan",
                    99.0,
                    100.0,
                    100.0,
                    0.05,
                    None,
                    None,
                    "2029-06-30",
                    "url",
                )
                for name in names
            ]
            return Portfolio(holdings, {})

        quarters = [
            ("2026Q1", quarter(date(2026, 3, 31), "ACME, LLC", "ACME, LLC", "ACME, LLC")),
            ("2026Q2", quarter(date(2026, 6, 30), "Acme, Inc.", "Acme, LLC", "Acme, LLC")),
            ("2026Q3", quarter(date(2026, 9, 30), "Other, LLC")),
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.duckdb"
            build(path, quarters)
            current, _ = open_quarters(path)
            [gone] = current.find_company("acme")["only_in_earlier_quarters"]
        self.assertEqual((gone["name"], gone["last_listed"]), ("Acme, LLC", "2026Q2"))

    def test_a_mark_above_other_managers_is_flagged_sooner_than_one_below(self):
        def lender(cik, filer, value, label="Acme, LLC, First Lien Term Loan"):
            day = date(2026, 9, 30)
            return Holding(
                cik,
                filer,
                f"a{cik}",
                "10-Q",
                day,
                day,
                label,
                value,
                100.0,
                100.0,
                0.05,
                None,
                None,
                "2029-06-30",
                "url",
            )

        def flagged(mine, theirs, label="Acme, LLC, First Lien Term Loan"):
            holdings = [lender("1", "Alpha", mine), lender("2", "Beta", theirs, label)]
            return bool(review(Portfolio(holdings, {}), Portfolio([], {}), "1")["flags"])

        self.assertEqual(
            [flagged(99.0, 95.0), flagged(95.0, 99.0), flagged(93.0, 99.0)], [True, False, True]
        )

    def test_units_and_missing_terms_are_not_changes(self):
        def lots(spread, maturity):
            return [
                Holding(
                    "1",
                    "Fund",
                    "a",
                    "10-Q",
                    date(2026, 9, 30),
                    date(2026, 9, 30),
                    "Co",
                    1.0,
                    1.0,
                    1.0,
                    spread,
                    None,
                    None,
                    maturity,
                    "url",
                )
            ]

        self.assertEqual(changed_terms(lots(5.0, "2029-07-01"), lots(0.05, "2029-06-30")), [])
        self.assertEqual(changed_terms(lots(None, None), lots(0.05, "2029-06-30")), [])

    def test_a_fund_has_its_latest_full_filing_in_each_quarter(self):
        def filing(accession, period, filed, lines):
            return [
                Holding(
                    "1",
                    "Fund",
                    accession,
                    "10-Q",
                    period,
                    filed,
                    f"Co {n}",
                    1.0,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    "url",
                )
                for n in range(lines)
            ]

        first = filing("a", date(2026, 8, 31), date(2026, 10, 1), 4)
        amended = filing("b", date(2026, 9, 30), date(2026, 11, 1), 3)
        cover = filing("c", date(2026, 9, 30), date(2026, 12, 1), 1)
        older = filing("d", date(2026, 6, 30), date(2026, 8, 1), 2)
        found = by_quarter([Portfolio(first + older, {}), Portfolio(amended + cover, {})])
        self.assertEqual(
            [(q, {h.accession for h in p.holdings}) for q, p in found],
            [("2026Q2", {"d"}), ("2026Q3", {"b"})],
        )


if __name__ == "__main__":
    unittest.main()
