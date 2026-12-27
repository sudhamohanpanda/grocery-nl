"""Parse Dutch package sizes and normalise prices to €/L, €/kg or €/stuk."""

from __future__ import annotations

import re
from dataclasses import dataclass

# Handles "ca. 100 g", "2 x 35g", "1,5 l", "330ML", "20 stuks", "1lt",
# "1 liter", "Per 200 g", "per stuk" (a missing number means 1)
_PATTERN = re.compile(
    r"^\s*(?:per\s+)?(?P<approx>ca\.?\s*)?"
    r"(?:(?P<count>\d+)\s*[x×]\s*)?"
    r"(?P<qty>\d+(?:[.,]\d+)?)?\s*"
    r"(?P<unit>[a-z]+)\.?\s*$",
    re.IGNORECASE,
)

# unit -> (base kind, multiplier into the base unit)
_UNITS: dict[str, tuple[str, float]] = {
    "ml": ("litre", 0.001),
    "milliliter": ("litre", 0.001),
    "centiliter": ("litre", 0.01),
    "cl": ("litre", 0.01),
    "l": ("litre", 1.0),
    "lt": ("litre", 1.0),
    "liter": ("litre", 1.0),
    "litre": ("litre", 1.0),
    "g": ("kilogram", 0.001),
    "gram": ("kilogram", 0.001),
    "kilogram": ("kilogram", 1.0),
    "gr": ("kilogram", 0.001),
    "kg": ("kilogram", 1.0),
    "stuk": ("piece", 1.0),
    "stuks": ("piece", 1.0),
    "st": ("piece", 1.0),
}

_LABELS = {"litre": "€/L", "kilogram": "€/kg", "piece": "€/stuk"}


@dataclass(frozen=True)
class PackSize:
    total: float       # litres, kilograms or pieces
    kind: str          # "litre" | "kilogram" | "piece"
    approximate: bool  # True for "ca." weights


@dataclass(frozen=True)
class UnitPrice:
    per_unit: float    # price per litre, kilogram or piece
    label: str         # "€/L", "€/kg" or "€/stuk"
    approximate: bool


def parse_amount(amount: str) -> PackSize:
    match = _PATTERN.match(amount or "")
    if not match:
        raise ValueError(f"Cannot parse package size: {amount!r}")
    unit = match["unit"].lower()
    if unit not in _UNITS:
        raise ValueError(f"Unknown unit {unit!r} in {amount!r}")
    kind, factor = _UNITS[unit]
    count = int(match["count"] or 1)
    qty = float(match["qty"].replace(",", ".")) if match["qty"] else 1.0
    total = count * qty * factor
    if total <= 0:
        raise ValueError(f"Package size must be positive: {amount!r}")
    return PackSize(total=total, kind=kind, approximate=match["approx"] is not None)


def calculate_unit_price(price: float, amount: str) -> UnitPrice:
    if price <= 0:
        raise ValueError("Price must be positive")
    size = parse_amount(amount)
    return UnitPrice(
        per_unit=round(price / size.total, 2),
        label=_LABELS[size.kind],
        approximate=size.approximate,
    )
