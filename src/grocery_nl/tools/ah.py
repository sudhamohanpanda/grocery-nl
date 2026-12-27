"""Albert Heijn search backend."""

from pathlib import Path
from typing import Any

from .catalog import search_store


def search_ah(query: str, brand: str | None = None, path: Path | None = None) -> dict[str, Any]:
    return search_store("ah", query, brand, path=path)
