import unittest

import polars as pl

from private_credit.evaluation.score import score


class ScoreTest(unittest.TestCase):
    def test_counts_checked_rows_and_reports_mistakes(self):
        sample = pl.DataFrame(
            {
                "label": [
                    "Acme, LLC | First lien",
                    "Beta Inc. | Revolver",
                    "Gamma Corp | Loan",
                    "Delta LLC",
                ],
                "extracted": ["Acme, LLC", "Beta Inc.", "Gamma Corp", "Delta LLC"],
                "correct": ["y", "Beta Holdings Inc.", "none", None],
            }
        )
        checked, mistakes = score(sample)
        self.assertEqual(checked, 3)
        self.assertEqual([m["expected"] for m in mistakes], ["Beta Holdings Inc.", ""])


if __name__ == "__main__":
    unittest.main()
