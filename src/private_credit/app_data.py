"""What the review app shows, worked out from the database. No model calls here."""

import json

from private_credit.store.portfolio import Portfolio

ASK = """\
This question is about one flag from a review of {fund}, quarter ended {period}. \
Filing check: {check}. Use the tools if you need more than the flag holds.
Flag:
{flag}

Question: {question}"""


def fund_choices(portfolio: Portfolio) -> dict[str, str]:
    """Fund name to cik, in name order."""
    return {name: cik for name, cik in sorted({(h.filer, h.cik) for h in portfolio.holdings})}


def question_about(result: dict, flag: dict, question: str) -> str:
    """A first question about a flag, with the flag attached."""
    return ASK.format(
        fund=result["name"],
        period=result["period"],
        check=result["filing_check"],
        flag=json.dumps(flag),
        question=question,
    )


def _quarters(history: dict, label: str) -> list[dict]:
    """The loan whose latest line has this label."""
    for loan in history.get("loans", []):
        if loan["quarters"][-1].get("label_as_filed") == label:
            return loan["quarters"]
    return []


def loan_view(portfolio, cik: str, flag: dict) -> dict:
    """One flagged loan quarter by quarter, for the fund and each other lender."""
    mine = _quarters(portfolio.loan_history(cik, flag["company_key"]), flag["label_as_filed"])
    others = {}
    for peer in flag["peers"]:
        found = _quarters(
            portfolio.loan_history(peer["cik"], flag["company_key"]), peer["label_as_filed"]
        )
        if found:
            others[peer["lender"]] = found
    return {"quarters": mine, "peers": others}


def mark_points(fund: str, view: dict) -> list[dict]:
    """One row per lender and quarter that has a mark.

    "run" numbers each unbroken stretch, so that a chart draws no line across a
    quarter without one.
    """
    points = []
    for lender, quarters in {fund: view["quarters"], **view["peers"]}.items():
        run = 0
        for q in quarters:
            if q.get("mark") is None:
                run += 1
            else:
                points.append(
                    {
                        "lender": lender,
                        "this_fund": lender == fund,
                        "quarter": q["quarter"],
                        "mark": q["mark"],
                        "run": f"{lender} {run}",
                    }
                )
    return points


def _change(change: dict) -> str:
    return f"{change['field']}: {change['old_value']} to {change['new_value']}"


def history_rows(quarters: list[dict]) -> list[dict]:
    """The fund's loan as a table, newest first, saying why any quarter is blank."""
    rows = []
    for q in reversed(quarters):
        notes = [q["not_reported"]] if "not_reported" in q else []
        if "not_reported" not in q and q.get("mark") is None:
            notes.append("no usable mark: value and amount owed do not fit, or nothing owed")
        notes += map(_change, q.get("changed_from_previous_quarter", []))
        if "linked_to_previous_quarter_because" in q:
            notes.append("joined to the quarter before by our guess that terms changed")
        if q.get("filing_check", "reconciles") != "reconciles":
            notes.append(f"filing {q['filing_check']}")
        rows.append(
            {
                "Quarter": q["quarter"],
                "Mark": q.get("mark"),
                "Owed": q.get("principal"),
                "Fair value": q.get("fair_value"),
                "Non-accrual": "yes" if q.get("non_accrual") else "",
                "Notes": "; ".join(notes),
                "Filing": q.get("filing_url", ""),
            }
        )
    return rows
