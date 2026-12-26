"""Needle exchanges (item 29): the Needle Exchange page.

Reading the lines, the register and needle stock needs any WMS role (item 30:
the register is read-only for every role). Scanning a needle pack
and recording an exchange need `needle_exchange`; a machine set-up (no needles
back) also needs `needle_setup` (checked in the service). The router is off
(404) while FEATURE_ACCESSORIES or FEATURE_NEEDLES is off (see api.py); every
call is for an Accessory warehouse (module `needle_exchange`).

All rules live in `domains/accessories/needles.py`.
"""
from datetime import date
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend import models
from backend.core.authz import PERM_NEEDLE_EXCHANGE
from backend.core.deps import get_db, require_permission
from backend.core.warehouse_modules import ensure_module
from backend.domains.accessories import needles, tools
from backend.schemas import AccessoryPack, NeedleExchange, NeedleExchangeIn, NeedleStock, ProductionLine

router = APIRouter()


@router.get("/lines", response_model=List[ProductionLine])
def lines(db: Session = Depends(get_db)):
    """The sewing lines needles go to (the same lines as Line tools)."""
    return tools.sewing_lines(db)


@router.get("/pack", response_model=AccessoryPack)
def scan_pack(
    warehouse_id: int = Query(...),
    barcode: str = Query(..., max_length=50),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_permission(PERM_NEEDLE_EXCHANGE)),
):
    """The needle pack behind a scanned label, refused unless it can be used."""
    return needles.scan(db, warehouse_id, barcode)


@router.post("/", response_model=NeedleExchange, status_code=status.HTTP_201_CREATED)
def record_exchange(
    payload: NeedleExchangeIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_permission(PERM_NEEDLE_EXCHANGE)),
):
    """One exchange: the register row + the needles out of the pack."""
    row = needles.exchange(db, current_user, payload)
    db.commit()
    db.refresh(row)
    return row


@router.get("/", response_model=List[NeedleExchange])
def register(
    warehouse_id: int = Query(...),
    day: Optional[date] = Query(None, description="One day (kept for item 29); same as date_from = date_to"),
    date_from: Optional[date] = Query(None, description="Default: today (Cairo)"),
    date_to: Optional[date] = Query(None, description="Default: date_from; at most 93 days in all"),
    phase_id: Optional[int] = Query(None),
    exchange_type: Optional[Literal["replacement", "machine_setup"]] = Query(None),
    condition: Optional[Literal["missing", "broken", "whole"]] = Query(None),
    received_by: Optional[str] = Query(None, max_length=50),
    hide_reversed: bool = Query(False),
    db: Session = Depends(get_db),
):
    """The needle register (item 30): exchanges here in a date range, newest
    first, with filters. Any WMS role may read it."""
    ensure_module(db, warehouse_id, needles.MODULE)
    if day is not None:
        date_from = date_to = day
    return needles.register(
        db, warehouse_id, date_from, date_to, phase_id=phase_id, exchange_type=exchange_type,
        condition=condition, received_by=received_by, hide_reversed=hide_reversed,
    )


@router.get("/stock", response_model=List[NeedleStock])
def stock(warehouse_id: int = Query(...), db: Session = Depends(get_db)):
    """Needle items (NDL) with stock here: on hand and pack count (item 30)."""
    ensure_module(db, warehouse_id, needles.MODULE)
    return needles.needle_stock(db, warehouse_id)
