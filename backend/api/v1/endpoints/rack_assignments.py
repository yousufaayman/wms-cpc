"""Assign to Rack (item 31): the scanner page's three calls.

`GET /rack` turns a scanned rack label into a rack of this warehouse,
`POST /` puts a scanned roll / pack / tool on it (or off its rack, for Undo),
`GET /unracked` lists what is still waiting for a rack. Rules are in
`crud/rack_assignments.py`. All three need `assign_racks` (W_Manager,
W_Worker). Works in Fabric warehouses always and in Accessory warehouses when
FEATURE_ACCESSORIES is on (module `rack_assignment`).
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend import models
from backend.core.authz import PERM_ASSIGN_RACKS
from backend.core.deps import get_db, require_permission
from backend.crud import rack_assignments as crud
from backend.schemas import RackAssignmentIn, RackAssignmentOut, RackPlaced, RackUnracked, WarehouseRack

router = APIRouter()

_REQUIRE = Depends(require_permission(PERM_ASSIGN_RACKS))


def _out(placed: crud.Placed) -> dict:
    return {
        "kind": placed.kind, "id": placed.id, "barcode": placed.barcode, "label": placed.label,
        "detail": placed.detail,
        "rack_id": placed.rack.id if placed.rack is not None else None,
        "rack_code": placed.rack.rack_code if placed.rack is not None else None,
    }


@router.get("/rack", response_model=WarehouseRack)
def scan_rack(warehouse_id: int = Query(...), barcode: str = Query(..., min_length=1),
              db: Session = Depends(get_db), current_user: models.User = _REQUIRE):
    return crud.find_rack(db, warehouse_id, barcode)


@router.post("/", response_model=RackAssignmentOut)
def assign(payload: RackAssignmentIn, db: Session = Depends(get_db), current_user: models.User = _REQUIRE):
    placed, previous = crud.assign(db, payload.warehouse_id, payload.rack_id, payload.barcode, current_user.id)
    return {
        **_out(placed),
        "previous_rack_id": previous.id if previous is not None else None,
        "previous_rack_code": previous.rack_code if previous is not None else None,
    }


@router.get("/unracked", response_model=RackUnracked)
def unracked(warehouse_id: int = Query(...), db: Session = Depends(get_db), current_user: models.User = _REQUIRE):
    rows, total = crud.unracked(db, warehouse_id)
    return {"total": total, "rows": [RackPlaced(**_out(p)) for p in rows]}
