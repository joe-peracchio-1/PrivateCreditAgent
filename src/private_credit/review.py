"""Find one fund's loans that deserve a second look. No model calls here."""

import re
from collections import defaultdict
from statistics import median

from private_credit.borrowers import extract_borrower
from private_credit.holdings import Holding
from private_credit.portfolio import Portfolio

DROP = 3.0  # fall in mark since the prior quarter, in points per 100 of principal
GAP = 5.0  # distance from the median of other managers' marks, in points
_NOT_A_TERM_LOAN = re.compile(
    r"revolv|delayed|ddtl|preferred|common|warrant|\bunits?\b|equity|shares|"
    r"collateralized\s+loan\s+obligation", re.I)
# Equity and earnouts, which some filers list among a borrower's loans.
_EQUITY_LINE = re.compile(r"\b(LP|LLC|membership) interests?\b|\bearn[- ]?out\b", re.I)
# Funds run by one manager mark alike, so they are not a second opinion. This
# list is made by hand and is incomplete.
_MANAGERS = {"GOLDMAN": ("GOLDMAN", "PHILLIP STREET", "WEST BAY"),
             "MORGAN STANLEY": ("MORGAN STANLEY", "NORTH HAVEN", "SL INVESTMENT",
                                "T SERIES", "LGAM"),
             "NEW MOUNTAIN": ("NEW MOUNTAIN", "NMF"),
             "APOLLO": ("APOLLO", "MIDCAP")}
# All-in rates further apart than this suggest a different base rate, so another
# currency, where fair value per principal also moves with the exchange rate.
RATE_GAP = 0.0075
# Benchmarks and signs of a loan whose amount owed is not in dollars.
_FOREIGN = re.compile(r"sonia|euribor|saron|\bE\s?\+|\bstibor|\bnibor|[£€]|\b(GBP|EUR|CHF)\b", re.I)
# A PIK rate written into a label, before or after the word.
_PIK_IN_LABEL = re.compile(r"(\d+(?:\.\d+)?)\s?%\s*PIK|\bPIK\s+(\d+(?:\.\d+)?)\s?%", re.I)
# Places in the repayment line behind ordinary first lien, most specific first.
_RANKS = [(name, re.compile(pattern, re.I)) for name, pattern in (
    ("subordinated", r"subordinat|mezzanine|\bunsecured"),
    ("other debt", r"\bother debt\b"),
    ("second lien", r"\b(second|2nd)[- ]lien"),
    ("last out", r"\b(last|second)[- ]out\b"),
    ("first out", r"\bfirst[- ]out\b"))]


def manager(filer: str) -> str:
    for name, prefixes in _MANAGERS.items():
        if filer.upper().startswith(prefixes):
            return name
    return filer.upper().split()[0]


def rank(label: str) -> str:
    """Where the loan stands for repayment. Unstated is taken to be first lien."""
    return next((name for name, pattern in _RANKS if pattern.search(label)), "first lien")


def lien_as_stated(label: str) -> str:
    """What the filing says about rank, without the assumption matching makes."""
    place = rank(label)
    if place != "first lien":
        return place
    if re.search(r"uni[- ]?tranche|\bone stop\b", label, re.I):
        return "unitranche"
    stated = re.search(r"\b(first|1st)[- ]lien", label, re.I)
    return "first lien" if stated else "not stated"


def is_loan(h: Holding) -> bool:
    """Whether a line is money lent: not equity, and not an undrawn commitment.

    A lender who has promised to lend at full price something now worth less
    carries the promise at a negative value.
    """
    return not (_EQUITY_LINE.search(h.label) or h.principal == 0 or h.fair_value < 0)


def funded(h: Holding) -> bool:
    """Whether fair value per principal says something about price.

    Undrawn commitments and foreign-currency principal make cost and principal
    differ widely. This also leaves out loans bought at a deep discount, and lines
    valued at over one and a half times what is owed, which are filing errors or
    foreign currency. A cost well above what is owed is what a written-down loan
    looks like, so it is priced unless its value is above what is owed too.
    """
    if not h.principal or h.principal <= 0 or not 0 <= h.fair_value <= 1.5 * h.principal:
        return False
    if h.cost is None or 0.9 <= h.cost / h.principal <= 1.1:
        return True
    return (h.cost > h.principal and h.fair_value <= h.principal
            and not _FOREIGN.search(h.label))


