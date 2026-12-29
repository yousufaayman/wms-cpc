"""Accessory items: the list/search, create (the server makes the code), edit,
and each item's own unit conversions.

Anyone with a WMS role can read; creating and editing needs
`manage_accessory_items`. The whole router is off (404) while
FEATURE_ACCESSORIES is off (see api.py). Items are never deleted: send
`active: false` to switch one off.

Search (item 11): the list takes a quick search `q` (each word found
somewhere) plus advanced filters that all must match (see
`schemas.AccessoryItemSearch`), paging and sort. `/similar` lists look-alike
items for the New item warning.

References (item 9): each item carries client/supplier codes. A new item needs
at least one; `/refs/lookup` tells a form whether a code is already taken.

Templates + variants (item 10): `/{id}/fields` are a template's variable lines
(adding the first one makes the item a template); `/{id}/variants` lists and
creates its variants; `/{id}/variants/check` tells the form whether a
combination already exists. A variant is edited with the normal PATCH
(`variable_values`, color, size).

Excel import (item 35, `manage_accessory_items`): `GET /import/template`
(blank sheet), `POST /import/preview` (upload, check every row, save
nothing), `POST /import/confirm` (same file; creates every row or none),
`GET /import/result?ids=` (the created items with their codes). Rules in
`crud/accessory_item_import.py`.

Merge duplicates (item 23, admin only): `GET /{id}/merge-preview?keep_item_id=`
says what merging item `id` into the kept item would move and what blocks
it; `POST /{id}/merge` does it (rules in `domains/accessories/item_merge.py`).

Count by weight (item 32): `count_by_weight` / `weight_tolerance_pct` on the
item (the tolerance is admin only); `GET /{id}/weight-samples` = its reference
samples, newest first; `POST /{id}/weight-samples` weighs a new one
(`receive_accessories`). Rules in `domains/accessories/weighing.py`.
"""
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from backend import models
from backend.api.v1.endpoints.analytics import _LANG_PATTERN, _xlsx_response
from backend.core.authz import PERM_MANAGE_ACCESSORY_ITEMS, PERM_RECEIVE_ACCESSORIES, ensure_admin
from backend.core.deps import get_db, require_permission
from backend.crud import accessory_item_import as item_import
from backend.crud import accessory_items as crud
from backend.domains.accessories import item_merge, uom, weighing
from backend.schemas import (
    AccessoryItem,
    AccessoryItemCreate,
    AccessoryItemField,
    AccessoryItemFieldCreate,
    AccessoryItemFieldUpdate,
    AccessoryImportCreated,
    AccessoryImportPreview,
    AccessoryItemMergeIn,
    AccessoryItemMergeOut,
    AccessoryItemMergePreview,
    AccessoryItemPage,
    AccessoryItemRef,
    AccessoryItemRefIn,
    AccessoryItemRefUpdate,
    AccessoryItemSearch,
    AccessoryItemUnit,
    AccessoryItemUpdate,
    AccessoryVariantCreate,
    AccessoryWeightSample,
    AccessoryWeightSampleIn,
    UomConversion,
    UomConversionCreate,
)

router = APIRouter()
_can_manage = require_permission(PERM_MANAGE_ACCESSORY_ITEMS)


# ── Excel import (item 35) ──────────────────────────────────────────────────

@router.get("/import/template")
def import_template(
    lang: str = Query("en", pattern=_LANG_PATTERN), db: Session = Depends(get_db), _user=Depends(_can_manage),
):
    return _xlsx_response(item_import.build_template(db, lang), f"accessory-items-import_{lang}.xlsx")


@router.post("/import/preview", response_model=AccessoryImportPreview)
async def import_preview(file: UploadFile = File(...), db: Session = Depends(get_db), _user=Depends(_can_manage)):
    return item_import.preview(db, await file.read())


@router.post("/import/confirm", response_model=List[AccessoryImportCreated], status_code=status.HTTP_201_CREATED)
async def import_confirm(file: UploadFile = File(...), db: Session = Depends(get_db), user=Depends(_can_manage)):
    return item_import.create_all(db, await file.read(), user.id)


@router.get("/import/result")
def import_result(
    ids: List[int] = Query(..., max_length=item_import.MAX_ROWS),
    lang: str = Query("en", pattern=_LANG_PATTERN),
    db: Session = Depends(get_db),
    _user=Depends(_can_manage),
):
    return _xlsx_response(item_import.build_result(db, ids, lang), f"accessory-items-created_{lang}.xlsx")


