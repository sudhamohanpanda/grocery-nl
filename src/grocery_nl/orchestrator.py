"""Runs the orchestrator as a ClaudeSDKClient session with budget caps."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ResultMessage,
    TextBlock,
)

from .agents import ORCHESTRATOR_PROMPT, build_agents
from .hooks import GROCERY_TOOLS, build_hooks
from .models import ShoppingItem
from .tools.server import grocery_tools


@dataclass
class RunResult:
    text: str
    subtype: str
    cost_usd: float | None
    turns: int | None


def build_options(
    *,
    max_turns: int,
    max_budget_usd: float,
    audit_path: Path,
    debug: bool = False,
) -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        system_prompt=ORCHESTRATOR_PROMPT,
        agents=build_agents(),
        mcp_servers={"grocery-tools": grocery_tools},
        # Built-in tools: the orchestrator may only delegate.
        tools=["Agent"],
        # Auto-approve delegation and the grocery tools. Hooks decide who may call what.
        allowed_tools=["Agent", *GROCERY_TOOLS],
        max_turns=max_turns,
        max_budget_usd=max_budget_usd,
        hooks=build_hooks(audit_path, debug=debug),
        setting_sources=[],  # ignore any project CLAUDE.md
        env={"CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS": "1"},  # no general-purpose subagent
    )


def build_prompt(items: list[ShoppingItem]) -> str:
    payload = [item.model_dump() for item in items]
    return "Compare these shopping items between Albert Heijn and Vomar:\n" + json.dumps(payload, ensure_ascii=False)


async def run_comparison(
    items: list[ShoppingItem],
    *,
    max_turns: int = 30,
    max_budget_usd: float = 1.0,
    audit_path: Path = Path("price_audit.jsonl"),
    debug: bool = False,
) -> RunResult:
    options = build_options(
        max_turns=max_turns,
        max_budget_usd=max_budget_usd,
        audit_path=audit_path,
        debug=debug,
    )
    last_text = ""
    final: ResultMessage | None = None
    async with ClaudeSDKClient(options=options) as client:
        await client.query(build_prompt(items))
        async for message in client.receive_response():
            if isinstance(message, AssistantMessage):
                text = "".join(block.text for block in message.content if isinstance(block, TextBlock))
                if text:
                    last_text = text
            elif isinstance(message, ResultMessage):
                final = message

    if final is None:
        raise RuntimeError("The run ended without a result message")
    text = final.result or last_text
    return RunResult(
        text=text,
        subtype=final.subtype,
        cost_usd=getattr(final, "total_cost_usd", None),
        turns=getattr(final, "num_turns", None),
    )
