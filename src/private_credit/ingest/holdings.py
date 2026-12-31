"""Load loan and investment holdings from an SEC BDC data set ZIP."""

import csv
import io
import sys
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from private_credit.ingest.totals import clean

IDENTIFIER = "Investment, Identifier Axis"
ISSUER = "Investment, Issuer Name Axis"
FAIR_VALUE = "Investment Owned, Fair Value"
COST = "Investment Owned, Cost"
PRINCIPAL = "Investment Owned, Balance, Principal Amount"
SPREAD = "Investment, Basis Spread, Variable Rate"
RATE = "Investment Interest Rate"
PIK_RATE = "Investment, Interest Rate, Paid in Kind"
MATURITY = "Investment Maturity Date"
SUBSIDIARY = "Investment Company, Nonconsolidated Subsidiary Axis"
BREAKDOWNS = ("Industry Sector Axis", "Investment Type Axis")

REQUIRED = (
    "adsh",
    "cik",
    "name",
    "ddate",
    "period",
    "filed",
    "form",
    "inlineurl",
    IDENTIFIER,
    FAIR_VALUE,
)


@dataclass(frozen=True)
class Holding:
    cik: str
    filer: str
    accession: str
    form: str
    period: date
    filed: date
    label: str  # free text: borrower name, usually mixed with loan terms
    fair_value: float
    cost: float | None
    principal: float | None
    spread: float | None
    rate: float | None
    pik_rate: float | None
    maturity: str | None  # left as filed
    filing_url: str
    non_accrual: str | None = None  # footnote saying so, if the filing has one
    kind: str | None = None  # "revolver" or "delayed draw", as the filing's table says


def _number(text: str | None) -> float | None:
    try:
        return float(text) if text else None
    except ValueError:
        return None


def _parse(row: dict[str, str]) -> Holding | None:
    """Return a holding, or None for rows that are not the fund's own current position."""
    label = row.get(IDENTIFIER) or row.get(ISSUER)
    fair_value = _number(row.get(FAIR_VALUE))
    if not label or fair_value is None or row["ddate"] != row["period"]:
        return None
    if row.get(SUBSIDIARY):  # held by a joint venture, not by the fund itself
        return None
    if "[Member]" in label and any(row.get(axis) for axis in BREAKDOWNS):
        return None  # a slice of the portfolio by industry or type
    return Holding(
        cik=row["cik"],
        filer=row["name"],
        accession=row["adsh"],
        form=row["form"],
        period=date.fromisoformat(row["period"]),
        filed=date.fromisoformat(row["filed"]),
        label=label,
        fair_value=fair_value,
        cost=_number(row.get(COST)),
        principal=_number(row.get(PRINCIPAL)),
        spread=_number(row.get(SPREAD)),
        rate=_number(row.get(RATE)),
        pik_rate=_number(row.get(PIK_RATE)),
        maturity=row.get(MATURITY) or None,
        filing_url=row["inlineurl"],
    )


def _drop_unidentified(parsed: list[tuple[Holding, bool]]) -> list[Holding]:
    """Where a filing identifies its positions, drop the few lines that only name an issuer.

    Those come from other tables that describe positions already listed.
    """
    lines = Counter(h.accession for h, _ in parsed)
    unnamed = Counter(h.accession for h, identified in parsed if not identified)
    return [
        h
        for h, identified in parsed
        if identified or unnamed[h.accession] >= 0.3 * lines[h.accession]
    ]


def load_holdings(zip_path: str | Path) -> list[Holding]:
    """Read current-period holdings from the soi.tsv inside a data set ZIP."""
    csv.field_size_limit(10**9)
    with zipfile.ZipFile(zip_path) as archive, archive.open("soi.tsv") as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
        reader = csv.DictReader(text, delimiter="\t", quoting=csv.QUOTE_NONE)
        missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"soi.tsv is missing columns: {', '.join(missing)}")
        parsed = [(h, bool(row.get(IDENTIFIER))) for row in reader if (h := _parse(row))]
    return clean(_drop_unidentified(parsed))


def main() -> None:
    for path in sys.argv[1:]:
        holdings = load_holdings(path)
        filers = len({h.cik for h in holdings})
        print(f"{path}: {len(holdings):,} holdings from {filers} filers")


if __name__ == "__main__":
    main()
