"""Vomar search backend."""

from pathlib import Path
from typing import Any

from .catalog import search_store


def search_vomar(query: str, brand: str | None = None, path: Path | None = None) -> dict[str, Any]:
    return search_store("vomar", query, brand, path=path)
