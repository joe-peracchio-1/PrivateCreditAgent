import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

from private_credit.ingest import holdings as h

BASE = {
    "adsh": "0000000001-26-000001",
    "cik": "1",
    "name": "EXAMPLE BDC",
    "ddate": "2026-09-30",
    "period": "2026-09-30",
    "filed": "2026-11-10",
    "form": "10-Q",
    "inlineurl": "https://example.test/filing",
    h.IDENTIFIER: "Acme, LLC | First lien",
    h.ISSUER: "",
    h.FAIR_VALUE: "95.0",
    h.PRINCIPAL: "100.0",
}


def load(*rows, columns=tuple(BASE)):
    lines = ["\t".join(columns)]
    lines += ["\t".join(row.get(c, "") for c in columns) for row in rows]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "set.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("soi.tsv", "\n".join(lines) + "\n")
        return h.load_holdings(path)


class LoadHoldingsTest(unittest.TestCase):
    def test_parses_types_and_leaves_absent_values_empty(self):
        [holding] = load(BASE)
        self.assertEqual(holding.period, date(2026, 9, 30))
        self.assertEqual(holding.fair_value, 95.0)
        self.assertEqual(holding.principal, 100.0)
        self.assertIsNone(holding.cost)
        self.assertIsNone(holding.maturity)

    def test_skips_prior_period_totals_and_unvalued_rows(self):
        rows = [
            BASE | {"ddate": "2025-12-31"},
            BASE | {h.IDENTIFIER: ""},
            BASE | {h.FAIR_VALUE: ""},
        ]
        self.assertEqual(load(*rows), [])

    def test_falls_back_to_issuer_name(self):
        [holding] = load(BASE | {h.IDENTIFIER: "", h.ISSUER: "Acme, LLC"})
        self.assertEqual(holding.label, "Acme, LLC")

    def test_keeps_quote_characters_in_labels(self):
        [holding] = load(BASE | {h.IDENTIFIER: '"Acme" Holdings'})
        self.assertEqual(holding.label, '"Acme" Holdings')

    def test_reports_missing_columns(self):
        columns = tuple(c for c in BASE if c != h.FAIR_VALUE)
        with self.assertRaisesRegex(ValueError, "Fair Value"):
            load(BASE, columns=columns)


class IssuerOnlyTest(unittest.TestCase):
    def test_drops_a_stray_issuer_only_line(self):
        rows = [
            BASE | {h.IDENTIFIER: f"Borrower {n}, LLC | Loan", h.FAIR_VALUE: f"{n}.0"}
            for n in range(1, 5)
        ]
        rows.append(BASE | {h.IDENTIFIER: "", h.ISSUER: "Borrower 1, LLC"})
        self.assertEqual(len(load(*rows)), 4)


class SkipRowsTest(unittest.TestCase):
    def test_skips_joint_venture_and_breakdown_rows(self):
        columns = (*BASE, h.SUBSIDIARY, h.BREAKDOWNS[0])
        rows = [
            BASE | {h.SUBSIDIARY: "Example JV [Member]"},
            BASE | {h.IDENTIFIER: "First Lien [Member]", h.BREAKDOWNS[0]: "Chemicals"},
        ]
        self.assertEqual(load(*rows, columns=columns), [])


if __name__ == "__main__":
    unittest.main()
