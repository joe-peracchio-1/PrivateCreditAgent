import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

from private_credit.ingest.footnotes import non_accrual_note, non_accrual_positions

PERIOD = date(2026, 9, 30)


class NoteTest(unittest.TestCase):
    def test_reads_a_status_among_other_footnotes(self):
        text = "Co-investment. | The investment is on non-accrual status. See Note 2."
        self.assertEqual(non_accrual_note(text, PERIOD), "The investment is on non-accrual status.")
        self.assertIsNotNone(non_accrual_note("(7) Non-accruing debt investment.", PERIOD))

    def test_ignores_another_date(self):
        self.assertIsNone(
            non_accrual_note("Loan was on non-accrual status as of December 31, 2025.", PERIOD)
        )
        self.assertIsNotNone(
            non_accrual_note("Loan was on non-accrual status as of September 30, 2026.", PERIOD)
        )

    def test_ignores_denials_exclusions_and_policy(self):
        for text in (
            "As of September 30, 2026, the Company had no investments on non-accrual status.",
            "The rate on these investments, excluding those on non-accrual, contains PIK.",
            "Debt investments are generally placed on non-accrual status when doubtful.",
            "Gross additions include new investments and PIK (net of non-accrual amounts).",
        ):
            self.assertIsNone(non_accrual_note(text, PERIOD), text)


class PositionsTest(unittest.TestCase):
    def test_maps_current_values_to_their_label(self):
        note = "Non-accrual investment."
        columns = ("adsh", "ddate", "segments", "footnote")
        rows = [
            ("a", "20260930", "InvestmentIdentifierAxis(us-gaap/2026)=Acme | Loan();", note),
            ("a", "20251231", "InvestmentIdentifierAxis(us-gaap/2026)=Old | Loan();", note),
            (
                "a",
                "20260930",
                "InvestmentIdentifierAxis(us-gaap/2026)=Beta Loan;RangeAxis(x)=Minimum;",
                note,
            ),
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "set.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("datasets/sub.tsv", "adsh\tperiod\na\t20260930\n")
                archive.writestr(
                    "datasets/num.tsv", "\n".join("\t".join(r) for r in [columns, *rows]) + "\n"
                )
            self.assertEqual(
                non_accrual_positions(path), {("a", "Acme | Loan"): note, ("a", "Beta Loan"): note}
            )


if __name__ == "__main__":
    unittest.main()
