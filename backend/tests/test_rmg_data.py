"""RMG item 5: UPCs, pack ratios and client settings.

What these tests prove:
1. UPC rules: cleaning, check digit, a lost leading zero, a number Excel mangled
2. one active UPC per item: a new one switches the old one off, an old one
   can't go to another item, and can become active again on its own item
3. Excel import: blank sheet, every error blocks, names matched by hand,
   replaces the active UPC, all or nothing, never creates a style/color/size
4. ratios: any color or by size and color, total, and every refusal
5. client settings, permissions and the feature flag
"""
import io
import itertools

import pytest
from openpyxl import Workbook, load_workbook

from backend import models
from backend.core.config import settings
from backend.domains.rmg import upc
from backend.domains.rmg.sizes import size_sort_key

BASE = "/api/v1/rmg-data"
UPC_A, UPC_B, UPC_C = "036000291452", "012345678905", "614141000036"
_seq = itertools.count(1)


@pytest.fixture(autouse=True)
def rmg_on(monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_RMG", True)


@pytest.fixture
def s(db):
    n = next(_seq)
    rows = dict(
        client=models.Client(client_name=f"RMG Client {n}", client_code=f"R{n}"),
        other=models.Client(client_name=f"RMG Other {n}", client_code=f"O{n}"),
        style=models.Model(model_name=f"RMG-ST-{n}"),
        navy=models.Color(color_name=f"RMG Navy Blue {n}"),
        black=models.Color(color_name=f"RMG Black {n}"),
        small=models.Size(size_value=f"RMG S {n}"),
        large=models.Size(size_value=f"RMG L {n}"),
    )
    db.add_all(rows.values())
    db.flush()
    return rows


@pytest.fixture
def h(auth_headers):
    return auth_headers(role="W_Manager")


def _body(s, code, size="small", color="navy", client="client"):
    return {"client_id": s[client].id, "style_id": s["style"].id, "color_id": s[color].id,
            "size_id": s[size].id, "upc": code}


def _all(client, h, s):
    r = client.get(f"{BASE}/upcs", params={"client_id": s["client"].id, "include_old": True}, headers=h)
    return {u["upc"]: u["active"] for u in r.json()["items"]}


# ── UPC rules ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,expected", [
    (UPC_A, (UPC_A, True, False)),
    (" 0360-0029 1452 ", (UPC_A, True, False)),
    ("36000291452", (UPC_A, True, True)),  # Excel dropped the zero
    ("036000291453", ("036000291453", False, False)),  # wrong check digit: allowed, flagged
    ("36000291453", ("36000291453", False, False)),  # can't prove a lost zero
])
def test_parse(text, expected):
    u = upc.parse(text)
    assert (u.upc, u.check_digit_ok, u.zero_restored) == expected
    assert u.gtin == u.upc.zfill(14)


@pytest.mark.parametrize("text", [None, "", "1.23457E+11", "ABC036000291", "123456", "0" * 12, "1" * 15, "٠٣٦٠٠٠٢٩١٤٥٢"])
def test_parse_refuses(text):
    assert upc.parse(text) is None


def test_size_order():
    sizes = ["10", "2XL", "L", "8", "XXXL", "XS", "M", "One Size", "XL", "S", "90/100", "XXS"]
    assert sorted(sizes, key=size_sort_key) == [
        "XXS", "XS", "S", "M", "L", "XL", "2XL", "XXXL", "8", "10", "90/100", "One Size"]


# ── One active UPC ──────────────────────────────────────────────────────────

def test_new_upc_replaces_the_active_one(client, h, s):
    first = client.post(f"{BASE}/upcs", json=_body(s, UPC_A), headers=h)
    assert first.status_code == 201, first.text
    assert client.post(f"{BASE}/upcs", json=_body(s, UPC_B), headers=h).status_code == 201
    assert _all(client, h, s) == {UPC_A: False, UPC_B: True}
    # an old UPC can't go to another item, also when written with 13 digits
    r = client.post(f"{BASE}/upcs", json=_body(s, "0" + UPC_A, size="large"), headers=h)
    assert r.status_code == 409 and r.json()["detail"] == "upc_taken"
    # but it can come back on its own item
    again = client.post(f"{BASE}/upcs", json=_body(s, UPC_A), headers=h)
    assert again.status_code == 201 and again.json()["id"] == first.json()["id"]
    assert _all(client, h, s) == {UPC_A: True, UPC_B: False}
    # another client may use the same number
    assert client.post(f"{BASE}/upcs", json=_body(s, UPC_A, client="other"), headers=h).status_code == 201


