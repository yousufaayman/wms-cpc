from typing import Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import models, schemas
from ...core.config import settings
from ...crud import warehouse_racks, warehouses

# What can point at a warehouse: (key shown to the admin, model, its warehouse
# column). A warehouse any of these uses is "in use": it can't be deleted or
# change type (its rolls / packs / documents would end up in the wrong kind
# of warehouse). Keep in step with the FKs to wms.warehouses.
_USES = (
    ("racks", models.WarehouseRack, "warehouse_id"),
    ("dyed_rolls", models.DyedFabricRoll, "warehouse_id"),
    ("undyed_rolls", models.UndyedFabricRoll, "warehouse_id"),
    ("packs", models.AccessoryPack, "warehouse_id"),
    ("cartons", models.Box, "warehouse_id"),
    ("tools", models.ReturnableUnit, "warehouse_id"),
    ("supplier_receipts", models.SupplierReceipt, "source_warehouse_id"),
    ("internal_receipts", models.InternalReceipt, "source_warehouse_id"),
    ("external_receipts", models.ExternalReceipt, "source_warehouse_id"),
    ("expected_deliveries", models.ExpectedDelivery, "warehouse_id"),
    ("needle_exchanges", models.NeedleExchange, "warehouse_id"),
    ("stock_counts", models.StockCount, "warehouse_id"),
)


def usage(db: Session, warehouse_ids: Optional[List[int]] = None) -> Dict[int, Dict[str, int]]:
    """Per warehouse: how many rows of each kind use it (only kinds above 0)."""
    out: Dict[int, Dict[str, int]] = {}
    for key, model, column in _USES:
        col = getattr(model, column)
        q = select(col, func.count()).where(col.is_not(None)).group_by(col)
        if warehouse_ids is not None:
            q = q.where(col.in_(warehouse_ids))
        for warehouse_id, count in db.execute(q).all():
            out.setdefault(warehouse_id, {})[key] = count
    return out


def admin_list(db: Session) -> List[dict]:
    """Every warehouse with its rack count and what uses it (management page)."""
    rows = list(db.scalars(select(models.Warehouse).order_by(models.Warehouse.name)))
    used = usage(db)
    return [
        {"id": w.id, "name": w.name, "type": w.type, "racks": used.get(w.id, {}).get("racks", 0),
         "usage": used.get(w.id, {}), "in_use": bool(used.get(w.id))}
        for w in rows
    ]


def _ensure_not_in_use(db: Session, warehouse_id: int, action: str) -> None:
    used = usage(db, [warehouse_id]).get(warehouse_id)
    if used:
        what = ", ".join(f"{count} {key.replace('_', ' ')}" for key, count in used.items())
        raise HTTPException(status_code=400, detail=f"This warehouse is in use ({what}): it can't {action}")


def _clean_name(name: Optional[str]) -> Optional[str]:
    if name is None:
        return None
    name = name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Enter a warehouse name")
    return name


def _ensure_type_allowed(warehouse_type) -> None:
    """An Accessory / RMG warehouse only while its feature is on."""
    name = getattr(warehouse_type, "value", warehouse_type)
    feature = {"Accessory": "accessories", "RMG": "rmg"}.get(name)
    if feature and not settings.features_enabled()[feature]:
        raise HTTPException(status_code=400, detail=f"{name} warehouses are switched off")


def create_warehouse(db: Session, warehouse_in: schemas.WarehouseCreate) -> models.Warehouse:
    warehouse_in = warehouse_in.model_copy(update={"name": _clean_name(warehouse_in.name)})
    _ensure_type_allowed(warehouse_in.type)
    existing = warehouses.get_warehouse_by_name(db, name=warehouse_in.name)
    if existing:
        raise HTTPException(status_code=400, detail="A warehouse with this name already exists.")
    return warehouses.create_warehouse(db=db, obj_in=warehouse_in)


