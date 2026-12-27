"""Deterministic guardrails for the grocery tools.

PreToolUse   : validate arguments, throttle per store, cap total searches per run.
PostToolUse  : validate and sanitise scraper output, then write an audit log.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from claude_agent_sdk import HookMatcher

SEARCH_TOOLS = {
    "mcp__grocery-tools__search_ah_products": "ah",
    "mcp__grocery-tools__search_vomar_products": "vomar",
}
AH_TOOL = "mcp__grocery-tools__search_ah_products"
VOMAR_TOOL = "mcp__grocery-tools__search_vomar_products"
PRICE_TOOL = "mcp__grocery-tools__calculate_unit_price"
GROCERY_TOOLS = [*SEARCH_TOOLS, PRICE_TOOL]
MATCHER = "|".join(GROCERY_TOOLS)

# Which subagent may call which grocery tool. The orchestrator (no agent_type) may call none.
AGENT_TOOLS: dict[str, set[str]] = {
    "ah-specialist": {AH_TOOL},
    "vomar-specialist": {VOMAR_TOOL},
    "price-analyst": {PRICE_TOOL},
}

MAX_QUERY_LEN = 80
MAX_BRAND_LEN = 40
MAX_PRICE_EUR = 1000.0
_SAFE_TEXT = re.compile(r"^[\w\s'.&-]+$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


# ---------- helpers ----------

def _text_result(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}]}


def _json_result(payload: Any) -> dict[str, Any]:
    return _text_result(json.dumps(payload, ensure_ascii=False))


def _deny(event: str, reason: str) -> dict[str, Any]:
    return {
        "hookSpecificOutput": {
            "hookEventName": event,
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def _replace_output(event: str, output: dict[str, Any]) -> dict[str, Any]:
    return {"hookSpecificOutput": {"hookEventName": event, "updatedToolOutput": output}}


def _extract_payload(tool_response: Any) -> Any:
    """Return the JSON payload from an MCP-style result, or None if unreadable."""
    if isinstance(tool_response, str):
        text = tool_response
    elif isinstance(tool_response, dict) and isinstance(tool_response.get("content"), list):
        blocks = [b for b in tool_response["content"] if isinstance(b, dict) and b.get("type") == "text"]
        if not blocks:
            return None
        text = blocks[0].get("text", "")
    else:
        return tool_response if isinstance(tool_response, dict) else None
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


# ---------- validation ----------

def validate_search_args(args: dict[str, Any]) -> str | None:
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        return "query must be a non-empty string"
    if len(query) > MAX_QUERY_LEN:
        return f"query is longer than {MAX_QUERY_LEN} characters"
    brand = args.get("brand")
    if brand is not None and not isinstance(brand, str):
        return "brand must be a string or null"
    if brand and len(brand) > MAX_BRAND_LEN:
        return f"brand is longer than {MAX_BRAND_LEN} characters"
    if not _SAFE_TEXT.match(query) or (brand and not _SAFE_TEXT.match(brand)):
        return "query or brand contains unsupported characters"
    return None


def validate_price_args(args: dict[str, Any]) -> str | None:
    price = args.get("price")
    if isinstance(price, bool) or not isinstance(price, (int, float)) or not 0 < price < MAX_PRICE_EUR:
        return f"price must be a number between 0 and {MAX_PRICE_EUR:g}"
    amount = args.get("amount")
    if not isinstance(amount, str) or not amount.strip() or len(amount) > 40:
        return "amount must be a short package-size string"
    return None


# ---------- sanitising ----------

def clean_text(value: str, limit: int = 120) -> str:
    return _CONTROL.sub(" ", value).strip()[:limit]


def sanitize_search_payload(payload: Any) -> dict[str, Any] | None:
    if not isinstance(payload, dict) or not isinstance(payload.get("matches"), list):
        return None
    matches = []
    for raw in payload["matches"]:
        if not isinstance(raw, dict):
            continue
        try:
            price = round(float(raw["price"]), 2)
        except (KeyError, TypeError, ValueError):
            continue
        name = clean_text(str(raw.get("name", "")))
        if not name or not 0 < price < MAX_PRICE_EUR:
            continue
        url = raw.get("url")
        unit_price = raw.get("unit_price")
        matches.append({
            "name": name,
            "price": price,
            "size": clean_text(str(raw.get("size") or ""), 30),
            "unit_price": unit_price if isinstance(unit_price, dict) and "per_unit" in unit_price else None,
            "url": url if isinstance(url, str) and url.startswith("https://") else None,
            "brand_match": bool(raw.get("brand_match")),
        })
    note = payload.get("note")
    return {
        "store": clean_text(str(payload.get("store", "")), 20),
        "query": clean_text(str(payload.get("query", "")), MAX_QUERY_LEN),
        "brand": payload.get("brand"),
        "snapshot_downloaded_utc": clean_text(str(payload.get("snapshot_downloaded_utc", "")), 40),
        "total_candidates": payload.get("total_candidates", 0),
        "matches": matches,
        "note": clean_text(str(note), 200) if note else None,
    }


# ---------- throttle and audit ----------

class StoreThrottle:
    """Spaces calls to each store and caps the total number of searches in one run."""

    def __init__(
        self,
        min_interval_s: float = 1.0,
        max_searches: int = 40,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.min_interval_s = min_interval_s
        self.max_searches = max_searches
        self.searches = 0
        self._clock = clock
        self._sleep = sleep
        self._last: dict[str, float] = {}

    def budget_left(self) -> bool:
        return self.searches < self.max_searches

    async def wait_turn(self, store: str) -> None:
        now = self._clock()
        last = self._last.get(store)
        if last is not None and now - last < self.min_interval_s:
            await self._sleep(self.min_interval_s - (now - last))
            now = self._clock()
        self._last[store] = now
        self.searches += 1


class AuditLog:
    def __init__(self, path: Path) -> None:
        self.path = path

    def write(self, event: str, **fields: Any) -> None:
        record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": event, **fields}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


# ---------- SDK callbacks ----------

def make_pre_hook(throttle: StoreThrottle, audit: AuditLog, debug: bool = False):
    async def pre_tool_use(input_data, tool_use_id, context):
        event = input_data.get("hook_event_name", "PreToolUse")
        tool = input_data.get("tool_name", "")
        args = input_data.get("tool_input") or {}
        agent_type = input_data.get("agent_type")
        if debug:
            audit.write("debug_pre", tool=tool, input_keys=sorted(input_data.keys()))

        if tool in GROCERY_TOOLS and tool not in AGENT_TOOLS.get(agent_type or "", set()):
            reason = f"{tool} is not available to this agent."
            audit.write("denied", tool=tool, agent_type=agent_type, reason=reason, tool_use_id=tool_use_id)
            return _deny(event, reason)

        if tool in SEARCH_TOOLS:
            error = validate_search_args(args)
            if error:
                audit.write("denied", tool=tool, reason=error, tool_use_id=tool_use_id)
                return _deny(event, error)
            if not throttle.budget_left():
                reason = "Search budget for this run is used up. Answer from the results already gathered."
                audit.write("denied", tool=tool, reason=reason, tool_use_id=tool_use_id)
                return _deny(event, reason)
            await throttle.wait_turn(SEARCH_TOOLS[tool])
        elif tool == PRICE_TOOL:
            error = validate_price_args(args)
            if error:
                audit.write("denied", tool=tool, reason=error, tool_use_id=tool_use_id)
                return _deny(event, error)
        return {}

    return pre_tool_use


def make_post_hook(audit: AuditLog, debug: bool = False):
    async def post_tool_use(input_data, tool_use_id, context):
        event = input_data.get("hook_event_name", "PostToolUse")
        tool = input_data.get("tool_name", "")
        if debug:
            audit.write("debug_post", tool=tool, input_keys=sorted(input_data.keys()))
        if tool not in GROCERY_TOOLS:
            return {}

        payload = _extract_payload(input_data.get("tool_response"))
        if tool in SEARCH_TOOLS:
            clean = sanitize_search_payload(payload)
            if clean is None:
                audit.write("malformed", tool=tool, tool_use_id=tool_use_id)
                return _replace_output(event, _text_result(
                    f"{tool} returned an unreadable response. Treat this store as having no data for this item."
                ))
            for match in clean["matches"]:
                audit.write(
                    "price_observed",
                    store=SEARCH_TOOLS[tool],
                    query=clean["query"],
                    name=match["name"],
                    price=match["price"],
                    size=match["size"],
                    snapshot_downloaded_utc=clean["snapshot_downloaded_utc"],
                )
            return _replace_output(event, _json_result(clean))

        # calculate_unit_price
        if not isinstance(payload, dict) or not isinstance(payload.get("per_unit"), (int, float)):
            audit.write("malformed", tool=tool, tool_use_id=tool_use_id)
            return _replace_output(event, _text_result(
                "calculate_unit_price returned an unreadable response. Report the unit price as unavailable."
            ))
        return {}

    return post_tool_use


def build_hooks(
    audit_path: Path = Path("price_audit.jsonl"),
    *,
    min_interval_s: float = 1.0,
    max_searches: int = 40,
    debug: bool = False,
) -> dict[str, list[HookMatcher]]:
    """Create one set of hooks. Call once per run so the throttle state is fresh."""
    throttle = StoreThrottle(min_interval_s=min_interval_s, max_searches=max_searches)
    audit = AuditLog(audit_path)
    return {
        "PreToolUse": [HookMatcher(matcher=MATCHER, hooks=[make_pre_hook(throttle, audit, debug)])],
        "PostToolUse": [HookMatcher(matcher=MATCHER, hooks=[make_post_hook(audit, debug)])],
    }
