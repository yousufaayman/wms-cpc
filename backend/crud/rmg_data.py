"""RMG Data page: UPCs, pack ratios and client settings (RMG item 5).

Rules:
- Each client + style + color + size has one active UPC. Saving another one
  switches the old one off; it is never deleted.
- A UPC belongs to one item per client for good, old ones included. Saving an
  old UPC again on the same item makes it the active one.
- A ratio has at least one line. Its lines either all name a color (the pack
  holds exactly those) or none does (one color, any color).

Problems are answered with a short code (`upc_taken`...) that the screen turns
into a sentence.
"""
from typing import List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from backend.domains.rmg import upc as upc_rules
from backend.domains.rmg.sizes import size_sort_key
from backend.models import Box, Client, Color, Model, PackRatio, PackRatioLine, Size, SkuUpc
from backend.schemas import PackRatioIn, PackRatioUpdate, SkuUpcIn, SkuUpcUpdate

Sku = Tuple[int, int, int]  # style, color, size


def _bad(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def require(db: Session, model, *ids: int) -> None:
    """404 unless every id exists in the list."""
    for id_ in set(ids):
        if db.get(model, id_) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{model.__name__} {id_} not found")


def commit(db: Session, conflict: str) -> None:
    """Commit; if someone saved the same thing at the same moment, say so."""
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _conflict(conflict) from exc


# ── Lists and client settings ───────────────────────────────────────────────

def lists(db: Session) -> dict:
    def options(rows):
        return [{"id": r.id, "name": r.name} for r in rows]

    sizes = sorted(db.query(Size).all(), key=lambda s: size_sort_key(s.size_value))
    return {
        "styles": options(db.query(Model).order_by(Model.model_name)),
        "colors": options(db.query(Color).order_by(Color.color_name)),
        "sizes": [{"id": s.size_id, "name": s.size_value} for s in sizes],
    }


def client_settings(db: Session) -> List[Client]:
    return db.query(Client).order_by(Client.client_name).all()


def set_client_settings(db: Session, client_id: int, verification_method: Optional[str]) -> Client:
    require(db, Client, client_id)
    client = db.get(Client, client_id)
    client.verification_method = verification_method
    db.commit()
    return client


# ── UPCs ────────────────────────────────────────────────────────────────────

def _upc_query(db: Session):
    return (
        db.query(SkuUpc, Client.client_name, Model.model_name, Color.color_name, Size.size_value)
        .join(Client, Client.client_id == SkuUpc.client_id)
        .join(Model, Model.model_id == SkuUpc.model_id)
        .join(Color, Color.color_id == SkuUpc.color_id)
        .join(Size, Size.size_id == SkuUpc.size_id)
    )


def _upc_out(row) -> dict:
    u, client, style, color, size = row
    return {
        "id": u.id, "client_id": u.client_id, "client_name": client,
        "style_id": u.model_id, "style_name": style,
        "color_id": u.color_id, "color_name": color,
        "size_id": u.size_id, "size_name": size,
        "upc": u.upc, "active": u.active, "check_digit_ok": upc_rules.check_digit_ok(u.upc),
    }


def list_upcs(
    db: Session, client_id: Optional[int], style_id: Optional[int], color_id: Optional[int],
    size_id: Optional[int], q: Optional[str], include_old: bool, skip: int, limit: int,
) -> dict:
    query = _upc_query(db)
    for column, value in (
        (SkuUpc.client_id, client_id), (SkuUpc.model_id, style_id),
        (SkuUpc.color_id, color_id), (SkuUpc.size_id, size_id),
    ):
        if value is not None:
            query = query.filter(column == value)
    if not include_old:
        query = query.filter(SkuUpc.active)
    for word in (q or "").split():
        # gtin: a 13-digit scan also finds the 12-digit UPC
        query = query.filter(or_(*(
            column.icontains(word, autoescape=True)
            for column in (SkuUpc.gtin, Model.model_name, Color.color_name, Size.size_value)
        )))
    total = query.count()
    rows = (
        query.order_by(Client.client_name, Model.model_name, Color.color_name, SkuUpc.size_id,
                       SkuUpc.active.desc(), SkuUpc.id.desc())
        .offset(skip).limit(limit).all()
    )
    return {"items": [_upc_out(r) for r in rows], "total": total}


def _get_upc_out(db: Session, upc_id: int) -> dict:
    return _upc_out(_upc_query(db).filter(SkuUpc.id == upc_id).one())


def _parse(text: str) -> upc_rules.Upc:
    parsed = upc_rules.parse(text)
    if parsed is None:
        raise _bad("bad_upc")
    return parsed


def find_by_gtin(db: Session, client_id: int, gtin: str) -> Optional[SkuUpc]:
    return db.query(SkuUpc).filter(SkuUpc.client_id == client_id, SkuUpc.gtin == gtin).first()


def sku_of(u: SkuUpc) -> Sku:
    return u.model_id, u.color_id, u.size_id


def make_current(
    db: Session, client_id: int, sku: Sku, parsed: upc_rules.Upc, user_id: int, row: Optional[SkuUpc],
) -> SkuUpc:
    """Make this UPC the item's active one and switch the previous one off.
    `row` = the saved UPC to use, or None for a new one. Doesn't commit."""
    style_id, color_id, size_id = sku
    current = (
        db.query(SkuUpc)
        .filter(SkuUpc.client_id == client_id, SkuUpc.model_id == style_id,
                SkuUpc.color_id == color_id, SkuUpc.size_id == size_id, SkuUpc.active)
        .with_for_update()
        .first()
    )
    if current is not None and current is not row:
        current.active = False
        db.flush()  # before the new one, or the database sees two active UPCs
    if row is None:
        row = SkuUpc(client_id=client_id, created_by=user_id)
        db.add(row)
    row.model_id, row.color_id, row.size_id = sku
    row.upc, row.gtin, row.active = parsed.upc, parsed.gtin, True
    return row


def add_upc(db: Session, data: SkuUpcIn, user_id: int) -> dict:
    parsed = _parse(data.upc)
    require(db, Client, data.client_id)
    require(db, Model, data.style_id)
    require(db, Color, data.color_id)
    require(db, Size, data.size_id)
    sku = (data.style_id, data.color_id, data.size_id)
    existing = find_by_gtin(db, data.client_id, parsed.gtin)
    if existing is not None and sku_of(existing) != sku:
        raise _conflict("upc_taken")
    row = make_current(db, data.client_id, sku, parsed, user_id, existing)
    commit(db, "upc_taken")
    return _get_upc_out(db, row.id)


def correct_upc(db: Session, upc_id: int, data: SkuUpcUpdate, user_id: int) -> dict:
    """Fix a typing mistake on a saved UPC. An old one stays old."""
    row = db.get(SkuUpc, upc_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="UPC not found")
    parsed = _parse(data.upc)
    require(db, Model, data.style_id)
    require(db, Color, data.color_id)
    require(db, Size, data.size_id)
    other = find_by_gtin(db, row.client_id, parsed.gtin)
    if other is not None and other is not row:
        raise _conflict("upc_taken")
    sku = (data.style_id, data.color_id, data.size_id)
    if row.active:
        make_current(db, row.client_id, sku, parsed, user_id, row)
    else:
        row.model_id, row.color_id, row.size_id = sku
        row.upc, row.gtin = parsed.upc, parsed.gtin
    commit(db, "upc_taken")
    return _get_upc_out(db, upc_id)


# ── Pack ratios ─────────────────────────────────────────────────────────────

def _ratio_out(r: PackRatio) -> dict:
    lines = sorted(
        r.lines, key=lambda l: (l.color.color_name if l.color else "", size_sort_key(l.size.size_value)),
    )
    return {
        "id": r.id, "client_id": r.client_id, "client_name": r.client.client_name,
        "style_id": r.model_id, "style_name": r.model.model_name,
        "ratio_code": r.ratio_code, "active": r.active,
        "pieces_per_set": sum(l.qty for l in lines),
        "lines": [
            {"color_id": l.color_id, "color_name": l.color.color_name if l.color else None,
             "size_id": l.size_id, "size_name": l.size.size_value, "qty": l.qty}
            for l in lines
        ],
    }


def list_ratios(db: Session, client_id: Optional[int], style_id: Optional[int], include_off: bool) -> List[dict]:
    query = (
        db.query(PackRatio)
        .join(PackRatio.client).join(PackRatio.model)
        .options(selectinload(PackRatio.client), selectinload(PackRatio.model))
    )
    if client_id is not None:
        query = query.filter(PackRatio.client_id == client_id)
    if style_id is not None:
        query = query.filter(PackRatio.model_id == style_id)
    if not include_off:
        query = query.filter(PackRatio.active)
    return [_ratio_out(r) for r in query.order_by(Client.client_name, Model.model_name, PackRatio.ratio_code)]


def _fill_ratio(db: Session, ratio: PackRatio, data: PackRatioUpdate) -> None:
    code = data.ratio_code.strip()
    if not code:
        raise _bad("ratio_code_required")
    if not data.lines:
        raise _bad("ratio_needs_size")
    keys = [(l.color_id, l.size_id) for l in data.lines]
    if len(set(keys)) != len(keys):
        raise _bad("ratio_line_repeated")
    colors = [l.color_id for l in data.lines if l.color_id is not None]
    if colors and len(colors) != len(data.lines):
        raise _bad("ratio_colors_mixed")
    require(db, Color, *colors)
    require(db, Size, *(l.size_id for l in data.lines))
    same_code = db.query(PackRatio.id).filter(
        PackRatio.client_id == ratio.client_id, PackRatio.model_id == ratio.model_id,
        func.lower(PackRatio.ratio_code) == code.lower(),
    )
    if ratio.id is not None:
        same_code = same_code.filter(PackRatio.id != ratio.id)
    if same_code.first():
        raise _conflict("ratio_code_exists")

    ratio.ratio_code, ratio.active = code, data.active
    # Keep the lines that stay, so an unchanged line isn't deleted and re-added.
    saved = {(l.color_id, l.size_id): l for l in ratio.lines}
    lines = []
    for l in data.lines:
        line = saved.get((l.color_id, l.size_id)) or PackRatioLine(color_id=l.color_id, size_id=l.size_id)
        line.qty = l.qty
        lines.append(line)
    ratio.lines = lines


def create_ratio(db: Session, data: PackRatioIn, user_id: int) -> dict:
    require(db, Client, data.client_id)
    require(db, Model, data.style_id)
    ratio = PackRatio(client_id=data.client_id, model_id=data.style_id, created_by=user_id)
    _fill_ratio(db, ratio, data)
    db.add(ratio)
    commit(db, "ratio_code_exists")
    return _ratio_out(ratio)


def update_ratio(db: Session, ratio_id: int, data: PackRatioUpdate) -> dict:
    """Client and style can't change. Once a carton uses the ratio its lines
    can't either, or the carton's contents would change with them."""
    ratio = db.get(PackRatio, ratio_id)
    if ratio is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pack ratio not found")
    saved = {(l.color_id, l.size_id, l.qty) for l in ratio.lines}
    if saved != {(l.color_id, l.size_id, l.qty) for l in data.lines} and (
        db.query(Box.id).filter(Box.pack_ratio_id == ratio_id).first()
    ):
        raise _conflict("ratio_in_use")
    _fill_ratio(db, ratio, data)
    commit(db, "ratio_code_exists")
    return _ratio_out(ratio)