def _loans(portfolio: Portfolio) -> dict[tuple, list[Holding]]:
    """Group positions that are the same loan to the same fund."""
    loans = defaultdict(list)
    for company, rows in portfolio.companies.items():
        for _, h in rows:
            # A credit line's principal can include money never drawn.
            if not _NOT_A_TERM_LOAN.search(h.label) and not h.kind and is_loan(h):
                spread = round(h.spread, 4) if h.spread else None
                # Lenders give different days for one maturity, so keep the month.
                month = h.maturity[:7] if h.maturity else None
                loans[company, h.cik, rank(h.label), spread, month].append(h)
    return loans


def _rate(rows: list[Holding]) -> float | None:
    """The rate on the largest funded lot that states one."""
    rated = [h for h in rows if h.rate and funded(h)]
    return max(rated, key=lambda h: h.fair_value).rate if rated else None


def pik_of(h: Holding) -> float | None:
    """The part of the interest added to the debt instead of paid in cash."""
    if h.pik_rate:
        return h.pik_rate
    found = _PIK_IN_LABEL.search(h.label)
    return float(found[1] or found[2]) / 100 if found else None


def _same_spread(a: Holding, b: Holding) -> bool:
    """Whether two lenders state one spread.

    Some write the cash part only and others cash plus PIK, so spreads that
    differ by exactly the PIK rate are the same.
    """
    gap = abs(a.spread - b.spread)
    return any(abs(gap - part) < 0.0002 for part in (0, pik_of(a), pik_of(b)) if part is not None)


def _other_rate(h: Holding, rate: float, pik: float | None) -> bool:
    """Whether a lot's rate is too far from ours, with or without PIK counted."""
    pik = pik or pik_of(h) or 0
    return all(abs(h.rate + part - rate) > RATE_GAP for part in (0, pik, -pik))


def _mark(rows: list[Holding], rate: float | None = None,
          pik: float | None = None) -> float | None:
    """Price of the funded lots in one currency, judged by closeness of rate."""
    rate = rate or _rate(rows)
    ours = [h for h in rows if not (rate and h.rate and _other_rate(h, rate, pik))]
    rows = [h for h in ours if funded(h)]
    if not rows:
        return None
    # On a stopped loan, a small side line must not stand for one that could not
    # be priced. Lines valued above what is owed are left out: they are mostly
    # other currencies, as are many on healthy loans.
    if any(h.non_accrual for h in ours):
        owed = sum(h.principal for h in ours
                   if h.principal and h.principal > 0 and h.fair_value <= h.principal)
        if sum(h.principal for h in rows) < 0.5 * owed:
            return None
    return round(100 * sum(h.fair_value for h in rows) / sum(h.principal for h in rows), 2)


def _peer_index(loans: dict) -> dict[tuple, list]:
    """Priced loans by company and rank, each with its maturity month."""
    index = defaultdict(list)
    for (company, _, place, spread, month), rows in loans.items():
        if spread and _mark(rows) is not None:
            index[company, place].append((month, rows))
    return index


def _months_apart(a: str, b: str) -> int:
    """Whole months between two dates written as YYYY-MM."""
    (year_a, month_a), (year_b, month_b) = (map(int, d.split("-")) for d in (a, b))
    return abs(12 * (year_a - year_b) + month_a - month_b)


def _peers(candidates: list, month: str | None, ours: Holding,
           rate: float | None) -> list[tuple]:
    """Other managers' marks on the same loan, as (holding, mark, how it matched).

    Filers sometimes print one loan's maturity a month apart, so that much is
    allowed. A lender that reports no maturity is included only when every dated
    position with this company, rank and spread is that close. A lender's lots whose
    rate is far from ours are left out of its mark; unstated rates are kept.
    """
    if not ours.spread:
        return []
    candidates = [(m, rows) for m, rows in candidates if _same_spread(ours, rows[0])]
    dated = {m for m, _ in candidates if m}
    known = dated | ({month} if month else set())
    single = bool(dated) and all(_months_apart(a, b) <= 1 for a in known for b in known)
    found = []
    for other_month, rows in candidates:
        value = _mark(rows, rate, pik_of(ours))
        if value is None or manager(rows[0].filer) == manager(ours.filer):
            continue
        h = rows[0]
        if month and other_month and _months_apart(month, other_month) <= 1:
            found.append((h, value, "same maturity" if month == other_month
                          else "maturity a month apart"))
        elif single and (month is None or other_month is None):
            found.append((h, value, "maturity not reported"))
    return found


