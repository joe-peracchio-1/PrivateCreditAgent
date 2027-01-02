"""Do flagged loans go on to get worse? Test the flags against later quarters.

    uv run python -m private_credit.evaluation.backtest

The quarters the cutoffs were chosen on are reported apart from the earlier ones,
which were held back.

Each quarter with one before it is screened with the review's own rules, using
nothing later. Every loan, flagged or not, is then followed forward. Flagged loans
are already marked lower, and a low mark predicts trouble by itself, so the two
groups are also compared at the same starting mark.
"""

import random
from collections import defaultdict
from pathlib import Path

import duckdb
import polars as pl

from private_credit.matching.review import (
    DROP,
    GAP_ABOVE,
    GAP_BELOW,
    LOW_REASON,
    manager_median,
    screen,
)
from private_credit.store.database import PATH, Stored

HORIZONS = (1, 2, 4)  # quarters ahead
FALL = 5.0  # a further fall worth worrying about, in points
# Starting marks, so loans are compared with others priced alike.
BANDS = (80.0, 90.0, 95.0, 98.0, 100.0)
# Narrower ones, to check the wide bands do not flatter a signal.
FINE_BANDS = (50, 60, 70, 75, 80, 85, 87.5, 90, 92.5, 94, 95, 96, 97, 97.5, 98, 98.5, 99, 99.5, 100)
CHEAP = 90.0  # the plain rule the flags are measured against: a mark below this
RESAMPLES = 500
TUNED_FROM = "2025"  # the cutoffs were chosen on signals from this year on

# Which loans of those screened each row of the report is about.
SIGNALS: dict[str, pl.Expr] = {
    # The price rule flags every loan that low, leaving none to compare with.
    "any flag but price": pl.col("moved"),
    "mark fell": pl.col("change") < -DROP,
    "below other managers": pl.col("gap") < -GAP_BELOW,
    "above other managers": pl.col("gap") > GAP_ABOVE,
}


def observations(path: Path = PATH) -> pl.DataFrame:
    """One row per loan and quarter screened, with what happened to it afterwards."""
    with duckdb.connect(str(path), read_only=True) as connection:
        [(sources,)] = connection.execute("select sources from builds").fetchall()
        quarters = sources.split()
        stakes = connection.execute(
            "select stake_id, previous_stake_id, mark, non_accrual from stakes"
        ).fetchall()
        stopped = set(
            connection.execute(
                "select distinct p.source, f.cik, p.company_key from positions p "
                "join filings f using (source, accession) "
                "where p.non_accrual is not null and p.company_key is not null"
            ).fetchall()
        )
        listed = set(
            connection.execute(
                "select distinct p.source, f.cik, p.company_key from positions p "
                "join filings f using (source, accession) where p.company_key is not null"
            ).fetchall()
        )
        statuses = connection.execute("select source, cik, status from filings").fetchall()
    filed = {(source, cik): status for source, cik, status in statuses}
    mark = {stake: value for stake, _, value, _ in stakes}
    on_non_accrual = {stake: bool(flag) for stake, _, _, flag in stakes}
    following = {before: stake for stake, before, _, _ in stakes if before is not None}

    rows = []
    prior = Stored(path, quarters[0])
    for at, quarter in enumerate(quarters[1:], 1):
        current = Stored(path, quarter)
        ids = {id(lots): stake for stake, lots in current._stakes.items()}
        for cik in sorted({h.cik for h in current.holdings}):
            for loan in screen(current, prior, cik):
                stake, company = ids[id(loan["rows"])], loan["company"]
                row = {
                    "quarter": quarter,
                    "cik": cik,
                    "company": company,
                    "reconciles": filed.get((quarter, cik)) == "reconciles",
                    "mark": loan["mark"],
                    "change": loan["change"],
                    "gap": loan["gap"],
                    "peer_median": loan["peer_median"],
                    "flagged": bool(loan["reasons"]),
                    # Flagged for something other than how low the mark is.
                    "moved": any(r != LOW_REASON for r in loan["reasons"]),
                    "non_accrual": on_non_accrual[stake],
                    # The borrower as a whole, at this fund.
                    "company_stopped": (quarter, cik, company) in stopped,
                }
                later = stake
                # The other lenders' own stakes, followed forward the same way.
                peers = [(h, was, ids[id(lots)]) for h, was, _, lots, _ in loan["others"]]
                troubled = False
                for ahead in range(1, max(HORIZONS) + 1):
                    then = quarters[at + ahead] if at + ahead < len(quarters) else None
                    later = following.get(later) if later is not None else None
                    if then is None or (then, cik) not in filed:
                        then = None  # nothing to judge by
                    else:
                        troubled = troubled or (then, cik, company) in stopped
                    peers = [(h, was, following.get(peer)) for h, was, peer in peers]
                    peers = [p for p in peers if p[2] is not None]
                    if ahead not in HORIZONS:
                        continue
                    # The same lenders before and after, so a changed group is not a move.
                    held = [p for p in peers if then and mark.get(p[2]) is not None]
                    now, _ = manager_median([(h, was) for h, was, _ in held])
                    after, _ = manager_median([(h, mark[peer]) for h, _, peer in held])
                    row[f"peer_move_{ahead}"] = (
                        None if now is None or after is None else after - now
                    )
                    seen = then is not None and later is not None
                    value = mark.get(later) if seen else None
                    row[f"non_accrual_{ahead}"] = troubled if then else None
                    row[f"gone_{ahead}"] = later is None if then else None
                    row[f"exited_{ahead}"] = (then, cik, company) not in listed if then else None
                    row[f"move_{ahead}"] = (
                        value - loan["mark"]
                        if value is not None and loan["mark"] is not None
                        else None
                    )
                rows.append(row)
        prior = current
    return pl.DataFrame(rows, infer_schema_length=None)


