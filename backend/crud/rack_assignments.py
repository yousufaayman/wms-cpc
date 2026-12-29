"""Assign to Rack (item 31): put things on a rack by scanning their labels.

A worker scans a rack label, then the labels of what they put on it. This file
holds the rules for one scan:

- the label says what it is by its ending: ``<id>*F`` dyed roll, ``<id>*K``
  undyed roll, ``<id>*ACC`` accessory pack, ``<id>*TL`` returnable tool. A
  rack label is the rack code (or ``<rack id>*R`` on old labels);
- the rack must be in the warehouse the worker is in, and that warehouse must
  hold that kind of thing (rolls only in Fabric, packs and tools only in
  Accessory);
- the thing must be in this warehouse, still in stock (not an issued roll, an
  empty pack, or a tool that is out on a line / retired) and not already on
  that rack.

Moving to "no rack" (``rack_id`` None) is how Undo puts an item back to
"not on a rack yet". Rolls keep only their current rack and warehouse; packs
write a move row (``crud.accessory_packs.move_pack``); tools keep only their
rack. Nothing touches quantities.

Refusals answer 400/404 with a short code (``issued``, ``other_warehouse``…)
that the screen translates, so the worker reads it in their language.
"""
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend import models
from backend.core.warehouse_modules import _type_name, ensure_module, module_enabled
from backend.crud import accessory_packs
from backend.domains.accessories import tools
from backend.domains.accessories.pack_barcode import pack_barcode, parse_pack_barcode

MODULE = "rack_assignment"
# Which module a warehouse needs to hold each kind of thing.
_KIND_MODULE = {
    "dyed_roll": "fabric_rolls",
    "undyed_roll": "fabric_rolls",
    "pack": "accessory_inventory",
    "tool": "returnable_tools",
}
_ROLL_RE = re.compile(r"^([1-9][0-9]*)\*(F|K)$")
_RACK_ID_RE = re.compile(r"^([1-9][0-9]*)\*R$")
UNRACKED_LIMIT = 200