def _manager_median(others: list[tuple]) -> tuple[float | None, int]:
    """Median across managers, so one manager's many funds count once."""
    marks = defaultdict(list)
    for h, value, *_ in others:
        marks[manager(h.filer)].append(value)
    if not marks:
        return None, 0
    return round(median(median(values) for values in marks.values()), 2), len(marks)


def _pieces(mine: list[tuple], flagged: list[Holding]) -> list[dict]:
    """Every line the fund holds in this company, so a blended figure can be taken apart."""
    return [{"label_as_filed": h.label, "principal": h.principal, "cost": h.cost,
             "fair_value": h.fair_value, "rate": h.rate,
             "mark": round(100 * h.fair_value / h.principal, 2) if h.principal else None,
             "non_accrual": bool(h.non_accrual), "kind": h.kind, "in_flag": h in flagged}
            for _, h in mine]


def _to_cost(rows: list[Holding]) -> float | None:
    """Fair value per 100 of cost, which also works for loans bought at a discount."""
    cost = sum(h.cost or 0 for h in rows)
    return round(100 * sum(h.fair_value for h in rows) / cost, 2) if cost > 0 else None


def link(now: dict, before: dict) -> dict[tuple, tuple]:
    """Match each loan to the same loan a quarter earlier, as {key now: key before}.

    Identical terms match first. What is left is linked only where one fund has
    exactly one unmatched loan of one rank to a company on each side: an
    amendment. With more than one, nothing is linked rather than guessed.
    """
    found = {key: key for key in now if key in before}
    left_now, left_before = defaultdict(list), defaultdict(list)
    for keys, matched, left in ((now, found, left_now), (before, found, left_before)):
        for key in keys:
            if key not in matched:
                left[key[:3]].append(key)  # company, fund, rank
    for group, keys in left_now.items():
        old = left_before.get(group, [])
        if len(keys) == 1 and len(old) == 1:
            found[keys[0]] = old[0]
    return found


def spread_value(spread: float | None) -> float | None:
    """A spread as a fraction. Some filers write 5.0 where others write 0.05."""
    if not spread:
        return None
    return round(spread / 100 if spread > 0.3 else spread, 4)


def changed_terms(rows: list[Holding], earlier: list[Holding]) -> list[dict]:
    """What differs between a loan's lots in two quarters.

    A term that one filing leaves out is not a change, nor is a spread within
    2 basis points or a due date a month apart.
    """
    if not earlier:
        return []
    found = []

    def add(field, old, new):
        found.append({"field": field, "old_value": str(old), "new_value": str(new)})

    old, new = (spread_value(lots[0].spread) for lots in (earlier, rows))
    if old and new and abs(new - old) > 0.00021:
        add("spread", old, new)
    old, new = (lots[0].maturity[:7] if lots[0].maturity else None for lots in (earlier, rows))
    if old and new:
        try:
            moved = _months_apart(old, new) > 1
        except ValueError:  # a few filings put something else in the date
            moved = False
        if moved:
            add("maturity", old, new)
    old, new = (any(h.non_accrual for h in lots) for lots in (earlier, rows))
    if old != new:
        add("non-accrual", "yes" if old else "no", "yes" if new else "no")
    return found


def _amended(rows: list[Holding], earlier: list[Holding]) -> list[dict]:
    """Changed loan terms. Non-accrual is left out, as results state it already."""
    return [c for c in changed_terms(rows, earlier) if c["field"] != "non-accrual"]


