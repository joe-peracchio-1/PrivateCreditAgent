"""Find one fund's loans that deserve a second look. No model calls here."""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from collections.abc import Iterator
from statistics import median
from typing import TYPE_CHECKING

from private_credit.ingest.holdings import Holding
from private_credit.matching.borrowers import extract_borrower
from private_credit.matching.loans import (
    changed_terms,
    lien_as_stated,
    manager,
    pik_of,
    stake_mark,
    typical_rate,
)

if TYPE_CHECKING:
    from private_credit.store.portfolio import Portfolio

DROP = 3.0  # fall in mark since the prior quarter, in points per 100 of principal
# Distance from the median of other managers' marks, in points. A mark above theirs
# is the sharper warning (the fund tends to be late), so less is needed to flag it.
GAP_ABOVE = 3.0
GAP_BELOW = 5.0
LOW = 80.0  # a mark this low deserves a look even if it has not moved
LOW_REASON = f"marked under {LOW:.0f}"


def manager_median(others: list[tuple]) -> tuple[float | None, int]:
    """Median across managers, so one manager's many funds count once."""
    marks = defaultdict(list)
    for h, value, *_ in others:
        marks[manager(h.filer)].append(value)
    if not marks:
        return None, 0
    return round(median(median(values) for values in marks.values()), 2), len(marks)


def _pieces(mine: list[tuple], flagged: list[Holding]) -> list[dict]:
    """Every line the fund holds in this company, so a blended figure can be taken apart."""
    return [
        {
            "label_as_filed": h.label,
            "principal": h.principal,
            "cost": h.cost,
            "fair_value": h.fair_value,
            "rate": h.rate,
            "mark": round(100 * h.fair_value / h.principal, 2) if h.principal else None,
            "non_accrual": bool(h.non_accrual),
            "kind": h.kind,
            "in_flag": h in flagged,
        }
        for _, h in mine
    ]


def _to_cost(rows: list[Holding]) -> float | None:
    """Fair value per 100 of cost, which also works for loans bought at a discount."""
    cost = sum(h.cost or 0 for h in rows)
    return round(100 * sum(h.fair_value for h in rows) / cost, 2) if cost > 0 else None


def _amended(rows: list[Holding], earlier: list[Holding]) -> list[dict]:
    """Changed loan terms. Non-accrual is left out, as results state it already."""
    return [c for c in changed_terms(rows, earlier) if c["field"] != "non-accrual"]


def _earlier_mark(
    rows: list[Holding], earlier: list[Holding], rate: float | None, pik: float | None
) -> float | None:
    """Last quarter's mark, comparing non-accrual lots with non-accrual lots."""
    if any(h.non_accrual for h in rows):
        earlier = [h for h in earlier if h.non_accrual]
    return stake_mark(earlier, rate, pik)


def history(current: Portfolio, prior: Portfolio, company: str) -> dict[int, dict]:
    """For each of a company's term loan lines: last quarter, and who else holds it.

    Keyed by the id() of the holding.
    """
    found = {}
    held = {h.cik for _, h in prior.companies.get(company, [])}
    filed = {h.cik for h in prior.holdings}
    for cik in {h.cik for _, h in current.companies.get(company, [])}:
        for name, rows, earlier, others in current.comparisons(prior, cik):
            if name != company:
                continue
            if earlier:
                was = {
                    "mark": stake_mark(earlier),
                    "non_accrual": any(h.non_accrual for h in earlier),
                }
                if changes := _amended(rows, earlier):
                    was["terms_changed"] = changes
            elif cik not in filed:
                was = "unknown: no filing from this fund in last quarter's data"
            elif cik in held:
                was = "fund held this company, but no term loan on the same terms"
            else:
                was = "fund did not list this company"
            lenders = sorted({h.filer for h, *_ in others})
            for h in rows:
                found[id(h)] = {
                    "previous_quarter": was,
                    "same_loan_lenders": len(lenders),
                    "same_loan_as": lenders[:10],
                }
    return found


