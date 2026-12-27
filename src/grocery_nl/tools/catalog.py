"""Local price snapshot (Checkjebon open dataset) and product search."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx

from .units import calculate_unit_price

SOURCE_URL = "https://raw.githubusercontent.com/supermarkt/checkjebon/main/data/supermarkets.json"
DEFAULT_PATH = Path(os.environ.get("GROCERY_DATA_PATH", "data/supermarkets.json"))
MAX_AGE_SECONDS = 24 * 60 * 60


def ensure_snapshot(path: Path = DEFAULT_PATH) -> Path:
    """Download the dataset if it is missing or older than a day."""
    if path.exists() and time.time() - path.stat().st_mtime < MAX_AGE_SECONDS:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    try:
        with httpx.stream("GET", SOURCE_URL, timeout=120, follow_redirects=True) as response:
            response.raise_for_status()
            with tmp.open("wb") as handle:
                for chunk in response.iter_bytes():
                    handle.write(chunk)
    except httpx.HTTPError:
        if path.exists():  # keep serving the previous snapshot
            return path
        raise
    tmp.replace(path)
    return path


@lru_cache(maxsize=4)
def _load(path_str: str) -> dict[str, dict[str, Any]]:
    raw = json.loads(Path(path_str).read_text(encoding="utf-8"))
    return {store["n"]: store for store in raw}


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", text.lower()) if t]


def _contains_all(name_lc: str, tokens: list[str]) -> bool:
    return all(token in name_lc for token in tokens)


def _unit_price(product: dict[str, Any]) -> dict[str, Any] | None:
    try:
        return asdict(calculate_unit_price(product["p"], product["s"]))
    except (ValueError, KeyError, TypeError):
        return None


def search_store(
    store: str,
    query: str,
    brand: str | None = None,
    limit: int = 8,
    path: Path | None = None,
) -> dict[str, Any]:
    query_tokens = _tokens(query)
    if not query_tokens:
        raise ValueError("Query is empty")
    brand_tokens = _tokens(brand or "")

    snapshot = ensure_snapshot(path or DEFAULT_PATH)
    stores = _load(str(snapshot))
    if store not in stores:
        raise ValueError(f"Unknown store {store!r}")
    entry = stores[store]
    downloaded = datetime.fromtimestamp(snapshot.stat().st_mtime, tz=timezone.utc)

    candidates = [
        p for p in entry["d"]
        if isinstance(p.get("p"), (int, float)) and _contains_all(p["n"].lower(), query_tokens)
    ]

    note = None
    chosen = candidates
    if brand_tokens:
        preferred = [p for p in candidates if _contains_all(p["n"].lower(), brand_tokens)]
        if preferred:
            chosen = preferred
        elif candidates:
            note = f"No product matched brand {brand!r}; showing other brands."

    chosen = sorted(chosen, key=lambda p: (len(p["n"]), p["p"]))[:limit]
    matches = [
        {
            "name": p["n"],
            "price": p["p"],
            "size": p["s"],
            "unit_price": _unit_price(p),
            "url": entry["u"] + p["l"],
            "brand_match": bool(brand_tokens) and _contains_all(p["n"].lower(), brand_tokens),
        }
        for p in chosen
    ]
    return {
        "store": store,
        "query": query,
        "brand": brand,
        "snapshot_downloaded_utc": downloaded.isoformat(timespec="minutes"),
        "total_candidates": len(candidates),
        "matches": matches,
        "note": note,
    }