def comparisons(current: Portfolio, prior: Portfolio, cik: str) -> list[tuple]:
    """Each of one fund's term loans as (company, lots, last quarter's lots, peers).

    A peer is (holding, mark, how it matched, lots, last quarter's lots). This is
    where loans are matched; the database stores the result.
    """
    now, before, index, keys = current.loans, prior.loans, current.peer_index, current.loan_keys
    linked = link(now, before)
    found = []
    for key, rows in now.items():
        company, fund, place, _, month = key
        if fund != cik:
            continue
        others = [(h, value, how, now[keys[id(h)]], before.get(linked.get(keys[id(h)]), []))
                  for h, value, how in _peers(index.get((company, place), []), month, rows[0],
                                              _rate(rows))]
        found.append((company, rows, before.get(linked.get(key), []), others))
    return found


def _earlier_mark(rows: list[Holding], earlier: list[Holding], rate: float | None,
                  pik: float | None) -> float | None:
    """Last quarter's mark, comparing non-accrual lots with non-accrual lots."""
    if any(h.non_accrual for h in rows):
        earlier = [h for h in earlier if h.non_accrual]
    return _mark(earlier, rate, pik)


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
                was = {"mark": _mark(earlier),
                       "non_accrual": any(h.non_accrual for h in earlier)}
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
                found[id(h)] = {"previous_quarter": was, "same_loan_lenders": len(lenders),
                                "same_loan_as": lenders[:10]}
    return found


def review(current: Portfolio, prior: Portfolio, cik: str) -> dict:
    """Loans newly or still on non-accrual, marked down, or marked unlike other managers."""
    flags, loans, compared, peered = [], 0, 0, 0
    for company, rows, earlier, others in current.comparisons(prior, cik):
        first = rows[0]
        spread = round(first.spread, 4) if first.spread else None
        month = first.maturity[:7] if first.maturity else None
        if earlier and earlier[0].period >= first.period:
            raise ValueError("prior data set is not from an earlier quarter")
        # A loan's accruing lots must not stand in for the ones on non-accrual.
        stopped = [h for h in rows if h.non_accrual]
        # Compare like with like: a non-accrual lot with the same lot a quarter ago.
        before_lots = [h for h in earlier if h.non_accrual] if stopped else []
        value, old = _mark(stopped or rows), _mark(before_lots or earlier)
        non_accrual = bool(stopped)
        if value is None:
            old = None  # nothing to set an earlier mark against
        if value is None and not non_accrual:
            continue
        loans += 1
        compared += old is not None
        peered += bool(others)
        change = round(value - old, 2) if value is not None and old is not None else None
        peer_median, managers = _manager_median(others)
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
            "company": extract_borrower(first.label) or company, "company_key": company,
            "label_as_filed": first.label, "reasons": reasons,
            "mark": value, "prior_mark": old, "change": change,
            "in_prior_quarter": bool(earlier),
            "fair_value": sum(h.fair_value for h in rows),
            "non_accrual_value_to_cost": _to_cost(stopped),
            "lien": lien_as_stated(first.label),
            "pieces": _pieces([p for p in current.companies[company] if p[1].cik == cik], rows), "spread": spread, "maturity_month": month, "peer_median": peer_median, "peer_managers": managers,
            "gap_to_peers": gap,
            "peers": [{"lender": h.filer, "cik": h.cik, "label_as_filed": h.label, "manager": manager(h.filer), "mark": v,
                       "match": how, "filing_url": h.filing_url,
                       "filing_check": current.checks[h.accession].status,
                      "non_accrual": any(lot.non_accrual for lot in lots),
                      "prior_mark": _earlier_mark(lots, was, _rate(rows), pik_of(first))}
                      for h, v, how, lots, was in others],
            "non_accrual_footnote": next((h.non_accrual for h in rows if h.non_accrual), None),
            "filing_url": first.filing_url,
            "prior_filing_url": earlier[0].filing_url if earlier else None})
        if changes := _amended(rows, earlier):
            flags[-1]["terms_changed"] = changes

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

    from private_credit.database import open_quarters  # database imports this module

    [cik] = sys.argv[1:]
    print(json.dumps(review(*open_quarters(), cik), indent=1))


if __name__ == "__main__":
    main()
