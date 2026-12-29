import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from private_credit.database import build, by_quarter, open_quarters
from private_credit.holdings import Holding
from private_credit.portfolio import Portfolio
from private_credit.review import changed_terms, review
from private_credit.scenarios import SCENARIOS, portfolio, stored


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
            holdings = [Holding("1", "Fund", f"a{period}", "10-Q", period, period, f"{name}, LLC, "
                                "First Lien Term Loan", value, 100.0, 100.0, spread, None, None,
                                maturity, "url") for name, spread, maturity, value in loans]
            return Portfolio(holdings, {})

        before = quarter(date(2026, 6, 30), ("Repriced", 0.06, "2029-06-30", 99.0),
                         ("Twins", 0.05, "2029-06-30", 99.0), ("Twins", 0.055, "2029-06-30", 99.0),
                         ("Gone", 0.05, "2029-06-30", 91.0))
        now = quarter(date(2026, 9, 30), ("Repriced", 0.05, "2030-06-30", 90.0),
                      ("Twins", 0.06, "2029-06-30", 80.0), ("Twins", 0.065, "2029-06-30", 80.0))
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

    def test_units_and_missing_terms_are_not_changes(self):
        def lots(spread, maturity):
            return [Holding("1", "Fund", "a", "10-Q", date(2026, 9, 30), date(2026, 9, 30), "Co",
                            1.0, 1.0, 1.0, spread, None, None, maturity, "url")]

        self.assertEqual(changed_terms(lots(5.0, "2029-07-01"), lots(0.05, "2029-06-30")), [])
        self.assertEqual(changed_terms(lots(None, None), lots(0.05, "2029-06-30")), [])

    def test_a_fund_has_its_latest_full_filing_in_each_quarter(self):
        def filing(accession, period, filed, lines):
            return [Holding("1", "Fund", accession, "10-Q", period, filed, f"Co {n}", 1.0,
                            None, None, None, None, None, None, "url") for n in range(lines)]

        first = filing("a", date(2026, 8, 31), date(2026, 10, 1), 4)
        amended = filing("b", date(2026, 9, 30), date(2026, 11, 1), 3)
        cover = filing("c", date(2026, 9, 30), date(2026, 12, 1), 1)
        older = filing("d", date(2026, 6, 30), date(2026, 8, 1), 2)
        found = by_quarter([Portfolio(first + older, {}), Portfolio(amended + cover, {})])
        self.assertEqual([(q, {h.accession for h in p.holdings}) for q, p in found],
                         [("2026Q2", {"d"}), ("2026Q3", {"b"})])


if __name__ == "__main__":
    unittest.main()
