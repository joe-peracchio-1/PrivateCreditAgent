import tempfile
import unittest
from pathlib import Path

from private_credit.evaluation.flag_sample import pick, unseen


def flag(cik, *reasons):
    return {"cik": cik, "reasons": list(reasons)}


class PickTest(unittest.TestCase):
    def test_fills_each_quota_and_limits_one_fund(self):
        flags = [flag("1", "mark fell") for _ in range(5)] + [flag("2", "mark fell")]
        chosen = pick(flags, {"mark fell": 4})
        self.assertEqual(sorted(f["cik"] for f in chosen), ["1", "1", "2"])

    def test_leaves_out_loans_already_labeled(self):
        flags = [{"fund": "F", "label_as_filed": "Old"}, {"fund": "F", "label_as_filed": "New"}]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.csv"
            path.write_text("fund,label_as_filed\nF,Old\n")
            self.assertEqual(unseen(flags, [path]), flags[1:])

    def test_a_flag_counts_as_its_first_kind_only(self):
        both = flag("1", "newly on non-accrual", "mark fell")
        chosen = pick([both], {"newly on non-accrual": 1, "mark fell": 1})
        self.assertEqual(chosen, [both])


if __name__ == "__main__":
    unittest.main()
