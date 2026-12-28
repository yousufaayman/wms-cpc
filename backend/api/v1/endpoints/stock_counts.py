"""Stock counts (item 36): spot checks, rack counts and full cycle counts.

- GET  /stock-counts/?warehouse_id=          counts here, newest first
- GET  /stock-counts/options?warehouse_id=   what the New count filters can offer
- POST /stock-counts/                        start one or more (picks the packs)
- GET  /stock-counts/{id}                    one count with its lines
- PUT  /stock-counts/{id}/checker            change the default checker
- POST /stock-counts/{id}/cancel             cancel an open count (reason)
- GET  /stock-counts/{id}/rack?barcode=      rack count: the rack behind a rack label
- GET  /stock-counts/{id}/scan?barcode=      the line behind a pack label (rack
                                             count: a pack not listed comes back unsaved)
- PUT  /stock-counts/lines/{line_id}         save a count (again = replace); move_to_rack_id
                                             re-racks it too (needs assign_racks)
- POST /stock-counts/{id}/found              rack count: add a pack found there + its count
- POST /stock-counts/{id}/close              close it (every pack counted)
- POST /stock-counts/lines/{line_id}/fix     post the difference / move the pack (admin)
- POST /stock-counts/{id}/fix-all            everything not fixed yet (admin)

Counting and reading need `count_stock`; starting, closing, cancelling, the
default checker and seeing the results need `manage_stock_counts` (counters
count blind: no system quantity, difference or system rack is sent to
them); fixing needs `adjust_accessories`. Every call is for a warehouse with
the `stock_count` module (Accessory, behind FEATURE_ACCESSORIES).
Rules: backend/domains/stock_counts.py.
"""
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend import models
from backend.core.authz import (
    PERM_ADJUST_ACCESSORIES,
    PERM_ASSIGN_RACKS,
    PERM_COUNT_STOCK,
    PERM_MANAGE_STOCK_COUNTS,
    has_permission,
)
from backend.core.deps import get_db, require_permission
from backend.domains import stock_counts as svc
from backend.schemas import (
    StockCountCancelIn,
    StockCountCheckerIn,
    StockCountDetail,
    StockCountFixAllOut,
    StockCountFoundIn,
    StockCountIn,
    StockCountLineOut,
    StockCountOptions,
    StockCountOut,
    StockCountRackOut,
    StockCountRecordIn,
    StockCountStartOut,
)

router = APIRouter()

_COUNT = Depends(require_permission(PERM_COUNT_STOCK))
_MANAGE = Depends(require_permission(PERM_MANAGE_STOCK_COUNTS))
_ADJUST = Depends(require_permission(PERM_ADJUST_ACCESSORIES))


def _line(ln: models.StockCountLine, results: bool) -> dict:
    item = ln.item
    out = {
        "id": ln.id, "count_id": ln.count_id, "pack_id": ln.pack_id, "accessory_item_id": ln.accessory_item_id,
        "unplanned": bool(ln.unplanned),
        "item_code": item.code if item else None,
        "item_description": item.description if item else None,
        "uom_code": item.base_uom.code if item else None,
        "whole_units": not item.base_uom.allows_decimals if item else True,
        "weighs": item.weighs if item else False,
        "rack_id": ln.rack_id, "rack_code": ln.rack.rack_code if ln.rack else None,
        "found_rack_id": ln.found_rack_id, "found_rack_code": ln.found_rack.rack_code if ln.found_rack else None,
        "counted_qty": ln.counted_qty, "counted_weight_kg": ln.counted_weight_kg,
        "counted_by_name": ln.counter.username if ln.counter else None,
        "checker": ln.checker, "counted_at": ln.counted_at,
    }
    if ln.id is not None and svc.moved_during_count(ln):
        frm = ln.pack_move.from_rack
        out.update({"moved_during_count": True, "moved_from_rack_code": frm.rack_code if frm else None})
    if results:
        counted = ln.counted_qty is not None
        out.update({
            "system_qty": ln.system_qty, "difference": ln.difference, "off": svc.is_off(ln) if counted else None,
            "wrong_rack": ln.wrong_rack if counted else None,
            "adjustment_posting_id": ln.adjustment_posting_id,
            "fix_reversed": (ln.adjustment.reversed_by_posting_id is not None) if ln.adjustment else None,
            "pack_move_id": ln.pack_move_id,
            "needs_fix": (svc.needs_adjustment(ln) or svc.needs_move(ln)) if counted and ln.id else None,
        })
    elif ln.count is not None and ln.count.mode == "rack":
        # Blind rack count: the system's rack would tell the counter where
        # the system thinks the pack is.
        out.update({"rack_id": None, "rack_code": None})
    return out


