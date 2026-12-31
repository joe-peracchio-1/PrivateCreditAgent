"""Check loaded holdings against each filing's own reported portfolio total."""

import csv
import io
import sys
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from private_credit.ingest.holdings import load_holdings

# Tags a filing may use for the value of its whole portfolio, best first.
TOTAL_TAGS = ("InvestmentOwnedAtFairValue", "InvestmentsFairValueDisclosure", "Investments")


def _table(archive: zipfile.ZipFile, name: str):
    text = io.TextIOWrapper(archive.open(name), encoding="utf-8", errors="replace", newline="")
    return csv.DictReader(text, delimiter="\t", quoting=csv.QUOTE_NONE)


def reported_totals(zip_path: str | Path) -> dict[str, float]:
    csv.field_size_limit(10**9)
    with zipfile.ZipFile(zip_path) as archive:
        periods = {
            r["adsh"]: r["period"].replace("-", "") for r in _table(archive, "datasets/sub.tsv")
        }
        found = defaultdict(dict)
        for row in _table(archive, "datasets/num.tsv"):
            if (
                row["tag"] in TOTAL_TAGS
                and not row["segments"]
                and row["value"]
                and row["ddate"].replace("-", "") == periods.get(row["adsh"])
            ):
                found[row["adsh"]][row["tag"]] = float(row["value"])
    return {
        filing: next(values[t] for t in TOTAL_TAGS if t in values)
        for filing, values in found.items()
    }


def band(ratio: float) -> str:
    if ratio < 0.99:
        return "under by more than 1%"
    if ratio <= 1.01:
        return "within 1%"
    return "over by 1-10%" if ratio <= 1.1 else "over by more than 10%"


def ratios(holdings, totals: dict[str, float]) -> dict[str, float]:
    return {f: c.loaded / c.reported for f, c in checks(holdings, totals).items() if c.reported}


@dataclass(frozen=True)
class Check:
    loaded: float
    reported: float | None  # None when the filing reports no portfolio total

    @property
    def status(self) -> str:
        if not self.reported:
            return "unverified"
        return (
            "reconciles"
            if band(self.loaded / self.reported) == "within 1%"
            else "does not reconcile"
        )


def checks(holdings, totals: dict[str, float]) -> dict[str, Check]:
    """One Check per filing that has holdings."""
    sums = defaultdict(float)
    for holding in holdings:
        sums[holding.accession] += holding.fair_value
    return {f: Check(value, totals.get(f)) for f, value in sums.items()}


def main() -> None:
    for path in sys.argv[1:]:
        result = ratios(load_holdings(path), reported_totals(path))
        print(f"{path}: {len(result)} filings compared")
        counts = Counter(map(band, result.values()))
        for name in (
            "within 1%",
            "over by 1-10%",
            "over by more than 10%",
            "under by more than 1%",
        ):
            print(f"  {name}: {counts[name]}")


if __name__ == "__main__":
    main()