def test_correct_a_upc(client, h, s):
    a = client.post(f"{BASE}/upcs", json=_body(s, UPC_A), headers=h).json()
    client.post(f"{BASE}/upcs", json=_body(s, UPC_B, size="large"), headers=h)
    fix = {k: v for k, v in _body(s, UPC_C).items() if k != "client_id"}
    r = client.put(f"{BASE}/upcs/{a['id']}", json=fix, headers=h)
    assert r.status_code == 200 and _all(client, h, s) == {UPC_C: True, UPC_B: True}
    assert client.put(f"{BASE}/upcs/{a['id']}", json={**fix, "upc": UPC_B}, headers=h).status_code == 409
    # moved to the size that has an active one: that one becomes old
    moved = client.put(f"{BASE}/upcs/{a['id']}", json={**fix, "size_id": s["large"].id}, headers=h)
    assert moved.status_code == 200 and _all(client, h, s) == {UPC_C: True, UPC_B: False}
    # correcting an old one leaves it old
    old = client.get(f"{BASE}/upcs", params={"q": UPC_B, "include_old": True, "client_id": s["client"].id}, headers=h).json()["items"][0]
    client.put(f"{BASE}/upcs/{old['id']}", json={**fix, "upc": UPC_A, "size_id": s["large"].id}, headers=h)
    assert _all(client, h, s) == {UPC_C: True, UPC_A: False}


def test_search_and_bad_input(client, h, s):
    client.post(f"{BASE}/upcs", json=_body(s, UPC_A), headers=h)
    for q in (UPC_A, "0" + UPC_A, s["style"].name, "navy " + UPC_A[3:8]):
        r = client.get(f"{BASE}/upcs", params={"q": q, "client_id": s["client"].id}, headers=h).json()
        assert r["total"] == 1, q
    assert client.post(f"{BASE}/upcs", json=_body(s, "12"), headers=h).json()["detail"] == "bad_upc"
    assert client.post(f"{BASE}/upcs", json={**_body(s, UPC_B), "size_id": 99999999}, headers=h).status_code == 404


# ── Import ──────────────────────────────────────────────────────────────────

def _read(client, h, s, *rows, header=("Style *", "Color *", "Size *", "UPC *")):
    wb = Workbook()
    for r in (header, *rows):
        wb.active.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return client.post(f"{BASE}/upcs/import/read", params={"client_id": s["client"].id},
                       files={"file": ("u.xlsx", buf.getvalue())}, headers=h)


def _rows(result):
    return [{k: r[k] for k in ("row", "style", "color", "size", "upc")} for r in result["rows"]]


@pytest.mark.parametrize("lang,first", [("en", "Style *"), ("ar", "الموديل *")])
def test_blank_sheet_can_be_filled_and_read(client, h, s, lang, first):
    r = client.get(f"{BASE}/upcs/import/template", params={"lang": lang}, headers=h)
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb.worksheets[0]
    assert ws["A1"].value == first and ws["D2"].number_format == "@"
    assert len(ws.data_validations.dataValidation) == 3
    for cell, value in zip("ABCD", (s["style"].name, s["navy"].name, s["small"].value, UPC_A)):
        ws[f"{cell}2"] = value
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post(f"{BASE}/upcs/import/read", params={"client_id": s["client"].id},
                    files={"file": ("u.xlsx", buf.getvalue())}, headers=h)
    assert r.status_code == 200 and r.json()["ok_count"] == 1 and r.json()["error_count"] == 0, r.text


def test_import_with_names_matched_by_hand(client, h, s, db):
    client.post(f"{BASE}/upcs", json=_body(s, UPC_B), headers=h)
    counts = [db.query(m).count() for m in (models.Model, models.Color, models.Size)]
    style = s["style"].name.lower()
    got = _read(client, h, s,
                (style, "NAVY", s["small"].value, 36000291452),  # a number: the zero is gone
                (style, "NAVY", s["large"].value, UPC_C)).json()
    assert got["error_count"] == 2
    assert got["rows"][0]["errors"] == [{"code": "unknown", "field": "color", "value": "NAVY", "row": None}]
    body = {"client_id": s["client"].id, "rows": _rows(got)}
    assert client.post(f"{BASE}/upcs/import/confirm", json=body, headers=h).json()["detail"] == "has_errors"
    body["matches"] = {"color": {"NAVY": s["navy"].id}}
    checked = client.post(f"{BASE}/upcs/import/check", json=body, headers=h).json()
    assert checked["error_count"] == 0
    assert [w["code"] for w in checked["rows"][0]["warnings"]] == ["zero_restored", "replaces"]
    assert checked["rows"][0]["warnings"][1]["value"] == UPC_B
    done = client.post(f"{BASE}/upcs/import/confirm", json=body, headers=h)
    assert done.status_code == 201 and done.json() == {"imported": 2}, done.text
    assert _all(client, h, s) == {UPC_A: True, UPC_B: False, UPC_C: True}
    assert [db.query(m).count() for m in (models.Model, models.Color, models.Size)] == counts
    # the same file again changes nothing
    assert client.post(f"{BASE}/upcs/import/confirm", json=body, headers=h).status_code == 201
    assert _all(client, h, s) == {UPC_A: True, UPC_B: False, UPC_C: True}


