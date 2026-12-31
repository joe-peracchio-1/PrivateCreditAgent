import unittest
from dataclasses import replace
from datetime import date

from private_credit.ingest.holdings import Holding
from private_credit.matching.loans import funded, lien_as_stated, stake_mark
from private_credit.matching.review import review
from private_credit.store.portfolio import Portfolio


def loan(
    filer,
    value,
    cik,
    principal=100.0,
    cost=99.0,
    period=date(2026, 9, 30),
    non_accrual=None,
    maturity="2030-01-01",
    label="Term Loan",
):
    return Holding(
        cik=cik,
        filer=filer,
        accession=f"a{cik}{period}",
        form="10-Q",
        period=period,
        filed=date(2026, 11, 1),
        label=f"Acme Holdings, LLC | {label}",
        fair_value=value,
        cost=cost,
        principal=principal,
        spread=0.05,
        rate=None,
        pik_rate=None,
        maturity=maturity,
        filing_url="u",
        non_accrual=non_accrual,
    )


JUNE = date(2026, 6, 30)


def run(current, prior):
    return review(Portfolio(current, {}), Portfolio(prior, {}), "1")


class ReviewTest(unittest.TestCase):
    def test_flags_a_fall_and_a_gap_to_another_manager(self):
        result = run(
            [loan("ALPHA FUND", 80.0, "1"), loan("BETA FUND", 98.0, "2")],
            [loan("ALPHA FUND", 97.0, "1", period=JUNE)],
        )
        [flag] = result["flags"]
        self.assertEqual(flag["reasons"], ["mark fell", "marked unlike other managers"])
        self.assertEqual((flag["change"], flag["gap_to_peers"]), (-17.0, -18.0))

    def test_a_low_mark_is_flagged_even_when_it_has_not_moved(self):
        def reasons(value):
            before = [loan("ALPHA FUND", value, "1", period=JUNE)]
            flags = run([loan("ALPHA FUND", value, "1")], before)["flags"]
            return [f["reasons"] for f in flags]

        self.assertEqual((reasons(79.9), reasons(80.0)), ([["marked under 80"]], []))

    def test_same_manager_is_not_a_peer(self):
        result = run([loan("GOLDMAN SACHS FUND", 80.0, "1"), loan("WEST BAY BDC", 98.0, "2")], [])
        self.assertEqual((result["with_peers"], result["flags"]), (0, []))

    def test_one_managers_funds_count_once(self):
        [flag] = run(
            [
                loan("ALPHA FUND", 80.0, "1"),
                loan("NORTH HAVEN A", 99.0, "2"),
                loan("NORTH HAVEN B", 99.0, "3"),
                loan("T SERIES BDC", 99.0, "4"),
                loan("BETA FUND", 91.0, "5"),
            ],
            [],
        )["flags"]
        self.assertEqual((flag["peer_median"], flag["peer_managers"]), (95.0, 2))

    def test_second_lien_is_not_compared_with_first_lien(self):
        result = run(
            [
                loan("ALPHA FUND", 80.0, "1", label="Second Lien Term Loan"),
                loan("BETA FUND", 98.0, "2", label="First Lien Term Loan"),
            ],
            [],
        )
        self.assertEqual(result["with_peers"], 0)

    def test_undated_lender_joins_when_there_is_one_maturity(self):
        [flag] = run(
            [
                loan("ALPHA FUND", 80.0, "1", maturity="2030-01-18"),
                loan("BETA FUND", 98.0, "2", maturity=None),
                loan("GAMMA FUND", 98.0, "3", maturity="2030-01-31"),
            ],
            [],
        )["flags"]
        self.assertEqual(
            [p["match"] for p in flag["peers"]], ["maturity not reported", "same maturity"]
        )

    def test_undated_lender_is_left_out_when_maturities_differ(self):
        result = run(
            [
                loan("ALPHA FUND", 80.0, "1"),
                loan("BETA FUND", 98.0, "2", maturity=None),
                loan("GAMMA FUND", 98.0, "3", maturity="2032-05-01"),
            ],
            [],
        )
        self.assertEqual(result["with_peers"], 0)

    def test_a_lot_in_another_currency_does_not_move_the_peer_mark(self):
        ours = replace(loan("ALPHA FUND", 99.0, "1"), rate=0.088)
        same = replace(loan("BETA FUND", 99.0, "2"), rate=0.086)
        euro = replace(loan("BETA FUND", 115.0, "2", cost=101.0), rate=0.0735)
        result = run([ours, same, euro], [])
        self.assertEqual((result["with_peers"], result["flags"]), (1, []))

    def test_the_funds_own_lot_in_another_currency_is_left_out(self):
        main = replace(loan("ALPHA FUND", 98.0, "1"), rate=0.090)
        other = replace(loan("ALPHA FUND", 55.0, "1", principal=50.0, cost=50.0), rate=0.078)
        result = run([main, other, replace(loan("BETA FUND", 98.0, "2"), rate=0.090)], [])
        self.assertEqual(result["flags"], [])

    def test_cash_spread_plus_pik_matches_a_total_spread(self):
        total = replace(
            loan("ALPHA FUND", 73.0, "1", label="Term Loan (Incl. 4.50% PIK)"),
            spread=0.075,
            rate=0.1117,
        )
        cash = replace(
            loan("BETA FUND", 90.0, "2", label="Term Loan + 4.50% PIK"), spread=0.03, rate=0.114
        )
        [flag] = run([total, cash], [])["flags"]
        self.assertEqual(flag["gap_to_peers"], -17.0)

    def test_a_cash_only_rate_does_not_hide_a_peer(self):
        total = replace(loan("ALPHA FUND", 73.0, "1"), spread=0.105, rate=0.1426, pik_rate=0.095)
        cash = replace(loan("BETA FUND", 90.0, "2"), spread=0.01, rate=0.0476, pik_rate=0.095)
        self.assertEqual(run([total, cash], [])["with_peers"], 1)

    def test_a_spread_gap_that_is_not_the_pik_stays_apart(self):
        ours = replace(loan("ALPHA FUND", 73.0, "1"), spread=0.075, pik_rate=0.02)
        theirs = replace(loan("BETA FUND", 90.0, "2"), spread=0.03)
        self.assertEqual(run([ours, theirs], [])["with_peers"], 0)

    def test_a_line_the_filing_calls_a_revolver_is_not_priced(self):
        line = replace(loan("BETA FUND", 30.0, "2"), kind="revolver")
        result = run([loan("ALPHA FUND", 98.0, "1"), line], [])
        self.assertEqual(result["with_peers"], 0)

    def test_maturities_a_month_apart_match_and_two_do_not(self):
        [flag] = run(
            [
                loan("ALPHA FUND", 80.0, "1", maturity="2026-12-22"),
                loan("BETA FUND", 98.0, "2", maturity="2027-01-22"),
                loan("GAMMA FUND", 60.0, "3", maturity="2027-02-22"),
            ],
            [],
        )["flags"]
        self.assertEqual(
            [(p["lender"], p["match"]) for p in flag["peers"]],
            [("BETA FUND", "maturity a month apart")],
        )

    def test_equity_and_undrawn_commitments_are_not_loans(self):
        good = loan("ALPHA FUND", 98.0, "1")
        earnout = loan("ALPHA FUND", 50.0, "1", label="Earnout Interest", non_accrual="x")
        promise = replace(loan("ALPHA FUND", -5.0, "1", non_accrual="x"), principal=0.0)
        result = run([good, earnout, promise], [loan("ALPHA FUND", 98.0, "1", period=JUNE)])
        self.assertEqual(result["flags"], [])

    def test_a_flag_lists_every_piece_and_does_not_assume_first_lien(self):
        [flag] = run(
            [
                loan("ALPHA FUND", 0.0, "1", label="Other Debt", non_accrual="x"),
                loan("ALPHA FUND", 98.0, "1"),
            ],
            [],
        )["flags"]
        self.assertEqual(flag["lien"], "other debt")
        self.assertEqual([p["in_flag"] for p in flag["pieces"]], [True, False])

    def test_lien_is_reported_only_as_stated(self):
        self.assertEqual(lien_as_stated("Acme | Term Loan"), "not stated")
        self.assertEqual(lien_as_stated("Acme | One stop 1"), "unitranche")

    def test_a_reported_zero_is_a_mark(self):
        [flag] = run([loan("ALPHA FUND", 0.0, "1")], [loan("ALPHA FUND", 80.0, "1", period=JUNE)])[
            "flags"
        ]
        self.assertEqual((flag["mark"], flag["reasons"]), (0.0, ["mark fell", "marked under 80"]))

    def test_undrawn_line_does_not_look_like_a_fall(self):
        drawn = loan("ALPHA FUND", 98.0, "1")
        undrawn = replace(drawn, fair_value=5.0, cost=6.0, principal=50.0)
        result = run([drawn, undrawn], [loan("ALPHA FUND", 98.0, "1", period=JUNE)])
        self.assertEqual(result["flags"], [])

    def test_reports_new_non_accrual_even_for_a_discounted_loan(self):
        result = run(
            [loan("ALPHA FUND", 30.0, "1", cost=40.0, non_accrual="Non-accrual.")],
            [loan("ALPHA FUND", 35.0, "1", cost=40.0, period=JUNE)],
        )
        [flag] = result["flags"]
        self.assertEqual(flag["reasons"], ["newly on non-accrual"])
        self.assertIsNone(flag["mark"])
        self.assertEqual(flag["non_accrual_value_to_cost"], 75.0)

    def test_accruing_lot_does_not_give_the_non_accrual_mark(self):
        stopped = loan("ALPHA FUND", 30.0, "1", cost=40.0, non_accrual="Non-accrual.")
        [flag] = run([stopped, loan("ALPHA FUND", 99.0, "1")], [])["flags"]
        self.assertIsNone(flag["mark"])

    def test_an_accruing_lot_does_not_give_the_earlier_non_accrual_mark(self):
        def lots(period):
            return [
                loan("ALPHA FUND", 100.0, "1", period=period),
                loan("ALPHA FUND", 27.0, "1", cost=80.0, period=period, non_accrual="n"),
            ]

        [flag] = run(lots(date(2026, 9, 30)), lots(JUNE))["flags"]
        self.assertEqual((flag["mark"], flag["prior_mark"]), (None, None))

    def test_a_written_down_loan_is_priced_though_it_cost_far_more(self):
        self.assertTrue(funded(loan("A", 10.0, "1", principal=100.0, cost=270.0)))
        self.assertFalse(
            funded(loan("A", 90.0, "1", principal=100.0, cost=270.0, label="Term Loan SONIA + 5%"))
        )
        self.assertFalse(funded(loan("A", 110.0, "1", principal=100.0, cost=130.0)))

    def test_a_small_side_line_does_not_stand_for_the_loan(self):
        side = loan("A", 1.0, "1", principal=1.0, cost=1.0, non_accrual="stopped")
        unpriced = loan("A", 10.0, "1", principal=100.0, cost=50.0)
        self.assertIsNone(stake_mark([side, unpriced]))

    def test_refuses_quarters_in_the_wrong_order(self):
        with self.assertRaises(ValueError):
            run([loan("ALPHA FUND", 80.0, "1", period=JUNE)], [loan("ALPHA FUND", 97.0, "1")])


if __name__ == "__main__":
    unittest.main()
