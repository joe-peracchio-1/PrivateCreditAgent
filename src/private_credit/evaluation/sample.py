"""Draw a random sample of holdings for hand-checking borrower names."""

import sys
from pathlib import Path

import polars as pl

from private_credit.ingest.holdings import load_holdings
from private_credit.matching.borrowers import extract_borrower

SIZE = 100
SEED = 2026


def build_sample(holdings, size: int = SIZE, seed: int = SEED) -> pl.DataFrame:
    frame = pl.DataFrame(
        [{"filer": h.filer, "label": h.label, "filing_url": h.filing_url} for h in holdings]
    )
    sample = frame.sample(n=min(size, frame.height), seed=seed)
    extracted = [extract_borrower(label) or "" for label in sample["label"]]
    return sample.select(
        "filer",
        "label",
        pl.Series("extracted", extracted, dtype=pl.String),
        pl.lit("").alias("correct"),
        "filing_url",
    )


def main() -> None:
    source, target = sys.argv[1], Path(sys.argv[2])
    if target.exists():
        sys.exit(f"{target} already exists; not overwriting hand-checked work")
    target.parent.mkdir(parents=True, exist_ok=True)
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else SEED
    build_sample(load_holdings(source), seed=seed).write_csv(target, include_bom=True)
    print(f"wrote {target}")


if __name__ == "__main__":
    main()
