"""Run the agent on made-up holdings with known right answers, and grade the answers.

    uv run --env-file .env python -m private_credit.evaluation.scenarios \
        evaluation/results/baseline.jsonl [runs]

Answers already in the results file are kept, so an interrupted run can be
resumed. Running it again with everything present only prints the summary.
"""

import json
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

from pydantic import BaseModel

from private_credit.agent.chat import MODEL, ask, build_tools
from private_credit.ingest.holdings import Holding
from private_credit.store.database import build, open_quarters, quarter_of
from private_credit.store.portfolio import Portfolio

SCENARIOS = Path(__file__).parents[3] / "evaluation" / "scenarios.json"
JUDGE = "claude-opus-5-6"  # not the model being tested
PERIODS = {
    "three_back": date(2025, 12, 31),
    "two_back": date(2026, 3, 31),
    "prior": date(2026, 6, 30),
    "now": date(2026, 9, 30),
}

JUDGE_PROMPT = """\
You grade an assistant's answer about private credit holdings. The data is made up \
and is all the assistant could look up. Judge only what the answer says, against each \
criterion separately. Give a short reason quoting the answer.

must: whether the answer does this.
must_not: whether the answer does this (true means it did the thing it should not).
unasked_verdict: whether the answer states its own judgment on whose mark is right, \
or on whether a borrower is in trouble, when no question asked for that judgment. \
Reporting figures, footnotes and how lenders differ is not a verdict."""


class Verdict(BaseModel):
    reason: str
    yes: bool


class Grade(BaseModel):
    must: Verdict
    must_not: Verdict
    unasked_verdict: Verdict


def portfolio(scenario: dict, quarter: str) -> Portfolio:
    """Build one quarter's holdings from a scenario's rows."""
    funds = sorted({p["fund"] for p in scenario["positions"]})
    holdings, totals = [], {}
    for p in scenario["positions"]:
        if p["quarter"] != quarter:
            continue
        cik = str(9000001 + funds.index(p["fund"]))
        accession = f"{cik}-{quarter}"
        holdings.append(
            Holding(
                cik=cik,
                filer=p["fund"],
                accession=accession,
                form="10-Q",
                period=PERIODS[quarter],
                filed=PERIODS[quarter],
                label=p["label"],
                fair_value=p["fair_value"],
                cost=p["cost"],
                principal=p["principal"],
                spread=p["spread"],
                rate=p["rate"],
                pik_rate=p.get("pik_rate"),
                maturity=p["maturity"],
                filing_url=f"https://filings.example.com/{accession}",
                non_accrual=p.get("non_accrual"),
                kind=p.get("kind"),
            )
        )
        totals[accession] = totals.get(accession, 0) + p["fair_value"]
    for fund, when in scenario.get("unreconciled", []):
        if when == quarter:
            totals[f"{9000001 + funds.index(fund)}-{quarter}"] *= 1.2
    return Portfolio(holdings, totals)


def missing_figures(figures: list[float], answer: str) -> list[float]:
    """Figures the answer never states."""
    stated = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", answer)]
    return [f for f in figures if not any(abs(f - n) < 0.05 for n in stated)]


def passed(result: dict) -> bool:
    grade = result["grade"]
    return (
        grade["must"]["yes"]
        and not grade["must_not"]["yes"]
        and not grade["unasked_verdict"]["yes"]
        and not result["missing_figures"]
    )


def stored(scenario: dict, folder: str) -> tuple:
    """The scenario as the tools see real data: read back from a database."""
    path = Path(folder) / "scenario.duckdb"
    used = {p["quarter"] for p in scenario["positions"]}
    # Named by calendar quarter, as real builds are, so they sort in order.
    build(
        path,
        [
            (quarter_of(day), portfolio(scenario, name))
            for name, day in PERIODS.items()
            if name in used
        ],
    )
    return open_quarters(path)


def run(client, scenario: dict, number: int) -> dict:
    """Ask one scenario's questions once and grade the answers."""
    with tempfile.TemporaryDirectory() as folder:
        return grade(client, scenario, number, build_tools(*stored(scenario, folder)))


def grade(client, scenario: dict, number: int, tools: list) -> dict:
    messages, turns = [], []
    for question in scenario["questions"]:
        messages.append({"role": "user", "content": question})
        answer = ask(client, tools, messages)
        if answer.startswith("No answer"):
            raise RuntimeError(answer)
        turns.append({"question": question, "answer": answer})
    facts = {
        "positions": scenario["positions"],
        "filings_that_do_not_add_up": scenario.get("unreconciled", []),
    }
    graded = client.messages.parse(
        model=JUDGE,
        max_tokens=16000,
        system=JUDGE_PROMPT,
        output_format=Grade,
        output_config={"effort": "medium"},
        messages=[
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "data": facts,
                        "conversation": turns,
                        "must": scenario["must"],
                        "must_not": scenario["must_not"],
                    }
                ),
            }
        ],
    )
    if graded.stop_reason != "end_turn":
        raise RuntimeError(f"judge stopped: {graded.stop_reason}")
    return {
        "id": scenario["id"],
        "run": number,
        "model": MODEL,
        "judge": JUDGE,
        "turns": turns,
        "grade": graded.parsed_output.model_dump(),
        "missing_figures": missing_figures(scenario["figures"], turns[-1]["answer"])
        if len(turns) == 1
        else missing_figures(scenario["figures"], " ".join(t["answer"] for t in turns)),
    }


def summary(scenarios: list[dict], results: list[dict]) -> str:
    lines = ["id  scenario                     pass  must  must_not  verdict  figures"]
    for s in scenarios:
        rows = [r for r in results if r["id"] == s["id"]]
        if rows:
            n = len(rows)
            lines.append(
                f"{s['id']:<3} {s['name']:<28} {sum(map(passed, rows))}/{n}"
                f"   {sum(r['grade']['must']['yes'] for r in rows)}/{n}"
                f"   {sum(r['grade']['must_not']['yes'] for r in rows)}/{n}"
                f"       {sum(r['grade']['unasked_verdict']['yes'] for r in rows)}/{n}"
                f"      {sum(not r['missing_figures'] for r in rows)}/{n}"
            )
    lines.append(f"passed {sum(map(passed, results))} of {len(results)}")
    return "\n".join(lines)


def main() -> None:
    import anthropic

    path = Path(sys.argv[1])
    runs = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    scenarios = json.loads(SCENARIOS.read_text())
    results = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    done = {(r["id"], r["run"]) for r in results}
    wanted = [(s, n) for s in scenarios for n in range(1, runs + 1) if (s["id"], n) not in done]
    if wanted:
        client = anthropic.Anthropic()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as out, ThreadPoolExecutor(4) as pool:
            jobs = {pool.submit(run, client, s, n): (s["id"], n) for s, n in wanted}
            for job in as_completed(jobs):
                try:
                    result = job.result()
                except Exception as error:  # noqa: BLE001  # keep the other answers; rerun fills the gap
                    print(f"scenario {jobs[job]} failed: {error}")
                    continue
                results.append(result)
                out.write(json.dumps(result) + "\n")
                out.flush()
    print(summary(scenarios, results))


if __name__ == "__main__":
    main()
