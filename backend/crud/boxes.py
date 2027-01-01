"""Reading cartons (RMG item 6). Cartons come from the PLM or an import, and
change only through specific actions (verify, move, ship...) of later items."""
from typing import List, Optional

from sqlalchemy.orm import Session, joinedload

from backend.domains.rmg.cartons import scan_rule
from backend.models import Box


def _query(db: Session):
    return db.query(Box).options(joinedload(Box.client), joinedload(Box.rack), joinedload(Box.job_order))


def to_out(box: Box) -> dict:
    """The carton's own columns plus the names and the scan rule (`schemas.BoxOut`)."""
    job_order = box.job_order
    return {
        **{c.key: getattr(box, c.key) for c in Box.__table__.columns},
        "client": box.client,
        "rack_code": box.rack.rack_code if box.rack else None,
        "job_order_number": job_order.job_order_number if job_order else None,
        "job_order_archived": bool(job_order and job_order.archived_at),
        "scan_rule": scan_rule(box),
    }


def get_box(db: Session, box_id: int) -> Optional[Box]:
    return _query(db).filter(Box.id == box_id).first()


def get_box_by_barcode(db: Session, barcode: str) -> Optional[Box]:
    return _query(db).filter(Box.barcode == barcode.strip()).first()


def get_boxes(
    db: Session, *, warehouse_id: Optional[int], status: Optional[str], owner: Optional[str],
    client_id: Optional[int], job_order_id: Optional[int], rack_id: Optional[int], skip: int, limit: int,
) -> List[Box]:
    query = _query(db)
    for column, value in (
        (Box.warehouse_id, warehouse_id), (Box.status, status), (Box.owner, owner),
        (Box.client_id, client_id), (Box.job_order_id, job_order_id), (Box.rack_id, rack_id),
    ):
        if value is not None:
            query = query.filter(column == value)
    return query.order_by(Box.id).offset(skip).limit(limit).all()
