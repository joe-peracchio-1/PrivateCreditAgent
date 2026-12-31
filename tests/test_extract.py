import unittest
from dataclasses import replace
from datetime import date

from private_credit.ingest.extract import Details, add_details, extract, kind, row_key
from private_credit.ingest.holdings import Holding


def context(name, label, instant="2026-09-30"):
    return (
        f'<xbrli:context id="{name}"><xbrli:entity><xbrli:segment>'
        f'<xbrldi:typedMember dimension="us-gaap:InvestmentIdentifierAxis">'
        f"<a:domain>{label}</a:domain></xbrldi:typedMember></xbrli:segment></xbrli:entity>"
        f"<xbrli:period><xbrli:instant>{instant}</xbrli:instant></xbrli:period>"
        f"</xbrli:context>"
    )


def row(context_name, *cells):
    value = (
        f'<ix:nonFraction name="us-gaap:InvestmentOwnedAtFairValue" '
        f'contextRef="{context_name}">10</ix:nonFraction>'
    )
    return "<tr>" + "".join(f"<td><span>{c}</span></td>" for c in cells) + f"<td>{value}</td></tr>"


class ExtractTest(unittest.TestCase):
    def test_reads_maturity_and_kind_from_the_tagged_row(self):
        page = (
            context("c1", "Acme LLC 1")
            + context("c2", "Acme LLC 2")
            + context("old", "Acme LLC 1", "2025-12-31")
            + "<table>"
            + row("c1", "Acme LLC", "Revolver 1L 03/25", "3/5/2032")
            + row("c2", "Acme LLC", "TL 1L 03/25", "03/32")
            + row("old", "Acme LLC", "TL", "1/2040")
            + "</table>"
        )
        found = {r["label"]: r for r in extract(page, "2026-09-30")}
        self.assertEqual(
            (found["Acme LLC 1"]["maturity"], found["Acme LLC 1"]["kind"]), ("2032-03", "revolver")
        )
        self.assertEqual(
            (found["Acme LLC 2"]["maturity"], found["Acme LLC 2"]["kind"]), ("2032-03", None)
        )

    def test_positions_come_out_in_the_order_the_page_gives_them(self):
        names = [f"c{i}" for i in range(20)]
        shared = "".join(
            f'<ix:nonFraction name="us-gaap:InvestmentOwnedAtFairValue" contextRef="{n}">1'
            "</ix:nonFraction>"
            for n in names
        )
        page = "".join(context(n, f"Acme {n}") for n in names)
        page += f"<table><tr><td>{shared}</td></tr></table>"
        self.assertEqual(
            [r["label"] for r in extract(page, "2026-09-30")], [f"Acme {n}" for n in names]
        )

    def test_key_ignores_the_dashes_and_quotes_the_data_set_drops(self):
        self.assertEqual(
            row_key("'Debt \u2013217.3% United States'"), row_key("Debt  217.3% United States")
        )

    def test_a_date_pattern_is_not_a_delayed_draw(self):
        self.assertIsNone(kind("Term Loan M/DD 5/18/2033"))
        self.assertIsNone(kind("MM/DD/YY"))
        self.assertEqual(kind("TL 1L DD 03/25"), "delayed draw")

    def test_a_purchase_date_alone_is_not_a_maturity(self):
        page = context("c1", "Acme LLC") + "<table>" + row("c1", "Acme LLC", "04/2023") + "</table>"
        self.assertIsNone(extract(page, "2026-09-30")[0]["maturity"])

    def test_a_purchase_date_is_read_only_under_a_heading_that_says_so(self):
        table = "<table>" + row("c1", "Acme LLC", "2/13/2024", "2/2032") + "</table>"
        heading = "<table><tr><td>Acquisition <br/>Date</td></tr></table>"
        page = context("c1", "Acme LLC")
        self.assertIsNone(extract(page + table, "2026-09-30")[0]["acquired"])
        self.assertEqual(extract(page + heading + table, "2026-09-30")[0]["acquired"], "2024-02")

    def test_a_footnote_saying_non_accrual_is_tied_to_its_position(self):
        page = (
            context("c1", "Acme LLC")
            + context("c2", "Beta LLC")
            + '<table><tr><td><ix:nonFraction id="f1" contextRef="c1" '
            'name="us-gaap:InvestmentOwnedAtFairValue">1</ix:nonFraction></td></tr>'
            '<tr><td><ix:nonFraction id="f2" contextRef="c2" '
            'name="us-gaap:InvestmentOwnedAtFairValue">1</ix:nonFraction></td></tr></table>'
            + '<ix:footnote id="n1" continuedAt="n2">(8) Loan was on </ix:footnote>'
            '<ix:continuation id="n2">non-accrual status.</ix:continuation>'
            '<ix:relationship fromRefs="f1" toRefs="n1"/>'
        )
        found = {r["label"]: r["non_accrual"] for r in extract(page, "2026-09-30")}
        self.assertEqual(found, {"Acme LLC": "Loan was on non-accrual status.", "Beta LLC": None})


class DetailsTest(unittest.TestCase):
    def test_a_cut_off_label_matches_only_when_the_answers_agree(self):
        stem = "Acme LLC " + "very long description " * 12

        def record(end, maturity):
            return {
                "accession": "a",
                "key": row_key(stem + end),
                "maturity": maturity,
                "kind": None,
            }

        one = Details([record("Term Loan", "2030-01")])
        found = one.get("a", stem)
        assert found is not None
        self.assertEqual(found["maturity"], "2030-01")
        two = Details([record("Term Loan", "2030-01"), record("Revolver", "2031-01")])
        self.assertIsNone(two.get("a", stem))
        self.assertIsNone(one.get("a", "Acme LLC"))


class AddDetailsTest(unittest.TestCase):
    def test_keeps_the_data_sets_maturity_and_fills_a_missing_one(self):
        records = [
            {"accession": "a", "key": row_key("Acme"), "maturity": "2030-01", "kind": "revolver"}
        ]
        line = Holding(
            "1",
            "F",
            "a",
            "10-Q",
            date(2026, 9, 30),
            date(2026, 11, 1),
            "Acme",
            1.0,
            1.0,
            1.0,
            None,
            None,
            None,
            None,
            "u",
        )
        [missing] = add_details([line], records)
        [kept] = add_details([replace(line, maturity="2029-06-30")], records)
        self.assertEqual((missing.maturity, missing.kind), ("2030-01", "revolver"))
        self.assertEqual(kept.maturity, "2029-06-30")


if __name__ == "__main__":
    unittest.main()
