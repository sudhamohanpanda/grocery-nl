"""Deterministic basket maths. The model chooses products; Python adds up the money."""

from __future__ import annotations

from dataclasses import dataclass

from .models import Pick


@dataclass
class ItemOutcome:
    item: str
    quantity: int
    ah_cost: float | None
    vomar_cost: float | None
    cheapest: str          # "ah" | "vomar" | "tie" | "none"
    best_cost: float | None


@dataclass
class BasketSummary:
    items: list[ItemOutcome]
    ah_total: float                 # every item AH carries
    vomar_total: float              # every item Vomar carries
    ah_missing: list[str]
    vomar_missing: list[str]
    common_count: int               # items both stores carry
    common_ah: float
    common_vomar: float
    overall: str                    # "ah" | "vomar" | "tie" | "undetermined"
    split_total: float              # cheapest store per item
    split_missing: list[str]        # items neither store carries


def _cost(price: float | None, quantity: int) -> float | None:
    return None if price is None else round(price * quantity, 2)


def summarise(picks: list[Pick]) -> BasketSummary:
    outcomes: list[ItemOutcome] = []
    for pick in picks:
        ah = _cost(pick.ah.price if pick.ah else None, pick.quantity)
        vomar = _cost(pick.vomar.price if pick.vomar else None, pick.quantity)
        if ah is None and vomar is None:
            cheapest, best = "none", None
        elif vomar is None or (ah is not None and ah < vomar):
            cheapest, best = "ah", ah
        elif ah is None or vomar < ah:
            cheapest, best = "vomar", vomar
        else:
            cheapest, best = "tie", ah
        outcomes.append(ItemOutcome(pick.item, pick.quantity, ah, vomar, cheapest, best))

    common = [o for o in outcomes if o.ah_cost is not None and o.vomar_cost is not None]
    common_ah = round(sum(o.ah_cost for o in common), 2)
    common_vomar = round(sum(o.vomar_cost for o in common), 2)
    if not common:
        overall = "undetermined"
    elif common_ah < common_vomar:
        overall = "ah"
    elif common_vomar < common_ah:
        overall = "vomar"
    else:
        overall = "tie"

    priced = [o for o in outcomes if o.best_cost is not None]
    return BasketSummary(
        items=outcomes,
        ah_total=round(sum(o.ah_cost for o in outcomes if o.ah_cost is not None), 2),
        vomar_total=round(sum(o.vomar_cost for o in outcomes if o.vomar_cost is not None), 2),
        ah_missing=[o.item for o in outcomes if o.ah_cost is None],
        vomar_missing=[o.item for o in outcomes if o.vomar_cost is None],
        common_count=len(common),
        common_ah=common_ah,
        common_vomar=common_vomar,
        overall=overall,
        split_total=round(sum(o.best_cost for o in priced), 2),
        split_missing=[o.item for o in outcomes if o.best_cost is None],
    )
