"""Stock counts (item 36): spot checks, rack counts and full cycle counts.

A manager starts one or more counts at once. Two modes:
- **sample**: a share of the packs with stock (10% by default, 100% = full
  count) that match the filters (racks, categories, clients / generic, items
  or templates, sizes, colors, variable values). Picked at random **per item**
  (that share of each item's packs, at least one pack of every item, so a
  small item like a label with one pack is never skipped) right away and
  saved as the count's lines.
- **rack**: every pack the system has on the chosen racks (100%). The counter
  scans a rack label, then every pack found there; a pack that wasn't listed
  is added while counting (`unplanned`). A pack found on another rack than
  the system's is "on the wrong rack".
"Split into" makes one count per rack / category / client in one go. Several
counts can be open in a warehouse, but a pack is in at most one open count
(packs already in one are skipped and reported) and a rack in at most one
open rack count.

Counters enter what they counted plus the checker's employee ID (the count's
default checker fills the box; they can change it), **blind**: they never see
the system quantity. The system quantity and rack are read at the moment a
pack is counted, so stock isn't frozen meanwhile. A pack can be counted again
while the count is open (the last count wins).

Results: a pack is **off** when counted <> system (for count-by-weight items,
only beyond the item's weight tolerance, since a weight is an estimate).
A pack found on the wrong rack is **not** off: it's flagged "wrong location"
on its own (and counted separately). Off % = packs off / packs counted; above
the threshold (2% by default) = full recount needed. Closing needs every pack
counted (a pack that can't be found is counted as 0). An open count can be
cancelled instead (reason required): what was counted is kept, read-only,
and its packs are free again.

Re-racking while counting (like Assign to Rack, needs `assign_racks`): a
rack count can put each saved pack on the scanned rack, a sample count on a
rack the counter picks. The move is recorded like any pack move and linked
on the line; the pack stays flagged "wrong location" (not off) and Fix then
only handles the quantity. A pack counted as 0 isn't moved.

A count never changes stock quantities. After closing, an admin (`adjust_accessories`)
fixes a pack: one `adjustment` row of exactly counted - system (reason "Stock
count #N"), and a wrong-rack pack is moved to the rack it was found on.

Warehouse-neutral tables; Accessory packs only for now (Fabric rolls are
item 41). Refusals are short codes the page translates: bad_split, no_packs,
no_racks, rack_in_count, closed, not_open, not_label, not_found,
not_in_count, in_other_count, scan_rack, rack_not_in_count, whole_qty,
no_checker, no_reason, not_all_counted, not_closed, no_difference,
already_fixed, held, moved_since (and rack_not_found / rack_twice from the
rack lookup).
"""
import math
import random
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Set, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, or_, select, text
from sqlalchemy.orm import Session

from backend import models
from backend.core.warehouse_modules import ensure_module
from backend.crud.rack_assignments import rack_by_label
from backend.domains.accessories import weighing
from backend.domains.accessories.issuing import pending_by_pack
from backend.domains.accessories.pack_barcode import parse_pack_barcode
from backend.domains.posting import accessory as posting
from backend.domains.posting.accessory import LedgerLine

MODULE = "stock_count"
OPEN, CLOSED, CANCELLED = models.STOCK_COUNT_STATUSES
SAMPLE, RACK = models.STOCK_COUNT_MODES
SPLITS = ("none", "rack", "category", "client")

_ST = models.accessory_stock.c
_ITEM = models.AccessoryItem
_LINE = models.StockCountLine
_COUNT = models.StockCount


