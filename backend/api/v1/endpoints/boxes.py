"""Cartons, read only (RMG item 6). Off (404) while FEATURE_RMG is off.

There is no generic create / edit / delete: a carton's status, place and owner
only change through the specific actions of later RMG items.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.core.deps import get_db
from backend.crud import boxes as crud
from backend.models import Box
from backend.schemas import BoxContentOut, BoxOut

router = APIRouter()


def _or_404(box: Optional[Box]) -> Box:
    if box is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Carton not found")
    return box


@router.get("/", response_model=List[BoxOut])
def list_boxes(
    warehouse_id: Optional[int] = None,
    carton_status: Optional[str] = Query(None, alias="status"),
    owner: Optional[str] = None,
    client_id: Optional[int] = None,
    job_order_id: Optional[int] = None,
    rack_id: Optional[int] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    boxes = crud.get_boxes(
        db, warehouse_id=warehouse_id, status=carton_status, owner=owner, client_id=client_id,
        job_order_id=job_order_id, rack_id=rack_id, skip=skip, limit=limit,
    )
    return [crud.to_out(b) for b in boxes]


@router.get("/barcode/{barcode}", response_model=BoxOut)
def get_box_by_barcode(barcode: str, db: Session = Depends(get_db)):
    return crud.to_out(_or_404(crud.get_box_by_barcode(db, barcode)))


@router.get("/{box_id}", response_model=BoxOut)
def get_box(box_id: int, db: Session = Depends(get_db)):
    return crud.to_out(_or_404(crud.get_box(db, box_id)))


@router.get("/{box_id}/contents", response_model=List[BoxContentOut])
def get_box_contents(box_id: int, db: Session = Depends(get_db)):
    return crud.get_contents(db, _or_404(crud.get_box(db, box_id)))
