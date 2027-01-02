"""Build the database the tools read, and read it back.

    uv run python -m private_credit.store.database \
        data/raw/*.zip

Positions are grouped by the calendar quarter their filing's period ends in,
whichever data set they came from. The database is rebuilt from scratch every
time and is never edited by hand. See docs/database_design.md.
"""

import subprocess
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from functools import cached_property
from pathlib import Path

import duckdb
import polars as pl

from private_credit.ingest.extract import Details, extracted_path
from private_credit.ingest.holdings import Holding
from private_credit.ingest.reconcile import Check
from private_credit.matching.borrowers import borrower_key
from private_credit.matching.loans import (
    NOT_A_TERM_LOAN,
    build_peer_index,
    changed_terms,
    find_peers,
    funded,
    group_loans,
    is_loan,
    link,
    manager,
    rank,
    spread_value,
    stake_mark,
    typical_rate,
)
from private_credit.store.portfolio import MAX_ROWS, Portfolio

PATH = Path("data/private_credit.duckdb")

SHOWN = 8  # quarters of history the lookups give; the database keeps all of them

# `source` is the calendar quarter, such as 2026Q3. Funds' own period ends differ,
# so a date would split one quarter into several.
SCHEMAS = {
    "filings": {
        "source": pl.String,
        "accession": pl.String,
        "cik": pl.String,
        "fund": pl.String,
        "manager": pl.String,
        "period": pl.Date,
        "filed": pl.Date,
        "form": pl.String,
        "url": pl.String,
        "reported_total": pl.Float64,
        "loaded_total": pl.Float64,
        "status": pl.String,
    },
    "positions": {
        "position_id": pl.Int64,
        "source": pl.String,
        "accession": pl.String,
        "label": pl.String,
        "fair_value": pl.Float64,
        "cost": pl.Float64,
        "principal": pl.Float64,
        "spread": pl.Float64,
        "rate": pl.Float64,
        "pik_rate": pl.Float64,
        "maturity": pl.String,
        "kind": pl.String,
        "non_accrual": pl.String,
        "acquired": pl.String,
        "row_text": pl.String,
        "company_key": pl.String,
        "company_name": pl.String,
        "lien": pl.String,
        "stake_id": pl.Int64,
        "not_priced_because": pl.String,
    },
    "stakes": {
        "stake_id": pl.Int64,
        "source": pl.String,
        "accession": pl.String,
        "cik": pl.String,
        "company_key": pl.String,
        "lien": pl.String,
        "spread": pl.Float64,
        "maturity_month": pl.String,
        "principal": pl.Float64,
        "fair_value": pl.Float64,
        "mark": pl.Float64,
        "non_accrual": pl.Boolean,
        "previous_stake_id": pl.Int64,
        "link_reason": pl.String,
    },
    "stake_changes": {
        "stake_id": pl.Int64,
        "previous_stake_id": pl.Int64,
        "field": pl.String,
        "old_value": pl.String,
        "new_value": pl.String,
        "link_reason": pl.String,
        "accession": pl.String,
    },
    "matches": {
        "stake_id": pl.Int64,
        "peer_stake_id": pl.Int64,
        "peer_mark": pl.Float64,
        "reason": pl.String,
    },
    "builds": {"built_at": pl.Datetime, "code_version": pl.String, "sources": pl.String},
}


def _not_priced(h: Holding) -> str:
    """Why a line with a company name is not part of any stake."""
    if not is_loan(h):
        return "equity or undrawn commitment"
    if h.kind:
        return h.kind
    found = NOT_A_TERM_LOAN.search(h.label)
    return f"label says {found[0].lower()}" if found else "no company name"


def _why_unpriced_stake(rows: list[Holding]) -> str | None:
    if stake_mark(rows) is not None:
        return None
    return (
        "cost far from the amount owed, or no principal"
        if not any(map(funded, rows))
        else "other currency"
    )


def _link_reason(key: tuple, old: tuple) -> str:
    """How two quarters of one stake were connected."""
    if key == old:
        return "same terms"
    found = []
    if spread_value(key[3]) != spread_value(old[3]):
        found.append("spread changed" if key[3] and old[3] else "spread not stated in one quarter")
    if key[4] != old[4]:
        found.append(
            "due date moved" if key[4] and old[4] else "due date not stated in one quarter"
        )
    return ", ".join(found) or "spread written differently"