def list_warehouses(db: Session, skip: int = 0, limit: int = 100) -> List[models.Warehouse]:
    return warehouses.get_warehouses(db, skip=skip, limit=limit)


def get_warehouse(db: Session, warehouse_id: int) -> models.Warehouse:
    warehouse = warehouses.get_warehouse(db=db, id=warehouse_id)
    if not warehouse:
        raise HTTPException(status_code=404, detail="Warehouse not found")
    return warehouse


def update_warehouse(
    db: Session, warehouse_id: int, warehouse_in: schemas.WarehouseUpdate
) -> models.Warehouse:
    warehouse = get_warehouse(db, warehouse_id)
    if warehouse_in.name is not None:
        warehouse_in = warehouse_in.model_copy(update={"name": _clean_name(warehouse_in.name)})
    if warehouse_in.type is not None and warehouse_in.type != warehouse.type:
        _ensure_type_allowed(warehouse_in.type)
        _ensure_not_in_use(db, warehouse_id, "change type")
    if warehouse_in.name and warehouse_in.name != warehouse.name:
        existing = warehouses.get_warehouse_by_name(db, name=warehouse_in.name)
        if existing:
            raise HTTPException(status_code=400, detail="A warehouse with this name already exists.")
    return warehouses.update_warehouse(db=db, db_obj=warehouse, obj_in=warehouse_in)


def delete_warehouse(db: Session, warehouse_id: int) -> models.Warehouse:
    get_warehouse(db, warehouse_id)
    _ensure_not_in_use(db, warehouse_id, "be deleted")
    return warehouses.delete_warehouse(db=db, id=warehouse_id)


def list_warehouse_racks(
    db: Session, skip: int = 0, limit: int = 100, warehouse_id: Optional[int] = None
) -> List[models.WarehouseRack]:
    if warehouse_id:
        return warehouse_racks.get_warehouse_racks_by_warehouse(
            db, warehouse_id=warehouse_id, skip=skip, limit=limit
        )
    return warehouse_racks.get_warehouse_racks(db, skip=skip, limit=limit)


def get_warehouse_rack(db: Session, rack_id: int) -> models.WarehouseRack:
    rack = warehouse_racks.get_warehouse_rack(db, id=rack_id)
    if rack is None:
        raise HTTPException(status_code=404, detail="Warehouse rack not found")
    return rack


def create_warehouse_rack(
    db: Session, rack_in: schemas.WarehouseRackCreate
) -> models.WarehouseRack:
    get_warehouse(db, rack_in.warehouse_id)
    existing = warehouse_racks.get_warehouse_rack_by_code(
        db, warehouse_id=rack_in.warehouse_id, rack_code=rack_in.rack_code
    )
    if existing:
        raise HTTPException(status_code=400, detail="Rack code already exists in this warehouse")
    return warehouse_racks.create_warehouse_rack(db=db, obj_in=rack_in)


def update_warehouse_rack(
    db: Session, rack_id: int, rack_in: schemas.WarehouseRackUpdate
) -> models.WarehouseRack:
    rack = get_warehouse_rack(db, rack_id)
    if rack_in.warehouse_id is not None:
        get_warehouse(db, rack_in.warehouse_id)
    if rack_in.rack_code is not None:
        warehouse_id = rack_in.warehouse_id if rack_in.warehouse_id is not None else rack.warehouse_id
        existing = warehouse_racks.get_warehouse_rack_by_code(
            db, warehouse_id=warehouse_id, rack_code=rack_in.rack_code
        )
        if existing and existing.id != rack_id:
            raise HTTPException(status_code=400, detail="Rack code already exists in this warehouse")
    return warehouse_racks.update_warehouse_rack(db=db, db_obj=rack, obj_in=rack_in)


def delete_warehouse_rack(db: Session, rack_id: int) -> models.WarehouseRack:
    get_warehouse_rack(db, rack_id)
    return warehouse_racks.delete_warehouse_rack(db=db, id=rack_id)
