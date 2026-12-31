"""Run the scenarios through `claude -p`, billed to a Claude subscription, not API credits.

    uv run python -m private_credit.evaluation.cli_scenarios \
        evaluation/results/cli_history.jsonl [runs] [ids, such as 14,16]

Log in first with `claude auth login`. Do not add --env-file: API keys are removed
from claude's environment anyway. The agent gets the same instructions and tools as
in private_credit.evaluation.scenarios, but runs inside Claude Code, so compare these results
only with other results from this runner. Usage counts against the plan's limits.

The same module serves the tools to claude as a local MCP server (--serve).
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from private_credit.agent.chat import MODEL, SYSTEM, build_tools
from private_credit.evaluation.scenarios import (
    JUDGE,
    JUDGE_PROMPT,
    SCENARIOS,
    Grade,
    missing_figures,
    stored,
    summary,
)
from private_credit.store.database import open_quarters

SERVER = "bdc"


def serve(database: str) -> None:
    """Answer MCP requests on stdin with the tools for one scenario's database."""
    tools = {t.name: t for t in build_tools(*open_quarters(Path(database)))}
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:  # a notification expects no reply
            continue
        method, params = request["method"], request.get("params", {})
        if method == "initialize":
            reply = {
                "result": {
                    "protocolVersion": params["protocolVersion"],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": SERVER, "version": "1"},
                }
            }
        elif method == "tools/list":
            listed = [t.to_dict() for t in tools.values()]
            reply = {
                "result": {
                    "tools": [
                        {
                            "name": t["name"],
                            "description": t["description"],
                            "inputSchema": t["input_schema"],
                        }
                        for t in listed
                    ]
                }
            }
        elif method == "tools/call":
            try:
                text, failed = tools[params["name"]].call(params.get("arguments", {})), False
            except Exception as error:  # noqa: BLE001  # the model sees the error, as with the API
                text, failed = repr(error), True
            reply = {"result": {"content": [{"type": "text", "text": text}], "isError": failed}}
        else:
            reply = {"error": {"code": -32601, "message": f"no method {method}"}}
        print(json.dumps({"jsonrpc": "2.0", "id": request["id"], **reply}), flush=True)


def environment() -> dict:
    """The environment without API keys or settings left by a surrounding session."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE"))}
    # Without the second setting claude can answer before the tool server has started.
    return env | {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "MCP_CONNECTION_NONBLOCKING": "false"}


def claude(folder: str, prompt: str, system: str, model: str, *extra: str) -> dict:
    """One `claude -p` turn with no built-in tools, settings or project files."""
    command = [
        "claude",
        "-p",
        "--model",
        model,
        "--system-prompt",
        system,
        "--effort",
        "medium",
        "--tools",
        "",
        "--setting-sources",
        "",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--output-format",
        "stream-json",
        "--verbose",
        *extra,
    ]
    done = subprocess.run(
        command,
        check=False,
        input=prompt,
        capture_output=True,
        text=True,
        cwd=folder,
        env=environment(),
        timeout=900,
    )
    events = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
    start = next((e for e in events if e.get("subtype") == "init"), {})
    if start.get("apiKeySource", "none") != "none":
        raise RuntimeError(f"claude would bill an API key ({start['apiKeySource']}); stopping")
    result = next((e for e in events if e.get("type") == "result"), None)
    if result is None or result.get("is_error") or result.get("subtype") != "success":
        raise RuntimeError(f"claude failed: {(result or {}).get('result') or done.stderr[-500:]}")
    servers = {s["name"]: s["status"] for s in start.get("mcp_servers", [])}
    if "--mcp-config" in extra and servers.get(SERVER) != "connected":
        raise RuntimeError(f"the tools did not connect: {servers}")
    result["tool_calls"] = [
        block["name"].removeprefix(f"mcp__{SERVER}__")
        for e in events
        if e.get("type") == "assistant"
        for block in e["message"]["content"]
        if block["type"] == "tool_use"
    ]
    return result


def run(scenario: dict, number: int) -> dict:
    """Ask one scenario's questions once and grade the answers."""
    with tempfile.TemporaryDirectory() as folder:
        current, _ = stored(scenario, folder)
        config = json.dumps(
            {
                "mcpServers": {
                    SERVER: {
                        "command": sys.executable,
                        "args": [
                            "-m",
                            "private_credit.evaluation.cli_scenarios",
                            "--serve",
                            str(current.path),
                        ],
                    }
                }
            }
        )
        turns, session = [], []
        for question in scenario["questions"]:
            result = claude(
                folder,
                question,
                SYSTEM,
                MODEL,
                "--mcp-config",
                config,
                "--allowedTools",
                f"mcp__{SERVER}",
                *session,
            )
            session = ["--resume", result["session_id"]]
            turns.append(
                {
                    "question": question,
                    "answer": result["result"],
                    "tool_calls": result["tool_calls"],
                }
            )
        facts = {
            "positions": scenario["positions"],
            "filings_that_do_not_add_up": scenario.get("unreconciled", []),
        }
        graded = claude(
            folder,
            json.dumps(
                {
                    "data": facts,
                    "conversation": [
                        {"question": t["question"], "answer": t["answer"]} for t in turns
                    ],
                    "must": scenario["must"],
                    "must_not": scenario["must_not"],
                }
            ),
            JUDGE_PROMPT,
            JUDGE,
            "--no-session-persistence",
            "--json-schema",
            json.dumps(Grade.model_json_schema()),
        )
    grade = Grade.model_validate(graded["structured_output"])
    return {
        "id": scenario["id"],
        "run": number,
        "model": MODEL,
        "judge": JUDGE,
        "runner": "claude -p",
        "turns": turns,
        "grade": grade.model_dump(),
        "missing_figures": missing_figures(
            scenario["figures"], " ".join(t["answer"] for t in turns)
        ),
    }


def main() -> None:
    if sys.argv[1] == "--serve":
        serve(sys.argv[2])
        return
    path = Path(sys.argv[1])
    runs = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    scenarios = json.loads(SCENARIOS.read_text())
    if len(sys.argv) > 3:
        chosen = {int(i) for i in sys.argv[3].split(",")}
        scenarios = [s for s in scenarios if s["id"] in chosen]
    results = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    done = {(r["id"], r["run"]) for r in results}
    path.parent.mkdir(parents=True, exist_ok=True)
    # One at a time: a plan's limits are easy to use up.
    for s, n in [(s, n) for s in scenarios for n in range(1, runs + 1) if (s["id"], n) not in done]:
        try:
            result = run(s, n)
        except Exception as error:  # noqa: BLE001  # usually a usage limit; rerun later to fill the gap
            print(f"stopped at scenario {s['id']} run {n}: {error}")
            break
        results.append(result)
        with path.open("a") as out:
            out.write(json.dumps(result) + "\n")
        print(f"scenario {s['id']} run {n} done", flush=True)
    print(summary(scenarios, results))


if __name__ == "__main__":
    main()
