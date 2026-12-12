"""Returnable tools (items 33–34): folders, presser feet, machine equipment.

Reading needs any WMS role. Adding tools needs `receive_accessories`;
check-out / check-in to a sewing line need `issue_accessories`; retiring
(lost / broken) is admin only. Undo (during the page's session) needs
whichever of the first two recorded it: the service checks it was the same
person or an admin. The router is off (404) while FEATURE_ACCESSORIES is off
(see api.py); every call is for an Accessory warehouse (module
`returnable_tools`).

All rules live in `domains/accessories/tools.py`.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from backend import models
from backend.core.authz import PERM_ISSUE_ACCESSORIES, PERM_RECEIVE_ACCESSORIES, has_permission
from backend.core.deps import get_current_wt_or_admin, get_db, require_permission
from backend.core.warehouse_modules import ensure_module
from backend.domains.accessories import tools
from backend.schemas import (
    ProductionLine,
    ReturnableAddedRow,
    ReturnableAddIn,
    ReturnableCheckInIn,
    ReturnableCheckOutIn,
    ReturnableLineHoldings,
    ReturnableMovementRow,
    ReturnableOverdueRow,
    ReturnableRetiredRow,
    ReturnableRetireIn,
    ReturnableSummaryRow,
    ReturnableTopUpIn,
    ReturnableUnit,
)

router = APIRouter()


def _saved(db: Session, move: models.ReturnableMovement) -> dict:
    return {"movement_id": move.id, "unit": tools.unit_rows(db, [tools.get_unit_or_404(db, move.unit_id)])[0]}


@router.get("/summary", response_model=List[ReturnableSummaryRow])
def summary(
    warehouse_id: int = Query(...),
    q: Optional[str] = Query(None, max_length=100, description="Item code or description (contains)"),
    db: Session = Depends(get_db),
):
    """One row per tool item here: labels, owned / in / out / retired."""
    return tools.summary(db, warehouse_id, q)


@router.get("/units", response_model=List[ReturnableUnit])
def list_units(
    warehouse_id: int = Query(...),
    accessory_item_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
):
    """The pieces and packs here (of one item with `accessory_item_id`), oldest first."""
    return tools.list_units(db, warehouse_id, accessory_item_id)


@router.get("/scan", response_model=ReturnableUnit)
def scan(barcode: str, db: Session = Depends(get_db)):
    """The tool behind a scanned label, e.g. `?barcode=57*TL`."""
    unit = tools.find_by_barcode(db, barcode)
    ensure_module(db, unit.warehouse_id, tools.MODULE)
    return tools.unit_rows(db, [unit])[0]


@router.get("/lines", response_model=List[ProductionLine])
def lines(db: Session = Depends(get_db)):
    """The sewing lines tools can go to (`core.production_phases`, type sewing)."""
    return tools.sewing_lines(db)


@router.get("/by-line", response_model=List[ReturnableLineHoldings])
def by_line(warehouse_id: int = Query(...), db: Session = Depends(get_db)):
    """What each sewing line holds now, and since when."""
    return tools.by_line(db, warehouse_id)


@router.get("/overdue", response_model=List[ReturnableOverdueRow])
def overdue(
    warehouse_id: int = Query(...),
    days: int = Query(tools.OVERDUE_DAYS, ge=1, le=365),
    db: Session = Depends(get_db),
):
    """Dashboard: tools out on a line for more than `days` days, longest first."""
    return tools.overdue(db, warehouse_id, days)


@router.get("/retired", response_model=List[ReturnableRetiredRow])
def retired(warehouse_id: int = Query(...), db: Session = Depends(get_db)):
    """The Lost & retired record, newest first."""
    return tools.retired_list(db, warehouse_id)


@router.post("/add", response_model=List[ReturnableAddedRow], status_code=status.HTTP_201_CREATED)
def add(
    payload: ReturnableAddIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_permission(PERM_RECEIVE_ACCESSORIES)),
):
    """New pieces (one label each) or one new tracked pack."""
    made = tools.add_tools(db, current_user.id, payload)
    db.commit()
    rows = tools.unit_rows(db, [unit for unit, _ in made])
    return [{"movement_id": move.id, "unit": row} for (_, move), row in zip(made, rows)]


@router.post("/units/{unit_id}/add", response_model=ReturnableAddedRow, status_code=status.HTTP_201_CREATED)
def top_up(
    unit_id: int,
    payload: ReturnableTopUpIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_permission(PERM_RECEIVE_ACCESSORIES)),
):
    """More identical tools into an existing tracked pack (same label)."""
    move = tools.top_up(db, current_user.id, unit_id, payload.qty)
    db.commit()
    return _saved(db, move)


@router.post("/check-out", response_model=ReturnableAddedRow, status_code=status.HTTP_201_CREATED)
def check_out(
    payload: ReturnableCheckOutIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_permission(PERM_ISSUE_ACCESSORIES)),
):
    """A sewing line takes a piece, or some of a tracked pack."""
    move = tools.check_out(db, current_user.id, payload.unit_id, payload.phase_id, payload.qty, payload.note)
    db.commit()
    return _saved(db, move)


@router.post("/check-in", response_model=ReturnableAddedRow, status_code=status.HTTP_201_CREATED)
def check_in(
    payload: ReturnableCheckInIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_permission(PERM_ISSUE_ACCESSORIES)),
):
    """Tools back from a line (optionally onto a rack)."""
    move = tools.check_in(db, current_user.id, payload.unit_id, payload.phase_id, payload.qty,
                          payload.rack_id, payload.note)
    db.commit()
    return _saved(db, move)


@router.post("/units/{unit_id}/retire", response_model=ReturnableAddedRow, status_code=status.HTTP_201_CREATED)
def retire(
    unit_id: int,
    payload: ReturnableRetireIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_wt_or_admin),
):
    """Admin: lost / broken tools off the books, from stock or lost on a line."""
    move = tools.retire(db, current_user, unit_id, payload.reason, payload.qty, payload.lost_on_phase_id)
    db.commit()
    return _saved(db, move)


@router.get("/units/{unit_id}/history", response_model=List[ReturnableMovementRow])
def history(unit_id: int, db: Session = Depends(get_db)):
    """Everything that happened to one tool, oldest first."""
    return tools.history(db, unit_id)


@router.delete("/movements/{movement_id}", status_code=status.HTTP_204_NO_CONTENT)
def undo(
    movement_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_wt_or_admin),
):
    """The page's Undo: cancel an Add, check-out or check-in while it is still
    the tool's latest row. Needs the permission that recorded it."""
    move = db.get(models.ReturnableMovement, movement_id)
    needed = PERM_RECEIVE_ACCESSORIES if move is not None and move.movement_type == "added" else PERM_ISSUE_ACCESSORIES
    if not has_permission(db, current_user, needed):
        return Response(status_code=status.HTTP_403_FORBIDDEN)
    tools.undo_movement(db, current_user, movement_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{unit_id}", response_model=ReturnableUnit)
def get_unit(unit_id: int, db: Session = Depends(get_db)):
    unit = tools.get_unit_or_404(db, unit_id)
    ensure_module(db, unit.warehouse_id, tools.MODULE)
    return tools.unit_rows(db, [unit])[0]