def tally(
    frame: pl.DataFrame,
    signal: pl.Expr,
    outcome: str,
    bands: tuple = BANDS,
    price: str = "mark",
) -> dict[str, list[tuple]]:
    """Per borrower: (starting mark band, has the signal, loans, loans with the outcome)."""
    counts = (
        frame.filter(pl.col(outcome).is_not_null())
        .group_by(
            "company",
            band=pl.sum_horizontal(pl.col(price) >= edge for edge in bands),
            hit=signal.fill_null(False),
        )
        .agg(loans=pl.len(), cases=pl.col(outcome).sum())
        .sort("company", "band", "hit")
    )
    found = defaultdict(list)
    for company, band, hit, loans, cases in counts.iter_rows():
        found[company].append((band, hit, loans, cases))
    return found


def rates(borrowers: list[list[tuple]]) -> dict | None:
    """How often the outcome follows the signal, against loans without it.

    "expected" is the rate among loans without the signal, weighted to the
    starting marks of the loans that have it.
    """
    totals = defaultdict(lambda: [0, 0])  # (band, hit) -> loans, cases
    for rows in borrowers:
        for band, hit, loans, cases in rows:
            total = totals[band, hit]
            total[0] += loans
            total[1] += cases
    flagged = cases = expected = 0
    for (band, hit), (loans, found) in totals.items():
        if hit and (others := totals.get((band, False))):
            flagged += loans
            cases += found
            expected += loans * others[1] / others[0]
    if not flagged:
        return None
    return {"loans": flagged, "rate": cases / flagged, "expected": expected / flagged}


def interval(borrowers: list[list[tuple]], seed: int = 0) -> tuple[float, float]:
    """A 95% range for rate minus expected, resampling borrowers.

    Many funds hold one borrower, so its loans are not separate pieces of evidence.
    """
    pick = random.Random(seed)
    found = sorted(
        drawn["rate"] - drawn["expected"]
        for _ in range(RESAMPLES)
        if (drawn := rates(pick.choices(borrowers, k=len(borrowers))))
    )
    return found[int(0.025 * len(found))], found[int(0.975 * len(found))]


