"""Questions the agent can ask about one data set. No model calls here."""

import sys
from collections import defaultdict
from dataclasses import replace
from functools import cached_property

import polars as pl

from private_credit.ingest.extract import add_details, extracted_path
from private_credit.ingest.footnotes import label_key, non_accrual_positions
from private_credit.ingest.holdings import Holding, load_holdings
from private_credit.ingest.reconcile import Check, checks, reported_totals
from private_credit.matching.borrowers import borrower_key, extract_borrower
from private_credit.matching.loans import build_peer_index, comparisons, group_loans
from private_credit.matching.review import history

MAX_ROWS = 40
MAX_POSITIONS = 200  # enough for the most widely held companies


def mark(holding: Holding) -> float | None:
    """Fair value per 100 of principal, or None where that is not meaningful."""
    if not holding.principal or holding.principal <= 0:
        return None
    value = 100 * holding.fair_value / holding.principal
    # Far outside this range usually means principal is in a foreign currency.
    return round(value, 2) if 0 <= value <= 150 else None


class Portfolio:
    def __init__(self, holdings: list[Holding], totals: dict[str, float]):
        self.holdings = holdings
        self.checks: dict[str, Check] = checks(holdings, totals)

    @classmethod
    def load(cls, zip_path: str) -> "Portfolio":
        notes = non_accrual_positions(zip_path)
        holdings = [
            replace(h, non_accrual=notes.get((h.accession, label_key(h.label))))
            for h in load_holdings(zip_path)
        ]
        extracted = extracted_path(zip_path)
        if extracted.exists():
            holdings = add_details(holdings, pl.read_parquet(extracted).iter_rows(named=True))
        else:
            print(
                f"No filing details at {extracted}; run private_credit.ingest.extract to add them.",
                file=sys.stderr,
            )
        return cls(holdings, reported_totals(zip_path))

    @cached_property
    def companies(self) -> dict[str, list[tuple[str, Holding]]]:
        found = defaultdict(list)
        for holding in self.holdings:
            name = extract_borrower(holding.label)
            if name and (key := borrower_key(name)):
                found[key].append((name, holding))
        return found

    @cached_property
    def loans(self) -> dict[tuple, list[Holding]]:
        return group_loans(self)

    @cached_property
    def loan_keys(self) -> dict[int, tuple]:
        """Which loan a holding belongs to, by the holding's id()."""
        return {id(h): key for key, rows in self.loans.items() for h in rows}

    @cached_property
    def peer_index(self) -> dict[tuple, list]:
        return build_peer_index(self.loans)

    def comparisons(self, prior: "Portfolio", cik: str) -> list[tuple]:
        return comparisons(self, prior, cik)

    def find_company(self, query: str) -> dict:
        words = borrower_key(query).split()
        hits = [
            (key, rows)
            for key, rows in self.companies.items()
            if words and all(word in key for word in words)
        ]
        hits.sort(key=lambda hit: (-len({h.cik for _, h in hit[1]}), hit[0]))
        return {
            "matches": len(hits),
            "companies": [
                {"company_key": key, "name": rows[0][0], "lenders": len({h.cik for _, h in rows})}
                for key, rows in hits[:MAX_ROWS]
            ],
        }

    def company_holdings(self, company_key: str, prior: "Portfolio | None" = None) -> dict:
        rows = sorted(
            (h for _, h in self.companies.get(company_key, [])),
            key=lambda h: (h.filer, -h.fair_value),
        )
        past = {}
        if prior is not None:
            past = history(self, prior, company_key)
        return {
            "positions": len(rows),
            "shown": min(len(rows), MAX_POSITIONS),
            "holdings": [
                {
                    "lender": h.filer,
                    "lender_cik": h.cik,
                    "period": str(h.period),
                    "label_as_filed": h.label,
                    "fair_value": h.fair_value,
                    "cost": h.cost,
                    "principal": h.principal,
                    "mark": mark(h),
                    "spread": h.spread,
                    "rate": h.rate,
                    "pik_rate": h.pik_rate,
                    "maturity": h.maturity,
                    "kind": h.kind,
                    "non_accrual_footnote": h.non_accrual,
                    "filing_check": self.checks[h.accession].status,
                    "filing_url": h.filing_url,
                    **past.get(id(h), {}),
                }
                for h in rows[:MAX_POSITIONS]
            ],
        }

    def find_fund(self, query: str) -> dict:
        funds = {h.cik: h.filer for h in self.holdings if query.lower() in h.filer.lower()}
        return {
            "matches": len(funds),
            "funds": [
                {"cik": c, "name": n}
                for c, n in sorted(funds.items(), key=lambda f: f[1])[:MAX_ROWS]
            ],
        }

    def fund_summary(self, cik: str) -> dict:
        rows = sorted((h for h in self.holdings if h.cik == cik), key=lambda h: -h.fair_value)
        if not rows:
            return {"error": f"no fund with cik {cik}"}
        check = self.checks[rows[0].accession]
        return {
            "name": rows[0].filer,
            "period": str(rows[0].period),
            "form": rows[0].form,
            "filing_url": rows[0].filing_url,
            "filing_check": check.status,
            "reported_total": check.reported,
            "sum_of_loaded_positions": check.loaded,
            "positions": len(rows),
            "largest": [
                {"label_as_filed": h.label, "fair_value": h.fair_value, "mark": mark(h)}
                for h in rows[:15]
            ],
        }