def _rows(quarters: list[tuple[str, Portfolio, Details]]) -> dict[str, list[dict]]:
    """Every table's rows. quarters is (source, holdings, row details), oldest first."""
    tables = {name: [] for name in SCHEMAS}
    previous, previous_loans = {}, {}  # a quarter earlier: loan key -> stake_id, lots
    position_id = stake_id = 0
    for source, portfolio, details in quarters:
        for h in {h.accession: h for h in portfolio.holdings}.values():
            check = portfolio.checks[h.accession]
            tables["filings"].append(
                {
                    "source": source,
                    "accession": h.accession,
                    "cik": h.cik,
                    "fund": h.filer,
                    "manager": manager(h.filer),
                    "period": h.period,
                    "filed": h.filed,
                    "form": h.form,
                    "url": h.filing_url,
                    "reported_total": check.reported,
                    "loaded_total": check.loaded,
                    "status": check.status,
                }
            )
        names = {
            id(h): (key, name) for key, rows in portfolio.companies.items() for name, h in rows
        }
        loans = group_loans(portfolio)
        ids, stake_of, why = {}, {}, {}
        linked = link(loans, previous_loans)
        for key, rows in loans.items():
            stake_id += 1
            ids[key] = stake_id
            company, cik, place, spread, month = key
            for h in rows:
                stake_of[id(h)] = stake_id
                why[id(h)] = _why_unpriced_stake(rows)
            tables["stakes"].append(
                {
                    "stake_id": stake_id,
                    "source": source,
                    "accession": rows[0].accession,
                    "cik": cik,
                    "company_key": company,
                    "lien": place,
                    "spread": spread,
                    "maturity_month": month,
                    "principal": sum(h.principal or 0 for h in rows),
                    "fair_value": sum(h.fair_value for h in rows),
                    "mark": stake_mark(rows),
                    "non_accrual": any(h.non_accrual for h in rows),
                    "previous_stake_id": previous.get(linked.get(key)),
                    "link_reason": _link_reason(key, linked[key]) if key in linked else None,
                }
            )
            if key in linked:
                tables["stake_changes"] += [
                    {
                        "stake_id": stake_id,
                        "previous_stake_id": previous[linked[key]],
                        **change,
                        "link_reason": _link_reason(key, linked[key]),
                        "accession": rows[0].accession,
                    }
                    for change in changed_terms(rows, previous_loans[linked[key]])
                ]
        index = build_peer_index(loans)
        for key, rows in loans.items():
            company, _, place, _, month = key
            for h, value, reason in find_peers(
                index.get((company, place), []), month, rows[0], typical_rate(rows)
            ):
                tables["matches"].append(
                    {
                        "stake_id": ids[key],
                        "peer_stake_id": stake_of[id(h)],
                        "peer_mark": value,
                        "reason": reason,
                    }
                )
        for h in portfolio.holdings:
            position_id += 1
            key, name = names.get(id(h), (None, None))
            found = details.get(h.accession, h.label) or {}
            tables["positions"].append(
                {
                    "position_id": position_id,
                    "source": source,
                    "accession": h.accession,
                    "label": h.label,
                    "fair_value": h.fair_value,
                    "cost": h.cost,
                    "principal": h.principal,
                    "spread": h.spread,
                    "rate": h.rate,
                    "pik_rate": h.pik_rate,
                    "maturity": h.maturity,
                    "kind": h.kind,
                    "non_accrual": h.non_accrual,
                    "acquired": found.get("acquired"),
                    "row_text": found.get("row_text"),
                    "company_key": key,
                    "company_name": name,
                    "lien": rank(h.label),
                    "stake_id": stake_of.get(id(h)),
                    "not_priced_because": why[id(h)] if id(h) in why else _not_priced(h),
                }
            )
        previous, previous_loans = ids, loans
    return tables


def _code_version() -> str:
    found = subprocess.run(
        ["git", "describe", "--always", "--dirty"],
        check=False,
        capture_output=True,
        text=True,
        cwd=Path(__file__).parent,
    )
    return found.stdout.strip() or "unknown"


