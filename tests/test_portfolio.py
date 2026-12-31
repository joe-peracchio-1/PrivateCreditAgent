import unittest
from datetime import date

from private_credit.ingest.holdings import Holding
from private_credit.store.portfolio import Portfolio, mark


def holding(label, fair_value, cik="1", principal=None):
    return Holding(
        cik=cik,
        filer=f"Fund {cik}",
        accession=f"a{cik}",
        form="10-Q",
        period=date(2026, 9, 30),
        filed=date(2026, 11, 1),
        label=label,
        fair_value=fair_value,
        cost=None,
        principal=principal,
        spread=None,
        rate=None,
        pik_rate=None,
        maturity=None,
        filing_url="u",
    )


class PortfolioTest(unittest.TestCase):
    def setUp(self):
        self.portfolio = Portfolio(
            [
                holding("Acme Holdings, LLC | Term Loan", 99.0, "1", principal=100.0),
                holding("Acme Holdings LLC | Revolver", 50.0, "2", principal=50.0),
                holding("Other Co, Inc. | Term Loan", 10.0, "3"),
            ],
            {"a1": 99.0, "a2": 80.0},
        )

    def test_groups_lenders_of_one_company(self):
        found = self.portfolio.find_company("acme")
        self.assertEqual([c["lenders"] for c in found["companies"]], [2])

    def test_every_position_carries_its_filing_check(self):
        key = self.portfolio.find_company("acme")["companies"][0]["company_key"]
        rows = self.portfolio.company_holdings(key)["holdings"]
        self.assertEqual([r["filing_check"] for r in rows], ["reconciles", "does not reconcile"])

    def test_fund_without_a_reported_total_is_unverified(self):
        self.assertEqual(self.portfolio.fund_summary("3")["filing_check"], "unverified")

    def test_unknown_fund(self):
        self.assertIn("error", self.portfolio.fund_summary("9"))

    def test_mark_is_blank_when_not_meaningful(self):
        self.assertEqual(mark(holding("x", 99.0, principal=100.0)), 99.0)
        self.assertIsNone(mark(holding("x", 99.0)))
        self.assertIsNone(mark(holding("x", 99.0, principal=1.0)))


if __name__ == "__main__":
    unittest.main()
