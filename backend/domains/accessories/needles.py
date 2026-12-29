"""Needle exchanges (item 29): one for one, logged for metal-contamination audits.

A sewing line gets new needles only when it hands the old ones back. One
exchange = needles from **one pack** (part of it, or the whole pack) go to a
**sewing line** (`core.production_phases`, type sewing, the same lines as
Line tools) and an **operator** (employee ID, typed or scanned). The needles
that come back are counted by condition: whole / broken with all fragments /
broken with fragments missing (the one supervisors must see).

Two kinds (user, 2026-12-26: no "why", only whether they came back):
- `replacement`: as many come back as were issued (one for one).
- `machine_setup`: needles for a new machine, none come back. Only with the
  `needle_setup` permission (admin, W_Manager) (D-3).

Rules for a needle pack: it is in this warehouse, its item is in the **NDL**
category, the item's base unit counts whole pieces (one for one needs whole
needles), and it has stock. Saving writes the register row and one `issue`
ledger row that points to it (no job order) in one transaction. Nothing is
edited later: a wrong exchange = an admin reverses its posting from the pack
history, and the register shows it as reversed.

Refusals are short codes (the page translates them): not_label, not_found,
other_warehouse, not_needle, whole_unit, empty, not_line, no_receiver,
setup_manager, too_many, whole_qty, must_match, setup_returned; register:
bad_range, range_too_long (item 30).
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import List

from fastapi import HTTPException, status
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from backend import models
from backend.core.authz import PERM_NEEDLE_SETUP, has_permission
from backend.core.warehouse_modules import ensure_module
from backend.domains.accessories.pack_barcode import parse_pack_barcode
from backend.domains.accessories.tools import SEWING
from backend.domains.accessories.weighing import LOCAL_TZ
from backend.domains.posting import accessory as posting

MODULE = "needle_exchange"
NEEDLE_CATEGORY = "NDL"  # category codes never change (item 7)
REPLACEMENT, MACHINE_SETUP = models.NEEDLE_EXCHANGE_TYPES


def _bad(code: str, http: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(status_code=http, detail=code)


# ── The pack ────────────────────────────────────────────────────────────────

def check_pack(db: Session, warehouse_id: int, pack: models.AccessoryPack | None) -> Decimal:
    """Refuse anything but a needle pack of this warehouse with stock; return
    what it holds."""
    if pack is None:
        raise _bad("not_found", status.HTTP_404_NOT_FOUND)
    if pack.warehouse_id != warehouse_id:
        raise _bad("other_warehouse")
    item = pack.item
    if item.category is None or item.category.code != NEEDLE_CATEGORY:
        raise _bad("not_needle")
    if item.base_uom is not None and item.base_uom.allows_decimals:
        raise _bad("whole_unit")
    left = posting.pack_quantity(db, pack.id)
    if left <= 0:
        raise _bad("empty")
    return left


def scan(db: Session, warehouse_id: int, barcode: str) -> models.AccessoryPack:
    """The needle pack behind a scanned label (`1042*ACC`)."""
    ensure_module(db, warehouse_id, MODULE)
    pack_id = parse_pack_barcode(barcode or "")
    if pack_id is None:
        raise _bad("not_label")
    pack = db.get(models.AccessoryPack, pack_id)
    check_pack(db, warehouse_id, pack)
    return pack


# ── The exchange ────────────────────────────────────────────────────────────

def _line(db: Session, phase_id: int) -> models.ProductionPhase:
    phase = db.get(models.ProductionPhase, phase_id)
    if phase is None or phase.type != SEWING:
        raise _bad("not_line")
    return phase


def exchange(db: Session, user: models.User, payload) -> models.NeedleExchange:
    """Record one exchange and take the needles out of the pack. `user` = the
    login (issued_by). Flushes, doesn't commit."""
    ensure_module(db, payload.warehouse_id, MODULE)
    _line(db, payload.phase_id)
    if not payload.received_by.strip():
        raise _bad("no_receiver")
    if payload.exchange_type == MACHINE_SETUP and not has_permission(db, user, PERM_NEEDLE_SETUP):
        raise _bad("setup_manager", status.HTTP_403_FORBIDDEN)

    pack = db.get(models.AccessoryPack, payload.pack_id)
    left = check_pack(db, payload.warehouse_id, pack)
    if payload.whole_pack:
        if left != left.to_integral_value():
            raise _bad("whole_qty")
        qty = int(left)
    else:
        qty = payload.qty_issued or 0
        if qty < 1:
            raise _bad("Enter how many needles are issued")
        if qty > left:
            raise _bad("too_many")

    returned = payload.returned_whole + payload.returned_broken_complete + payload.returned_broken_missing
    if payload.exchange_type == MACHINE_SETUP and returned != 0:
        raise _bad("setup_returned")
    if payload.exchange_type == REPLACEMENT and returned != qty:
        raise _bad("must_match")

    row = models.NeedleExchange(
        warehouse_id=payload.warehouse_id,
        phase_id=payload.phase_id,
        exchange_type=payload.exchange_type,
        received_by=payload.received_by.strip(),
        pack_id=pack.id,
        accessory_item_id=pack.accessory_item_id,
        qty_issued=qty,
        whole_pack=payload.whole_pack,
        returned_whole=payload.returned_whole,
        returned_broken_complete=payload.returned_broken_complete,
        returned_broken_missing=payload.returned_broken_missing,
        note=(payload.note or "").strip() or None,
        issued_by=user.id,
    )
    db.add(row)
    db.flush()
    posting.needle_issue(db, user.id, pack.id, qty, row.id)
    db.refresh(row)
    return row