def line(
    name: str,
    frame: pl.DataFrame,
    signal: pl.Expr,
    outcome: str,
    bands: tuple = BANDS,
    price: str = "mark",
) -> str:
    """One row of a report table."""
    borrowers = list(tally(frame, signal, outcome, bands, price).values())
    if not (found := rates(borrowers)):
        return f"| {name} | 0 | | | | |"
    low, high = interval(borrowers)
    ratio = f"{found['rate'] / found['expected']:.1f}x" if found["expected"] else ""
    return (
        f"| {name} | {found['loans']:,} | {found['rate']:.1%} | {found['expected']:.1%} "
        f"| {ratio} | {100 * low:+.1f} to {100 * high:+.1f} |"
    )


def table(title: str, rows: list[str]) -> str:
    head = "| Signal | Loans | Happened | Expected at that mark | Ratio | Gap, 95% range (points) |"
    return "\n".join([f"\n### {title}\n", head, "|---|---|---|---|---|---|", *rows])


def catches(frame: pl.DataFrame) -> str:
    """Of borrowers that went on non-accrual within 2 quarters, how many each rule picked.

    One row per borrower and quarter, picked if any fund's loan to it was.
    """
    borrowers = (
        frame.filter(pl.col("non_accrual_2").is_not_null())
        .with_columns(cheap=(pl.col("mark") < CHEAP).fill_null(False))
        .group_by("quarter", "company")
        .agg(pl.col("flagged", "moved", "cheap", "non_accrual_2").any())
    )
    bad = borrowers.filter("non_accrual_2").height
    rows = [
        "\n### Borrowers picked, and those that went on non-accrual within 2 quarters\n",
        "| Rule | Share picked | Picked that went bad | Bad ones caught |",
        "|---|---|---|---|",
    ]
    for name, rule in (
        ("any flag", pl.col("flagged")),
        ("any flag but price", pl.col("moved")),
        (f"marked under {CHEAP:.0f}", pl.col("cheap")),
        ("either", pl.col("flagged") | pl.col("cheap")),
    ):
        picked = borrowers.filter(rule)
        hits = picked.filter("non_accrual_2").height
        rows.append(
            f"| {name} | {picked.height / borrowers.height:.1%} "
            f"| {hits / max(picked.height, 1):.1%} | {hits / max(bad, 1):.1%} |"
        )
    return "\n".join(rows)


def who_moves(frame: pl.DataFrame) -> str:
    """When a fund marks a loan apart from others, whose mark gives way?"""
    rows = [
        "\n### Who moves after a disagreement (average change in points)\n",
        "| Fund marks the loan | Quarters later | Loans | Gap at start | Fund moved | Others moved |",
        "|---|---|---|---|---|---|",
    ]
    for name, signal in (
        ("below others", pl.col("gap") < -GAP_BELOW),
        ("close to others", pl.col("gap").abs() <= 1),
        ("above others", pl.col("gap") > GAP_ABOVE),
    ):
        for ahead in HORIZONS:
            both = frame.filter(
                signal,
                pl.col(f"move_{ahead}").is_not_null(),
                pl.col(f"peer_move_{ahead}").is_not_null(),
            )
            gap, ours, theirs = (
                both[c].mean() for c in ("gap", f"move_{ahead}", f"peer_move_{ahead}")
            )
            rows.append(
                f"| {name} | {ahead} | {both.height:,} | {gap:+.1f} | {ours:+.1f} | {theirs:+.1f} |"
            )
    return "\n".join(rows)


