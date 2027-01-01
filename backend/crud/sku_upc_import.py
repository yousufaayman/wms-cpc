"""UPC import from Excel (RMG item 5). One file = one client's UPCs.

1. `build_template`: a blank sheet (Style, Color, Size, UPC) with dropdowns
   from the live lists. The UPC column is text, so Excel keeps leading zeros.
2. `read_rows`: the uploaded sheet as plain rows. Nothing is checked or saved.
3. `check`: every row against the lists and the saved UPCs. An unknown name is
   an error until the user matches it to one of ours on the screen (`matches`);
   the import never creates a style, color or size.
4. `import_rows`: checks again, then saves every row or none.

Messages are codes the screen translates (`schemas.UpcImportMessage`).
"""
import io
from typing import Dict, List, Tuple

from fastapi import HTTPException, status
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy.orm import Session

from backend.crud import rmg_data
from backend.crud.accessory_item_import import _LISTS_SHEET, MAX_FILE_BYTES, _cell_text, _write_list
from backend.crud.analytics_export import _apply_direction, _to_bytes, _write_header
from backend.domains.rmg import upc as upc_rules
from backend.models import Client, SkuUpc
from backend.schemas import UpcImportIn

MAX_ROWS = 2000
COLUMNS = ("style", "color", "size", "upc")

_LABELS = {
    "en": {
        "sheet": "UPCs", "sheet_help": "Instructions",
        "style": "Style", "color": "Color", "size": "Size", "upc": "UPC",
        "help_title": "How to fill this sheet",
        "help": "One row per style, color and size. All four columns are required. "
                "Use one file per client, up to 2000 rows. "
                "Keep the UPC as text, so Excel doesn't remove the zero at the start.",
    },
    "ar": {
        "sheet": "أكواد UPC", "sheet_help": "التعليمات",
        "style": "الموديل", "color": "اللون", "size": "المقاس", "upc": "كود UPC",
        "help_title": "طريقة تعبئة الشيت",
        "help": "صف واحد لكل موديل ولون ومقاس. الأعمدة الأربعة مطلوبة. "
                "ملف واحد لكل عميل، حتى 2000 صف. "
                "اترك كود UPC كنص حتى لا يحذف إكسل الصفر في البداية.",
    },
}


