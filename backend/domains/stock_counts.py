"""Stock counts (item 36): spot checks and full cycle counts.

A manager starts a count: a share of what the warehouse holds (10% by
default, 100% = full count), optionally only some racks / categories. The
packs are picked at random right away and saved as the count's lines.
Counters scan a pack and enter what they counted plus the checker's employee
ID, **blind** (they never see the system quantity). The system quantity is
read at the moment a pack is counted, so stock isn't frozen meanwhile. A pack
can be counted again while the count is open (the last count wins).

Results: a pack is **off** when counted <> system (for count-by-weight items,
only when the difference is beyond the item's weight tolerance, since a
weight is an estimate). Off % = packs off / packs counted; above the count's
threshold (2% by default) = full recount needed. Closing needs every pack
counted (a pack that can't be found is counted as 0) and makes it read-only.

A count never changes stock. After closing, an admin (`adjust_accessories`)
fixes a difference: one `adjustment` row of exactly counted - system, reason
"Stock count #N", linked on the line.

Warehouse-neutral tables; Accessory packs only for now (Fabric rolls are
item 41). Refusals are short codes the page translates: count_open, no_packs,
closed, not_open, not_label, not_in_count, whole_qty, no_checker,
not_all_counted, not_closed, no_difference, already_fixed, held.
"""
import math
import random
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Sequence

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import models
from backend.core.warehouse_modules import ensure_module
from backend.domains.accessories import weighing
from backend.domains.accessories.issuing import pending_by_pack
from backend.domains.accessories.pack_barcode import parse_pack_barcode
from backend.domains.posting import accessory as posting
from backend.domains.posting.accessory import LedgerLine

MODULE = "stock_count"
OPEN, CLOSED = models.STOCK_COUNT_STATUSES


