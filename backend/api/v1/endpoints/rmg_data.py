"""RMG Data page (RMG item 5): UPCs, pack ratios, client settings.

Everything here needs `manage_rmg_data`, and the router is off (404) while
FEATURE_RMG is off (see api.py). Rules: `crud/rmg_data.py`.

UPC import: `GET /upcs/import/template` (blank sheet), `POST /upcs/import/read`
(upload, get the rows checked, save nothing), `POST /upcs/import/check` (the
same rows again after matching names by hand), `POST /upcs/import/confirm`
(save every row or none). Rules: `crud/sku_upc_import.py`.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from backend.api.v1.endpoints.analytics import _LANG_PATTERN, _xlsx_response
from backend.core.authz import PERM_MANAGE_RMG_DATA
from backend.core.deps import get_db, require_permission
from backend.crud import rmg_data as crud
from backend.crud import sku_upc_import as upc_import
from backend.schemas import (
    PackRatioIn,
    PackRatioOut,
    PackRatioUpdate,
    RmgClientSettings,
    RmgClientSettingsIn,
    RmgLists,
    SkuUpcIn,
    SkuUpcOut,
    SkuUpcPage,
    SkuUpcUpdate,
    UpcImportDone,
    UpcImportIn,
    UpcImportResult,
)

_can_manage = require_permission(PERM_MANAGE_RMG_DATA)
router = APIRouter(dependencies=[Depends(_can_manage)])


@router.get("/lists", response_model=RmgLists)
def get_lists(db: Session = Depends(get_db)):
    return crud.lists(db)


@router.get("/clients", response_model=List[RmgClientSettings])
def get_client_settings(db: Session = Depends(get_db)):
    return [{"id": c.id, "name": c.name, "verification_method": c.verification_method}
            for c in crud.client_settings(db)]


@router.patch("/clients/{client_id}", response_model=RmgClientSettings)
def update_client_settings(client_id: int, data: RmgClientSettingsIn, db: Session = Depends(get_db)):
    c = crud.set_client_settings(db, client_id, data.verification_method)
    return {"id": c.id, "name": c.name, "verification_method": c.verification_method}


# ── UPCs ────────────────────────────────────────────────────────────────────

@router.get("/upcs/import/template")
def upc_import_template(lang: str = Query("en", pattern=_LANG_PATTERN), db: Session = Depends(get_db)):
    return _xlsx_response(upc_import.build_template(db, lang), f"upc-import_{lang}.xlsx")


@router.post("/upcs/import/read", response_model=UpcImportResult)
async def upc_import_read(client_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    rows = upc_import.read_rows(await file.read())
    return upc_import.check(db, UpcImportIn(client_id=client_id, rows=rows))


@router.post("/upcs/import/check", response_model=UpcImportResult)
def upc_import_check(data: UpcImportIn, db: Session = Depends(get_db)):
    return upc_import.check(db, data)


@router.post("/upcs/import/confirm", response_model=UpcImportDone, status_code=status.HTTP_201_CREATED)
def upc_import_confirm(data: UpcImportIn, db: Session = Depends(get_db), user=Depends(_can_manage)):
    return {"imported": upc_import.import_rows(db, data, user.id)}


@router.get("/upcs", response_model=SkuUpcPage)
def list_upcs(
    client_id: Optional[int] = None,
    style_id: Optional[int] = None,
    color_id: Optional[int] = None,
    size_id: Optional[int] = None,
    q: Optional[str] = Query(None, max_length=100),
    include_old: bool = False,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return crud.list_upcs(db, client_id, style_id, color_id, size_id, q, include_old, skip, limit)


@router.post("/upcs", response_model=SkuUpcOut, status_code=status.HTTP_201_CREATED)
def add_upc(data: SkuUpcIn, db: Session = Depends(get_db), user=Depends(_can_manage)):
    """Save a UPC as the item's active one; the previous one becomes old."""
    return crud.add_upc(db, data, user.id)


@router.put("/upcs/{upc_id}", response_model=SkuUpcOut)
def correct_upc(upc_id: int, data: SkuUpcUpdate, db: Session = Depends(get_db), user=Depends(_can_manage)):
    """Fix a typing mistake. To replace a UPC, add the new one instead."""
    return crud.correct_upc(db, upc_id, data, user.id)


# ── Pack ratios ─────────────────────────────────────────────────────────────

@router.get("/pack-ratios", response_model=List[PackRatioOut])
def list_ratios(
    client_id: Optional[int] = None,
    style_id: Optional[int] = None,
    include_off: bool = False,
    db: Session = Depends(get_db),
):
    return crud.list_ratios(db, client_id, style_id, include_off)


@router.post("/pack-ratios", response_model=PackRatioOut, status_code=status.HTTP_201_CREATED)
def create_ratio(data: PackRatioIn, db: Session = Depends(get_db), user=Depends(_can_manage)):
    return crud.create_ratio(db, data, user.id)


@router.put("/pack-ratios/{ratio_id}", response_model=PackRatioOut)
def update_ratio(ratio_id: int, data: PackRatioUpdate, db: Session = Depends(get_db)):
    return crud.update_ratio(db, ratio_id, data)