def build(path: Path, quarters: list[tuple]) -> None:
    """Replace the database. quarters is (source, Portfolio[, Details]), oldest first."""
    tables = _rows([(q[0], q[1], q[2] if len(q) > 2 else Details([])) for q in quarters])
    tables["builds"].append(
        {
            "built_at": datetime.now(),
            "code_version": _code_version(),
            "sources": " ".join(q[0] for q in quarters),
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    unfinished = path.with_suffix(".building")
    unfinished.unlink(missing_ok=True)
    with duckdb.connect(str(unfinished)) as connection:
        for name, schema in SCHEMAS.items():
            frame = pl.DataFrame(tables[name], schema=schema)  # noqa: F841 - read by DuckDB
            connection.execute(f"create table {name} as select * from frame")
    unfinished.replace(path)  # a failed build leaves the old database in place


def quarter_of(day: date) -> str:
    return f"{day.year}Q{(day.month - 1) // 3 + 1}"


def by_quarter(portfolios: list[Portfolio]) -> list[tuple[str, Portfolio]]:
    """Regroup several data sets into calendar quarters, oldest first.

    A fund has one filing per quarter: the latest filed, so an amendment replaces
    the original, unless it restates only a small part of the positions.

    Data sets carry a few late reports for long-past periods. Quarters before
    the first with a tenth as many filings as the fullest are left out.
    """
    filings, totals = defaultdict(list), {}
    for portfolio in portfolios:
        rows = defaultdict(list)
        for h in portfolio.holdings:
            rows[h.accession].append(h)
        filings.update(rows)  # a filing repeated in a later data set counts once
        totals |= {a: c.reported for a, c in portfolio.checks.items()}
    versions = defaultdict(list)
    for rows in filings.values():
        versions[quarter_of(rows[0].period), rows[0].cik].append(rows)
    quarters, filers = defaultdict(list), Counter()
    for (quarter, _), found in versions.items():
        filers[quarter] += 1
        most = max(map(len, found))
        full = [rows for rows in found if len(rows) >= most / 2]
        quarters[quarter] += max(full, key=lambda rows: (rows[0].filed, rows[0].accession))
    found = sorted(quarters)
    first = next((q for q in found if filers[q] >= max(filers.values()) / 10), None)
    return [(q, Portfolio(quarters[q], totals)) for q in found if q >= first]


def _records(connection, query: str, *values) -> list[dict]:
    result = connection.execute(query, list(values))
    columns = [c[0] for c in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


class Stored(Portfolio):
    """One quarter read from the database. The lookups behave as Portfolio's do."""

    def __init__(self, path: Path, source: str):
        self.path, self.source = path, source
        with duckdb.connect(str(path), read_only=True) as connection:
            filings = {
                f["accession"]: f
                for f in _records(connection, "select * from filings where source = ?", source)
            }
            positions = _records(
                connection, "select * from positions where source = ? order by position_id", source
            )
        self.checks = {a: Check(f["loaded_total"], f["reported_total"]) for a, f in filings.items()}
        self.holdings = [self._holding(p, filings[p["accession"]]) for p in positions]
        self._positions = positions

    @staticmethod
    def _holding(p: dict, f: dict) -> Holding:
        return Holding(
            cik=f["cik"],
            filer=f["fund"],
            accession=f["accession"],
            form=f["form"],
            period=f["period"],
            filed=f["filed"],
            label=p["label"],
            fair_value=p["fair_value"],
            cost=p["cost"],
            principal=p["principal"],
            spread=p["spread"],
            rate=p["rate"],
            pik_rate=p["pik_rate"],
            maturity=p["maturity"],
            filing_url=f["url"],
            non_accrual=p["non_accrual"],
            kind=p["kind"],
        )

    @cached_property
    def companies(self) -> dict[str, list[tuple[str, Holding]]]:
        found = {}
        for p, h in zip(self._positions, self.holdings, strict=True):
            if p["company_key"]:
                found.setdefault(p["company_key"], []).append((p["company_name"], h))
        return found

    @cached_property
    def _stakes(self) -> dict[int, list[Holding]]:
        """This quarter's stakes and their lots."""
        with duckdb.connect(str(self.path), read_only=True) as connection:
            stake_ids = {
                p["position_id"]: p["stake_id"]
                for p in _records(
                    connection,
                    "select position_id, stake_id from positions "
                    "where source = ? and stake_id is not null",
                    self.source,
                )
            }
        found = {}
        for p, h in zip(self._positions, self.holdings, strict=True):
            if p["position_id"] in stake_ids:
                found.setdefault(stake_ids[p["position_id"]], []).append(h)
        return found

    @cached_property
    def _shown(self) -> list[str]:
        """The quarters the lookups look back over, oldest first."""
        with duckdb.connect(str(self.path), read_only=True) as connection:
            [build_row] = _records(connection, "select sources from builds")
        return [q for q in build_row["sources"].split() if q <= self.source][-SHOWN:]

    def find_company(self, query: str) -> dict:
        """As Portfolio's, plus companies that were only held in earlier quarters."""
        found = super().find_company(query)
        words = borrower_key(query).split()
        with duckdb.connect(str(self.path), read_only=True) as connection:
            rows = _records(
                connection,
                # The spelling from the last quarter listed: the commonest there,
                # and the first alphabetically if two are as common.
                "select company_key, company_name as name, source as last_listed "
                "from positions where source < ? and source >= ? and company_key is not null "
                "group by company_key, company_name, source "
                "qualify row_number() over (partition by company_key "
                "order by source desc, count(*) desc, company_name) = 1 "
                "order by company_key",
                self.source,
                self._shown[0],
            )
        gone = [
            r
            for r in rows
            if words
            and r["company_key"] not in self.companies
            and all(word in r["company_key"] for word in words)
        ]
        if gone:
            found["only_in_earlier_quarters"] = gone[:MAX_ROWS]
        return found

    def loan_history(self, cik: str, company_key: str) -> dict:
        """One fund's term loans to one company in the latest quarters, up to SHOWN."""
        quarters, first = self._shown, self._shown[0]
        with duckdb.connect(str(self.path), read_only=True) as connection:
            filings = {
                f["source"]: f
                for f in _records(
                    connection,
                    "select * from filings where cik = ? and source <= ? and source >= ?",
                    cik,
                    self.source,
                    first,
                )
            }
            positions = _records(
                connection,
                """
                select p.* from positions p join filings f using (source, accession)
                where f.cik = ? and p.company_key = ? and p.source <= ? and p.source >= ?
                order by p.position_id""",
                cik,
                company_key,
                self.source,
                first,
            )
            stakes = _records(
                connection,
                """
                select * from stakes
                where cik = ? and company_key = ? and source <= ? and source >= ?
                order by stake_id""",
                cik,
                company_key,
                self.source,
                first,
            )
            changes = _records(
                connection,
                """
                select c.* from stake_changes c join stakes s using (stake_id)
                where s.cik = ? and s.company_key = ? order by c.rowid""",
                cik,
                company_key,
            )
        if not positions:
            return {"error": "this fund has not listed this company in any quarter held"}

        chains, chain_of = [], {}  # stake ids ascend with the quarter
        for s in stakes:
            chain = chain_of.get(s["previous_stake_id"])
            if chain is None:
                chain = {}
                chains.append(chain)
            chain[s["source"]] = s
            chain_of[s["stake_id"]] = chain

        def not_reported(quarter: str) -> dict:
            if quarter not in filings:
                return {"not_reported": "no filing from this fund in the data"}
            filing = {
                "filing_check": filings[quarter]["status"],
                "filing_url": filings[quarter]["url"],
            }
            lines = [p for p in positions if p["source"] == quarter]
            if not lines:
                return {"not_reported": "the fund lists nothing in this company", **filing}
            return {
                "not_reported": "no loan that links to this one, though the fund lists the company",
                **filing,
                "lines_listed": [
                    {
                        "label_as_filed": p["label"],
                        "fair_value": p["fair_value"],
                        "cost": p["cost"],
                        "principal": p["principal"],
                    }
                    for p in lines
                ],
            }

        def reported(s: dict) -> dict:
            filing = filings[s["source"]]
            lots = [p for p in positions if p["stake_id"] == s["stake_id"]]
            holdings = [self._holding(p, filing) for p in lots]
            stopped = [h for h in holdings if h.non_accrual]
            found = {
                "label_as_filed": lots[0]["label"],
                "mark": s["mark"],
                "principal": s["principal"],
                "fair_value": s["fair_value"],
                "spread": spread_value(s["spread"]),
                "pik_rate": next((p["pik_rate"] for p in lots if p["pik_rate"]), None),
                "maturity_month": s["maturity_month"],
                "non_accrual": s["non_accrual"],
                "filing_check": filing["status"],
                "filing_url": filing["url"],
            }
            if stopped:
                found["non_accrual_mark"] = stake_mark(stopped)
                found["non_accrual_footnote"] = stopped[0].non_accrual
            if moved := [
                {k: c[k] for k in ("field", "old_value", "new_value")}
                for c in changes
                if c["stake_id"] == s["stake_id"]
            ]:
                found["changed_from_previous_quarter"] = moved
            if s["link_reason"] not in (None, "same terms"):
                found["linked_to_previous_quarter_because"] = (
                    "only unmatched loan of this rank in both quarters; " + s["link_reason"]
                )
            return found

        def history(chain: dict) -> list[dict]:
            return [
                {"quarter": q, **(reported(chain[q]) if q in chain else not_reported(q))}
                for q in quarters
            ]

        fund = next(iter(filings.values()))["fund"]
        result = {
            "fund": fund,
            "company_key": company_key,
            "latest_quarter": self.source,
            "loans": [
                {"lien": next(iter(c.values()))["lien"], "quarters": history(c)} for c in chains
            ],
        }
        if not chains:  # only equity, credit lines and the like
            result["no_term_loan_listed"] = [{"quarter": q, **not_reported(q)} for q in quarters]
        return result

    def comparisons(self, prior: Portfolio, cik: str) -> list[tuple]:
        assert isinstance(prior, Stored)  # both quarters come from one database
        with duckdb.connect(str(self.path), read_only=True) as connection:
            stakes = _records(
                connection,
                "select * from stakes where source = ? and cik = ? order by stake_id",
                self.source,
                cik,
            )
            matches = _records(
                connection,
                """
                select m.*, p.previous_stake_id as peer_previous
                from matches m join stakes s using (stake_id)
                join stakes p on p.stake_id = m.peer_stake_id
                where s.source = ? and s.cik = ? order by m.rowid""",
                self.source,
                cik,
            )
        peers = {}
        for m in matches:
            lots = self._stakes[m["peer_stake_id"]]
            peers.setdefault(m["stake_id"], []).append(
                (
                    lots[0],
                    m["peer_mark"],
                    m["reason"],
                    lots,
                    prior._stakes.get(m["peer_previous"], []),
                )
            )
        return [
            (
                s["company_key"],
                self._stakes[s["stake_id"]],
                prior._stakes.get(s["previous_stake_id"], []),
                peers.get(s["stake_id"], []),
            )
            for s in stakes
        ]


def open_quarters(path: Path = PATH) -> tuple[Stored, Stored]:
    """The latest quarter and the one before it."""
    if not path.exists():
        sys.exit(f"No database at {path}; build it with private_credit.database.")
    with duckdb.connect(str(path), read_only=True) as connection:
        [build_row] = _records(connection, "select sources from builds")
    *_, prior, current = build_row["sources"].split()
    return Stored(path, current), Stored(path, prior)


def main() -> None:
    portfolios, records = [], []
    for zip_path in sys.argv[1:]:
        print(f"Loading {zip_path}...", flush=True)
        portfolios.append(Portfolio.load(zip_path))
        if extracted_path(zip_path).exists():
            records += pl.read_parquet(extracted_path(zip_path)).iter_rows(named=True)
    details = Details(records) if records else Details([])
    quarters = [(name, portfolio, details) for name, portfolio in by_quarter(portfolios)]
    if len(quarters) < 2:
        sys.exit("Give data sets covering at least two quarters.")
    build(PATH, quarters)
    with duckdb.connect(str(PATH), read_only=True) as connection:
        for name in SCHEMAS:
            [row] = connection.execute(f"select count(*) from {name}").fetchall()
            print(f"  {name}: {row[0]:,}")
    print(f"Wrote {PATH} ({PATH.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
