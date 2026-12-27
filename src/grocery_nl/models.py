"""Typed inputs and outputs passed between the CLI, the agents and the basket maths."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ShoppingItem(BaseModel):
    item: str = Field(min_length=1, max_length=80)
    brand: str | None = Field(default=None, max_length=40)
    quantity: int = Field(default=1, ge=1, le=50)


class Product(BaseModel):
    name: str
    price: float = Field(gt=0, lt=1000)
    size: str = ""
    unit_price: float | None = None
    unit_label: str | None = None
    url: str | None = None


class Pick(BaseModel):
    item: str
    quantity: int = Field(default=1, ge=1, le=50)
    ah: Product | None = None
    vomar: Product | None = None
    note: str = ""


class Picks(BaseModel):
    picks: list[Pick]