def _bad(code: str, http: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(status_code=http, detail=code)


@dataclass
class Placed:
    """One thing that can sit on a rack, whatever its table."""
    kind: str
    id: int
    barcode: str
    label: str
    detail: Optional[str]
    warehouse_id: Optional[int]
    rack: Optional[models.WarehouseRack]
    obj: object


def _roll_placed(roll, kind: str) -> Placed:
    if kind == "dyed_roll":
        cfc = roll.client_fabric_code
        parts = [cfc.fabric_code or (cfc.material.material_name if cfc.material else None),
                 cfc.color.color_name if cfc.color else None]
        if roll.lot is not None:
            parts.append(roll.lot.lot_number)
        suffix = "F"
    else:
        parts = [roll.client.client_name if roll.client else None,
                 roll.material.material_name if roll.material else None, roll.lot_number]
        suffix = "K"
    weight = f"{float(roll.weight):g} kg" if roll.weight is not None else None
    return Placed(kind, roll.id, f"{roll.id}*{suffix}", " · ".join(p for p in parts if p),
                  weight, roll.warehouse_id, roll.rack, roll)


def _pack_placed(pack: models.AccessoryPack) -> Placed:
    detail = f"{float(pack.quantity):g} {pack.uom_code}"
    return Placed("pack", pack.id, pack_barcode(pack.id), f"{pack.item_code} · {pack.item_description}",
                  detail, pack.warehouse_id, pack.rack, pack)


def _tool_placed(unit: models.ReturnableUnit, in_stock=None) -> Placed:
    detail = unit.serial_no if unit.is_individual else (
        f"{float(in_stock):g} {unit.item.base_uom.code}" if in_stock is not None else None)
    return Placed("tool", unit.id, tools.tool_barcode(unit.id), f"{unit.item.code} · {unit.item.description}",
                  detail, unit.warehouse_id, unit.rack, unit)


def find(db: Session, barcode: str) -> Placed:
    """A scanned item label → what it is. 400 `not_label`, 404 `not_found`."""
    text = (barcode or "").strip().upper()
    match = _ROLL_RE.match(text)
    if match:
        roll_id, kind = int(match.group(1)), ("dyed_roll" if match.group(2) == "F" else "undyed_roll")
        model = models.DyedFabricRoll if kind == "dyed_roll" else models.UndyedFabricRoll
        roll = db.get(model, roll_id)
        if roll is None:
            raise _bad("not_found", status.HTTP_404_NOT_FOUND)
        return _roll_placed(roll, kind)
    pack_id = parse_pack_barcode(text)
    if pack_id is not None:
        pack = db.get(models.AccessoryPack, pack_id)
        if pack is None:
            raise _bad("not_found", status.HTTP_404_NOT_FOUND)
        return _pack_placed(pack)
    unit_id = tools.parse_tool_barcode(text)
    if unit_id is not None:
        unit = db.get(models.ReturnableUnit, unit_id)
        if unit is None:
            raise _bad("not_found", status.HTTP_404_NOT_FOUND)
        return _tool_placed(unit)
    raise _bad("not_label")


def find_rack(db: Session, warehouse_id: int, barcode: str) -> models.WarehouseRack:
    """A scanned rack label (the rack code, or `<id>*R`) → the rack of this
    warehouse. 404 `rack_not_found`; 400 `rack_twice` when two racks of this
    warehouse share the code (fix it in Manage Racks)."""
    ensure_module(db, warehouse_id, MODULE)
    return rack_by_label(db, warehouse_id, barcode)


def rack_by_label(db: Session, warehouse_id: int, barcode: str) -> models.WarehouseRack:
    """find_rack without the module check, for other pages that scan rack
    labels (stock counts, item 36). Same refusals."""
    text = (barcode or "").strip()
    match = _RACK_ID_RE.match(text.upper())
    if match:
        rack = db.get(models.WarehouseRack, int(match.group(1)))
        racks = [rack] if rack is not None and rack.warehouse_id == warehouse_id else []
    else:
        racks = list(db.scalars(
            select(models.WarehouseRack).where(
                models.WarehouseRack.warehouse_id == warehouse_id,
                func.upper(models.WarehouseRack.rack_code) == text.upper(),
            )
        ))
    if not racks:
        raise _bad("rack_not_found", status.HTTP_404_NOT_FOUND)
    if len(racks) > 1:
        raise _bad("rack_twice")
    return racks[0]


def _check(db: Session, warehouse: models.Warehouse, rack_id: Optional[int], placed: Placed) -> Optional[models.WarehouseRack]:
    """All the refusals; returns the target rack (None = off its rack)."""
    if not module_enabled(_type_name(warehouse), _KIND_MODULE[placed.kind]):
        raise _bad("wrong_kind")
    rack = None
    if rack_id is not None:
        rack = db.get(models.WarehouseRack, rack_id)
        if rack is None:
            raise _bad("rack_not_found", status.HTTP_404_NOT_FOUND)
        if rack.warehouse_id != warehouse.id:
            raise _bad("rack_other_warehouse")
    if placed.warehouse_id is not None and placed.warehouse_id != warehouse.id:
        raise _bad("other_warehouse")
    obj = placed.obj
    if placed.kind in ("dyed_roll", "undyed_roll") and obj.status == "out":
        raise _bad("issued")
    if placed.kind == "pack" and obj.status == "empty":
        raise _bad("empty")
    if placed.kind == "tool" and tools.unit_totals(db, [obj.id])[obj.id].in_stock <= 0:
        raise _bad("tool_out")
    current = placed.rack.id if placed.rack is not None else None
    if current == rack_id:
        raise _bad("already_here")
    return rack


def assign(db: Session, warehouse_id: int, rack_id: Optional[int], barcode: str, actor_id: int) -> Tuple[Placed, Optional[models.WarehouseRack]]:
    """Put the scanned thing on `rack_id` (None = take it off its rack).
    Returns it as it is now and the rack it was on before. Commits."""
    warehouse = ensure_module(db, warehouse_id, MODULE)
    placed = find(db, barcode)
    rack = _check(db, warehouse, rack_id, placed)
    previous = placed.rack
    obj = placed.obj
    if placed.kind == "pack":
        accessory_packs.move_pack(db, obj, rack_id, actor_id)  # writes the move row, commits
    else:
        obj.rack_id = rack_id
        if placed.kind != "tool":
            obj.warehouse_id = warehouse.id
        db.commit()
    db.refresh(obj)
    if placed.kind == "pack":
        now = _pack_placed(obj)
    elif placed.kind == "tool":
        now = _tool_placed(obj)
    else:
        now = _roll_placed(obj, placed.kind)
    now.rack = rack
    return now, previous


def unracked(db: Session, warehouse_id: int) -> Tuple[List[Placed], int]:
    """What is in this warehouse but on no rack yet: in-stock rolls (Fabric);
    active packs and tools with something in stock (Accessory). Newest first,
    at most UNRACKED_LIMIT rows; the count is of all of them."""
    warehouse = ensure_module(db, warehouse_id, MODULE)
    wtype = _type_name(warehouse)
    rows: List[Tuple[object, Placed]] = []
    total = 0
    if module_enabled(wtype, "fabric_rolls"):
        for model, kind in ((models.DyedFabricRoll, "dyed_roll"), (models.UndyedFabricRoll, "undyed_roll")):
            # Old rolls may have no warehouse (NULL, e.g. not filled in by the
            # migration's backfill): they show in every Fabric warehouse until
            # someone puts them on a rack, which records the warehouse.
            in_here = or_(model.warehouse_id == warehouse_id, model.warehouse_id.is_(None))
            cond = (in_here, model.rack_id.is_(None), model.status == "in")
            total += db.scalar(select(func.count()).select_from(model).where(*cond))
            for roll in db.scalars(select(model).where(*cond).order_by(model.id.desc()).limit(UNRACKED_LIMIT)):
                rows.append((roll.received_date, _roll_placed(roll, kind)))
    if module_enabled(wtype, "accessory_inventory"):
        P = models.AccessoryPack
        cond = (P.warehouse_id == warehouse_id, P.rack_id.is_(None), P.status == "active")
        total += db.scalar(select(func.count()).select_from(P).where(*cond))
        for pack in db.scalars(select(P).where(*cond).order_by(P.id.desc()).limit(UNRACKED_LIMIT)):
            rows.append((pack.created_at, _pack_placed(pack)))
    if module_enabled(wtype, "returnable_tools"):
        U = models.ReturnableUnit
        units = list(db.scalars(select(U).where(U.warehouse_id == warehouse_id, U.rack_id.is_(None)).order_by(U.id.desc())))
        totals = tools.unit_totals(db, [u.id for u in units])
        in_stock = [u for u in units if totals[u.id].in_stock > 0]
        total += len(in_stock)
        for unit in in_stock[:UNRACKED_LIMIT]:
            rows.append((unit.created_at, _tool_placed(unit, totals[unit.id].in_stock)))

    rows.sort(key=lambda row: row[0].timestamp() if row[0] is not None else 0, reverse=True)
    return [p for _, p in rows[:UNRACKED_LIMIT]], total
