"""Find one fund's loans that deserve a second look. No model calls here."""

import re
from collections import defaultdict
from statistics import median

from private_credit.holdings import Holding
from private_credit.portfolio import Portfolio

DROP = 3.0  # fall in mark since the prior quarter, in points per 100 of principal
GAP = 5.0  # distance from the median of other managers' marks, in points
_NOT_A_TERM_LOAN = re.compile(
    r"revolv|delayed|ddtl|preferred|common|warrant|\bunits?\b|equity|shares", re.I)
# Funds run by one manager mark alike, so they are not a second opinion. This
# list is made by hand and is incomplete.
_MANAGERS = {"GOLDMAN": ("GOLDMAN", "PHILLIP STREET", "WEST BAY"),
             "MORGAN STANLEY": ("MORGAN STANLEY", "NORTH HAVEN", "SL INVESTMENT",
                                "T SERIES", "LGAM")}


def manager(filer: str) -> str:
    for name, prefixes in _MANAGERS.items():
        if filer.upper().startswith(prefixes):
            return name
    return filer.upper().split()[0]


def funded(h: Holding) -> bool:
    """Whether fair value per principal says something about price.

    Undrawn commitments and foreign-currency principal make cost and principal
    differ widely. This also leaves out loans bought at a deep discount.
    """
    if not h.principal or h.principal <= 0 or h.fair_value <= 0:
        return False
    return h.cost is None or 0.9 <= h.cost / h.principal <= 1.1


def _loans(portfolio: Portfolio) -> dict[tuple, list[Holding]]:
    """Group positions that are the same loan to the same fund."""
    loans = defaultdict(list)
    for company, rows in portfolio.companies.items():
        for _, h in rows:
            if not _NOT_A_TERM_LOAN.search(h.label):
                spread = round(h.spread, 4) if h.spread else None
                loans[company, h.cik, spread, h.maturity].append(h)
    return loans


def _mark(rows: list[Holding]) -> float | None:
    rows = [h for h in rows if funded(h)]
    if not rows:
        return None
    return round(100 * sum(h.fair_value for h in rows) / sum(h.principal for h in rows), 2)


def _to_cost(rows: list[Holding]) -> float | None:
    """Fair value per 100 of cost, which also works for loans bought at a discount."""
    cost = sum(h.cost or 0 for h in rows)
    return round(100 * sum(h.fair_value for h in rows) / cost, 2) if cost > 0 else None


def review(current: Portfolio, prior: Portfolio, cik: str) -> dict:
    """Loans newly or still on non-accrual, marked down, or marked unlike other managers."""
    now, before = _loans(current), _loans(prior)
    peers = defaultdict(list)
    for (company, other, spread, maturity), rows in now.items():
        if spread and maturity and (value := _mark(rows)) is not None:
            peers[company, spread, maturity].append((other, rows[0], value))

    flags, loans, compared, peered = [], 0, 0, 0
    for key, rows in now.items():
        company, fund, spread, maturity = key
        if fund != cik:
            continue
        first, earlier = rows[0], before.get(key, [])
        if earlier and earlier[0].period >= first.period:
            raise ValueError("prior data set is not from an earlier quarter")
        # A loan's accruing lots must not stand in for the ones on non-accrual.
        stopped = [h for h in rows if h.non_accrual]
        value, old = _mark(stopped or rows), _mark(earlier)
        non_accrual = bool(stopped)
        if value is None and not non_accrual:
            continue
        others = [(h, v) for _, h, v in peers.get((company, spread, maturity), [])
                  if manager(h.filer) != manager(first.filer)]
        loans += 1
        compared += old is not None
        peered += bool(others)
        change = round(value - old, 2) if value is not None and old is not None else None
        peer_median = round(median(v for _, v in others), 2) if others else None
        gap = round(value - peer_median, 2) if value is not None and others else None

        reasons = []
        if non_accrual:
            was = any(h.non_accrual for h in earlier)
            reasons.append("still on non-accrual" if was else
                           "newly on non-accrual" if earlier else "on non-accrual")
        if change is not None and change < -DROP:
            reasons.append("mark fell")
        if gap is not None and abs(gap) > GAP:
            reasons.append("marked unlike other managers")
        if not reasons:
            continue
        flags.append({
            "company": company, "label_as_filed": first.label, "reasons": reasons,
            "mark": value, "prior_mark": old, "change": change,
            "fair_value": sum(h.fair_value for h in rows),
            "non_accrual_value_to_cost": _to_cost(stopped),
            "peer_median": peer_median, "gap_to_peers": gap,
            "peers": [{"lender": h.filer, "mark": v, "filing_url": h.filing_url,
                       "filing_check": current.checks[h.accession].status}
                      for h, v in others],
            "non_accrual_footnote": next((h.non_accrual for h in rows if h.non_accrual), None),
            "filing_url": first.filing_url,
            "prior_filing_url": earlier[0].filing_url if earlier else None})

    def order(flag):
        return (not any("non-accrual" in r for r in flag["reasons"]),
                flag["change"] if flag["change"] is not None else 0,
                -abs(flag["gap_to_peers"] or 0))

    mine = [h for h in current.holdings if h.cik == cik]
    if not mine:
        return {"error": f"no fund with cik {cik}"}
    return {"name": mine[0].filer, "period": str(mine[0].period),
            "filing_check": current.checks[mine[0].accession].status,
            "filing_footnotes_non_accrual": any(h.non_accrual for h in mine),
            "loans_screened": loans, "with_prior_quarter": compared, "with_peers": peered,
            "flags": sorted(flags, key=order)}


def main() -> None:
    import json
    import sys

    current, prior, cik = sys.argv[1:]
    print(json.dumps(review(Portfolio.load(current), Portfolio.load(prior), cik), indent=1))


if __name__ == "__main__":
    main()
