"""Run Claude on your own claude.ai plan instead of an API key, through Claude Code.

For personal use on your own machine, signed in with `claude auth login`. Anyone
building a product on this should use an API key (PRIVATE_CREDIT_BILLING=api).
"""

import asyncio
import json
import os
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKError,
    ResultMessage,
    SystemMessage,
    ToolUseBlock,
    create_sdk_mcp_server,
    query,
    tool,
)

# Each of these would be used ahead of the plan sign-in, and billed separately.
OTHER_CREDENTIALS = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_PROFILE",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
)
PREFIX = "mcp__holdings__"


class PlanError(RuntimeError):
    """No answer could be had on the plan."""


def _wrapped(beta):
    """One of the agent's lookups, in the form Claude Code takes."""

    async def call(arguments):
        return {"content": [{"type": "text", "text": beta.func(**arguments)}]}

    return tool(beta.name, beta.description, beta.input_schema)(call)


def as_prompt(messages: list) -> str:
    """The conversation as one prompt, since each question is a fresh session."""
    *earlier, last = messages
    if not earlier:
        return last["content"]
    said = "\n\n".join(
        f"{'Question' if m['role'] == 'user' else 'Your answer'}: {m['content']}" for m in earlier
    )
    return f"Earlier in this conversation:\n\n{said}\n\nQuestion: {last['content']}"


async def _run(prompt: str, options: ClaudeAgentOptions, lookups: list) -> ResultMessage | None:
    result = None
    async for message in query(prompt=prompt, options=options):
        if isinstance(message, SystemMessage) and message.subtype == "init":
            source = message.data.get("apiKeySource", "none")
            if source != "none":
                raise PlanError(f"Claude Code would bill {source}, not your plan. Stopped.")
        elif isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, ToolUseBlock) and block.name.startswith(PREFIX):
                    lookups.append(f"{block.name.removeprefix(PREFIX)} {json.dumps(block.input)}")
                    print(f"  [{lookups[-1]}]")
        elif isinstance(message, ResultMessage):
            result = message
    return result


def run(
    prompt: str,
    system: str,
    model: str,
    tools: Sequence = (),
    schema: dict | None = None,
    lookups: list | None = None,
) -> ResultMessage:
    """One session on the plan with only our lookups: no files, shell or local settings."""
    for name in OTHER_CREDENTIALS:
        os.environ.pop(name, None)
    options = ClaudeAgentOptions(
        model=model,
        system_prompt=system,
        effort="medium",
        max_turns=12,
        tools=[],
        setting_sources=[],
        strict_mcp_config=True,
        mcp_servers={
            "holdings": create_sdk_mcp_server("holdings", tools=[_wrapped(t) for t in tools])
        }
        if tools
        else {},
        allowed_tools=[PREFIX + t.name for t in tools],
        output_format={"type": "json_schema", "schema": schema} if schema else None,
        extra_args={"no-session-persistence": None},
        # A large fund's review is longer than Claude Code passes on by default.
        env={"MAX_MCP_OUTPUT_TOKENS": "200000", "ENABLE_TOOL_SEARCH": "false"},
    )
    try:
        # On its own thread, because the app already has an event loop running.
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(
                asyncio.run, _run(prompt, options, [] if lookups is None else lookups)
            ).result()
    except ClaudeSDKError as error:
        raise PlanError(f"{error}\nCheck you are signed in: claude auth status") from error
    if result is None or result.is_error:
        why = result and (result.result or result.subtype)
        raise PlanError(f"No answer from Claude Code: {why}")
    return result