def _bad(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def build_template(db: Session, lang: str) -> bytes:
    lb = _LABELS[lang]
    wb = Workbook()
    ws = wb.active
    ws.title = lb["sheet"]
    _apply_direction(ws, lang)
    _write_header(ws, 1, [f"{lb[c]} *" for c in COLUMNS])
    for letter in "ABCD":
        ws.column_dimensions[letter].width = 26
    ws.freeze_panes = "A2"
    for row in range(2, MAX_ROWS + 2):
        ws.cell(row=row, column=4).number_format = "@"  # text

    hidden = wb.create_sheet(_LISTS_SHEET)
    hidden.sheet_state = "hidden"
    lists = rmg_data.lists(db)
    for column, name in enumerate(("styles", "colors", "sizes"), start=1):
        values = [o["name"] for o in lists[name]]
        if not values:
            continue
        dv = DataValidation(type="list", formula1=_write_list(hidden, column, values), allow_blank=True)
        dv.showErrorMessage = False  # the buyer's own name can be typed and matched on upload
        ws.add_data_validation(dv)
        letter = "ABC"[column - 1]
        dv.add(f"{letter}2:{letter}{MAX_ROWS + 1}")

    help_ws = wb.create_sheet(lb["sheet_help"])
    _apply_direction(help_ws, lang)
    help_ws["A1"] = lb["help_title"]
    help_ws["A1"].font = Font(bold=True, size=13)
    help_ws["A2"] = lb["help"]
    help_ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    help_ws.column_dimensions["A"].width = 90
    return _to_bytes(wb)


def read_rows(content: bytes) -> List[dict]:
    if len(content) > MAX_FILE_BYTES:
        raise _bad("too_big")
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = list(wb.worksheets[0].iter_rows(max_col=len(COLUMNS), values_only=True))
    except Exception as exc:  # noqa: BLE001 - any unreadable file gets the same answer
        raise _bad("not_import_sheet") from exc
    header = [(_cell_text(v) or "").rstrip(" *").casefold() for v in (sheet[0] if sheet else ())]
    if header not in [[lb[c].casefold() for c in COLUMNS] for lb in _LABELS.values()]:
        raise _bad("not_import_sheet")
    rows = []
    for number, values in enumerate(sheet[1:], start=2):
        cells = [_cell_text(v) for v in values]
        if any(cells):
            rows.append({"row": number, **dict(zip(COLUMNS, cells))})
    if not rows:
        raise _bad("no_rows")
    if len(rows) > MAX_ROWS:
        raise _bad("too_many_rows")
    return rows


def _check(db: Session, data: UpcImportIn) -> Tuple[List[dict], List[tuple]]:
    """(checked rows, what to save for the rows without errors)."""
    rmg_data.require(db, Client, data.client_id)
    lists = rmg_data.lists(db)
    by_name: Dict[str, Dict[str, int]] = {}
    for field, name in (("style", "styles"), ("color", "colors"), ("size", "sizes")):
        ids = {o["id"] for o in lists[name]}
        by_name[field] = {
            # a name of ours always wins over a match picked by hand
            **{text.strip().casefold(): id_ for text, id_ in data.matches.get(field, {}).items() if id_ in ids},
            **{o["name"].strip().casefold(): o["id"] for o in lists[name]},
        }

    saved = db.query(SkuUpc).filter(SkuUpc.client_id == data.client_id).all()
    by_gtin = {u.gtin: u for u in saved}
    active = {rmg_data.sku_of(u): u for u in saved if u.active}
    seen_gtin: Dict[str, int] = {}
    seen_sku: Dict[tuple, int] = {}

    checked, ready = [], []
    for r in data.rows:
        errors, warnings, ids = [], [], []
        for field in ("style", "color", "size"):
            text = (getattr(r, field) or "").strip()
            id_ = by_name[field].get(text.casefold()) if text else None
            if id_ is None:
                errors.append({"code": "unknown", "field": field, "value": text} if text
                              else {"code": "required", "field": field})
            ids.append(id_)
        parsed = upc_rules.parse(r.upc)
        if parsed is None:
            errors.append({"code": "bad_upc" if r.upc else "required", "field": "upc"})
        else:
            if parsed.zero_restored:
                warnings.append({"code": "zero_restored", "field": "upc"})
            if not parsed.check_digit_ok:
                warnings.append({"code": "check_digit", "field": "upc"})

        sku = tuple(ids) if None not in ids else None
        # One row per item: with two UPCs for it we can't tell which is the active one.
        twin = (seen_sku.get(sku) if sku else None) or (seen_gtin.get(parsed.gtin) if parsed else None)
        if twin:
            errors.append({"code": "repeated", "row": twin})
        if sku:
            seen_sku.setdefault(sku, r.row)
        if parsed:
            seen_gtin.setdefault(parsed.gtin, r.row)

        existing = by_gtin.get(parsed.gtin) if parsed else None
        if existing is not None and sku and rmg_data.sku_of(existing) != sku:
            errors.append({"code": "upc_taken", "field": "upc"})
        current = active.get(sku) if sku else None
        if parsed and current is not None and current.gtin != parsed.gtin:
            warnings.append({"code": "replaces", "field": "upc", "value": current.upc})

        checked.append({**r.model_dump(), "errors": errors, "warnings": warnings})
        if not errors:
            ready.append((sku, parsed, existing))
    return checked, ready


def check(db: Session, data: UpcImportIn) -> dict:
    rows, ready = _check(db, data)
    return {"rows": rows, "ok_count": len(ready), "error_count": len(rows) - len(ready)}


def import_rows(db: Session, data: UpcImportIn, user_id: int) -> int:
    rows, ready = _check(db, data)
    if len(ready) != len(rows):
        raise _bad("has_errors")
    for sku, parsed, existing in ready:
        rmg_data.make_current(db, data.client_id, sku, parsed, user_id, existing)
    rmg_data.commit(db, "has_errors")
    return len(ready)
