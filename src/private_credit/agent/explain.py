"""Have Claude explain the most serious flags from a fund review.

    uv run python -m private_credit.agent.explain CIK [how_many]

Each explanation costs a few cents.
"""

import json
import sys

from private_credit.agent.chat import ask, build_tools, connect
from private_credit.matching.review import review
from private_credit.store.database import open_quarters

REQUEST = """\
Explain this flag from a fund review to someone new to private credit. Use the tools \
if you need other lenders' positions in the company.

Write four short parts, each under its own heading:
1. What the filings show: the figures, with the filing link. Say what the mark was and \
is, and what the fund holds in the company.
2. Why it might be so: possible reasons, each tied to a figure above. Say plainly \
which are only guesses. A filing's data does not say how the business is doing.
3. Do other lenders agree: name them and their marks, or say there is no comparison.
4. What to check next: one or two things in the filing that would settle it.

Define any lending term the first time you use it. Keep it under 250 words.

Fund: {fund}, quarter ended {period}. Filing check: {check}.
Flag:
{flag}
"""


def request(result: dict, flag: dict) -> str:
    """The question put to the agent about one flag from a review result."""
    return REQUEST.format(
        fund=result["name"],
        period=result["period"],
        check=result["filing_check"],
        flag=json.dumps(flag),
    )


def main() -> None:
    import anthropic

    cik, *rest = sys.argv[1:]
    print("Loading holdings...")
    current, prior = open_quarters()
    result = review(current, prior, cik)
    if "error" in result:
        sys.exit(result["error"])
    flags = result["flags"][: int(rest[0]) if rest else 3]
    print(f"{result['name']}: {len(result['flags'])} flags, explaining {len(flags)}.")
    tools, client = build_tools(current, prior), connect()
    for flag in flags:
        print(f"\n=== {flag['company']}: {', '.join(flag['reasons'])}")
        try:
            print(ask(client, tools, [{"role": "user", "content": request(result, flag)}]))
        except (anthropic.APIError, RuntimeError) as error:
            print(f"Error: {error}")


if __name__ == "__main__":
    main()
