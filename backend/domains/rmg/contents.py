"""Filling a carton's contents (RMG item 7).

The one place that writes `wms.box_contents`: the Excel import uses it, and the
PLM should too. Nothing is committed here; the caller does that.

- Solid and mixed cartons are given their lines (`set_lines`).
- Ratio cartons are given sets per color and the lines are calculated
  (`set_ratio_lines`): pieces = pieces in the ratio x sets.

A refused carton raises `ContentsError` with a short code for the caller to
turn into a sentence.
"""
from typing import Dict, List, NamedTuple, Optional

from sqlalchemy.orm import Session

from backend.domains.rmg import upc as upc_rules
from backend.domains.rmg.cartons import EXPECTED
from backend.models import Box, BoxContent, PackRatio, SkuUpc


class ContentsError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Line(NamedTuple):
    model_id: int
    color_id: int
    size_id: int
    piece_count: int
    upc: Optional[str] = None


def set_lines(db: Session, carton: Box, lines: List[Line]) -> None:
    """Replace the contents of a solid or mixed carton."""
    _lock(db, carton)
    if carton.packing_mode == "ratio":
        raise ContentsError("ratio_lines_are_calculated")
    lines = [line._replace(upc=_checked_upc(db, carton, line)) for line in lines]
    items = {line[:3] for line in lines}
    if not lines:
        raise ContentsError("no_lines")
    if any(line.piece_count < 1 for line in lines):
        raise ContentsError("bad_quantity")
    if carton.packing_mode == "solid" and len(items) > 1:
        raise ContentsError("solid_one_item")
    if len({(line[:3], _gtin(line.upc)) for line in lines}) < len(lines):
        raise ContentsError("item_twice")
    if len(items) < len(lines) and carton.owner != "company":
        raise ContentsError("upcs_mixed")
    _replace(db, carton, lines)


def set_ratio_lines(db: Session, carton: Box, sets_by_color: Optional[Dict[int, int]] = None) -> None:
    """Calculate the contents of a ratio carton.

    `sets_by_color` ({color id: sets}) is needed when the ratio names no
    colors, and refused when it does. Each line gets today's active UPC: an
    assumption, nobody has scanned the pieces.
    """
    _lock(db, carton)
    if carton.packing_mode != "ratio":
        raise ContentsError("not_a_ratio_carton")
    ratio = db.get(PackRatio, carton.pack_ratio_id)
    if carton.client_id is not None and ratio.client_id != carton.client_id:
        raise ContentsError("ratio_other_client")

    if all(rl.color_id is not None for rl in ratio.lines):
        if sets_by_color:
            raise ContentsError("ratio_has_colors")
        pieces = [(rl.color_id, rl.size_id, rl.qty * carton.sets_count) for rl in ratio.lines]
    else:
        if not sets_by_color:
            raise ContentsError("sets_per_color_missing")
        if min(sets_by_color.values()) < 1:
            raise ContentsError("bad_quantity")
        if sum(sets_by_color.values()) != carton.sets_count:
            raise ContentsError("sets_dont_add_up")
        pieces = [(color_id, rl.size_id, rl.qty * sets)
                  for color_id, sets in sets_by_color.items() for rl in ratio.lines]

    active = {
        (u.color_id, u.size_id): u.upc
        for u in db.query(SkuUpc).filter_by(client_id=ratio.client_id, model_id=ratio.model_id, active=True)
    }
    _replace(db, carton, [
        Line(ratio.model_id, color_id, size_id, qty, active.get((color_id, size_id)))
        for color_id, size_id, qty in pieces
    ])


def _lock(db: Session, carton: Box) -> None:
    """Contents change only before the carton arrives. The row lock stops it
    from being received at the same moment."""
    db.flush()
    db.refresh(carton, with_for_update=True)
    if carton.status != EXPECTED:
        raise ContentsError("carton_arrived")


def _gtin(upc: Optional[str]) -> Optional[str]:
    return upc.zfill(14) if upc else None


def _checked_upc(db: Session, carton: Box, line: Line) -> Optional[str]:
    """The line's UPC, cleaned. Old and unknown UPCs are kept as declared: the
    verification station is what stops them. One that belongs to another item
    is refused."""
    if not (line.upc or "").strip():
        return None
    parsed = upc_rules.parse(line.upc)
    if parsed is None:
        raise ContentsError("bad_upc")
    known = db.query(SkuUpc).filter_by(client_id=carton.client_id, gtin=parsed.gtin).first()
    if known is None:
        return parsed.upc
    if (known.model_id, known.color_id, known.size_id) != line[:3]:
        raise ContentsError("upc_other_item")
    return known.upc


def _replace(db: Session, carton: Box, lines: List[Line]) -> None:
    db.query(BoxContent).filter(BoxContent.box_id == carton.id).delete()
    db.add_all(BoxContent(box_id=carton.id, **line._asdict()) for line in lines)
    db.flush()
    db.expire(carton, ["contents"])
