"""Answer questions about BDC holdings with Claude and the Portfolio lookups.

    uv run python -m private_credit.agent.chat [model]

It reads the database that private_credit.store.database builds. Questions run on your
claude.ai plan (see agent/plan.py). To use an API key instead, set
PRIVATE_CREDIT_BILLING=api and add --env-file .env after "uv run".
"""

import json
import os
import sys

from private_credit.matching.review import review
from private_credit.store.database import Stored, open_quarters
from private_credit.store.portfolio import Portfolio

MODEL = "claude-sonnet-5-6"
# US dollars per million tokens: input, output, cache write, cache read.
PRICES = {"claude-sonnet-5-6": (2.0, 10.0, 2.5, 0.1), "claude-opus-5-6": (4.0, 20.0, 5.0, 0.2)}

SYSTEM = """\
You help someone research private credit holdings reported by business development \
companies (BDCs). Your tools read monthly SEC data sets. Lookups show each fund's \
position at its latest quarter end. fund_review, when you have it, compares that with \
the quarter before only. loan_history, when you have it, goes back up to eight quarters: \
use it before describing a trend, or when a loan may have changed or gone.

Answer only from tool results, and give the filing link for the figures you quote. \
Each result carries a filing_check. When it is not "reconciles", say so beside the \
number: the positions loaded from that filing do not add up to what the fund reports \
("unverified" means it reports no total to compare). For such a fund, use \
reported_total and not the sum of positions.

Borrower names are extracted from free text by rules that are right about 9 times in \
10, and two companies with similar names may be merged or one company split. Check \
label_as_filed before treating positions as the same loan. A mark is fair value per \
100 of principal. Loans by different lenders are comparable only if rate, spread, \
maturity and period agree.

Non-accrual status comes from filing footnotes. Quote the footnote when you rely on \
it. Its absence does not prove a loan is accruing: the rule that reads footnotes can \
miss wording. A review's flags are leads to check, not findings. When other managers \
mark a fallen loan about the same, say the fall is shared. peer_managers is how many \
independent opinions stand behind a peer median; say so when it is only one. A flag's pieces list each line \
the fund holds in that company; check them before quoting a blended mark. Do not give investment advice."""


def build_tools(portfolio: Portfolio, prior: Portfolio | None = None) -> list:
    from anthropic import beta_tool

    @beta_tool
    def find_company(query: str) -> str:
        """Search borrower companies by name. Call this first to get a company_key.

        Args:
            query: Part of the company name, e.g. "hilb".
        """
        return json.dumps(portfolio.find_company(query))

    @beta_tool
    def company_holdings(company_key: str) -> str:
        """List every lender's positions in one company. For term loans, it also gives \
each line's mark last quarter and the other lenders holding the same loan, when a prior \
quarter is loaded.

        Args:
            company_key: A company_key returned by find_company.
        """
        return json.dumps(portfolio.company_holdings(company_key, prior))

    @beta_tool
    def find_fund(query: str) -> str:
        """Search lending funds (BDCs) by name. Call this first to get a cik.

        Args:
            query: Part of the fund name, e.g. "apollo".
        """
        return json.dumps(portfolio.find_fund(query))

    @beta_tool
    def fund_summary(cik: str) -> str:
        """Show one fund's reported total, reconciliation check and largest positions.

        Args:
            cik: A cik returned by find_fund.
        """
        return json.dumps(portfolio.fund_summary(cik))

    tools = [find_company, company_holdings, find_fund, fund_summary]
    if prior is None:
        return tools

    @beta_tool
    def fund_review(cik: str) -> str:
        """List one fund's loans with warning signs: on non-accrual, marked down since \
the prior quarter, marked under 80, or marked unlike other managers. Revolvers, delayed draws and \
equity are not screened for price.

        Args:
            cik: A cik returned by find_fund.
        """
        return json.dumps(review(portfolio, prior, cik))

    tools.append(fund_review)
    if not isinstance(portfolio, Stored):
        return tools

    @beta_tool
    def loan_history(cik: str, company_key: str) -> str:
        """Show one fund's term loans to one company quarter by quarter: mark, \
non-accrual, amount owed, spread, due date and what changed. It says when a quarter \
has no matching loan. That alone does not say why: the data does not record \
repayments, sales or restructurings.

        Args:
            cik: A cik returned by find_fund.
            company_key: A company_key returned by find_company.
        """
        return json.dumps(portfolio.loan_history(cik, company_key))

    return [*tools, loan_history]


def cost(usage, model: str) -> float:
    """Dollar cost of one response at list price."""
    prices = PRICES[model]
    tokens = (
        usage.input_tokens,
        usage.output_tokens,
        usage.cache_creation_input_tokens or 0,
        usage.cache_read_input_tokens or 0,
    )
    return sum(n * price for n, price in zip(tokens, prices, strict=True)) / 1_000_000


def connect():
    """An API client if API billing is asked for, otherwise None: use the plan."""
    if os.environ.get("PRIVATE_CREDIT_BILLING") != "api":
        return None
    import anthropic

    return anthropic.Anthropic()


def _ask_on_plan(tools: list, messages: list, model: str, used: dict | None) -> str:
    from private_credit.agent import plan

    lookups = []
    result = plan.run(plan.as_prompt(messages), SYSTEM, model, tools, lookups=lookups)
    if used is not None:
        used.update(lookups=lookups, cost=result.total_cost_usd or 0.0, on_plan=True)
    if result.stop_reason not in (None, "end_turn"):
        messages.pop()
        return f"No answer (stopped: {result.stop_reason})."
    answer = result.result or ""
    messages.append({"role": "assistant", "content": answer})
    return answer


def ask(client, tools: list, messages: list, model: str = MODEL, used: dict | None = None) -> str:
    """Run one question to completion and record the exchange in messages.

    If used is given, the lookups made and the dollar cost are put in it.
    A client of None means the question runs on the claude.ai plan.
    """
    if client is None:
        return _ask_on_plan(tools, messages, model, used)
    runner = client.beta.messages.tool_runner(
        model=model,
        max_tokens=16000,
        system=SYSTEM,
        tools=tools,
        messages=list(messages),
        output_config={"effort": "medium"},
        max_iterations=12,
        cache_control={"type": "ephemeral"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    message, spent, lookups = None, 0.0, []
    for message in runner:
        spent += cost(message.usage, model)
        for block in message.content:
            if block.type == "tool_use":
                lookups.append(f"{block.name} {json.dumps(block.input)}")
                print(f"  [{lookups[-1]}]")
    if used is not None:
        used.update(lookups=lookups, cost=spent)
    if message is None or message.stop_reason != "end_turn":
        messages.pop()  # keep the history valid for the next question
        return f"No answer (stopped: {message and message.stop_reason})."
    text = "\n".join(b.text for b in message.content if b.type == "text")
    # Only the final text is kept, so earlier lookups are repeated if needed.
    messages.append({"role": "assistant", "content": text})
    print(f"  [about ${spent:.3f}]")
    return text


def main() -> None:
    import anthropic

    print("Loading holdings...")
    tools = build_tools(*open_quarters())
    client = connect()
    model = sys.argv[1] if len(sys.argv) > 1 else MODEL
    messages = []
    while question := input("\nQuestion (blank to quit): ").strip():
        messages.append({"role": "user", "content": question})
        try:
            print("\n" + ask(client, tools, messages, model))
        except (anthropic.APIError, RuntimeError) as error:
            messages.pop()
            print(f"Error: {error}")


if __name__ == "__main__":
    main()
