import unittest
from dataclasses import dataclass

from private_credit.ingest.totals import clean


@dataclass
class Row:
    label: str
    fair_value: float
    principal: float | None = None
    cost: float | None = 1.0
    accession: str = "a"


def labels(*rows):
    return [r.label for r in clean(list(rows))]


class CleanTest(unittest.TestCase):
    def test_drops_a_company_total(self):
        self.assertEqual(
            labels(
                Row("Hilb Group [Member]", 30_000),
                Row("Insurance Hilb Group Term Loan", 20_000, principal=20_000),
                Row("Insurance Hilb Group Revolver", 10_000, principal=10_000),
            ),
            ["Insurance Hilb Group Term Loan", "Insurance Hilb Group Revolver"],
        )

    def test_keeps_an_equity_stake_that_is_not_a_sum(self):
        self.assertEqual(
            len(
                labels(
                    Row("Acme, LLC", 5_000_000),
                    Row("Acme, LLC Term Loan", 90_000_000, principal=1.0),
                )
            ),
            2,
        )

    def test_never_totals_across_filings(self):
        self.assertEqual(
            len(
                labels(Row("Acme, LLC", 10_000), Row("Acme, LLC Loan", 10_000, 1.0, accession="b"))
            ),
            2,
        )

    def test_keeps_the_priced_copy_of_a_restated_position(self):
        self.assertEqual(
            labels(
                Row("Acme, LLC | Secured Debt 2", 500.0, cost=None),
                Row("Acme, LLC | Secured Debt", 500.0, principal=500.0),
            ),
            ["Acme, LLC | Secured Debt"],
        )

    def test_drops_an_affiliate_schedule_line_with_no_cost_or_principal(self):
        self.assertEqual(
            labels(
                Row("Acme, LLC | Term Loan", 90.0, principal=100.0),
                Row("Controlled Investments Acme, LLC", 70.0, cost=None),
                Row("Beta, LLC | Common Units", 5.0, cost=None),
            ),
            ["Acme, LLC | Term Loan", "Beta, LLC | Common Units"],
        )

    def test_keeps_a_priced_equity_stake_with_a_long_label(self):
        label = "Preferred Equity  Acme Holdings, LLC Industry Health Care Acquisition Date 9/2024"
        self.assertEqual(labels(Row(label, 5.0)), [label])
        self.assertEqual(labels(Row("First lien senior secured loans", 5.0)), [])

    def test_drops_balance_sheet_lines(self):
        self.assertEqual(
            labels(Row("Net Assets", 9.0), Row("Investments at Fair Value [Member]", 9.0)), []
        )


if __name__ == "__main__":
    unittest.main()