# ── The register (item 30) ─────────────────────────────────────────────────

MAX_DAYS = 93  # longest range one register request may cover
CONDITIONS = ("missing", "broken", "whole")


def _reversed(exchange_id_col):
    """True when an admin reversed the exchange's posting: a reversal row
    (it copies `needle_exchange_id`) exists for it."""
    return exists().where(
        models.AccessoryLedgerEntry.needle_exchange_id == exchange_id_col,
        models.AccessoryLedgerEntry.reversal_of.is_not(None),
    )


def register(
    db: Session,
    warehouse_id: int,
    date_from: date | None = None,
    date_to: date | None = None,
    *,
    phase_id: int | None = None,
    exchange_type: str | None = None,
    condition: str | None = None,
    received_by: str | None = None,
    hide_reversed: bool = False,
) -> List[models.NeedleExchange]:
    """Exchanges in this warehouse from `date_from` to `date_to` (Cairo days,
    both included; default today), newest first. Filters: one line, one type,
    the returned condition (`missing` = fragments missing, `broken` = any
    broken needle, `whole` = a replacement with only whole needles back), the
    operator's employee ID (part of it, case ignored), and hiding reversed
    rows. Refused: `bad_range` (to before from), `range_too_long` (> 93 days)."""
    today = datetime.now(LOCAL_TZ).date()
    date_from = date_from or date_to or today
    date_to = date_to or date_from
    if date_to < date_from:
        raise _bad("bad_range")
    if (date_to - date_from).days + 1 > MAX_DAYS:
        raise _bad("range_too_long")
    start = datetime.combine(date_from, time.min, tzinfo=LOCAL_TZ)
    end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=LOCAL_TZ)

    nx = models.NeedleExchange
    q = select(nx).where(nx.warehouse_id == warehouse_id, nx.issued_at >= start, nx.issued_at < end)
    if phase_id is not None:
        q = q.where(nx.phase_id == phase_id)
    if exchange_type is not None:
        q = q.where(nx.exchange_type == exchange_type)
    if condition == "missing":
        q = q.where(nx.returned_broken_missing > 0)
    elif condition == "broken":
        q = q.where(nx.returned_broken_complete + nx.returned_broken_missing > 0)
    elif condition == "whole":
        q = q.where(nx.exchange_type == REPLACEMENT,
                    nx.returned_broken_complete + nx.returned_broken_missing == 0)
    if received_by and received_by.strip():
        q = q.where(nx.received_by.icontains(received_by.strip(), autoescape=True))
    if hide_reversed:
        q = q.where(~_reversed(nx.id))
    return list(db.scalars(q.order_by(nx.issued_at.desc(), nx.id.desc())))


def needle_stock(db: Session, warehouse_id: int) -> List[dict]:
    """Every needle item (NDL) with stock in this warehouse: what's on hand and
    in how many packs. Items used up show only in the register totals."""
    st = models.accessory_stock.c
    item = models.AccessoryItem
    rows = db.execute(
        select(item.id, item.code, item.description,
               func.sum(st.on_hand), func.count())
        .join(item, item.id == st.accessory_item_id)
        .join(models.AccessoryCategory, models.AccessoryCategory.id == item.category_id)
        .where(st.warehouse_id == warehouse_id, st.on_hand > 0,
               models.AccessoryCategory.code == NEEDLE_CATEGORY)
        .group_by(item.id, item.code, item.description)
        .order_by(item.code)
    ).all()
    return [{"accessory_item_id": i, "item_code": c, "item_description": d, "on_hand": q, "packs": p}
            for i, c, d, q, p in rows]
