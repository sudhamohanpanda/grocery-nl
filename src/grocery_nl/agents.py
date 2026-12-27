"""Subagent definitions and the orchestrator prompt."""

from __future__ import annotations

from claude_agent_sdk import AgentDefinition

from .hooks import AH_TOOL, PRICE_TOOL, VOMAR_TOOL

SPECIALIST_MODEL = "haiku"  # cheap model for narrow lookups; change if your account lacks it

ORCHESTRATOR_PROMPT = """You coordinate a grocery price comparison between Albert Heijn (AH) and Vomar.

For the shopping list you receive:
1. Delegate every item to the ah-specialist and the vomar-specialist. Put all of these calls in one message so they run in parallel. Set run_in_background to false on every call so you receive each result before you continue.
2. When all specialist results are back, delegate once to the price-analyst. Give it every item together with both stores' results.
3. Your final message must be only the analyst's JSON object, in the form {"picks": [...]}. No prose and no markdown fences.

Never search products or calculate prices yourself. If a store has no match, leave that store's field null."""

AH_PROMPT = """You find one Albert Heijn product for a shopping item.
Call search_ah_products once, using the item as the query (Dutch wording works best) and the brand if one is given.
Choose the match whose name best fits the item and brand. It doesn't have to be the cheapest.
Reply with only this JSON object, with no prose:
{"item": str, "store": "ah", "found": bool, "product": {"name", "price", "size", "unit_price", "unit_label", "url"} or null, "note": str}
Copy the unit_price number and unit_label from the tool's unit_price field, or use null if it has none. Put any tool note in "note"."""

VOMAR_PROMPT = AH_PROMPT.replace("Albert Heijn", "Vomar").replace("search_ah_products", "search_vomar_products").replace('"store": "ah"', '"store": "vomar"')

ANALYST_PROMPT = """You compare Albert Heijn and Vomar results for each shopping item.
For each item, choose one AH product and one Vomar product to represent that store. Pick the product that matches the requested item and brand. If the package sizes differ, call calculate_unit_price for each option and mention the comparison in the note.
Leave a store's field null if its specialist found no match. Copy prices exactly from the input. Never invent a product or price.
Reply with only this JSON, with no prose:
{"picks": [{"item": str, "quantity": int, "ah": product or null, "vomar": product or null, "note": str}]}
A product is {"name", "price", "size", "unit_price", "unit_label", "url"}."""


def build_agents() -> dict[str, AgentDefinition]:
    return {
        "ah-specialist": AgentDefinition(
            description="Finds the best Albert Heijn match for one shopping item. Use once per item for AH.",
            prompt=AH_PROMPT,
            tools=[AH_TOOL],
            model=SPECIALIST_MODEL,
        ),
        "vomar-specialist": AgentDefinition(
            description="Finds the best Vomar match for one shopping item. Use once per item for Vomar.",
            prompt=VOMAR_PROMPT,
            tools=[VOMAR_TOOL],
            model=SPECIALIST_MODEL,
        ),
        "price-analyst": AgentDefinition(
            description="Chooses comparable AH and Vomar products for the whole list and checks unit prices. Use once, after both specialists finish.",
            prompt=ANALYST_PROMPT,
            tools=[PRICE_TOOL],
        ),
    }
