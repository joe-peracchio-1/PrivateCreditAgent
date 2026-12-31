import tempfile
import unittest
from pathlib import Path

import polars as pl

from private_credit.evaluation.labeling import next_blank, read_sample, save_sample, set_answer


def sample(*answers):
    return pl.DataFrame(
        {"label": [f"row {i}" for i in range(len(answers))], "correct": list(answers)},
        schema={"label": pl.String, "correct": pl.String},
    )


class LabelingTest(unittest.TestCase):
    def test_next_blank_skips_answered_rows_and_wraps(self):
        self.assertEqual(next_blank(sample("y", "", "y")), 1)
        self.assertEqual(next_blank(sample("", "y", "y"), after=1), 0)
        self.assertIsNone(next_blank(sample("y", "none")))

    def test_answers_survive_a_save_and_reload(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.csv"
            save_sample(set_answer(sample("", ""), 1, "  Acme, LLC "), path)
            self.assertEqual(read_sample(path)["correct"].to_list(), ["", "Acme, LLC"])


if __name__ == "__main__":
    unittest.main()