def _bad(code: str, http: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(status_code=http, detail=code)


def get_count_or_404(db: Session, count_id: int) -> models.StockCount:
    count = db.get(models.StockCount, count_id)
    if count is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stock count not found")
    ensure_module(db, count.warehouse_id, MODULE)
    return count


def get_line_or_404(db: Session, line_id: int) -> models.StockCountLine:
    line = db.get(models.StockCountLine, line_id)
    if line is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stock count line not found")
    ensure_module(db, line.count.warehouse_id, MODULE)
    return line


# ── Starting a count ────────────────────────────────────────────────────────

def _candidates(db: Session, warehouse_id: int, rack_ids: Sequence[int], category_ids: Sequence[int]):
    """(pack id, item id, rack id) of every pack with stock here, in scope."""
    st = models.accessory_stock.c
    q = select(st.pack_id, st.accessory_item_id, st.rack_id).where(
        st.warehouse_id == warehouse_id, st.on_hand > 0)
    if rack_ids:
        q = q.where(st.rack_id.in_(rack_ids))
    if category_ids:
        q = q.where(st.category_id.in_(category_ids))
    return db.execute(q.order_by(st.pack_id)).all()


def _scope_text(db: Session, rack_ids: Sequence[int], category_ids: Sequence[int]) -> Optional[str]:
    parts = []
    if rack_ids:
        codes = db.scalars(select(models.WarehouseRack.rack_code)
                           .where(models.WarehouseRack.id.in_(rack_ids)).order_by(models.WarehouseRack.rack_code))
        parts.append("Racks: " + ", ".join(codes))
    if category_ids:
        codes = db.scalars(select(models.AccessoryCategory.code)
                           .where(models.AccessoryCategory.id.in_(category_ids)).order_by(models.AccessoryCategory.code))
        parts.append("Categories: " + ", ".join(codes))
    return ("; ".join(parts))[:300] or None


def start(db: Session, user: models.User, data) -> models.StockCount:
    """Pick the packs and save the count. One open count per warehouse at a
    time (a pack can't be in two counts at once). Flushes only."""
    ensure_module(db, data.warehouse_id, MODULE)
    open_one = db.scalar(select(models.StockCount.id).where(
        models.StockCount.warehouse_id == data.warehouse_id, models.StockCount.status == OPEN))
    if open_one is not None:
        raise _bad("count_open")
    rack_ids = sorted(set(data.rack_ids or []))
    category_ids = sorted(set(data.category_ids or []))
    rows = _candidates(db, data.warehouse_id, rack_ids, category_ids)
    if not rows:
        raise _bad("no_packs")
    pct = Decimal(str(data.sample_pct))
    take = min(len(rows), max(1, math.ceil(len(rows) * pct / 100)))
    picked = sorted(random.SystemRandom().sample(list(rows), take), key=lambda r: r.pack_id)

    count = models.StockCount(
        warehouse_id=data.warehouse_id,
        sample_pct=pct,
        threshold_pct=Decimal(str(data.threshold_pct)),
        scope=_scope_text(db, rack_ids, category_ids),
        note=(data.note or "").strip() or None,
        created_by=user.id,
    )
    db.add(count)
    db.flush()
    db.add_all(models.StockCountLine(count_id=count.id, pack_id=r.pack_id, accessory_item_id=r.accessory_item_id,
                                     rack_id=r.rack_id) for r in picked)
    db.flush()
    db.refresh(count)
    return count


def list_counts(db: Session, warehouse_id: int) -> List[models.StockCount]:
    ensure_module(db, warehouse_id, MODULE)
    return list(db.scalars(select(models.StockCount).where(models.StockCount.warehouse_id == warehouse_id)
                           .order_by(models.StockCount.id.desc())))


# ── Counting ────────────────────────────────────────────────────────────────

def scan(db: Session, count: models.StockCount, barcode: str) -> models.StockCountLine:
    """The line behind a scanned pack label (`1042*ACC`)."""
    if count.status != OPEN:
        raise _bad("closed")
    pack_id = parse_pack_barcode(barcode or "")
    if pack_id is None:
        raise _bad("not_label")
    line = db.scalar(select(models.StockCountLine).where(
        models.StockCountLine.count_id == count.id, models.StockCountLine.pack_id == pack_id))
    if line is None:
        raise _bad("not_in_count")
    return line


def record(db: Session, user: models.User, line: models.StockCountLine, data) -> models.StockCountLine:
    """Save what was counted (base unit; 0 = the pack isn't there). Again =
    replaces the earlier count. The system quantity is read now. Flushes only."""
    if line.count.status != OPEN:
        raise _bad("closed")
    checker = (data.checker or "").strip()
    if not checker:
        raise _bad("no_checker")
    qty = Decimal(str(data.counted_qty))
    item = line.item
    if not item.base_uom.allows_decimals and qty != qty.to_integral_value():
        raise _bad("whole_qty")
    line.system_qty = posting.pack_quantity(db, line.pack_id)
    line.counted_qty = qty
    line.counted_weight_kg = data.counted_weight_kg if item.weighs else None
    line.counted_by = user.id
    line.checker = checker
    line.counted_at = datetime.now(timezone.utc)
    db.flush()
    return line


# ── Results ─────────────────────────────────────────────────────────────────

def is_off(line: models.StockCountLine) -> bool:
    """Counted <> system; for a count-by-weight item only beyond its weight
    tolerance (% of the system quantity)."""
    diff = line.difference
    if diff is None or diff == 0:
        return False
    if line.counted_weight_kg is not None and line.system_qty:
        return abs(diff) > abs(line.system_qty) * weighing.tolerance(line.item) / 100
    return True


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
        "needs_recount": bool(counted) and off_pct > count.threshold_pct,
        "to_fix": sum(1 for ln in counted if ln.difference and ln.adjustment_posting_id is None),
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


# ── Fixing differences (admin) ──────────────────────────────────────────────

def fix(db: Session, user: models.User, line: models.StockCountLine) -> models.StockCountLine:
    """Post counted - system as one adjustment (reason "Stock count #N").
    Only after the count is closed. Flushes only."""
    if line.count.status != CLOSED:
        raise _bad("not_closed")
    if line.adjustment_posting_id is not None:
        raise _bad("already_fixed")
    diff = line.difference
    if not diff:
        raise _bad("no_difference")
    if diff < 0:
        after = posting.pack_quantity(db, line.pack_id) + diff
        held = pending_by_pack(db, [line.pack_id]).get(line.pack_id, Decimal(0))
        if after < held:
            raise _bad("held")
    entry = posting.post(db, user.id, [LedgerLine(line.pack_id, "adjustment", diff)],
                         reason=f"Stock count #{line.count_id}")
    line.adjustment_posting_id = entry.id
    db.flush()
    return line


def fix_all(db: Session, user: models.User, count: models.StockCount) -> int:
    """Fix every counted pack with a difference that isn't fixed yet; returns
    how many. One refusal (e.g. `held`) stops the whole call."""
    if count.status != CLOSED:
        raise _bad("not_closed")
    lines = [ln for ln in count.lines if ln.difference and ln.adjustment_posting_id is None]
    for ln in lines:
        fix(db, user, ln)
    return len(lines)