@router.get("/", response_model=AccessoryItemPage)
def list_items(search: Annotated[AccessoryItemSearch, Query()], db: Session = Depends(get_db)):
    """Quick search + advanced filters + paging; see `AccessoryItemSearch`.
    A template line filter is `?line=po_number:451` (repeat for several)."""
    items, total = crud.list_items(db, search)
    return {"items": items, "total": total}


@router.get("/similar", response_model=List[AccessoryItem])
def similar_items(
    category_id: int,
    description: str,
    client_id: Optional[int] = None,
    color: Optional[str] = None,
    size: Optional[str] = None,
    exclude_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    """Items that look like the same trim (same category + client, same
    description / color / size ignoring case, spaces and - . / _). The form
    only warns: look-alikes can still be saved."""
    return crud.find_similar(db, category_id, client_id, description, color, size, exclude_id)


@router.get("/refs/lookup", response_model=Optional[AccessoryItem])
def lookup_ref(
    code: str,
    client_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    """The item that already carries this client's / supplier's code, or null.
    Codes are compared ignoring case, spaces and - . / _"""
    ref = crud.find_ref(db, code, client_id=client_id, supplier_id=supplier_id)
    return ref.item if ref else None


@router.get("/{item_id}", response_model=AccessoryItem)
def get_item(item_id: int, db: Session = Depends(get_db)):
    return crud.get_item_or_404(db, item_id)


@router.post("/", response_model=AccessoryItem, status_code=status.HTTP_201_CREATED)
def create_item(payload: AccessoryItemCreate, db: Session = Depends(get_db), user=Depends(_can_manage)):
    if payload.weight_tolerance_pct is not None:
        ensure_admin(db, user)  # item 32: the tolerance is admin only
    return crud.create_item(db, payload, user_id=user.id)


@router.patch("/{item_id}", response_model=AccessoryItem)
def update_item(item_id: int, payload: AccessoryItemUpdate, db: Session = Depends(get_db), user=Depends(_can_manage)):
    if "weight_tolerance_pct" in payload.model_fields_set:
        current = crud.get_item_or_404(db, item_id).weight_tolerance_pct
        if payload.weight_tolerance_pct != current:
            ensure_admin(db, user)  # item 32: the tolerance is admin only
    return crud.update_item(db, item_id, payload)


@router.get("/{item_id}/weight-samples", response_model=List[AccessoryWeightSample])
def list_weight_samples(item_id: int, db: Session = Depends(get_db)):
    """Item 32: reference samples, newest first (the first is the reference)."""
    crud.get_item_or_404(db, item_id)
    return weighing.samples(db, item_id)


@router.post("/{item_id}/weight-samples", response_model=AccessoryWeightSample, status_code=status.HTTP_201_CREATED)
def add_weight_sample(item_id: int, payload: AccessoryWeightSampleIn, db: Session = Depends(get_db),
                      user=Depends(require_permission(PERM_RECEIVE_ACCESSORIES))):
    """Item 32: weigh a new reference sample; the login is who measured it."""
    item = crud.get_item_or_404(db, item_id)
    sample = weighing.add_sample(db, user.id, item, payload.sample_qty, payload.sample_weight_kg, payload.note)
    db.commit()
    db.refresh(sample)
    return sample


@router.get("/{item_id}/units", response_model=List[AccessoryItemUnit])
def list_item_units(item_id: int, db: Session = Depends(get_db)):
    """Units a quantity of this item can be typed in (base unit first), with
    how many base units one of each is. For quantity boxes (item 15+)."""
    item = crud.get_item_or_404(db, item_id)
    return [
        AccessoryItemUnit(
            uom_id=u.id, code=u.code, name_en=u.name_en, name_ar=u.name_ar,
            allows_decimals=u.allows_decimals, factor=f, is_base=(u.id == item.base_uom_id),
        )
        for u, f in uom.item_units(db, item)
    ]


@router.get("/{item_id}/conversions", response_model=List[UomConversion])
def list_item_conversions(item_id: int, db: Session = Depends(get_db)):
    return crud.list_item_conversions(db, item_id)


@router.post("/{item_id}/conversions", response_model=UomConversion, status_code=status.HTTP_201_CREATED)
def create_item_conversion(
    item_id: int, payload: UomConversionCreate, db: Session = Depends(get_db), _user=Depends(_can_manage)
):
    return crud.create_item_conversion(db, item_id, payload)


@router.delete("/{item_id}/conversions/{conversion_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item_conversion(
    item_id: int, conversion_id: int, db: Session = Depends(get_db), _user=Depends(_can_manage)
):
    crud.delete_item_conversion(db, item_id, conversion_id)


@router.get("/{item_id}/refs", response_model=List[AccessoryItemRef])
def list_refs(item_id: int, db: Session = Depends(get_db)):
    return crud.list_refs(db, item_id)


@router.post("/{item_id}/refs", response_model=AccessoryItemRef, status_code=status.HTTP_201_CREATED)
def add_ref(item_id: int, payload: AccessoryItemRefIn, db: Session = Depends(get_db), user=Depends(_can_manage)):
    return crud.add_ref(db, item_id, payload, user_id=user.id)


@router.patch("/{item_id}/refs/{ref_id}", response_model=AccessoryItemRef)
def update_ref(
    item_id: int, ref_id: int, payload: AccessoryItemRefUpdate, db: Session = Depends(get_db), _user=Depends(_can_manage)
):
    return crud.update_ref(db, item_id, ref_id, payload)


@router.delete("/{item_id}/refs/{ref_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_ref(item_id: int, ref_id: int, db: Session = Depends(get_db), _user=Depends(_can_manage)):
    crud.delete_ref(db, item_id, ref_id)


@router.get("/{item_id}/fields", response_model=List[AccessoryItemField])
def list_fields(item_id: int, db: Session = Depends(get_db)):
    return crud.list_fields(db, item_id)


@router.post("/{item_id}/fields", response_model=AccessoryItemField, status_code=status.HTTP_201_CREATED)
def add_field(item_id: int, payload: AccessoryItemFieldCreate, db: Session = Depends(get_db), _user=Depends(_can_manage)):
    return crud.add_field(db, item_id, payload)


@router.patch("/{item_id}/fields/{field_id}", response_model=AccessoryItemField)
def update_field(
    item_id: int, field_id: int, payload: AccessoryItemFieldUpdate, db: Session = Depends(get_db), _user=Depends(_can_manage)
):
    return crud.update_field(db, item_id, field_id, payload)


@router.delete("/{item_id}/fields/{field_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_field(item_id: int, field_id: int, db: Session = Depends(get_db), _user=Depends(_can_manage)):
    crud.delete_field(db, item_id, field_id)


@router.get("/{item_id}/variants", response_model=List[AccessoryItem])
def list_variants(item_id: int, active_only: bool = False, db: Session = Depends(get_db)):
    return crud.list_variants(db, item_id, active_only=active_only)


@router.post("/{item_id}/variants/check", response_model=Optional[AccessoryItem])
def check_variant(item_id: int, payload: AccessoryVariantCreate, db: Session = Depends(get_db)):
    """The variant that already has this combination, or null. Saves nothing."""
    return crud.check_variant(db, item_id, payload)


@router.post("/{item_id}/variants", response_model=AccessoryItem, status_code=status.HTTP_201_CREATED)
def create_variant(
    item_id: int, payload: AccessoryVariantCreate, db: Session = Depends(get_db), user=Depends(_can_manage)
):
    return crud.create_variant(db, item_id, payload, user_id=user.id)


# ── Merge duplicates (item 23, admin) ───────────────────────────────────────

def _preview_out(p: item_merge.MergePreview) -> dict:
    return {
        "duplicate": p.duplicate, "keep": p.keep, "packs": p.packs, "total": p.total, "refs": p.refs,
        "delivery_lines": len(p.delivery_lines), "conversions": len(p.conversions),
        "category_differs": p.category_differs, "blockers": p.blockers,
    }


@router.get("/{item_id}/merge-preview", response_model=AccessoryItemMergePreview)
def merge_preview(
    item_id: int, keep_item_id: int = Query(...), db: Session = Depends(get_db),
    current_user: models.User = Depends(_can_manage),
):
    ensure_admin(db, current_user)
    return _preview_out(item_merge.preview(db, item_id, keep_item_id))


@router.post("/{item_id}/merge", response_model=AccessoryItemMergeOut)
def merge_item(
    item_id: int, payload: AccessoryItemMergeIn, db: Session = Depends(get_db),
    current_user: models.User = Depends(_can_manage),
):
    ensure_admin(db, current_user)
    _p, posting, new_packs = item_merge.merge(db, current_user.id, item_id, payload.keep_item_id, payload.reason)
    db.commit()
    for pack in new_packs:
        db.refresh(pack)
    return {
        "posting_id": posting.id if posting is not None else None,
        "item": crud.get_item_or_404(db, item_id),
        "new_packs": new_packs,
    }
