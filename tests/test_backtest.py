import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

import polars as pl

from private_credit.evaluation.backtest import observations, rates, tally
from private_credit.ingest.holdings import Holding
from private_credit.store.database import build
from private_credit.store.portfolio import Portfolio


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
            0.05,
            None,
            None,
            "2029-06-30",
            "url",
            non_accrual=note,
        )
        for name, value, note in loans
    ]
    return Portfolio(holdings, {})


class BacktestTest(unittest.TestCase):
    def test_each_flag_is_followed_into_later_quarters(self):
        quarters = [
            ("2025Q4", quarter(date(2025, 12, 31), ("Falls", 99.0, None), ("Holds", 99.0, None))),
            ("2026Q1", quarter(date(2026, 3, 31), ("Falls", 90.0, None), ("Holds", 99.0, None))),
            ("2026Q2", quarter(date(2026, 6, 30), ("Falls", 70.0, "on"), ("Holds", 99.0, None))),
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.duckdb"
            build(path, quarters)
            found = {
                (r["quarter"], r["company"]): r for r in observations(path).iter_rows(named=True)
            }
        first = found["2026Q1", "falls"]
        self.assertEqual(
            (first["flagged"], first["non_accrual_1"], first["move_1"]), (True, True, -20.0)
        )
        self.assertEqual(found["2026Q1", "holds"]["non_accrual_1"], False)
        # There is no later quarter to judge the last one by.
        self.assertIsNone(found["2026Q2", "falls"]["non_accrual_1"])

    def test_the_other_lenders_are_followed_too(self):
        def funds(period, ours, theirs):
            holding = quarter(period, ("Split", ours, None)).holdings[0]
            other = replace(
                holding, cik="2", accession=f"b{period}", filer="Other", fair_value=theirs
            )
            return Portfolio([holding, other], {})

        quarters = [
            ("2025Q4", funds(date(2025, 12, 31), 80.0, 99.0)),
            ("2026Q1", funds(date(2026, 3, 31), 80.0, 99.0)),
            ("2026Q2", funds(date(2026, 6, 30), 80.0, 85.0)),
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.duckdb"
            build(path, quarters)
            found = observations(path).filter(cik="1", quarter="2026Q1")
        self.assertEqual(found.select("gap", "move_1", "peer_move_1").row(0), (-19.0, 0.0, -14.0))

    def test_the_expected_rate_is_taken_at_the_same_starting_mark(self):
        frame = pl.DataFrame(
            {
                "company": ["a", "b", "c", "d", "e"],
                "mark": [85.0, 85.0, 85.0, 99.0, 99.0],
                "flagged": [True, False, False, False, False],
                "bad": [True, True, False, False, False],
            }
        )
        found = rates(list(tally(frame, pl.col("flagged"), "bad").values()))
        self.assertEqual(found, {"loans": 1, "rate": 1.0, "expected": 0.5})


if __name__ == "__main__":
    unittest.main()
