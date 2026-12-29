"""Minimum stock (item 39): how full each item is against its minimum.

Some items have a minimum (`AccessoryItem.min_stock`, base unit; plain items
and variants only, never a template). For one warehouse we compare the
item's **free** stock with it:

    free  = on hand (all its packs here) - held by issues not confirmed yet
    level = free / minimum, as a %

    red    = below the minimum            (level < 100%)
    amber  = near it: up to 1.5 x minimum  (100% <= level < 150%)
    green  = above that

Used by the dashboard's Stock levels widget (every item with a minimum,
emptiest first), the issue screen's warning ("after this issue X falls
below its minimum") and Accessory Inventory's "Below minimum" filter.
Read only: nothing here changes stock.
"""
from decimal import Decimal
from typing import Dict, List, Optional, Set

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import models
from backend.domains.accessories.issuing import pending_by_pack

# Amber up to this many times the minimum (user: 1.5x, 2026-12-28).
AMBER_FACTOR = Decimal("1.5")
RED, AMBER, GREEN = "red", "amber", "green"

_ST = models.accessory_stock.c
_ITEM = models.AccessoryItem


def status_of(free: Decimal, minimum: Decimal) -> str:
    if free < minimum:
        return RED
    if free < minimum * AMBER_FACTOR:
        return AMBER
    return GREEN


def _free_by_item(db: Session, warehouse_id: int, item_ids: List[int]) -> Dict[int, Dict[str, Decimal]]:
    """Per item: on hand and held in this warehouse (0 when it has no packs)."""
    out = {i: {"on_hand": Decimal(0), "held": Decimal(0)} for i in item_ids}
    if not item_ids:
        return out
    packs = db.execute(
        select(_ST.pack_id, _ST.accessory_item_id, _ST.on_hand)
        .where(_ST.warehouse_id == warehouse_id, _ST.accessory_item_id.in_(item_ids), _ST.on_hand > 0)
    ).all()
    held = pending_by_pack(db, [p.pack_id for p in packs])
    for p in packs:
        row = out[p.accessory_item_id]
        row["on_hand"] += Decimal(p.on_hand)
        row["held"] += held.get(p.pack_id, Decimal(0))
    return out


def _row(item: models.AccessoryItem, stock: Dict[str, Decimal]) -> dict:
    free = max(stock["on_hand"] - stock["held"], Decimal(0))
    minimum = Decimal(item.min_stock)
    return {
        "accessory_item_id": item.id,
        "code": item.code,
        "description": item.description,
        "template_id": item.parent_template_id,
        "uom_code": item.base_uom.code if item.base_uom else None,
        "min_stock": minimum,
        "on_hand": stock["on_hand"],
        "held": stock["held"],
        "free": free,
        "level_pct": (free * 100 / minimum).quantize(Decimal("0.1")),
        "status": status_of(free, minimum),
    }


def levels(db: Session, warehouse_id: int) -> List[dict]:
    """Every active item with a minimum, emptiest first (then by code)."""
    items = list(db.scalars(
        select(_ITEM).where(_ITEM.min_stock.is_not(None), _ITEM.active.is_(True)).order_by(_ITEM.code)
    ))
    stock = _free_by_item(db, warehouse_id, [i.id for i in items])
    rows = [_row(i, stock[i.id]) for i in items]
    return sorted(rows, key=lambda r: (r["level_pct"], r["code"]))


def item_level(db: Session, warehouse_id: int, item_id: int) -> Optional[dict]:
    """One item's level, or None when it has no minimum."""
    item = db.get(_ITEM, item_id)
    if item is None or item.min_stock is None:
        return None
    return _row(item, _free_by_item(db, warehouse_id, [item.id])[item.id])


def below_minimum_ids(db: Session, warehouse_id: int) -> Set[int]:
    return {r["accessory_item_id"] for r in levels(db, warehouse_id) if r["status"] == RED}

