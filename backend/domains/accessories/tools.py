"""Returnable tools (items 33–34): folders, presser feet, machine equipment.

Tools are never used up, so they don't go through packs and the ledger.
They are either **in** (in the warehouse) or **out** (on a sewing line), and
the number we own only goes up when tools are added and down when an admin
retires one (lost / broken).

Which items are tools: an item whose category is `tracked` (Units &
Categories). If the category is also `individual`, every **piece** gets its
own label (`wms.returnable_units` row, quantity always 1, optional serial
number). If not, a **tracked pack** holds several identical tools under one
label, with a quantity.

Who holds a tool: a **sewing line** = a `core.production_phases` row of type
`sewing` (item 34, user 2026-12-11: lines, not workers; a per-worker version
may come later, `worker_id` is kept for it).

Every change is a row in `wms.returnable_movements` (never edited):
  added    — new tools (item 33)
  out      — taken by a line          in — brought back from a line
  retired  — gone for good (admin). With a line = **lost on that line** (it
             ends the line's custody in the same row); without = from stock
The numbers are worked out from those rows:
  owned = added − retired
  out   = out − in − lost              (per line too)
  in    = owned − out

This file is the only writer of tools and their movements. Undo (the page's
button, during the session) deletes an `added` / `out` / `in` row while it is
the tool's latest; anything later is fixed by an admin retire.

Labels: the barcode is the tool's id + `*TL` (tool 57 = `57*TL`), like packs
(`*ACC`) and rolls (`*F` / `*K`), so a scan says what it is.

Nothing here commits; the endpoint commits once.
"""
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from backend import models
from backend.core.authz import user_has_admin_role
from backend.core.warehouse_modules import ensure_module
from backend.crud.accessory_analytics import supplier_names
from backend.crud.accessory_items import get_item_or_404
from backend.crud.accessory_packs import _check_supplier, _rack_in_warehouse
from backend.domains.accessories import uom
from backend.schemas import ReturnableAddIn

MODULE = "returnable_tools"
BARCODE_SUFFIX = "*TL"
_BARCODE_RE = re.compile(rf"^([1-9][0-9]*){re.escape(BARCODE_SUFFIX)}$")
MAX_PIECES = 500
SEWING = "sewing"
OVERDUE_DAYS = 7

_Unit = models.ReturnableUnit
_Move = models.ReturnableMovement
_Phase = models.ProductionPhase
_UNDOABLE = ("added", "out", "in")