def _count(c: models.StockCount, results: bool) -> dict:
    summary = svc.summary(c)
    if not results:
        summary = {"total": summary["total"], "counted": summary["counted"]}
    return {
        "id": c.id, "warehouse_id": c.warehouse_id, "sample_pct": c.sample_pct, "threshold_pct": c.threshold_pct,
        "scope": c.scope, "status": c.status, "note": c.note, "mode": c.mode, "filters": c.filters,
        "default_checker": c.default_checker, "cancel_reason": c.cancel_reason,
        "created_by": c.created_by, "created_by_name": c.created_by_name, "created_at": c.created_at,
        "closed_by": c.closed_by, "closed_by_name": c.closed_by_name, "closed_at": c.closed_at,
        "summary": summary,
    }


def _detail(db: Session, c: models.StockCount, user: models.User) -> dict:
    results = has_permission(db, user, PERM_MANAGE_STOCK_COUNTS)
    return {**_count(c, results), "lines": [_line(ln, results) for ln in c.lines], "can_see_results": results}


def _results(db: Session, user: models.User) -> bool:
    return has_permission(db, user, PERM_MANAGE_STOCK_COUNTS)


@router.get("/", response_model=List[StockCountOut])
def list_counts(warehouse_id: int = Query(...), db: Session = Depends(get_db),
                current_user: models.User = _COUNT):
    results = _results(db, current_user)
    return [_count(c, results) for c in svc.list_counts(db, warehouse_id)]


@router.get("/options", response_model=StockCountOptions)
def options(warehouse_id: int = Query(...), db: Session = Depends(get_db), current_user: models.User = _MANAGE):
    return svc.options(db, warehouse_id)


@router.post("/", response_model=StockCountStartOut, status_code=status.HTTP_201_CREATED)
def start_count(payload: StockCountIn, db: Session = Depends(get_db), current_user: models.User = _MANAGE):
    counts, skipped = svc.start(db, current_user, payload)
    db.commit()
    for c in counts:
        db.refresh(c)
    return {"counts": [_count(c, True) for c in counts], "skipped": skipped}


@router.get("/{count_id}", response_model=StockCountDetail)
def get_count(count_id: int, db: Session = Depends(get_db), current_user: models.User = _COUNT):
    return _detail(db, svc.get_count_or_404(db, count_id), current_user)


@router.put("/{count_id}/checker", response_model=StockCountDetail)
def set_checker(count_id: int, payload: StockCountCheckerIn, db: Session = Depends(get_db),
                current_user: models.User = _MANAGE):
    count = svc.set_default_checker(db, svc.get_count_or_404(db, count_id), payload.default_checker)
    db.commit()
    db.refresh(count)
    return _detail(db, count, current_user)


@router.post("/{count_id}/cancel", response_model=StockCountDetail)
def cancel(count_id: int, payload: StockCountCancelIn, db: Session = Depends(get_db),
           current_user: models.User = _MANAGE):
    count = svc.cancel(db, current_user, svc.get_count_or_404(db, count_id), payload.reason)
    db.commit()
    db.refresh(count)
    return _detail(db, count, current_user)


@router.get("/{count_id}/rack", response_model=StockCountRackOut)
def scan_rack(count_id: int, barcode: str = Query(..., max_length=50), db: Session = Depends(get_db),
              current_user: models.User = _COUNT):
    rack = svc.scan_rack(db, svc.get_count_or_404(db, count_id), barcode)
    return {"id": rack.id, "rack_code": rack.rack_code}


@router.get("/{count_id}/scan", response_model=StockCountLineOut)
def scan(count_id: int, barcode: str = Query(..., max_length=50), db: Session = Depends(get_db),
         current_user: models.User = _COUNT):
    count = svc.get_count_or_404(db, count_id)
    line = svc.scan(db, count, barcode)
    out = _line(line, _results(db, current_user))
    if line.id is None and count.mode == "rack" and not _results(db, current_user):
        out.update({"rack_id": None, "rack_code": None})
    return out


def _may_move(db: Session, user: models.User, payload) -> None:
    """Re-racking while counting is Assign to Rack's permission."""
    if payload.move_to_rack_id is not None and not has_permission(db, user, PERM_ASSIGN_RACKS):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed to move packs")


def _saved(db: Session, line: models.StockCountLine, moved: bool, user: models.User) -> dict:
    db.commit()
    db.refresh(line)
    out = _line(line, _results(db, user))
    if moved:
        frm = line.pack_move.from_rack
        out.update({"moved_now": True, "moved_from_rack_code": frm.rack_code if frm else None,
                    "moved_from_none": frm is None})
    return out


@router.put("/lines/{line_id}", response_model=StockCountLineOut)
def record(line_id: int, payload: StockCountRecordIn, db: Session = Depends(get_db),
           current_user: models.User = _COUNT):
    _may_move(db, current_user, payload)
    line, moved = svc.record(db, current_user, svc.get_line_or_404(db, line_id), payload)
    return _saved(db, line, moved, current_user)


@router.post("/{count_id}/found", response_model=StockCountLineOut, status_code=status.HTTP_201_CREATED)
def add_found(count_id: int, payload: StockCountFoundIn, db: Session = Depends(get_db),
              current_user: models.User = _COUNT):
    _may_move(db, current_user, payload)
    line, moved = svc.add_found(db, current_user, svc.get_count_or_404(db, count_id), payload)
    return _saved(db, line, moved, current_user)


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