def screen(current: Portfolio, prior: Portfolio, cik: str) -> Iterator[dict]:
    """Every loan of one fund that can be judged, with the reasons to flag it, if any."""
    for company, rows, earlier, others in current.comparisons(prior, cik):
        first = rows[0]
        if earlier and earlier[0].period >= first.period:
            raise ValueError("prior data set is not from an earlier quarter")
        # A loan's accruing lots must not stand in for the ones on non-accrual.
        stopped = [h for h in rows if h.non_accrual]
        # Compare like with like: a non-accrual lot with the same lot a quarter ago.
        before_lots = [h for h in earlier if h.non_accrual] if stopped else []
        value, old = stake_mark(stopped or rows), stake_mark(before_lots or earlier)
        non_accrual = bool(stopped)
        if value is None:
            old = None  # nothing to set an earlier mark against
        if value is None and not non_accrual:
            continue
        change = round(value - old, 2) if value is not None and old is not None else None
        peer_median, managers = manager_median(others)
        gap = None
        if value is not None and peer_median is not None:
            gap = round(value - peer_median, 2)

        reasons = []
        if non_accrual:
            was = any(h.non_accrual for h in earlier)
            reasons.append(
                "still on non-accrual"
                if was
                else "newly on non-accrual"
                if earlier
                else "on non-accrual"
            )
        if change is not None and change < -DROP:
            reasons.append("mark fell")
        if value is not None and value < LOW:
            reasons.append(LOW_REASON)
        if gap is not None and (gap > GAP_ABOVE or gap < -GAP_BELOW):
            reasons.append("marked unlike other managers")
        yield {
            "company": company,
            "rows": rows,
            "earlier": earlier,
            "others": others,
            "stopped": stopped,
            "mark": value,
            "prior_mark": old,
            "change": change,
            "peer_median": peer_median,
            "peer_managers": managers,
            "gap": gap,
            "reasons": reasons,
        }


def review(current: Portfolio, prior: Portfolio, cik: str) -> dict:
    """Loans on non-accrual, marked down, marked low, or marked unlike other managers."""
    flags, loans, compared, peered = [], 0, 0, 0
    for loan in screen(current, prior, cik):
        company, rows, earlier, others = (loan[k] for k in ("company", "rows", "earlier", "others"))
        loans += 1
        compared += loan["prior_mark"] is not None
        peered += bool(others)
        if not loan["reasons"]:
            continue
        first = rows[0]
        spread = round(first.spread, 4) if first.spread else None
        month = first.maturity[:7] if first.maturity else None
        flags.append(
            {
                "company": extract_borrower(first.label) or company,
                "company_key": company,
                "label_as_filed": first.label,
                "reasons": loan["reasons"],
                "mark": loan["mark"],
                "prior_mark": loan["prior_mark"],
                "change": loan["change"],
                "in_prior_quarter": bool(earlier),
                "fair_value": sum(h.fair_value for h in rows),
                "non_accrual_value_to_cost": _to_cost(loan["stopped"]),
                "lien": lien_as_stated(first.label),
                "pieces": _pieces([p for p in current.companies[company] if p[1].cik == cik], rows),
                "spread": spread,
                "maturity_month": month,
                "peer_median": loan["peer_median"],
                "peer_managers": loan["peer_managers"],
                "gap_to_peers": loan["gap"],
                "peers": [
                    {
                        "lender": h.filer,
                        "cik": h.cik,
                        "label_as_filed": h.label,
                        "manager": manager(h.filer),
                        "mark": v,
                        "match": how,
                        "filing_url": h.filing_url,
                        "filing_check": current.checks[h.accession].status,
                        "non_accrual": any(lot.non_accrual for lot in lots),
                        "prior_mark": _earlier_mark(lots, was, typical_rate(rows), pik_of(first)),
                    }
                    for h, v, how, lots, was in others
                ],
                "non_accrual_footnote": next((h.non_accrual for h in rows if h.non_accrual), None),
                "filing_url": first.filing_url,
                "prior_filing_url": earlier[0].filing_url if earlier else None,
            }
        )
        if changes := _amended(rows, earlier):
            flags[-1]["terms_changed"] = changes

    def order(flag):
        return (
            not any("non-accrual" in r for r in flag["reasons"]),
            flag["change"] if flag["change"] is not None else 0,
            -abs(flag["gap_to_peers"] or 0),
        )

    mine = [h for h in current.holdings if h.cik == cik]
    if not mine:
        return {"error": f"no fund with cik {cik}"}
    return {
        "name": mine[0].filer,
        "period": str(mine[0].period),
        "filing_check": current.checks[mine[0].accession].status,
        "filing_footnotes_non_accrual": any(h.non_accrual for h in mine),
        "loans_screened": loans,
        "with_prior_quarter": compared,
        "with_peers": peered,
        "flags": sorted(flags, key=order),
    }


def main() -> None:
    from private_credit.store.database import open_quarters  # the database reads through review

    [cik] = sys.argv[1:]
    print(json.dumps(review(*open_quarters(), cik), indent=1))


if __name__ == "__main__":
    main()