def _bad(detail: str, code: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(status_code=code, detail=detail)


def _show(q: Decimal) -> str:
    return format(q.normalize(), "f")


# ── Barcodes ────────────────────────────────────────────────────────────────

def tool_barcode(unit_id: int) -> str:
    if unit_id < 1:
        raise ValueError("tool ids start at 1")
    return f"{unit_id}{BARCODE_SUFFIX}"


def parse_tool_barcode(scanned: str) -> Optional[int]:
    """A scanned barcode → the tool id, or None if it isn't a tool label."""
    match = _BARCODE_RE.match(scanned.strip().upper())
    return int(match.group(1)) if match else None


# ── Quantities ──────────────────────────────────────────────────────────────

@dataclass
class Totals:
    added: Decimal = Decimal(0)
    retired: Decimal = Decimal(0)    # every `retired` row (lost ones too)
    out_total: Decimal = Decimal(0)  # every `out` row
    in_total: Decimal = Decimal(0)   # every `in` row
    lost: Decimal = Decimal(0)       # `retired` rows with a line

    @property
    def owned(self) -> Decimal:
        return self.added - self.retired

    @property
    def out(self) -> Decimal:
        return self.out_total - self.in_total - self.lost

    @property
    def in_stock(self) -> Decimal:
        return self.owned - self.out


def _sum(kind: str, *extra):
    cond = _Move.movement_type == kind
    for e in extra:
        cond = cond & e
    return func.coalesce(func.sum(case((cond, _Move.qty), else_=0)), 0)


_SUMS = (_sum("added"), _sum("retired"), _sum("out"), _sum("in"), _sum("retired", _Move.phase_id.isnot(None)))


def unit_totals(db: Session, unit_ids: Iterable[int]) -> Dict[int, Totals]:
    """{tool id: Totals}; a tool with no rows gets zeros."""
    ids = list(set(unit_ids))
    out = {i: Totals() for i in ids}
    if ids:
        for unit_id, *sums in db.execute(
            select(_Move.unit_id, *_SUMS).where(_Move.unit_id.in_(ids)).group_by(_Move.unit_id)
        ):
            out[unit_id] = Totals(*(Decimal(s) for s in sums))
    return out


@dataclass
class Holding:
    """What one line holds of one tool, and since when (the last time its
    holding went from 0 to more: topping up doesn't reset it)."""
    unit_id: int
    phase_id: int
    qty: Decimal
    since: datetime


def holdings(db: Session, unit_ids: Optional[Iterable[int]] = None,
             warehouse_id: Optional[int] = None) -> List[Holding]:
    """Every (tool, line) holding more than 0, oldest movement order."""
    query = select(_Move).where(_Move.phase_id.isnot(None)).order_by(_Move.id)
    if unit_ids is not None:
        query = query.where(_Move.unit_id.in_(list(unit_ids)))
    if warehouse_id is not None:
        query = query.join(_Unit, _Unit.id == _Move.unit_id).where(_Unit.warehouse_id == warehouse_id)
    balance: Dict[Tuple[int, int], Decimal] = defaultdict(Decimal)
    since: Dict[Tuple[int, int], datetime] = {}
    for m in db.scalars(query):
        key = (m.unit_id, m.phase_id)
        before = balance[key]
        balance[key] += Decimal(m.qty) if m.movement_type == "out" else -Decimal(m.qty)
        if before <= 0 < balance[key]:
            since[key] = m.created_at
    return [Holding(u, p, q, since[(u, p)]) for (u, p), q in balance.items() if q > 0]


def _held_by(db: Session, unit: models.ReturnableUnit, phase_id: int) -> Decimal:
    return next((h.qty for h in holdings(db, [unit.id]) if h.phase_id == phase_id), Decimal(0))


# ── Checks ──────────────────────────────────────────────────────────────────

def ensure_tool(item: models.AccessoryItem) -> None:
    """Only active, non-template items of a tracked category are tools."""
    if not item.is_tool:
        raise _bad(f"{item.code} is not a returnable tool")
    if item.is_template:
        raise _bad(f"{item.code} is a template: pick one of its variants")
    if not item.active:
        raise _bad(f"{item.code} is switched off")
    if item.parent_template is not None and not item.parent_template.active:
        raise _bad(f"The template {item.parent_template.code} is switched off")


def _whole(item: models.AccessoryItem, qty) -> Decimal:
    """A tool quantity: more than 0 and a whole number (tools are pieces)."""
    value = Decimal(str(qty)).quantize(uom.QTY_PLACES)
    if value <= 0:
        raise _bad("The quantity must be more than 0")
    if value != value.to_integral_value():
        raise _bad(f"{item.code} is counted in whole {item.base_uom.code}")
    return value


def _qty_for(unit: models.ReturnableUnit, qty) -> Decimal:
    """A piece always moves whole (qty 1, also when none is given)."""
    if unit.is_individual:
        if qty is not None and Decimal(str(qty)) != 1:
            raise _bad("A piece moves as one")
        return Decimal(1)
    if qty is None:
        raise _bad("How many?")
    return _whole(unit.item, qty)


def get_unit_or_404(db: Session, unit_id: int) -> models.ReturnableUnit:
    unit = db.get(_Unit, unit_id)
    if unit is None:
        raise _bad("Tool not found", status.HTTP_404_NOT_FOUND)
    return unit


def _locked_unit(db: Session, unit_id: int) -> models.ReturnableUnit:
    """The tool, row-locked until commit, so two scans of the same pack at
    the same moment can't both take the last ones."""
    unit = db.scalar(select(_Unit).where(_Unit.id == unit_id).with_for_update())
    if unit is None:
        raise _bad("Tool not found", status.HTTP_404_NOT_FOUND)
    ensure_module(db, unit.warehouse_id, MODULE)
    return unit


def find_by_barcode(db: Session, barcode: str) -> models.ReturnableUnit:
    unit_id = parse_tool_barcode(barcode)
    if unit_id is None:
        raise _bad("Not a tool label")
    return get_unit_or_404(db, unit_id)


def sewing_lines(db: Session) -> List[models.ProductionPhase]:
    """The lines tools can go to: production phases of type `sewing`."""
    return list(db.scalars(
        select(_Phase).where(_Phase.type == SEWING).order_by(_Phase.sequence_order.nulls_last(), _Phase.phase_name)
    ))


def _sewing_line(db: Session, phase_id: int) -> models.ProductionPhase:
    phase = db.get(_Phase, phase_id)
    if phase is None:
        raise _bad("Line not found", status.HTTP_404_NOT_FOUND)
    if phase.type != SEWING:
        raise _bad(f"{phase.phase_name} is not a sewing line")
    return phase


# ── Add (item 33) ───────────────────────────────────────────────────────────

def _check_serials(db: Session, item: models.AccessoryItem, serials: List[Optional[str]]) -> List[Optional[str]]:
    """Blank = none. The same serial number can't be used twice on one item."""
    cleaned = [(s or "").strip() or None for s in serials]
    given = [s.upper() for s in cleaned if s is not None]
    if len(given) != len(set(given)):
        raise _bad("The same serial number is entered twice")
    if given:
        taken = db.scalar(
            select(_Unit.serial_no).where(
                _Unit.accessory_item_id == item.id, func.upper(_Unit.serial_no).in_(given)
            ).limit(1)
        )
        if taken is not None:
            raise _bad(f"{item.code} already has a piece with serial number {taken}")
    return cleaned


def add_tools(
    db: Session, actor_id: int, payload: ReturnableAddIn
) -> List[Tuple[models.ReturnableUnit, models.ReturnableMovement]]:
    """New tools: `count` pieces (individual items, one label each) or one new
    tracked pack holding `qty`. Each gets its `added` row."""
    ensure_module(db, payload.warehouse_id, MODULE)
    item = get_item_or_404(db, payload.accessory_item_id)
    ensure_tool(item)
    if payload.rack_id is not None:
        _rack_in_warehouse(db, payload.rack_id, payload.warehouse_id)
    _check_supplier(db, payload.supplier_type, payload.client_supplier_id)

    individual = item.is_individual_tool
    if individual:
        if payload.qty is not None:
            raise _bad("Pieces are added by count: one label per piece")
        if payload.count is None:
            raise _bad("How many pieces?")
        if len(payload.serial_nos) > payload.count:
            raise _bad("More serial numbers than pieces")
        serials = _check_serials(db, item, payload.serial_nos)
        serials += [None] * (payload.count - len(serials))
        rows = [(s, Decimal(1)) for s in serials]
    else:
        if payload.count is not None or payload.serial_nos:
            raise _bad(f"{item.code} is kept in packs: give the quantity of the new pack")
        if payload.qty is None:
            raise _bad("How many are in the pack?")
        rows = [(None, _whole(item, payload.qty))]

    out = []
    for serial, qty in rows:
        unit = _Unit(
            accessory_item_id=item.id,
            is_individual=individual,
            warehouse_id=payload.warehouse_id,
            rack_id=payload.rack_id,
            supplier_type=payload.supplier_type,
            client_supplier_id=payload.client_supplier_id,
            serial_no=serial,
            remarks=payload.remarks,
            created_by=actor_id,
        )
        db.add(unit)
        db.flush()
        move = _Move(unit_id=unit.id, movement_type="added", qty=qty, created_by=actor_id)
        db.add(move)
        out.append((unit, move))
    db.flush()
    return out


def top_up(db: Session, actor_id: int, unit_id: int, qty) -> models.ReturnableMovement:
    """More identical tools into an existing tracked pack (no new label)."""
    unit = _locked_unit(db, unit_id)
    if unit.is_individual:
        raise _bad("A piece can't be topped up: add new pieces instead")
    ensure_tool(unit.item)
    move = _Move(unit_id=unit.id, movement_type="added", qty=_whole(unit.item, qty), created_by=actor_id)
    db.add(move)
    db.flush()
    return move


# ── Check out / check in / retire (item 34) ─────────────────────────────────

def _phase_names(db: Session, ids: Iterable[int]) -> Dict[int, str]:
    ids = list(set(ids))
    if not ids:
        return {}
    return dict(db.execute(select(_Phase.phase_id, _Phase.phase_name).where(_Phase.phase_id.in_(ids))).all())


def check_out(db: Session, actor_id: int, unit_id: int, phase_id: int, qty=None,
              note: Optional[str] = None) -> models.ReturnableMovement:
    """A sewing line takes a piece (whole) or some of a pack (≤ what's in)."""
    unit = _locked_unit(db, unit_id)
    phase = _sewing_line(db, phase_id)
    amount = _qty_for(unit, qty)
    t = unit_totals(db, [unit.id])[unit.id]
    if unit.is_individual and t.owned <= 0:
        raise _bad(f"{tool_barcode(unit.id)} was retired")
    if unit.is_individual and t.out > 0:
        holder = next((h for h in holdings(db, [unit.id])), None)
        name = _phase_names(db, [holder.phase_id]).get(holder.phase_id) if holder else "?"
        raise _bad(f"{tool_barcode(unit.id)} is already out on {name}")
    if amount > t.in_stock:
        raise _bad(f"Only {_show(t.in_stock)} {unit.item.base_uom.code} of {tool_barcode(unit.id)} are in")
    move = _Move(unit_id=unit.id, movement_type="out", qty=amount, phase_id=phase.phase_id,
                 note=(note or "").strip() or None, created_by=actor_id)
    db.add(move)
    db.flush()
    return move


def check_in(db: Session, actor_id: int, unit_id: int, phase_id: Optional[int] = None, qty=None,
             rack_id: Optional[int] = None, note: Optional[str] = None) -> models.ReturnableMovement:
    """Tools back from a line. A piece: its line is known (none needed). A
    pack: the line, and ≤ what that line holds. `rack_id` = put it there."""
    unit = _locked_unit(db, unit_id)
    held = {h.phase_id: h.qty for h in holdings(db, [unit.id])}
    if not held:
        raise _bad(f"{tool_barcode(unit.id)} is in the warehouse")
    if phase_id is None:
        if not unit.is_individual and len(held) > 1:
            raise _bad("Which line is returning it?")
        phase_id = next(iter(held))
    amount = _qty_for(unit, qty if not unit.is_individual else None)
    holding = held.get(phase_id, Decimal(0))
    if holding <= 0:
        name = _phase_names(db, [phase_id]).get(phase_id, "This line")
        raise _bad(f"{name} doesn't hold {tool_barcode(unit.id)}")
    if amount > holding:
        raise _bad(f"That line holds only {_show(holding)} of {tool_barcode(unit.id)}")
    if rack_id is not None:
        _rack_in_warehouse(db, rack_id, unit.warehouse_id)
        unit.rack_id = rack_id
    move = _Move(unit_id=unit.id, movement_type="in", qty=amount, phase_id=phase_id,
                 note=(note or "").strip() or None, created_by=actor_id)
    db.add(move)
    db.flush()
    return move


def retire(db: Session, user: models.User, unit_id: int, reason: str, qty=None,
           lost_on_phase_id: Optional[int] = None) -> models.ReturnableMovement:
    """Admin only. Take tools off the books with a reason: from stock (≤ in),
    or **lost on a line** (≤ what that line holds; ends its custody). Kept
    for good as a `retired` row: the Lost & retired list reads them."""
    if not user_has_admin_role(db, user):
        raise _bad("Only an admin can retire tools", status.HTTP_403_FORBIDDEN)
    reason = (reason or "").strip()
    if not reason:
        raise _bad("A reason is required")
    unit = _locked_unit(db, unit_id)
    amount = _qty_for(unit, qty)
    t = unit_totals(db, [unit.id])[unit.id]
    if lost_on_phase_id is not None:
        holding = _held_by(db, unit, lost_on_phase_id)
        if amount > holding:
            raise _bad(f"That line holds only {_show(holding)} of {tool_barcode(unit.id)}")
    elif amount > t.in_stock:
        raise _bad(f"Only {_show(t.in_stock)} of {tool_barcode(unit.id)} are in: "
                   "check it in first, or retire it as lost on its line")
    move = _Move(unit_id=unit.id, movement_type="retired", qty=amount, phase_id=lost_on_phase_id,
                 reason=reason, created_by=user.id)
    db.add(move)
    db.flush()
    return move


def undo_movement(db: Session, user: models.User, movement_id: int) -> Optional[int]:
    """The page's Undo, during the session: cancel an Add, a check-out or a
    check-in. Allowed for the person who recorded it (or an admin) while it is
    still the tool's latest row. The row is deleted; an undone Add of a new
    tool deletes the tool too. Returns the id of a deleted tool, or None."""
    move = db.get(_Move, movement_id)
    if move is None:
        raise _bad("Not found", status.HTTP_404_NOT_FOUND)
    if move.movement_type not in _UNDOABLE:
        raise _bad("This can't be undone")
    if move.created_by != user.id and not user_has_admin_role(db, user):
        raise _bad("Only the person who recorded it can undo it", status.HTTP_403_FORBIDDEN)
    unit = _locked_unit(db, move.unit_id)
    later = db.scalar(select(_Move.id).where(_Move.unit_id == unit.id, _Move.id > move.id).limit(1))
    if later is not None:
        raise _bad("This tool was used since, so it can't be undone")
    is_first = db.scalar(select(_Move.id).where(_Move.unit_id == unit.id, _Move.id < move.id).limit(1)) is None
    db.delete(move)
    db.flush()
    if move.movement_type == "added" and is_first:
        db.delete(unit)
        db.flush()
        return unit.id
    return None


# ── Reads ───────────────────────────────────────────────────────────────────

def _item_search(q: Optional[str]):
    if not q or not q.strip():
        return []
    like = f"%{q.strip()}%"
    return [or_(models.AccessoryItem.code.ilike(like), models.AccessoryItem.description.ilike(like))]


def summary(db: Session, warehouse_id: int, q: Optional[str] = None) -> List[dict]:
    """One row per tool item that has tools in this warehouse: how many
    labels, owned / in / out / retired."""
    ensure_module(db, warehouse_id, MODULE)
    Item = models.AccessoryItem
    rows = db.execute(
        select(_Unit.accessory_item_id, func.count(func.distinct(_Unit.id)), *_SUMS)
        .join(_Move, _Move.unit_id == _Unit.id)
        .join(Item, Item.id == _Unit.accessory_item_id)
        .where(_Unit.warehouse_id == warehouse_id, *_item_search(q))
        .group_by(_Unit.accessory_item_id)
    ).all()
    items = {i.id: i for i in db.scalars(select(Item).where(Item.id.in_([r[0] for r in rows])))}
    out = []
    for item_id, labels, *sums in rows:
        t = Totals(*(Decimal(s) for s in sums))
        item = items[item_id]
        out.append({
            "accessory_item_id": item.id, "item_code": item.code, "item_description": item.description,
            "item_color": item.color, "item_size": item.size, "uom_code": item.base_uom.code,
            "is_individual": item.is_individual_tool, "labels": labels,
            "owned": t.owned, "in_stock": t.in_stock, "out": t.out, "retired": t.retired,
        })
    return sorted(out, key=lambda r: r["item_code"])


def _held_rows(db: Session, held: List[Holding]) -> Dict[int, List[dict]]:
    names = _phase_names(db, [h.phase_id for h in held])
    by_unit: Dict[int, List[dict]] = defaultdict(list)
    for h in sorted(held, key=lambda h: h.since):
        by_unit[h.unit_id].append({"phase_id": h.phase_id, "phase_name": names.get(h.phase_id, "?"),
                                   "qty": h.qty, "since": h.since})
    return by_unit


def unit_rows(db: Session, units: List[models.ReturnableUnit]) -> List[dict]:
    """Tools as the API shows them: the row + barcode, item, rack, supplier
    name, its numbers and which lines hold it."""
    ids = [u.id for u in units]
    totals = unit_totals(db, ids)
    held = _held_rows(db, holdings(db, ids)) if ids else {}
    names = supplier_names(db, [(u.supplier_type, u.client_supplier_id) for u in units])
    rows = []
    for u in units:
        t = totals[u.id]
        rows.append({
            "id": u.id, "barcode": tool_barcode(u.id), "accessory_item_id": u.accessory_item_id,
            "item_code": u.item.code, "item_description": u.item.description,
            "item_color": u.item.color, "item_size": u.item.size, "uom_code": u.item.base_uom.code,
            "is_individual": u.is_individual, "warehouse_id": u.warehouse_id,
            "rack_id": u.rack_id, "rack_code": u.rack.rack_code if u.rack is not None else None,
            "supplier_type": u.supplier_type, "client_supplier_id": u.client_supplier_id,
            "supplier_name": names.get((u.supplier_type, u.client_supplier_id)),
            "serial_no": u.serial_no, "remarks": u.remarks,
            "created_by": u.created_by, "created_at": u.created_at,
            "owned": t.owned, "in_stock": t.in_stock, "out": t.out, "retired": t.retired,
            "held_by": held.get(u.id, []),
        })
    return rows


def list_units(db: Session, warehouse_id: int, item_id: Optional[int] = None) -> List[dict]:
    ensure_module(db, warehouse_id, MODULE)
    query = select(_Unit).where(_Unit.warehouse_id == warehouse_id)
    if item_id is not None:
        query = query.where(_Unit.accessory_item_id == item_id)
    return unit_rows(db, list(db.scalars(query.order_by(_Unit.id))))


def _users(db: Session, ids: Iterable[int]) -> Dict[int, str]:
    ids = list(set(ids))
    if not ids:
        return {}
    return dict(db.execute(select(models.User.id, models.User.username).where(models.User.id.in_(ids))).all())


def _movement_rows(db: Session, moves: List[models.ReturnableMovement]) -> List[dict]:
    phases = _phase_names(db, [m.phase_id for m in moves if m.phase_id is not None])
    users = _users(db, [m.created_by for m in moves])
    return [{
        "id": m.id, "unit_id": m.unit_id, "barcode": tool_barcode(m.unit_id), "movement_type": m.movement_type,
        "qty": m.qty, "phase_id": m.phase_id, "phase_name": phases.get(m.phase_id) if m.phase_id else None,
        "lost": m.movement_type == "retired" and m.phase_id is not None,
        "note": m.note, "reason": m.reason, "created_by": m.created_by,
        "created_by_name": users.get(m.created_by), "created_at": m.created_at,
    } for m in moves]


def history(db: Session, unit_id: int) -> List[dict]:
    """Everything that happened to one tool, oldest first."""
    unit = get_unit_or_404(db, unit_id)
    ensure_module(db, unit.warehouse_id, MODULE)
    return _movement_rows(db, list(db.scalars(select(_Move).where(_Move.unit_id == unit.id).order_by(_Move.id))))


def by_line(db: Session, warehouse_id: int) -> List[dict]:
    """What each sewing line holds now, oldest first: [{line, tools}]."""
    ensure_module(db, warehouse_id, MODULE)
    held = holdings(db, warehouse_id=warehouse_id)
    units = {u.id: u for u in db.scalars(select(_Unit).where(_Unit.id.in_([h.unit_id for h in held])))}
    names = _phase_names(db, [h.phase_id for h in held])
    lines: Dict[int, List[dict]] = defaultdict(list)
    for h in sorted(held, key=lambda h: h.since):
        u = units[h.unit_id]
        lines[h.phase_id].append({
            "unit_id": u.id, "barcode": tool_barcode(u.id), "item_code": u.item.code,
            "item_description": u.item.description, "uom_code": u.item.base_uom.code,
            "is_individual": u.is_individual, "serial_no": u.serial_no, "qty": h.qty, "since": h.since,
        })
    return [{"phase_id": p, "phase_name": names.get(p, "?"), "tools": tools}
            for p, tools in sorted(lines.items(), key=lambda kv: names.get(kv[0], ""))]


def overdue(db: Session, warehouse_id: int, days: int = OVERDUE_DAYS) -> List[dict]:
    """Tools out on a line for more than `days` days, longest first."""
    limit = datetime.now(timezone.utc) - timedelta(days=days)
    rows = []
    for line in by_line(db, warehouse_id):
        for tool in line["tools"]:
            since = tool["since"] if tool["since"].tzinfo else tool["since"].replace(tzinfo=timezone.utc)
            if since < limit:
                rows.append({**tool, "phase_id": line["phase_id"], "phase_name": line["phase_name"],
                             "days_out": (datetime.now(timezone.utc) - since).days})
    return sorted(rows, key=lambda r: r["since"])


def retired_list(db: Session, warehouse_id: int) -> List[dict]:
    """The Lost & retired record: every retired row of this warehouse,
    newest first, with the tool, the line it was lost on (if any) and why."""
    ensure_module(db, warehouse_id, MODULE)
    moves = list(db.scalars(
        select(_Move).join(_Unit, _Unit.id == _Move.unit_id)
        .where(_Unit.warehouse_id == warehouse_id, _Move.movement_type == "retired")
        .order_by(_Move.id.desc())
    ))
    rows = _movement_rows(db, moves)
    units = {u.id: u for u in db.scalars(select(_Unit).where(_Unit.id.in_([m.unit_id for m in moves])))}
    for r in rows:
        u = units[r["unit_id"]]
        r.update({"item_code": u.item.code, "item_description": u.item.description,
                  "uom_code": u.item.base_uom.code, "serial_no": u.serial_no})
    return rows