def test_import_errors_block_everything(client, h, s):
    client.post(f"{BASE}/upcs", json=_body(s, UPC_A, size="large"), headers=h)
    st, navy, small = s["style"].name, s["navy"].name, s["small"].value
    black = s["black"].name
    got = _read(client, h, s,
                (st, navy, small, UPC_B),
                (st, navy, small, UPC_C),  # same item twice
                (st, black, small, UPC_B),  # same UPC twice
                (st, black, small, UPC_A),  # belongs to the large one
                (st, None, small, "1.23457E+11")).json()
    codes = [[e["code"] for e in r["errors"]] for r in got["rows"]]
    assert codes == [[], ["repeated"], ["repeated"], ["repeated", "upc_taken"], ["required", "bad_upc"]]
    assert got["rows"][1]["errors"][0]["row"] == 2
    r = client.post(f"{BASE}/upcs/import/confirm", json={"client_id": s["client"].id, "rows": _rows(got)}, headers=h)
    assert r.status_code == 400 and _all(client, h, s) == {UPC_A: True}


def test_import_refuses_other_files(client, h, s):
    assert _read(client, h, s, header=("PO", "Color", "Size", "UPC")).json()["detail"] == "not_import_sheet"
    assert _read(client, h, s).json()["detail"] == "no_rows"
    r = client.post(f"{BASE}/upcs/import/read", params={"client_id": s["client"].id},
                    files={"file": ("u.xlsx", b"not excel")}, headers=h)
    assert r.json()["detail"] == "not_import_sheet"


# ── Ratios ──────────────────────────────────────────────────────────────────

def _ratio(s, *lines, code="A"):
    return {"client_id": s["client"].id, "style_id": s["style"].id, "ratio_code": code,
            "lines": [{"color_id": s[c].id if c else None, "size_id": s[z].id, "qty": q} for c, z, q in lines]}


def test_ratio_any_color_and_by_color(client, h, s):
    any_color = client.post(f"{BASE}/pack-ratios", json=_ratio(s, (None, "small", 1), (None, "large", 2)), headers=h)
    assert any_color.status_code == 201, any_color.text
    assert any_color.json()["pieces_per_set"] == 3
    mixed = client.post(f"{BASE}/pack-ratios", json=_ratio(
        s, ("navy", "small", 2), ("black", "small", 2), ("black", "large", 1), code="B"), headers=h)
    assert mixed.status_code == 201 and mixed.json()["pieces_per_set"] == 5
    # change: one line stays with a new qty, one goes, one comes
    new = _ratio(s, ("navy", "small", 3), ("navy", "large", 1), code="B2")
    r = client.put(f"{BASE}/pack-ratios/{mixed.json()['id']}", json={**new, "active": False}, headers=h)
    assert r.status_code == 200 and r.json()["pieces_per_set"] == 4 and len(r.json()["lines"]) == 2, r.text
    listed = client.get(f"{BASE}/pack-ratios", params={"client_id": s["client"].id}, headers=h).json()
    assert [x["ratio_code"] for x in listed] == ["A"]  # B2 is switched off


def test_ratio_refusals(client, h, s):
    def detail(body):
        return client.post(f"{BASE}/pack-ratios", json=body, headers=h).json()["detail"]

    line = (None, "small", 1)
    client.post(f"{BASE}/pack-ratios", json=_ratio(s, line), headers=h)
    assert detail(_ratio(s, line, code=" a ")) == "ratio_code_exists"
    assert detail(_ratio(s, line, code="  ")) == "ratio_code_required"
    assert detail(_ratio(s, code="X")) == "ratio_needs_size"
    assert detail(_ratio(s, line, line, code="X")) == "ratio_line_repeated"
    assert detail(_ratio(s, line, ("navy", "large", 1), code="X")) == "ratio_colors_mixed"
    assert client.post(f"{BASE}/pack-ratios", json=_ratio(s, (None, "small", 0), code="X"), headers=h).status_code == 422


# ── Client settings, access ─────────────────────────────────────────────────

def test_client_settings(client, h, s):
    url = f"{BASE}/clients/{s['client'].id}"
    for method in ("uid_only", "uid_upc_qty", "every_piece", None):
        assert client.patch(url, json={"verification_method": method}, headers=h).status_code == 200
        rows = client.get(f"{BASE}/clients", headers=h).json()
        assert next(c for c in rows if c["id"] == s["client"].id)["verification_method"] == method
    assert client.patch(url, json={"verification_method": "guess"}, headers=h).status_code == 422


@pytest.mark.parametrize("role,code", [("admin", 200), ("W_Manager", 200), ("gen_ops", 200), ("W_Worker", 403), ("Viewer", 403)])
def test_who_can_open_it(client, auth_headers, role, code):
    for path in ("lists", "clients", "upcs", "pack-ratios"):
        assert client.get(f"{BASE}/{path}", headers=auth_headers(role=role)).status_code == code, path


def test_off_without_the_flag(client, h, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_RMG", False)
    assert client.get(f"{BASE}/lists", headers=h).status_code == 404
