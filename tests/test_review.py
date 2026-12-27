import unittest
from dataclasses import replace
from datetime import date

from private_credit.holdings import Holding
from private_credit.portfolio import Portfolio
from private_credit.review import review


def loan(filer, value, cik, principal=100.0, cost=99.0, period=date(2026, 9, 30),
         non_accrual=None):
    return Holding(cik=cik, filer=filer, accession=f"a{cik}{period}", form="10-Q",
                   period=period, filed=date(2026, 11, 1), label="Acme Holdings, LLC | Term Loan",
                   fair_value=value, cost=cost, principal=principal, spread=0.05, rate=None,
                   pik_rate=None, maturity="2030-01-01", filing_url="u",
                   non_accrual=non_accrual)


JUNE = date(2026, 6, 30)


def run(current, prior):
    return review(Portfolio(current, {}), Portfolio(prior, {}), "1")


class ReviewTest(unittest.TestCase):
    def test_flags_a_fall_and_a_gap_to_another_manager(self):
        result = run([loan("ALPHA FUND", 80.0, "1"), loan("BETA FUND", 98.0, "2")],
                     [loan("ALPHA FUND", 97.0, "1", period=JUNE)])
        [flag] = result["flags"]
        self.assertEqual(flag["reasons"], ["mark fell", "marked unlike other managers"])
        self.assertEqual((flag["change"], flag["gap_to_peers"]), (-17.0, -18.0))

    def test_same_manager_is_not_a_peer(self):
        result = run([loan("GOLDMAN SACHS FUND", 80.0, "1"), loan("WEST BAY BDC", 98.0, "2")], [])
        self.assertEqual((result["with_peers"], result["flags"]), (0, []))

    def test_undrawn_line_does_not_look_like_a_fall(self):
        drawn = loan("ALPHA FUND", 98.0, "1")
        undrawn = replace(drawn, fair_value=5.0, cost=6.0, principal=50.0)
        result = run([drawn, undrawn], [loan("ALPHA FUND", 98.0, "1", period=JUNE)])
        self.assertEqual(result["flags"], [])

    def test_reports_new_non_accrual_even_for_a_discounted_loan(self):
        result = run([loan("ALPHA FUND", 30.0, "1", cost=40.0, non_accrual="Non-accrual.")],
                     [loan("ALPHA FUND", 35.0, "1", cost=40.0, period=JUNE)])
        [flag] = result["flags"]
        self.assertEqual(flag["reasons"], ["newly on non-accrual"])
        self.assertIsNone(flag["mark"])
        self.assertEqual(flag["non_accrual_value_to_cost"], 75.0)

    def test_accruing_lot_does_not_give_the_non_accrual_mark(self):
        stopped = loan("ALPHA FUND", 30.0, "1", cost=40.0, non_accrual="Non-accrual.")
        [flag] = run([stopped, loan("ALPHA FUND", 99.0, "1")], [])["flags"]
        self.assertIsNone(flag["mark"])

    def test_refuses_quarters_in_the_wrong_order(self):
        with self.assertRaises(ValueError):
            run([loan("ALPHA FUND", 80.0, "1", period=JUNE)], [loan("ALPHA FUND", 97.0, "1")])


if __name__ == "__main__":
    unittest.main()
