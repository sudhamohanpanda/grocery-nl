import asyncio
import json

import pytest

from grocery_nl import hooks


def test_search_args_validation():
    assert hooks.validate_search_args({"query": "melk"}) is None
    assert hooks.validate_search_args({"query": "  "}) is not None
    assert hooks.validate_search_args({"query": "melk", "brand": 3}) is not None
    assert hooks.validate_search_args({"query": "x" * 81}) is not None
    assert hooks.validate_search_args({"query": "melk; rm -rf /"}) is not None


def test_price_args_validation():
    assert hooks.validate_price_args({"price": 1.39, "amount": "1 l"}) is None
    assert hooks.validate_price_args({"price": True, "amount": "1 l"}) is not None
    assert hooks.validate_price_args({"price": 0, "amount": "1 l"}) is not None
    assert hooks.validate_price_args({"price": 1.0, "amount": ""}) is not None


def test_throttle_spaces_calls_per_store():
    waits = []
    now = [0.0]

    async def fake_sleep(seconds):
        waits.append(seconds)
        now[0] += seconds

    throttle = hooks.StoreThrottle(min_interval_s=1.0, clock=lambda: now[0], sleep=fake_sleep)

    async def run():
        await throttle.wait_turn("ah")   # first call: no wait
        await throttle.wait_turn("ah")   # 0 s elapsed: waits 1 s
        await throttle.wait_turn("vomar")  # different store: no wait

    asyncio.run(run())
    assert waits == [1.0]
    assert throttle.searches == 3


def test_search_budget_is_capped():
    throttle = hooks.StoreThrottle(max_searches=2)
    throttle.searches = 2
    assert throttle.budget_left() is False


def test_sanitize_drops_bad_rows_and_strips_control_chars():
    payload = {
        "store": "ah", "query": "melk", "brand": None,
        "snapshot_downloaded_utc": "2026-12-27T10:00",
        "total_candidates": 3, "note": None,
        "matches": [
            {"name": "Good\x00 melk", "price": 1.39, "size": "1 l", "unit_price": {"per_unit": 1.39},
             "url": "https://www.ah.nl/x", "brand_match": False},
            {"name": "Free", "price": -1, "size": "1 l"},
            {"name": "", "price": 2.0, "size": "1 l"},
            {"name": "Bad url", "price": 1.0, "size": "1 l", "url": "javascript:alert(1)"},
        ],
    }
    clean = hooks.sanitize_search_payload(payload)
    assert [m["name"] for m in clean["matches"]] == ["Good  melk", "Bad url"]
    assert clean["matches"][1]["url"] is None


def test_sanitize_rejects_non_payloads():
    assert hooks.sanitize_search_payload("nonsense") is None
    assert hooks.sanitize_search_payload({"matches": "x"}) is None


def test_extract_payload_from_mcp_result():
    result = {"content": [{"type": "text", "text": json.dumps({"matches": []})}]}
    assert hooks._extract_payload(result) == {"matches": []}
    assert hooks._extract_payload({"content": [{"type": "text", "text": "not json"}]}) is None


def test_post_hook_sanitises_and_audits(tmp_path):
    audit = hooks.AuditLog(tmp_path / "audit.jsonl")
    post = hooks.make_post_hook(audit)
    raw = {"store": "ah", "query": "melk", "brand": None, "snapshot_downloaded_utc": "t",
           "total_candidates": 1, "note": None,
           "matches": [{"name": "AH Halfvolle melk", "price": 1.39, "size": "1 l",
                        "unit_price": {"per_unit": 1.39}, "url": "https://x", "brand_match": False}]}
    input_data = {"hook_event_name": "PostToolUse", "tool_name": "mcp__grocery-tools__search_ah_products",
                  "tool_response": {"content": [{"type": "text", "text": json.dumps(raw)}]}}
    out = asyncio.run(post(input_data, "id1", None))
    replaced = json.loads(out["hookSpecificOutput"]["updatedToolOutput"]["content"][0]["text"])
    assert replaced["matches"][0]["name"] == "AH Halfvolle melk"
    lines = (tmp_path / "audit.jsonl").read_text().splitlines()
    assert json.loads(lines[0])["event"] == "price_observed"


def test_post_hook_flags_malformed_output(tmp_path):
    post = hooks.make_post_hook(hooks.AuditLog(tmp_path / "a.jsonl"))
    input_data = {"tool_name": "mcp__grocery-tools__search_vomar_products", "tool_response": "garbage"}
    out = asyncio.run(post(input_data, "id2", None))
    assert "unreadable" in out["hookSpecificOutput"]["updatedToolOutput"]["content"][0]["text"]


def test_pre_hook_denies_bad_args(tmp_path):
    throttle = hooks.StoreThrottle()
    pre = hooks.make_pre_hook(throttle, hooks.AuditLog(tmp_path / "a.jsonl"))
    input_data = {"hook_event_name": "PreToolUse", "tool_name": "mcp__grocery-tools__search_ah_products",
                  "tool_input": {"query": ""}}
    out = asyncio.run(pre(input_data, "id3", None))
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert throttle.searches == 0


def test_pre_hook_ignores_unrelated_tools(tmp_path):
    pre = hooks.make_pre_hook(hooks.StoreThrottle(), hooks.AuditLog(tmp_path / "a.jsonl"))
    assert asyncio.run(pre({"tool_name": "Read", "tool_input": {}}, None, None)) == {}


def test_build_hooks_registers_both_events(tmp_path):
    built = hooks.build_hooks(tmp_path / "a.jsonl")
    assert set(built) == {"PreToolUse", "PostToolUse"}
    assert built["PreToolUse"][0].matcher == hooks.MATCHER