def report(frame: pl.DataFrame) -> str:
    """Every table, as Markdown."""
    accruing = frame.filter(~pl.col("company_stopped"), ~pl.col("non_accrual"))
    priced = frame.filter(~pl.col("non_accrual"), pl.col("mark").is_not_null())
    fallen = priced.with_columns(
        (pl.col(f"move_{ahead}") <= -FALL).alias(f"fell_{ahead}") for ahead in HORIZONS
    )
    parts = []
    for ahead in HORIZONS:
        parts.append(
            table(
                f"Borrower goes on non-accrual within {ahead} quarters",
                [
                    line(name, accruing, signal, f"non_accrual_{ahead}")
                    for name, signal in SIGNALS.items()
                ],
            )
        )
        parts.append(
            table(
                f"Mark {FALL:.0f} or more points lower {ahead} quarters later",
                [line(name, fallen, signal, f"fell_{ahead}") for name, signal in SIGNALS.items()],
            )
        )
        parts.append(
            table(
                f"Loan no longer listed on the same terms {ahead} quarters later",
                [line(name, priced, signal, f"gone_{ahead}") for name, signal in SIGNALS.items()],
            )
        )

    # Does it hold in both years, or does one bad quarter carry it?
    years = sorted({quarter[:4] for quarter in frame["quarter"]})
    parts.append(
        table(
            "By year: borrower on non-accrual within 2 quarters",
            [
                line(
                    f"signals in {year}",
                    accruing.filter(pl.col("quarter").str.starts_with(year)),
                    SIGNALS["any flag but price"],
                    "non_accrual_2",
                )
                for year in years
            ],
        )
    )
    parts.append(
        table(
            "By quarter: borrower on non-accrual within 2 quarters, any flag but price",
            [
                line(
                    quarter,
                    accruing.filter(pl.col("quarter") == quarter),
                    SIGNALS["any flag but price"],
                    "non_accrual_2",
                )
                for quarter in sorted(set(frame["quarter"]))
            ],
        )
    )

    # Other cutoffs, to see whether 3 and 5 points are reasonable.
    sweeps = [(f"fell more than {c}", pl.col("change") < -c) for c in (1, 2, 3, 5, 10)]
    sweeps += [(f"below others by more than {c}", pl.col("gap") < -c) for c in (2, 3, 5, 10)]
    sweeps += [(f"above others by more than {c}", pl.col("gap") > c) for c in (2, 3, 5, 10)]
    for outcome, frame_of, title in (
        ("non_accrual_2", accruing, "Other cutoffs: non-accrual within 2 quarters"),
        ("fell_2", fallen, "Other cutoffs: further fall within 2 quarters"),
    ):
        parts.append(table(title, [line(name, frame_of, s, outcome) for name, s in sweeps]))
    parts.append(catches(accruing))
    parts.append(who_moves(priced))

    # Is a low mark early? Judge the others' marks, and the loan, at the price the
    # others put on it.
    seen = priced.filter(pl.col("peer_median").is_not_null()).with_columns(
        (pl.col(f"peer_move_{ahead}") <= -FALL).alias(f"peers_fell_{ahead}") for ahead in HORIZONS
    )
    for title, outcome in (
        ("Others mark it 5+ points lower", "peers_fell"),
        ("Borrower on non-accrual", "non_accrual"),
    ):
        rows = seen if outcome == "peers_fell" else seen.filter(~pl.col("company_stopped"))
        parts.append(
            table(
                f"{title}, against loans others price alike",
                [
                    line(
                        f"{name}, {ahead}q",
                        rows,
                        SIGNALS[name],
                        f"{outcome}_{ahead}",
                        price="peer_median",
                    )
                    for name in ("below other managers", "above other managers")
                    for ahead in HORIZONS
                ],
            )
        )

    for title, rows, bands in (
        (
            f"Marked {CHEAP:.0f} or more at signal date",
            accruing.filter(pl.col("mark") >= CHEAP),
            BANDS,
        ),
        ("Narrower price bands", accruing, FINE_BANDS),
        ("Only filings that add up", accruing.filter("reconciles"), BANDS),
        ("Only filings that do not", accruing.filter(~pl.col("reconciles")), BANDS),
        ("Only loans other managers hold", accruing.filter(pl.col("gap").is_not_null()), BANDS),
    ):
        parts.append(
            table(
                f"{title}: non-accrual within 2 quarters",
                [line(n, rows, s, "non_accrual_2", bands) for n, s in SIGNALS.items()],
            )
        )
    return "\n".join(parts)


def main() -> None:
    frame = observations()
    tuned = pl.col("quarter") >= TUNED_FROM
    for title, part in (
        (f"Signals from {TUNED_FROM}, which the cutoffs were chosen on", frame.filter(tuned)),
        (f"Signals before {TUNED_FROM}, held back", frame.filter(~tuned)),
    ):
        if part.height:
            flagged = part["flagged"].sum()
            print(f"\n## {title}: {part.height:,} loan-quarters, {flagged:,} flagged")
            print(report(part))


if __name__ == "__main__":
    main()
