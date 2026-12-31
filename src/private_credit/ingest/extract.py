"""Read what a filing prints about each position but the data set leaves out.

    uv run python -m private_credit.ingest.extract data/raw/2026_11_bdc.zip

Every value in a filing's tables is tagged with the position it belongs to, using
the same label as the data set, so a position's row is found without matching
names. From that row come its maturity, whether it is a revolver or a delayed draw,
and in some filings the date the fund bought it. The row's text is kept too, so later rules need not read the page again.

Footnotes are read as well, for non-accrual status. The data set carries few of
them for quarters before mid-2026.
"""

import gzip
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

import polars as pl

from private_credit.ingest.filings import FOLDER, saved_path
from private_credit.ingest.footnotes import non_accrual_note
from private_credit.ingest.holdings import load_holdings

MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_NUMERIC_DATE = re.compile(r"\b(\d{1,2})/(?:\d{1,2}/)?(\d{4}|\d{2})\b")
_NAMED_DATE = re.compile(
    rf"\b({'|'.join(MONTHS)})[a-z]*\.? (?:\d{{1,2}}, )?(\d{{4}})\b", re.IGNORECASE
)
_KINDS = (
    ("revolver", re.compile(r"revolv", re.IGNORECASE)),
    # "DD" alone, not the day in a date pattern such as "M/DD".
    ("delayed draw", re.compile(r"delayed|\bDDTL\b|(?<![/\w])DD\b(?!/)", re.IGNORECASE)),
)


@dataclass
class _Context:
    """What one XBRL context identifies, as it is read."""

    id: str
    label: str = ""
    instant: str = ""
    axes: int = 0


class _Page(HTMLParser):
    """Collect table rows, the facts in them, and what each context identifies."""

    def __init__(self):
        super().__init__()
        self.contexts = {}  # id -> (label, instant, number of dimensions)
        self.rows = []  # (cell texts, contexts of the fair values in the row)
        self.tagged = {}  # context -> maturity text, where the filing tags one
        self.facts = {}  # fact id -> context
        self.footnotes = {}  # id of a footnote or its continuation -> text
        self.continued = {}  # the same ids -> id the text carries on at
        self.links = []  # (fact ids, footnote ids)
        self._notes = []  # footnotes being read
        self._context: _Context | None = None
        self._reading = None  # "label" or "instant" while inside that element
        # Rows being read; tables can nest. Contexts are a dict to keep the page's order.
        self._open: list[tuple[list[str], dict]] = []
        self._maturity = None

    def handle_starttag(self, tag, attrs):
        attributes = {name: value or "" for name, value in attrs}
        if tag == "xbrli:context":
            self._context = _Context(attributes.get("id", ""))
        elif tag in ("xbrldi:typedmember", "xbrldi:explicitmember") and self._context:
            self._context.axes += 1
            if "InvestmentIdentifierAxis" in attributes.get("dimension", ""):
                self._reading = "label"
        elif tag == "xbrli:instant" and self._context:
            self._reading = "instant"
        elif tag == "tr":
            self._open.append(([], {}))
        elif tag in ("td", "th") and self._open:
            self._open[-1][0].append("")
        elif tag in ("ix:footnote", "ix:continuation"):
            note = attributes.get("id")
            self._notes.append(note)
            self.footnotes.setdefault(note, "")
            self.continued[note] = attributes.get("continuedat")
        elif tag == "ix:relationship":
            self.links.append(
                (attributes.get("fromrefs", "").split(), attributes.get("torefs", "").split())
            )
        if tag in ("ix:nonfraction", "ix:nonnumeric") and attributes.get("id"):
            self.facts[attributes["id"]] = attributes.get("contextref")
        if (
            tag == "ix:nonfraction"
            and self._open
            and attributes.get("name", "").endswith("InvestmentOwnedAtFairValue")
        ):
            self._open[-1][1][attributes.get("contextref")] = None
        elif tag == "ix:nonnumeric" and attributes.get("name", "").endswith(
            "InvestmentMaturityDate"
        ):
            self._maturity = attributes.get("contextref")

    def handle_endtag(self, tag):
        if tag == "xbrli:context" and self._context:
            found = self._context
            if found.label:
                self.contexts[found.id] = (
                    " ".join(found.label.split()),
                    found.instant.strip(),
                    found.axes,
                )
            self._context = None
        elif tag in ("xbrldi:typedmember", "xbrli:instant"):
            self._reading = None
        elif tag == "tr" and self._open:
            cells, contexts = self._open.pop()
            if contexts:
                self.rows.append(([t for c in cells if (t := " ".join(c.split()))], contexts))
        elif tag == "ix:nonnumeric":
            self._maturity = None
        elif tag in ("ix:footnote", "ix:continuation") and self._notes:
            self._notes.pop()

    def footnote(self, note: str) -> str:
        """A footnote's whole text, following the pieces it is split into."""
        parts, seen = [], set()
        while note in self.footnotes and note not in seen:
            seen.add(note)
            parts.append(self.footnotes[note])
            note = self.continued.get(note) or ""
        return " ".join(" ".join(parts).split())

    def handle_data(self, data):
        for note in self._notes:
            self.footnotes[note] += data
        if self._reading == "label" and self._context:
            self._context.label += data
        elif self._reading == "instant" and self._context:
            self._context.instant += data
        elif self._open and self._open[-1][0]:
            self._open[-1][0][-1] += data
        if self._maturity:
            self.tagged[self._maturity] = self.tagged.get(self._maturity, "") + data


def row_key(label: str) -> str:
    """Compare a label on the page with the data set, which drops dashes and quotes."""
    return re.sub(r"[^a-z0-9%.()]", "", label.lower())


