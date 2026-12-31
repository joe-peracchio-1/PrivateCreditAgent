import tempfile
import unittest
from pathlib import Path

from private_credit.evaluation.flag_labels import asked, next_open, read_flags, set_answers
from private_credit.evaluation.labeling import save_sample


class FlagLabelsTest(unittest.TestCase):
    def test_answers_survive_a_save_and_move_the_queue_on(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "flags.csv"
            path.write_text(
                "lenders,numbers_right,comparison_right,worth_a_look,notes\n"
                ",,,,\nOther | mark 90,,,,\n"
            )
            sample = set_answers(
                read_flags(path),
                0,
                {"numbers_right": "yes", "worth_a_look": "no", "notes": " a, b "},
            )
            save_sample(sample, path)
            sample = read_flags(path)
        self.assertEqual(sample["notes"][0], "a, b")
        self.assertEqual(next_open(sample, 0), 1)
        self.assertIn("comparison_right", asked(sample.row(1, named=True)))
        self.assertNotIn("comparison_right", asked(sample.row(0, named=True)))


if __name__ == "__main__":
    unittest.main()
