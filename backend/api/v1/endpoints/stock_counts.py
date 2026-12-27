"""Stock counts (item 36): spot checks and full cycle counts.

- GET  /stock-counts/?warehouse_id=          counts here, newest first
- POST /stock-counts/                        start one (picks the packs)
- GET  /stock-counts/{id}                    one count with its lines
- GET  /stock-counts/{id}/scan?barcode=      the line behind a pack label
- PUT  /stock-counts/lines/{line_id}         save a count (again = replace)
- POST /stock-counts/{id}/close              close it (every pack counted)
- POST /stock-counts/lines/{line_id}/fix     post the difference (admin)
- POST /stock-counts/{id}/fix-all            every difference not fixed yet (admin)

Counting and reading need `count_stock`; starting, closing and seeing the
results need `manage_stock_counts` (counters count blind: no system quantity
or difference is sent to them); fixing needs `adjust_accessories`. Every call
is for a warehouse with the `stock_count` module (Accessory, behind
FEATURE_ACCESSORIES). Rules: backend/domains/stock_counts.py.
"""
from typing import List

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend import models
from backend.core.authz import (
    PERM_ADJUST_ACCESSORIES,
    PERM_COUNT_STOCK,
    PERM_MANAGE_STOCK_COUNTS,
    has_permission,
)
from backend.core.deps import get_db, require_permission
from backend.domains import stock_counts as svc
from backend.schemas import (
    StockCountDetail,
    StockCountFixAllOut,
    StockCountIn,
    StockCountLineOut,
    StockCountOut,
    StockCountRecordIn,
)

router = APIRouter()

_COUNT = Depends(require_permission(PERM_COUNT_STOCK))
_MANAGE = Depends(require_permission(PERM_MANAGE_STOCK_COUNTS))
_ADJUST = Depends(require_permission(PERM_ADJUST_ACCESSORIES))


def _line(ln: models.StockCountLine, results: bool) -> dict:
    item = ln.item
    out = {
        "id": ln.id, "count_id": ln.count_id, "pack_id": ln.pack_id, "accessory_item_id": ln.accessory_item_id,
        "item_code": item.code if item else None,
        "item_description": item.description if item else None,
        "uom_code": item.base_uom.code if item else None,
        "whole_units": not item.base_uom.allows_decimals if item else True,
        "weighs": item.weighs if item else False,
        "rack_id": ln.rack_id, "rack_code": ln.rack.rack_code if ln.rack else None,
        "counted_qty": ln.counted_qty, "counted_weight_kg": ln.counted_weight_kg,
        "counted_by_name": ln.counter.username if ln.counter else None,
        "checker": ln.checker, "counted_at": ln.counted_at,
    }
    if results:
        out.update({
            "system_qty": ln.system_qty, "difference": ln.difference, "off": svc.is_off(ln),
            "adjustment_posting_id": ln.adjustment_posting_id,
            "fix_reversed": (ln.adjustment.reversed_by_posting_id is not None) if ln.adjustment else None,
        })
    return out


def _count(c: models.StockCount, results: bool) -> dict:
    summary = svc.summary(c)
    if not results:
        summary = {"total": summary["total"], "counted": summary["counted"]}
    return {
        "id": c.id, "warehouse_id": c.warehouse_id, "sample_pct": c.sample_pct, "threshold_pct": c.threshold_pct,
        "scope": c.scope, "status": c.status, "note": c.note,
        "created_by": c.created_by, "created_by_name": c.created_by_name, "created_at": c.created_at,
        "closed_by": c.closed_by, "closed_by_name": c.closed_by_name, "closed_at": c.closed_at,
        "summary": summary,
    }


def _detail(db: Session, c: models.StockCount, user: models.User) -> dict:
    results = has_permission(db, user, PERM_MANAGE_STOCK_COUNTS)
    return {**_count(c, results), "lines": [_line(ln, results) for ln in c.lines], "can_see_results": results}


@router.get("/", response_model=List[StockCountOut])
def list_counts(warehouse_id: int = Query(...), db: Session = Depends(get_db),
                current_user: models.User = _COUNT):
    results = has_permission(db, current_user, PERM_MANAGE_STOCK_COUNTS)
    return [_count(c, results) for c in svc.list_counts(db, warehouse_id)]


@router.post("/", response_model=StockCountDetail, status_code=status.HTTP_201_CREATED)
def start_count(payload: StockCountIn, db: Session = Depends(get_db), current_user: models.User = _MANAGE):
    count = svc.start(db, current_user, payload)
    db.commit()
    db.refresh(count)
    return _detail(db, count, current_user)


@router.get("/{count_id}", response_model=StockCountDetail)
def get_count(count_id: int, db: Session = Depends(get_db), current_user: models.User = _COUNT):
    return _detail(db, svc.get_count_or_404(db, count_id), current_user)


@router.get("/{count_id}/scan", response_model=StockCountLineOut)
def scan(count_id: int, barcode: str = Query(..., max_length=50), db: Session = Depends(get_db),
         current_user: models.User = _COUNT):
    line = svc.scan(db, svc.get_count_or_404(db, count_id), barcode)
    return _line(line, has_permission(db, current_user, PERM_MANAGE_STOCK_COUNTS))


@router.put("/lines/{line_id}", response_model=StockCountLineOut)
def record(line_id: int, payload: StockCountRecordIn, db: Session = Depends(get_db),
           current_user: models.User = _COUNT):
    line = svc.record(db, current_user, svc.get_line_or_404(db, line_id), payload)
    db.commit()
    db.refresh(line)
    return _line(line, has_permission(db, current_user, PERM_MANAGE_STOCK_COUNTS))


@router.post("/{count_id}/close", response_model=StockCountDetail)
def close(count_id: int, db: Session = Depends(get_db), current_user: models.User = _MANAGE):
    count = svc.close(db, current_user, svc.get_count_or_404(db, count_id))
    db.commit()
    db.refresh(count)
    return _detail(db, count, current_user)


@router.post("/lines/{line_id}/fix", response_model=StockCountLineOut)
def fix(line_id: int, db: Session = Depends(get_db), current_user: models.User = _ADJUST):
    line = svc.fix(db, current_user, svc.get_line_or_404(db, line_id))
    db.commit()
    db.refresh(line)
    return _line(line, True)


@router.post("/{count_id}/fix-all", response_model=StockCountFixAllOut)
def fix_all(count_id: int, db: Session = Depends(get_db), current_user: models.User = _ADJUST):
    fixed = svc.fix_all(db, current_user, svc.get_count_or_404(db, count_id))
    db.commit()
    return {"fixed": fixed}
