"""Command-line entry point: grocery-nl --list shopping_list.json"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from pydantic import ValidationError
from rich.console import Console
from rich.table import Table

from .basket import BasketSummary, summarise
from .models import Picks, ShoppingItem
from .orchestrator import run_comparison

console = Console()


def parse_item_arg(text: str) -> ShoppingItem:
    """Parse 'name[:brand[:quantity]]', e.g. 'halfvolle melk:Campina:2'."""
    parts = text.split(":")
    brand = parts[1] if len(parts) > 1 and parts[1] else None
    quantity = int(parts[2]) if len(parts) > 2 and parts[2] else 1
    return ShoppingItem(item=parts[0], brand=brand, quantity=quantity)


def load_items(list_path: Path | None, cli_items: list[str]) -> list[ShoppingItem]:
    items: list[ShoppingItem] = []
    if list_path:
        raw = json.loads(list_path.read_text(encoding="utf-8"))
        items += [ShoppingItem.model_validate(entry) for entry in raw]
    items += [parse_item_arg(text) for text in cli_items]
    if not items:
        raise SystemExit("No items given. Use --list or --item.")
    return items


def parse_picks(text: str) -> Picks:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object found in the orchestrator's reply")
    return Picks.model_validate(json.loads(text[start : end + 1]))


def _money(value: float | None) -> str:
    return "—" if value is None else f"€{value:.2f}"


def render(summary: BasketSummary) -> None:
    table = Table(title="AH vs Vomar")
    table.add_column("Item")
    table.add_column("Qty", justify="right")
    table.add_column("AH", justify="right")
    table.add_column("Vomar", justify="right")
    table.add_column("Cheapest")
    for o in summary.items:
        table.add_row(o.item, str(o.quantity), _money(o.ah_cost), _money(o.vomar_cost), o.cheapest)
    console.print(table)

    console.print(f"AH total (items AH carries): [bold]{_money(summary.ah_total)}[/]")
    console.print(f"Vomar total (items Vomar carries): [bold]{_money(summary.vomar_total)}[/]")
    if summary.overall == "undetermined":
        console.print("No item is carried by both stores, so there is no like-for-like winner.")
    else:
        console.print(
            f"Like-for-like ({summary.common_count} items both stores carry): "
            f"AH {_money(summary.common_ah)} vs Vomar {_money(summary.common_vomar)} "
            f"→ winner: [bold]{summary.overall}[/]"
        )
    console.print(f"Best split basket (cheapest store per item): [bold]{_money(summary.split_total)}[/]")
    missing = summary.ah_missing and f"Not at AH: {', '.join(summary.ah_missing)}"
    if missing:
        console.print(missing)
    if summary.vomar_missing:
        console.print(f"Not at Vomar: {', '.join(summary.vomar_missing)}")
    if summary.split_missing:
        console.print(f"Found at neither store: {', '.join(summary.split_missing)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="grocery-nl", description="Compare AH and Vomar prices.")
    parser.add_argument("--list", type=Path, help="JSON file with a list of items")
    parser.add_argument("--item", action="append", default=[], help="name[:brand[:quantity]], repeatable")
    parser.add_argument("--max-turns", type=int, default=30)
    parser.add_argument("--max-budget", type=float, default=1.0, help="USD cap for the whole run")
    parser.add_argument("--audit", type=Path, default=Path("price_audit.jsonl"))
    parser.add_argument("--debug", action="store_true", help="log hook input keys to the audit file")
    args = parser.parse_args(argv)
    print ({args.list})
    print ({args.item})

    try:
        items = load_items(args.list, args.item)
    except (ValidationError, ValueError, OSError) as exc:
        console.print(f"[red]Input error:[/] {exc}")
        return 2

    result = asyncio.run(run_comparison(
        items,
        max_turns=args.max_turns,
        max_budget_usd=args.max_budget,
        audit_path=args.audit,
        debug=args.debug,
    ))
    cost = f"${result.cost_usd:.4f}" if result.cost_usd is not None else "unknown"
    console.print(f"Run finished: {result.subtype}, turns {result.turns}, cost {cost}")
    if result.subtype != "success":
        console.print("[yellow]The run stopped early, so the comparison may be incomplete.[/]")

    try:
        picks = parse_picks(result.text)
    except (ValueError, ValidationError) as exc:
        console.print(f"[red]Could not read the analyst's result:[/] {exc}")
        console.print(result.text)
        return 1

    render(summarise(picks.picks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
