"""Accessory requirements of job orders (item 19): read-only API.

The planning system (POMS) writes the requirement lines; WMS has no create,
edit or delete here on purpose. Reads:
- GET /accessory-requirements/            the lines with needed / issued /
  returned / used / remaining (Material Requests page, accessory mode)
- GET /accessory-requirements/{id}/entries  the ledger rows counted against
  one line (its issue history)
- GET /accessory-requirements/job-orders   job orders with lines (issue: pick the JO)
- GET /accessory-requirements/shortages    per item: open JOs' remaining vs on hand (item 20)
- GET /accessory-requirements/open-job-orders  open JOs with lines still to issue (dashboard, item 24)
- GET /accessory-requirements/tracked      items issued with no requirement line (item 42)

Same permission as the Material Requests page (`operations`; Viewer has
none). The router is off (404) while FEATURE_ACCESSORIES is off (api.py).
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend import models
from backend.core.authz import PERM_OPERATIONS
from backend.core.deps import get_db, require_permission
from backend.core.warehouse_modules import ACCESSORY, ensure_module
from backend.crud import accessory_requirements as crud
from backend.schemas import (
    AccessoryLedgerEntry,
    AccessoryOpenJobOrder,
    AccessoryRequirement,
    AccessoryRequirementJobOrder,
    AccessoryRequirementPage,
    AccessoryShortage,
    AccessoryTrackedItem,
)

router = APIRouter()

_REQUIRE_OPERATIONS = Depends(require_permission(PERM_OPERATIONS))


@router.get("/", response_model=AccessoryRequirementPage)
def list_requirements(
    warehouse_id: Optional[int] = Query(None, description="The Accessory warehouse the page is in (checked, not a filter)"),
    job_order_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None, max_length=100),
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = _REQUIRE_OPERATIONS,
):
    # Requirements belong to job orders, not to a warehouse. A warehouse given
    # must be one where accessory material requests are shown.
    if warehouse_id is not None:
        _check_warehouse(db, warehouse_id)
    items, total = crud.list_requirements(
        db, job_order_id=job_order_id, search=search, status_filter=status_filter, limit=limit, offset=offset,
    )
    return {"items": items, "total": total}


def _check_warehouse(db: Session, warehouse_id: int) -> None:
    wh = ensure_module(db, warehouse_id, "material_requests")
    if getattr(wh.type, "value", wh.type) != ACCESSORY:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Accessory requirements are shown in Accessory warehouses")


@router.get("/job-orders", response_model=List[AccessoryRequirementJobOrder])
def requirement_job_orders(
    search: Optional[str] = Query(None, max_length=100),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: models.User = _REQUIRE_OPERATIONS,
):
    return crud.requirement_job_orders(db, search=search, limit=limit)


@router.get("/tracked", response_model=List[AccessoryTrackedItem])
def tracked_items(
    job_order_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None, max_length=100),
    db: Session = Depends(get_db),
    current_user: models.User = _REQUIRE_OPERATIONS,
):
    """Item 42: per job order and item, what was issued with no requirement
    line yet (until BOM integration), base unit."""
    return crud.tracked_items(db, job_order_id=job_order_id, search=search)


@router.get("/shortages", response_model=List[AccessoryShortage])
def shortages(
    warehouse_id: int = Query(..., description="The Accessory warehouse whose stock is compared"),
    db: Session = Depends(get_db),
    current_user: models.User = _REQUIRE_OPERATIONS,
):
    _check_warehouse(db, warehouse_id)
    return crud.shortages(db, warehouse_id)


@router.get("/open-job-orders", response_model=List[AccessoryOpenJobOrder])
def open_job_orders(
    warehouse_id: int = Query(..., description="The Accessory warehouse the dashboard is in (checked, not a filter)"),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: models.User = _REQUIRE_OPERATIONS,
):
    _check_warehouse(db, warehouse_id)
    return crud.open_job_orders(db, limit=limit)


@router.get("/{requirement_id}", response_model=AccessoryRequirement)
def get_requirement(requirement_id: int, db: Session = Depends(get_db), current_user: models.User = _REQUIRE_OPERATIONS):
    return crud.get_requirement(db, requirement_id)


@router.get("/{requirement_id}/entries", response_model=List[AccessoryLedgerEntry])
def requirement_entries(
    requirement_id: int, db: Session = Depends(get_db), current_user: models.User = _REQUIRE_OPERATIONS,
):
    return crud.requirement_entries(db, requirement_id)
