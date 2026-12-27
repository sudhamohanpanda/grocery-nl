"""In-process MCP server exposing the grocery tools to the agents."""

from __future__ import annotations

import json
from typing import Any

from claude_agent_sdk import create_sdk_mcp_server, tool

from . import units
from .ah import search_ah
from .vomar import search_vomar

SEARCH_SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string", "description": "Product name in Dutch, e.g. 'halfvolle melk'"},
        "brand": {"type": "string", "description": "Optional brand, e.g. 'Campina'"},
    },
    "required": ["query"],
}

PRICE_SCHEMA = {
    "type": "object",
    "properties": {
        "price": {"type": "number", "description": "Shelf price in euros"},
        "amount": {"type": "string", "description": "Package size, e.g. '1,5 l', '400 g', '20 stuks'"},
    },
    "required": ["price", "amount"],
}


def _ok(payload: Any) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]}


def _error(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "is_error": True}


@tool(
    "search_ah_products",
    "Search the Albert Heijn product snapshot by Dutch product name, optionally by brand. "
    "Returns up to 8 matches with price, size and unit price.",
    SEARCH_SCHEMA,
)
async def search_ah_products(args: dict[str, Any]) -> dict[str, Any]:
    try:
        return _ok(search_ah(args["query"], args.get("brand")))
    except Exception as exc:  # report to the model instead of crashing the server
        return _error(f"search_ah_products failed: {exc}")


@tool(
    "search_vomar_products",
    "Search the Vomar product snapshot by Dutch product name, optionally by brand. "
    "Returns up to 8 matches with price, size and unit price. Coverage is partial.",
    SEARCH_SCHEMA,
)
async def search_vomar_products(args: dict[str, Any]) -> dict[str, Any]:
    try:
        return _ok(search_vomar(args["query"], args.get("brand")))
    except Exception as exc:
        return _error(f"search_vomar_products failed: {exc}")


@tool(
    "calculate_unit_price",
    "Normalise a shelf price and package size to €/L, €/kg or €/stuk.",
    PRICE_SCHEMA,
)
async def calculate_unit_price_tool(args: dict[str, Any]) -> dict[str, Any]:
    try:
        return _ok(units.calculate_unit_price(float(args["price"]), args["amount"]).__dict__)
    except Exception as exc:
        return _error(f"calculate_unit_price failed: {exc}")


grocery_tools = create_sdk_mcp_server(
    name="grocery-tools",
    version="0.1.0",
    tools=[search_ah_products, search_vomar_products, calculate_unit_price_tool],
)
