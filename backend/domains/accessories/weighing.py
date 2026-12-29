"""Count by weight (item 32): turning a weight into a number of pieces.

Some trims (polybags, small labels) are stocked in pieces but weighed, not
counted. Such an item has "count by weight" on (a variant follows its
template). A **reference sample** says how much a known number of pieces
weighs, e.g. 100 PCS = 1.85 kg; the newest sample of the item is the
reference, older ones stay as history.

    estimated pieces = weight x sample qty / sample weight

rounded half-up to whole pieces when the base unit has no decimals (PCS).
**Stock stays in the base unit**: the estimate is what goes in the ledger,
and the ledger row also keeps the weight and the sample used.

Receiving needs a sample for every delivery: a new one with the Add, or one
of that item taken today (so several Adds of one delivery don't re-weigh).
The tolerance (per item, default 3 %, admin sets it) only drives a warning
when the estimate differs from what the delivery line still expects; it never
blocks.

Nothing here commits.
"""
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import List, Optional
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import models
from backend.domains.accessories import uom

DEFAULT_TOLERANCE_PCT = Decimal(3)
LOCAL_TZ = ZoneInfo("Africa/Cairo")  # "today" for a sample, as on the floor
WEIGHT_UNIT = "KG"


def _bad(detail: str, code: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(status_code=code, detail=detail)


def _dec(value) -> Decimal:
    return Decimal(str(value)).quantize(uom.QTY_PLACES, rounding=ROUND_HALF_UP)


# ── Item switch ─────────────────────────────────────────────────────────────

def check_switch(item: models.AccessoryItem, on: bool) -> None:
    """Rules for turning count by weight on (off is always allowed)."""
    if not on:
        return
    if item.parent_template_id is not None:
        raise _bad("A variant follows its base item: switch count by weight on the base item")
    if item.base_uom is not None and item.base_uom.code == WEIGHT_UNIT:
        raise _bad("Items counted in KG can't count by weight")
    if item.is_tool:
        raise _bad("Returnable tools can't count by weight")


def ensure_weighs(item: models.AccessoryItem) -> None:
    if not item.weighs:
        raise _bad(f"{item.code} isn't counted by weight")


def tolerance(item: models.AccessoryItem) -> Decimal:
    value = item.tolerance_pct
    return Decimal(value) if value is not None else DEFAULT_TOLERANCE_PCT


# ── Samples ─────────────────────────────────────────────────────────────────

def add_sample(db: Session, actor_id: int, item: models.AccessoryItem, sample_qty, sample_weight_kg,
               note: Optional[str] = None) -> models.AccessoryWeightSample:
    """A new reference sample (quantity in the base unit). Flushes only."""
    ensure_weighs(item)
    if item.is_template:
        raise _bad(f"{item.code} is a base item: weigh a sample of one of its variants")
    qty = _dec(sample_qty)
    weight = _dec(sample_weight_kg)
    if qty <= 0 or weight <= 0:
        raise _bad("The sample quantity and weight must be more than 0")
    if not item.base_uom.allows_decimals and qty != qty.to_integral_value():
        raise _bad(f"{item.code} is counted in whole {item.base_uom.code}")
    sample = models.AccessoryWeightSample(
        accessory_item_id=item.id, sample_qty=qty, sample_weight_kg=weight,
        measured_by=actor_id, note=(note or "").strip() or None,
    )
    db.add(sample)
    db.flush()
    db.refresh(sample)
    return sample


def samples(db: Session, item_id: int) -> List[models.AccessoryWeightSample]:
    """The item's samples, newest first (the first one is the reference)."""
    return list(db.scalars(
        select(models.AccessoryWeightSample)
        .where(models.AccessoryWeightSample.accessory_item_id == item_id)
        .order_by(models.AccessoryWeightSample.measured_at.desc(), models.AccessoryWeightSample.id.desc())
    ))


def todays_sample(db: Session, item: models.AccessoryItem, sample_id: int) -> models.AccessoryWeightSample:
    """A sample given by id for receiving: of this item and taken today."""
    sample = db.get(models.AccessoryWeightSample, sample_id)
    if sample is None or sample.accessory_item_id != item.id:
        raise _bad("This sample isn't for this item")
    if sample.measured_at.astimezone(LOCAL_TZ).date() != datetime.now(LOCAL_TZ).date():
        raise _bad("Weigh a new sample: the sample must be from today")
    return sample


def per_piece(sample: models.AccessoryWeightSample) -> Decimal:
    return Decimal(sample.sample_weight_kg) / Decimal(sample.sample_qty)


def estimate(item: models.AccessoryItem, sample: models.AccessoryWeightSample, weight_kg) -> Decimal:
    """Weight → pieces in the base unit (whole when the unit has no decimals)."""
    weight = Decimal(str(weight_kg))
    if weight <= 0:
        raise _bad("A weight must be more than 0")
    raw = weight * Decimal(sample.sample_qty) / Decimal(sample.sample_weight_kg)
    places = uom.QTY_PLACES if item.base_uom.allows_decimals else Decimal(1)
    qty = raw.quantize(places, rounding=ROUND_HALF_UP).quantize(uom.QTY_PLACES)
    if qty <= 0:
        raise _bad(f"{weight} kg is less than one {item.base_uom.code}")
    return qty


def outside_tolerance(item: models.AccessoryItem, estimated: Decimal, expected: Decimal) -> Optional[dict]:
    """The warning to show when `estimated` is more than the tolerance away
    from `expected` (None = within it, or nothing expected)."""
    if expected <= 0:
        return None
    diff = estimated - expected
    pct = (diff / expected * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    limit = tolerance(item)
    if abs(pct) <= limit:
        return None
    return {"expected": expected, "estimated": estimated, "difference": diff,
            "difference_pct": pct, "tolerance_pct": limit}