def _bad(code: str, http: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(status_code=http, detail=code)


def _lock(db: Session, warehouse_id: int) -> None:
    """One writer at a time per warehouse while packs are handed to counts,
    so two counts started together can't both take the same pack."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('wms.stock_counts'), :w)"), {"w": warehouse_id})


def get_count_or_404(db: Session, count_id: int) -> models.StockCount:
    count = db.get(_COUNT, count_id)
    if count is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stock count not found")
    ensure_module(db, count.warehouse_id, MODULE)
    return count


def get_line_or_404(db: Session, line_id: int) -> models.StockCountLine:
    line = db.get(_LINE, line_id)
    if line is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stock count line not found")
    ensure_module(db, line.count.warehouse_id, MODULE)
    return line


def count_rack_ids(count: models.StockCount) -> List[int]:
    return list((count.filters or {}).get("rack_ids") or [])


# ── Starting counts ─────────────────────────────────────────────────────────

def _clean_filters(data, mode: str) -> dict:
    """The chosen filters as stored on the count (sorted, no duplicates, no
    empties). A rack count uses racks only."""
    f = data.filters
    out = {"rack_ids": sorted(set(f.rack_ids))}
    if mode == RACK:
        return out
    out.update({
        "category_ids": sorted(set(f.category_ids)),
        "client_ids": sorted(set(f.client_ids)),
        "generic": bool(f.generic),
        "item_ids": sorted(set(f.item_ids)),
        "sizes": sorted({s.strip() for s in f.sizes if s.strip()}),
        "colors": sorted({c.strip() for c in f.colors if c.strip()}),
        "variables": sorted(
            ({"template_id": v.template_id, "field_key": v.field_key, "value": v.value.strip()}
             for v in f.variables if v.value.strip()),
            key=lambda v: (v["template_id"], v["field_key"], v["value"]),
        ),
    })
    return out


def _filtered(q, filters: dict):
    """Narrow a query over accessory_stock joined to the item by `filters`.
    Different filters must all match; choices inside one are alternatives."""
    if filters.get("rack_ids"):
        q = q.where(_ST.rack_id.in_(filters["rack_ids"]))
    if filters.get("category_ids"):
        q = q.where(_ST.category_id.in_(filters["category_ids"]))
    if filters.get("client_ids") or filters.get("generic"):
        conds = []
        if filters.get("client_ids"):
            conds.append(_ST.client_id.in_(filters["client_ids"]))
        if filters.get("generic"):
            conds.append(_ST.client_id.is_(None))
        q = q.where(or_(*conds))
    if filters.get("item_ids"):
        q = q.where(or_(_ITEM.id.in_(filters["item_ids"]), _ITEM.parent_template_id.in_(filters["item_ids"])))
    if filters.get("sizes"):
        q = q.where(_ITEM.size.in_(filters["sizes"]))
    if filters.get("colors"):
        q = q.where(_ITEM.color.in_(filters["colors"]))
    if filters.get("variables"):
        q = q.where(or_(*(
            and_(_ITEM.parent_template_id == v["template_id"],
                 _ITEM.variable_values[v["field_key"]].astext == v["value"])
            for v in filters["variables"]
        )))
    return q


def _candidates(db: Session, warehouse_id: int, filters: dict):
    """(pack, item, rack, category, client) of every pack with stock here
    that matches."""
    q = (select(_ST.pack_id, _ST.accessory_item_id, _ST.rack_id, _ST.category_id, _ST.client_id)
         .join(_ITEM, _ITEM.id == _ST.accessory_item_id)
         .where(_ST.warehouse_id == warehouse_id, _ST.on_hand > 0))
    return db.execute(_filtered(q, filters).order_by(_ST.pack_id)).all()


def packs_in_open_counts(db: Session, warehouse_id: int) -> Set[int]:
    return set(db.scalars(
        select(_LINE.pack_id).join(_COUNT, _COUNT.id == _LINE.count_id)
        .where(_COUNT.warehouse_id == warehouse_id, _COUNT.status == OPEN, _LINE.pack_id.is_not(None))
    ))


def _racks_in_open_rack_counts(db: Session, warehouse_id: int) -> Set[int]:
    out: Set[int] = set()
    for f in db.scalars(select(_COUNT.filters).where(
            _COUNT.warehouse_id == warehouse_id, _COUNT.status == OPEN, _COUNT.mode == RACK)):
        out.update((f or {}).get("rack_ids") or [])
    return out


def _names(db: Session, key_col, label_col, ids: Iterable) -> Dict:
    ids = list(ids)
    if not ids:
        return {}
    return dict(db.execute(select(key_col, label_col).where(key_col.in_(ids))).all())


def _scope_text(db: Session, filters: dict) -> Optional[str]:
    """What a count covers, as text (codes; shown as is)."""
    parts = []
    racks = _names(db, models.WarehouseRack.id, models.WarehouseRack.rack_code, filters.get("rack_ids") or [])
    if racks:
        parts.append("Racks: " + ", ".join(sorted(racks.values())))
    cats = _names(db, models.AccessoryCategory.id, models.AccessoryCategory.code, filters.get("category_ids") or [])
    if cats:
        parts.append("Categories: " + ", ".join(sorted(cats.values())))
    clients = sorted(_names(db, models.Client.client_id, models.Client.client_code,
                            filters.get("client_ids") or []).values())
    if filters.get("generic"):
        clients.append("Generic")
    if clients:
        parts.append("Clients: " + ", ".join(clients))
    items = _names(db, _ITEM.id, _ITEM.code, filters.get("item_ids") or [])
    if items:
        parts.append("Items: " + ", ".join(sorted(items.values())))
    if filters.get("sizes"):
        parts.append("Sizes: " + ", ".join(filters["sizes"]))
    if filters.get("colors"):
        parts.append("Colors: " + ", ".join(filters["colors"]))
    if filters.get("variables"):
        parts.append("Values: " + ", ".join(f'{v["field_key"]}={v["value"]}' for v in filters["variables"]))
    return ("; ".join(parts))[:300] or None


def _groups(rows, split: str, filters: dict, mode: str) -> List[Tuple[dict, list]]:
    """[(filters of that count, its candidate rows)]: one group, or one per
    rack / category / client. A rack count split per rack gets every chosen
    rack, even an empty one (packs found there are added while counting)."""
    if split == "none":
        return [(filters, list(rows))]
    col = {"rack": "rack_id", "category": "category_id", "client": "client_id"}[split]
    by_key: Dict = {}
    if mode == RACK and split == "rack":
        by_key = {rid: [] for rid in filters["rack_ids"]}
    for r in rows:
        by_key.setdefault(getattr(r, col), []).append(r)
    out = []
    for key in sorted(by_key, key=lambda k: (k is None, k or 0)):
        f = dict(filters)
        if split == "rack":
            f["rack_ids"] = [key] if key is not None else []
        elif split == "category":
            f["category_ids"] = [key]
        elif key is None:
            f["client_ids"], f["generic"] = [], True
        else:
            f["client_ids"], f["generic"] = [key], False
        out.append((f, by_key[key]))
    return out


def _sample_per_item(rng: random.SystemRandom, rows: list, pct: Decimal) -> list:
    """`pct` % of each item's packs (rounded up), at least one per item."""
    by_item: Dict[int, list] = {}
    for r in rows:
        by_item.setdefault(r.accessory_item_id, []).append(r)
    picked = []
    for packs in by_item.values():
        take = min(len(packs), max(1, math.ceil(len(packs) * pct / 100)))
        picked += rng.sample(packs, take)
    return picked


def start(db: Session, user: models.User, data) -> Tuple[List[models.StockCount], int]:
    """Pick the packs and save the count(s). Returns (counts, packs skipped
    because they're already in an open count). Flushes only."""
    ensure_module(db, data.warehouse_id, MODULE)
    mode = data.mode
    if data.split_by not in SPLITS or (mode == RACK and data.split_by not in ("none", "rack")):
        raise _bad("bad_split")
    filters = _clean_filters(data, mode)
    _lock(db, data.warehouse_id)
    if mode == RACK:
        if not filters["rack_ids"]:
            raise _bad("no_racks")
        if set(filters["rack_ids"]) & _racks_in_open_rack_counts(db, data.warehouse_id):
            raise _bad("rack_in_count")
    busy = packs_in_open_counts(db, data.warehouse_id)
    rows = _candidates(db, data.warehouse_id, filters)
    free = [r for r in rows if r.pack_id not in busy]
    skipped = len(rows) - len(free)
    pct = Decimal(100) if mode == RACK else Decimal(str(data.sample_pct))
    groups = [(f, g) for f, g in _groups(free, data.split_by, filters, mode) if g or mode == RACK]
    if not groups:
        raise _bad("no_packs")

    checker = (data.default_checker or "").strip() or None
    note = (data.note or "").strip() or None
    rng = random.SystemRandom()
    counts = []
    for f, group in groups:
        picked = sorted(_sample_per_item(rng, group, pct), key=lambda r: r.pack_id)
        count = _COUNT(
            warehouse_id=data.warehouse_id, mode=mode, sample_pct=pct,
            threshold_pct=Decimal(str(data.threshold_pct)), filters=f, scope=_scope_text(db, f),
            default_checker=checker, note=note, created_by=user.id,
        )
        db.add(count)
        db.flush()
        db.add_all(_LINE(count_id=count.id, pack_id=r.pack_id, accessory_item_id=r.accessory_item_id,
                         rack_id=r.rack_id) for r in picked)
        counts.append(count)
    db.flush()
    for c in counts:
        db.refresh(c)
    return counts, skipped


def list_counts(db: Session, warehouse_id: int) -> List[models.StockCount]:
    ensure_module(db, warehouse_id, MODULE)
    return list(db.scalars(select(_COUNT).where(_COUNT.warehouse_id == warehouse_id).order_by(_COUNT.id.desc())))


def options(db: Session, warehouse_id: int) -> dict:
    """What the New count filters can offer, as facts per stocked item so the
    page can narrow each filter by the others: every item with stock here
    (category, client, size, color, template + variable values, the racks
    its packs are on), the templates of the variants among them (with their
    variable lines) and the clients."""
    ensure_module(db, warehouse_id, MODULE)
    racks_by_item: Dict[int, Set[int]] = {}
    for item_id, rack_id in db.execute(
            select(_ST.accessory_item_id, _ST.rack_id).where(_ST.warehouse_id == warehouse_id, _ST.on_hand > 0)
            .distinct()):
        racks_by_item.setdefault(item_id, set())
        if rack_id is not None:
            racks_by_item[item_id].add(rack_id)
    items = list(db.scalars(select(_ITEM).where(_ITEM.id.in_(racks_by_item)).order_by(_ITEM.code))) \
        if racks_by_item else []
    template_ids = {i.parent_template_id for i in items if i.parent_template_id is not None}
    templates = list(db.scalars(select(_ITEM).where(_ITEM.id.in_(template_ids)).order_by(_ITEM.code))) \
        if template_ids else []
    client_ids = {i.client_id for i in items if i.client_id is not None}
    clients = list(db.scalars(select(models.Client).where(models.Client.client_id.in_(client_ids))
                              .order_by(models.Client.client_code))) if client_ids else []
    return {
        "items": [{
            "id": i.id, "code": i.code, "description": i.description, "category_id": i.category_id,
            "client_id": i.client_id, "size": i.size, "color": i.color, "template_id": i.parent_template_id,
            "values": {k: str(v) for k, v in (i.variable_values or {}).items() if v not in (None, "")},
            "rack_ids": sorted(racks_by_item.get(i.id, ())),
        } for i in items],
        "templates": [{
            "id": t.id, "code": t.code, "description": t.description,
            "fields": [{"key": f.field_key, "label_en": f.label_en, "label_ar": f.label_ar} for f in t.fields],
        } for t in templates],
        "clients": [{"id": c.client_id, "code": c.client_code, "name": c.client_name} for c in clients],
    }


# ── Running a count ─────────────────────────────────────────────────────────

def _open(count: models.StockCount) -> None:
    if count.status != OPEN:
        raise _bad("closed")


def scan_rack(db: Session, count: models.StockCount, barcode: str) -> models.WarehouseRack:
    """A scanned rack label → one of this rack count's racks."""
    _open(count)
    rack = rack_by_label(db, count.warehouse_id, barcode)
    if count.mode != RACK or rack.id not in count_rack_ids(count):
        raise _bad("rack_not_in_count")
    return rack


def _found_pack(db: Session, count: models.StockCount, pack_id: int) -> models.AccessoryPack:
    pack = db.get(models.AccessoryPack, pack_id)
    if pack is None:
        raise _bad("not_found", status.HTTP_404_NOT_FOUND)
    if pack.warehouse_id != count.warehouse_id:
        raise _bad("not_in_count")
    if pack_id in packs_in_open_counts(db, count.warehouse_id):
        raise _bad("in_other_count")
    return pack


def scan(db: Session, count: models.StockCount, barcode: str) -> models.StockCountLine:
    """The line behind a scanned pack label (`1042*ACC`). In a rack count, a
    pack that isn't listed comes back as a new, unsaved line (`unplanned`,
    no id): saving it adds it (add_found)."""
    _open(count)
    pack_id = parse_pack_barcode(barcode or "")
    if pack_id is None:
        raise _bad("not_label")
    line = db.scalar(select(_LINE).where(_LINE.count_id == count.id, _LINE.pack_id == pack_id))
    if line is not None:
        return line
    if count.mode != RACK:
        raise _bad("not_in_count")
    pack = _found_pack(db, count, pack_id)
    new = _LINE(pack_id=pack.id, accessory_item_id=pack.accessory_item_id, rack_id=pack.rack_id, unplanned=True)
    new.item = pack.item
    new.rack = pack.rack
    return new


def _move_target(db: Session, count: models.StockCount, data) -> Optional[int]:
    """The rack to put the pack on as it's saved (None = don't move)."""
    target = getattr(data, "move_to_rack_id", None)
    if target is None:
        return None
    if count.mode == RACK:
        if target != data.found_rack_id:
            raise _bad("rack_not_in_count")
        return target
    rack = db.get(models.WarehouseRack, target)
    if rack is None or rack.warehouse_id != count.warehouse_id:
        raise _bad("rack_not_found", status.HTTP_404_NOT_FOUND)
    return target


def _record(db: Session, user: models.User, line: models.StockCountLine, data) -> bool:
    """Save the count on the line; returns whether the pack was moved now."""
    checker = (data.checker or "").strip()
    if not checker:
        raise _bad("no_checker")
    count = line.count
    if count.mode == RACK:
        if data.found_rack_id is None:
            raise _bad("scan_rack")
        if data.found_rack_id not in count_rack_ids(count):
            raise _bad("rack_not_in_count")
    target = _move_target(db, count, data)
    qty = Decimal(str(data.counted_qty))
    item = line.item
    if not item.base_uom.allows_decimals and qty != qty.to_integral_value():
        raise _bad("whole_qty")
    pack = db.get(models.AccessoryPack, line.pack_id)
    line.system_qty = posting.pack_quantity(db, line.pack_id)
    if line.pack_move_id is None:
        # Once moved during the count, rack_id keeps the system's rack from
        # before the move (so the result still shows it was wrong).
        line.rack_id = pack.rack_id
    if count.mode == RACK:
        line.found_rack_id = data.found_rack_id
    elif target is not None:
        line.found_rack_id = target
    elif line.pack_move_id is None:
        line.found_rack_id = None
    line.counted_qty = qty
    line.counted_weight_kg = data.counted_weight_kg if item.weighs else None
    line.counted_by = user.id
    line.checker = checker
    line.counted_at = datetime.now(timezone.utc)
    if target is None or qty == 0 or pack.rack_id == target:
        return False
    mv = models.AccessoryPackMove(pack_id=pack.id, from_rack_id=pack.rack_id, to_rack_id=target, moved_by=user.id)
    db.add(mv)
    pack.rack_id = target
    db.flush()
    line.pack_move_id = mv.id
    return True


def record(db: Session, user: models.User, line: models.StockCountLine, data) -> Tuple[models.StockCountLine, bool]:
    """Save what was counted (base unit; 0 = the pack isn't there). Again =
    replaces the earlier count. The system quantity and rack are read now.
    Flushes only. Returns (line, moved now)."""
    _open(line.count)
    moved = _record(db, user, line, data)
    db.flush()
    return line, moved


def add_found(db: Session, user: models.User, count: models.StockCount, data) -> Tuple[models.StockCountLine, bool]:
    """Rack count: a pack found on the rack that wasn't listed. Adds it to
    the count (`unplanned`) and saves what was counted. Flushes only."""
    _open(count)
    if count.mode != RACK:
        raise _bad("not_in_count")
    _lock(db, count.warehouse_id)
    line = db.scalar(select(_LINE).where(_LINE.count_id == count.id, _LINE.pack_id == data.pack_id))
    if line is None:
        pack = _found_pack(db, count, data.pack_id)
        line = _LINE(count_id=count.id, pack_id=pack.id, accessory_item_id=pack.accessory_item_id,
                     rack_id=pack.rack_id, unplanned=True)
        db.add(line)
        db.flush()
        db.refresh(line)
    moved = _record(db, user, line, data)
    db.flush()
    return line, moved


def set_default_checker(db: Session, count: models.StockCount, checker: Optional[str]) -> models.StockCount:
    _open(count)
    count.default_checker = (checker or "").strip() or None
    db.flush()
    return count


def cancel(db: Session, user: models.User, count: models.StockCount, reason: str) -> models.StockCount:
    """Stop an open count. What was counted stays (read-only); its packs and
    racks are free for another count. Nothing is fixed from it."""
    if count.status != OPEN:
        raise _bad("not_open")
    reason = (reason or "").strip()
    if not reason:
        raise _bad("no_reason")
    count.status = CANCELLED
    count.cancel_reason = reason[:300]
    count.closed_by = user.id
    count.closed_at = datetime.now(timezone.utc)
    db.flush()
    return count


# ── Results ─────────────────────────────────────────────────────────────────

def qty_off(line: models.StockCountLine) -> bool:
    """Counted <> system; for a count-by-weight item only beyond its weight
    tolerance (% of the system quantity)."""
    diff = line.difference
    if diff is None or diff == 0:
        return False
    if line.counted_weight_kg is not None and line.system_qty:
        return abs(diff) > abs(line.system_qty) * weighing.tolerance(line.item) / 100
    return True


def is_off(line: models.StockCountLine) -> bool:
    """Quantity only: a wrong location is flagged separately (`wrong_rack`)."""
    return qty_off(line)


def needs_adjustment(line: models.StockCountLine) -> bool:
    return bool(line.difference) and line.adjustment_posting_id is None


def moved_during_count(line: models.StockCountLine) -> bool:
    """Re-racked while counting (not by Fix after closing)."""
    mv = line.pack_move
    if mv is None:
        return False
    closed = line.count.closed_at
    return closed is None or mv.moved_at <= closed


def needs_move(line: models.StockCountLine) -> bool:
    """Found on the wrong rack, not moved yet, and not already put there."""
    return (line.wrong_rack and line.pack_move_id is None
            and line.pack is not None and line.pack.rack_id != line.found_rack_id)


def summary(count: models.StockCount) -> Dict:
    total = len(count.lines)
    counted = [ln for ln in count.lines if ln.counted_qty is not None]
    off = sum(1 for ln in counted if is_off(ln))
    off_pct = (Decimal(off) * 100 / len(counted)).quantize(Decimal("0.01")) if counted else Decimal(0)
    return {
        "total": total,
        "counted": len(counted),
        "off": off,
        "off_pct": off_pct,
        "wrong_rack": sum(1 for ln in counted if ln.wrong_rack),
        "unplanned": sum(1 for ln in count.lines if ln.unplanned),
        "needs_recount": bool(counted) and off_pct > count.threshold_pct,
        "to_fix": sum(1 for ln in counted if needs_adjustment(ln) or needs_move(ln)),
    }


def close(db: Session, user: models.User, count: models.StockCount) -> models.StockCount:
    if count.status != OPEN:
        raise _bad("not_open")
    if any(ln.counted_qty is None for ln in count.lines):
        raise _bad("not_all_counted")
    count.status = CLOSED
    count.closed_by = user.id
    count.closed_at = datetime.now(timezone.utc)
    db.flush()
    return count


# ── Fixing (admin) ──────────────────────────────────────────────────────────

def fix(db: Session, user: models.User, line: models.StockCountLine) -> models.StockCountLine:
    """Post counted - system as one adjustment (reason "Stock count #N") and
    move a wrong-rack pack to the rack it was found on. Only after the count
    is closed. Flushes only."""
    if line.count.status != CLOSED:
        raise _bad("not_closed")
    adjust, move = needs_adjustment(line), needs_move(line)
    if not adjust and not move:
        done = line.adjustment_posting_id is not None or line.pack_move_id is not None
        raise _bad("already_fixed" if done else "no_difference")
    pack = line.pack
    if move and pack.rack_id != line.rack_id:
        raise _bad("moved_since")
    diff = line.difference
    if adjust:
        if diff < 0:
            after = posting.pack_quantity(db, line.pack_id) + diff
            held = pending_by_pack(db, [line.pack_id]).get(line.pack_id, Decimal(0))
            if after < held:
                raise _bad("held")
        entry = posting.post(db, user.id, [LedgerLine(line.pack_id, "adjustment", diff)],
                             reason=f"Stock count #{line.count_id}")
        line.adjustment_posting_id = entry.id
    if move:
        mv = models.AccessoryPackMove(pack_id=pack.id, from_rack_id=pack.rack_id, to_rack_id=line.found_rack_id,
                                      moved_by=user.id)
        db.add(mv)
        pack.rack_id = line.found_rack_id
        db.flush()
        line.pack_move_id = mv.id
    db.flush()
    return line


def fix_all(db: Session, user: models.User, count: models.StockCount) -> int:
    """Fix every counted pack that still needs it; returns how many. One
    refusal (e.g. `held`) stops the whole call."""
    if count.status != CLOSED:
        raise _bad("not_closed")
    lines = [ln for ln in count.lines if ln.counted_qty is not None and (needs_adjustment(ln) or needs_move(ln))]
    for ln in lines:
        fix(db, user, ln)
    return len(lines)