def months(text: str) -> list[str]:
    """Every date in a piece of text, as YYYY-MM."""
    found = [
        (int(y) + (2000 if len(y) == 2 else 0), int(m)) for m, y in _NUMERIC_DATE.findall(text)
    ]
    found += [(int(y), MONTHS.index(m.lower()) + 1) for m, y in _NAMED_DATE.findall(text)]
    return [f"{y}-{m:02d}" for y, m in found if 1 <= m <= 12 and 2000 <= y < 2070]


def kind(text: str) -> str | None:
    """Whether a description is of a credit line that may be partly undrawn."""
    return next((name for name, pattern in _KINDS if pattern.search(text)), None)


# A heading over a column of purchase dates. Filings word it several ways.
_ACQUIRED_HEADING = re.compile(
    r"(acquisition|investment|purchase)(\s|<[^>]*>|&#160;|&nbsp;)+date"
    r"|date(\s|<[^>]*>|&#160;|&nbsp;)+(of(\s|<[^>]*>|&#160;|&nbsp;)+)?(acquisition|investment|acquired)",
    re.IGNORECASE,
)


def extract(html: str, period: str) -> list[dict]:
    """One record per position at the period end (YYYY-MM-DD) that has a table row."""
    page = _Page()
    page.feed(html)
    page.close()
    found = {}  # label -> (number of dimensions, context, cells)
    for cells, contexts in page.rows:
        for context in contexts:
            label, instant, axes = page.contexts.get(context, ("", "", 0))
            # The plainest context is the one used in the schedule of investments.
            if instant == period and (label not in found or axes < found[label][0]):
                found[label] = (axes, context, cells)
    notes = {}  # label -> footnote saying it is on non-accrual
    for facts, footnotes in page.links:
        said = [
            n
            for f in footnotes
            if (n := non_accrual_note(page.footnote(f), date.fromisoformat(period)))
        ]
        if not said:
            continue
        for fact in facts:
            label, instant, _ = page.contexts.get(page.facts.get(fact), ("", "", 0))
            if instant == period:
                notes.setdefault(label, said[0])
    records = []
    dated = bool(_ACQUIRED_HEADING.search(html))
    for label, (_, context, cells) in found.items():
        text = " | ".join(cells)
        # Purchase dates are past, so the latest date from the period on is the maturity.
        ahead = [m for m in months(text) if m >= period[:7]]
        tagged = months(page.tagged.get(context, ""))
        # An earlier date is a purchase date only in a filing that has such a
        # column, and only on a row that also shows when the money is due.
        behind = [m for m in months(text) if m < period[:7]]
        acquired = min(behind) if dated and ahead and behind else None
        records.append(
            {
                "label": label,
                "key": row_key(label),
                "maturity": max(ahead, default=None),
                "tagged_maturity": tagged[0] if tagged else None,
                "kind": kind(text) or kind(label),
                "acquired": acquired,
                "non_accrual": notes.get(label),
                "row_text": text,
            }
        )
    return records


CUT = 250  # the data set cuts labels off at 255 bytes


class Details:
    """Look up what a filing's table printed for a holding."""

    def __init__(self, records):
        self.exact, self.filings = {}, defaultdict(list)
        for record in records:
            self.exact[record["accession"], record["key"]] = record
            self.filings[record["accession"]].append(record)

    def get(self, accession: str, label: str) -> dict | None:
        """The record for a label. A cut-off label must lead to one answer."""
        key = row_key(label)
        if found := self.exact.get((accession, key)):
            return found
        if len(label.encode()) < CUT:
            return None
        matches = [r for r in self.filings[accession] if r["key"].startswith(key)]
        answers = {(r["maturity"], r["kind"], bool(r.get("non_accrual"))) for r in matches}
        return matches[0] if len(answers) == 1 else None


SCHEMA = {
    "accession": pl.String,
    "label": pl.String,
    "key": pl.String,
    "maturity": pl.String,
    "tagged_maturity": pl.String,
    "kind": pl.String,
    "acquired": pl.String,
    "non_accrual": pl.String,
    "row_text": pl.String,
}


def extracted_path(zip_path: str | Path) -> Path:
    """Beside the folder holding the ZIP: data/raw/x.zip to data/extracted/x.parquet."""
    return Path(zip_path).parent.parent / "extracted" / f"{Path(zip_path).stem}.parquet"


def add_details(holdings: list, records) -> list:
    """Fill in what the filing pages say. A maturity the data set has is kept."""
    details = Details(records)

    def filled(h):
        found = details.get(h.accession, h.label)
        if not found:
            return h
        return replace(
            h,
            kind=found["kind"],
            maturity=h.maturity or found["maturity"],
            non_accrual=h.non_accrual or found.get("non_accrual"),
        )

    return [filled(h) for h in holdings]


def main() -> None:
    for zip_path in sys.argv[1:]:
        periods = {h.accession: h.period.isoformat() for h in load_holdings(zip_path)}
        records, missing = [], 0
        for number, (accession, period) in enumerate(sorted(periods.items()), 1):
            path = saved_path(accession, FOLDER)
            if not path.exists():
                missing += 1
                continue
            html = gzip.decompress(path.read_bytes()).decode("utf-8", errors="replace")
            records += [{"accession": accession} | r for r in extract(html, period)]
            if number % 25 == 0:
                print(f"  {number} of {len(periods)}", flush=True)
        target = extracted_path(zip_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(records, schema=SCHEMA).write_parquet(target)
        print(
            f"{zip_path}: {len(records):,} positions written to {target}; "
            f"{missing} filings not downloaded"
        )


if __name__ == "__main__":
    main()
