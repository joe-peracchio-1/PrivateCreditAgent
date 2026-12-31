"""Remove rows that repeat money already counted by other rows.

Filers tag totals (per company, per industry) the same way they tag loans, so
the only way to tell them apart is that a total's label is contained in the
labels of the rows under it and its value is their sum.
"""

import re
from collections import defaultdict

from private_credit.matching.borrowers import borrower_key, extract_borrower


def _words(label: str) -> str:
    text = label.lower().replace("[member]", " ")
    return f" {' '.join(re.findall(r'[a-z0-9]+', text))} "


# Balance sheet lines and section headings that carry a value but are not holdings.
_NOT_HOLDINGS = re.compile(
    r"^ (net assets|investments at fair value|investments in joint ventures|total\b.*|"
    r"(other )?cash( and)?( cash)? equivalents) $"
)


def drop_headings(holdings: list) -> list:
    return [h for h in holdings if not _NOT_HOLDINGS.match(_words(h.label))]


def drop_repeats(holdings: list) -> list:
    """Keep one copy of a position that a filing states more than once.

    Schedules of affiliated investments restate positions from the main
    schedule, usually without cost and sometimes with the label worded
    differently. The row that carries a cost is kept.
    """

    def name(h):
        return borrower_key(extract_borrower(h.label) or "") or _words(h.label)

    priced = {(h.accession, name(h), h.fair_value) for h in holdings if h.cost is not None}
    unique = {}
    for h in holdings:
        if h.fair_value and h.cost is None and (h.accession, name(h), h.fair_value) in priced:
            continue
        unique[(h.accession, _words(h.label), h.fair_value, h.principal or 0)] = h
    return list(unique.values())


# Labels used by the schedules that list affiliated companies again.
_AFFILIATE = re.compile(r"affiliat|\bcontrol(led)? investments|\[member\]", re.IGNORECASE)


def drop_restatements(holdings: list) -> list:
    """Drop affiliate schedule lines that list a position a second time.

    Such a line states a value with neither cost nor principal. It is dropped if
    it sits in an affiliate schedule, or if the same company is listed with a
    cost elsewhere in the filing.
    """

    def name(h):
        return h.accession, borrower_key(extract_borrower(h.label) or "") or _words(h.label)

    priced = {name(h) for h in holdings if h.cost is not None}
    # A filing that gives no cost at all has no way to tell the schedules apart.
    with_cost = {h.accession for h in holdings if h.cost is not None}
    return [
        h
        for h in holdings
        if h.cost is not None
        or h.principal is not None
        or h.accession not in with_cost
        or not (_AFFILIATE.search(h.label) or name(h) in priced)
    ]


def drop_totals(holdings: list) -> list:
    """Drop rows whose value is the sum of more detailed rows in the same filing."""
    filings = defaultdict(list)
    for holding in holdings:
        filings[holding.accession].append(holding)
    totals = set()
    for rows in filings.values():
        words = [_words(h.label) for h in rows]
        # Longest labels first, so lower-level totals are known before higher ones.
        for i in sorted(range(len(rows)), key=lambda i: -len(words[i])):
            row = rows[i]
            if row.principal is not None or not row.fair_value:
                continue  # a row with principal is a loan, never a total
            under = [
                j
                for j in range(len(rows))
                if j != i and id(rows[j]) not in totals and words[i] in words[j]
            ]
            if not under:
                continue
            gap = abs(sum(rows[j].fair_value for j in under) - row.fair_value)
            # Filings round to thousands, so allow that much per row added.
            if gap <= min(1000 * len(under), 0.001 * abs(row.fair_value)) + 1:
                totals.add(id(row))
    return [h for h in holdings if id(h) not in totals]


# Words that show a label names a company, even where the borrower can't be read out of it.
_COMPANY = re.compile(
    r"\b(inc|llc|l\.l\.c|ltd|limited|lp|l\.p|corp|corporation|holdings|holdco|topco|gmbh|sarl)\b",
    re.IGNORECASE,
)


def drop_nameless(holdings: list) -> list:
    """Drop rows with no principal whose label is only a category or industry.

    A row with a cost that names a company is kept: it is often an equity stake
    described in a long label.
    """
    return [
        h
        for h in holdings
        if h.principal is not None
        or extract_borrower(h.label)
        or (h.cost is not None and _COMPANY.search(h.label))
    ]


def clean(holdings: list) -> list:
    """Apply every rule, in the order they depend on each other."""
    kept = drop_restatements(drop_repeats(drop_headings(holdings)))
    return drop_nameless(drop_totals(kept))
