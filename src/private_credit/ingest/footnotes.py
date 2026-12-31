"""Read non-accrual status from the footnotes in an SEC BDC data set.

The holdings table does not tag it, but num.tsv carries each value's footnotes,
joined with " | ". Wording is free text and differs by filer.
"""

import csv
import io
import re
import zipfile
from datetime import date, datetime
from pathlib import Path

_NON_ACCRUAL = re.compile(r"non[- ]?accru", re.IGNORECASE)
# Denials, exclusions and accounting policy, none of which describe the position.
_NOT_A_STATUS = re.compile(
    r"\b(no|not|none|exclud\w*|includ\w*|net of|will|may|would|when|generally)\b", re.IGNORECASE
)
_DATE = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|October|"
    r"November|December) (\d{1,2}), (\d{4})"
)
_IDENTIFIER = re.compile(r"InvestmentIdentifierAxis\([^)]*\)=(.*?)(?:\(\w*\))?;(?=\w+Axis\(|$)")


def non_accrual_note(footnote: str, period: date) -> str | None:
    """The sentence saying a position is on non-accrual at period, if there is one."""
    for part in footnote.split(" | "):
        # Only the first sentence: longer footnotes go on to explain policy.
        first = re.split(r"(?<=\.)\s+(?=[A-Z])", re.sub(r'^["\s]*(\(\d+\)\s*)?', "", part))[0]
        if not _NON_ACCRUAL.search(first) or _NOT_A_STATUS.search(first):
            continue
        dates = [datetime.strptime(" ".join(d), "%B %d %Y").date() for d in _DATE.findall(first)]
        if not dates or period in dates:
            return first.strip('" ')
    return None


def label_key(label: str) -> str:
    """Compare labels across tables, which quote them differently."""
    return label.replace('"', "").strip()


def non_accrual_positions(zip_path: str | Path) -> dict[tuple[str, str], str]:
    """Map (accession, label) to the footnote sentence, for current positions."""
    csv.field_size_limit(10**9)
    found = {}
    with zipfile.ZipFile(zip_path) as archive:

        def table(name):
            text = io.TextIOWrapper(
                archive.open(name), encoding="utf-8", errors="replace", newline=""
            )
            return csv.DictReader(text, delimiter="\t", quoting=csv.QUOTE_NONE)

        periods = {
            r["adsh"]: date.fromisoformat(r["period"])
            if "-" in r["period"]
            else datetime.strptime(r["period"], "%Y%m%d").date()
            for r in table("datasets/sub.tsv")
            if r["period"]
        }
        for row in table("datasets/num.tsv"):
            period = periods.get(row["adsh"])
            if (
                not period
                or not row["footnote"]
                or not _NON_ACCRUAL.search(row["footnote"])
                or row["ddate"].replace("-", "") != period.strftime("%Y%m%d")
            ):
                continue
            label = _IDENTIFIER.search(row["segments"])
            if label and (note := non_accrual_note(row["footnote"], period)):
                found[row["adsh"], label_key(label[1])] = note
    return found
