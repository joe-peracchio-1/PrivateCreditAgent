"""Draw a sample of review flags for hand-checking against the filings."""

import random
import sys
from collections import Counter
from pathlib import Path

import polars as pl

from private_credit.matching.review import review
from private_credit.store.database import open_quarters
from private_credit.store.portfolio import Portfolio

# How many flags to draw of each kind. A flag with several reasons counts as the
# first kind here that applies.
QUOTAS = {
    "newly on non-accrual": 8,
    "still on non-accrual": 4,
    "mark fell": 10,
    "marked unlike other managers": 8,
    "marked under 80": 6,
}
PER_FUND = 2  # so that one fund's habits do not dominate
SEED = 2026


def pick(flags: list[dict], quotas: dict = QUOTAS, seed: int = SEED) -> list[dict]:
    """Choose flags at random within each kind, rarest kind first."""
    order = list(flags)
    random.Random(seed).shuffle(order)
    chosen, used = [], Counter()
    for kind, quota in quotas.items():
        taken = 0
        for flag in order:
            first = next((k for k in quotas if k in flag["reasons"]), None)
            if first == kind and taken < quota and used[flag["cik"]] < PER_FUND:
                chosen.append(flag)
                used[flag["cik"]] += 1
                taken += 1
    return chosen


def all_flags(current: Portfolio, prior: Portfolio) -> list[dict]:
    """Flags from every fund whose filings reconcile in both quarters."""

    def reconciling(portfolio):
        return {
            h.cik
            for h in portfolio.holdings
            if portfolio.checks[h.accession].status == "reconciles"
        }

    funds = sorted(reconciling(current) & reconciling(prior))
    found = []
    for cik in funds:
        result = review(current, prior, cik)
        found += [flag | {"cik": cik, "fund": result["name"]} for flag in result["flags"]]
    return found


def describe(pieces: list[dict]) -> str:
    """One line per piece. An asterisk marks the lines the flag is about."""

    def number(value, form="{:,.0f}"):
        return "-" if value is None else form.format(value)

    return "\n".join(
        f"{'*' if p['in_flag'] else ' '} owed {number(p['principal'])} | "
        f"cost {number(p['cost'])} | value {number(p['fair_value'])} | "
        f"mark {number(p['mark'], '{:.1f}')} | "
        f"rate {number(p['rate'] and 100 * p['rate'], '{:.2f}%')}"
        f"{' | NON-ACCRUAL' if p['non_accrual'] else ''}"
        f"{' | ' + p['kind'] if p.get('kind') else ''}"
        for p in pieces
    )


def lenders(peers: list[dict]) -> str:
    """One line per other lender, so the comparison can be checked."""
    return "\n".join(
        f"{p['lender']} | mark {p['mark']} | {p['match']} | {p['filing_url']}" for p in peers
    )


def unseen(flags: list[dict], labeled: list[Path]) -> list[dict]:
    """Leave out loans already in an earlier sample, since fixes were made from those."""
    seen = {
        (row["fund"], row["label_as_filed"])
        for path in labeled
        for row in pl.read_csv(path, infer_schema=False).iter_rows(named=True)
    }
    return [f for f in flags if (f["fund"], f["label_as_filed"]) not in seen]


def to_frame(flags: list[dict]) -> pl.DataFrame:
    def text(value):
        return "" if value is None else str(value)

    return pl.DataFrame(
        [
            {
                "kind": next(k for k in QUOTAS if k in f["reasons"]),
                "fund": f["fund"],
                "company": f["company"],
                "lien": f["lien"],
                "spread": text(f["spread"]),
                "maturity": text(f["maturity_month"]),
                "mark": text(f["mark"]),
                "prior_mark": text(f["prior_mark"]),
                "other_managers_median": text(f["peer_median"]),
                "other_managers": text(f["peer_managers"]),
                "fair_value": text(f["fair_value"]),
                "footnote": text(f["non_accrual_footnote"]),
                "pieces": describe(f["pieces"]),
                "lenders": lenders(f["peers"]),
                "numbers_right": "",
                "comparison_right": "",
                "worth_a_look": "",
                "notes": "",
                "label_as_filed": f["label_as_filed"],
                "filing_url": f["filing_url"],
                "prior_filing_url": text(f["prior_filing_url"]),
            }
            for f in flags
        ]
    )


def main() -> None:
    target, *labeled = sys.argv[1:]
    target = Path(target)
    if target.exists():
        sys.exit(f"{target} already exists; not overwriting hand-checked work")
    flags = all_flags(*open_quarters())
    chosen = pick(unseen(flags, [Path(p) for p in labeled]))
    target.parent.mkdir(parents=True, exist_ok=True)
    to_frame(chosen).write_csv(target, include_bom=True)
    funds = len({f["cik"] for f in flags})
    print(f"{len(flags)} flags from {funds} funds; wrote {len(chosen)} to {target}")
    for kind in QUOTAS:
        total = sum(next((k for k in QUOTAS if k in f["reasons"]), None) == kind for f in flags)
        print(
            f"  {kind}: {sum(kind == next(k for k in QUOTAS if k in f['reasons']) for f in chosen)} of {total}"
        )


if __name__ == "__main__":
    main()
