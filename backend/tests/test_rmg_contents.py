"""RMG item 7: carton contents.

What these tests prove:
1. ratio cartons: pieces = ratio x sets, per color, with the active UPC
2. solid and mixed cartons: which lines are accepted and refused
3. only company cartons mix UPCs of one item; arrived cartons are locked
4. the rules the database enforces by itself, and reading the lines
"""
import itertools

import pytest
from sqlalchemy.exc import IntegrityError

from backend import models
from backend.core.config import settings
from backend.domains.rmg.contents import ContentsError, Line, set_lines, set_ratio_lines

_seq = itertools.count(1)
OLD, NEW = "036000291452", "012345678905"


@pytest.fixture(autouse=True)
def rmg_on(monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_RMG", True)


@pytest.fixture
def s(db):
    n = next(_seq)
    client = models.Client(client_name=f"Contents Client {n}", client_code=f"T{n}")
    style, style2 = (models.Model(model_name=f"CONTENTS-{x}-{n}") for x in "AB")
    black, white = (models.Color(color_name=f"{x} contents {n}") for x in ("Black", "White"))
    small, large = (models.Size(size_value=f"{x} contents {n}") for x in ("S", "L"))
    warehouse = models.Warehouse(name=f"Contents RMG {n}", type="RMG")
    db.add_all([client, style, style2, black, white, small, large, warehouse])
    db.flush()
    item = dict(client_id=client.client_id, model_id=style.model_id, color_id=black.color_id, size_id=small.size_id)
    db.add_all([models.SkuUpc(**item, upc=OLD, gtin=OLD.zfill(14), active=False),
                models.SkuUpc(**item, upc=NEW, gtin=NEW.zfill(14))])
    db.flush()
    return dict(client=client, style=style.model_id, style2=style2.model_id, black=black.color_id,
                white=white.color_id, small=small.size_id, large=large.size_id, warehouse=warehouse)


def _box(db, s, mode="mixed", **values):
    box = models.Box(**{"barcode": f"CONTENTS-{next(_seq)}", "client_id": s["client"].client_id,
                        "packing_mode": mode, **values})
    db.add(box)
    db.flush()
    return box


def _ratio_box(db, s, lines, sets=3, **values):
    ratio = models.PackRatio(client_id=s["client"].client_id, model_id=s["style"], ratio_code=f"R{next(_seq)}",
                             lines=[models.PackRatioLine(color_id=c, size_id=z, qty=q) for c, z, q in lines])
    db.add(ratio)
    db.flush()
    return _box(db, s, "ratio", pack_ratio_id=ratio.id, sets_count=sets, **values)


def _got(box):
    return {(c.color_id, c.size_id): (c.piece_count, c.upc) for c in box.contents}


def _refused(code, call, *args):
    with pytest.raises(ContentsError) as e:
        call(*args)
    assert e.value.code == code


def test_ratio_sets_per_color(db, s):
    b, w, small, large = s["black"], s["white"], s["small"], s["large"]
    box = _ratio_box(db, s, [(None, small, 1), (None, large, 2)])
    set_ratio_lines(db, box, {b: 1, w: 2})
    assert _got(box) == {(b, small): (1, NEW), (b, large): (2, None), (w, small): (2, None), (w, large): (4, None)}
    set_ratio_lines(db, box, {b: 3})  # again: replaces, never adds
    assert _got(box) == {(b, small): (3, NEW), (b, large): (6, None)}


def test_ratio_with_its_own_colors(db, s):
    b, w, small, large = s["black"], s["white"], s["small"], s["large"]
    box = _ratio_box(db, s, [(b, small, 1), (w, large, 2)])
    _refused("ratio_has_colors", set_ratio_lines, db, box, {b: 3})
    set_ratio_lines(db, box)
    assert _got(box) == {(b, small): (3, NEW), (w, large): (6, None)}


@pytest.mark.parametrize("black,white,code", [
    (0, 0, "sets_per_color_missing"), (1, 1, "sets_dont_add_up"), (4, -1, "bad_quantity"),
])
def test_ratio_refused(db, s, black, white, code):
    box = _ratio_box(db, s, [(None, s["small"], 1)])
    sets = {s["black"]: black, s["white"]: white} if black else None
    _refused(code, set_ratio_lines, db, box, sets)


def test_wrong_kind_of_carton(db, s):
    ratio_box = _ratio_box(db, s, [(None, s["small"], 1)])
    _refused("ratio_lines_are_calculated", set_lines, db, ratio_box, [])
    _refused("not_a_ratio_carton", set_ratio_lines, db, _box(db, s), {s["black"]: 1})
    other = models.Client(client_name=f"Other {next(_seq)}", client_code=f"O{next(_seq)}")
    db.add(other)
    db.flush()
    ratio_box.client_id = other.client_id
    _refused("ratio_other_client", set_ratio_lines, db, ratio_box, {s["black"]: 3})


def test_solid_and_mixed(db, s):
    a = Line(s["style"], s["black"], s["small"], 10, "0" + NEW)  # 13-digit scan of the same UPC
    b = Line(s["style2"], s["white"], s["large"], 5)
    solid, mixed = _box(db, s, "solid"), _box(db, s)
    _refused("solid_one_item", set_lines, db, solid, [a, b])
    set_lines(db, solid, [a])
    assert _got(solid) == {(s["black"], s["small"]): (10, NEW)}
    set_lines(db, mixed, [a, b])  # two styles
    assert {c.model_id for c in mixed.contents} == {s["style"], s["style2"]}
    _refused("no_lines", set_lines, db, mixed, [])
    _refused("bad_quantity", set_lines, db, mixed, [b._replace(piece_count=0)])
    _refused("bad_upc", set_lines, db, mixed, [b._replace(upc="12AB")])
    _refused("upc_other_item", set_lines, db, mixed, [b._replace(upc=OLD)])
    _refused("item_twice", set_lines, db, mixed, [a, a._replace(upc=NEW)])
    assert len(mixed.contents) == 2  # a refused change leaves the lines alone


@pytest.mark.parametrize("mode", ["solid", "mixed"])
def test_only_the_company_mixes_upcs(db, s, mode):
    lines = [Line(s["style"], s["black"], s["small"], 10, OLD), Line(s["style"], s["black"], s["small"], 14, NEW)]
    _refused("upcs_mixed", set_lines, db, _box(db, s, mode), lines)
    box = _box(db, s, mode, owner="company")
    set_lines(db, box, lines)
    assert sorted(c.piece_count for c in box.contents) == [10, 14]


def test_locked_after_arrival(db, s):
    line = Line(s["style"], s["black"], s["small"], 10)
    for status in ("on_hold", "in_stock", "shipped"):
        box = _box(db, s, status=status, warehouse_id=s["warehouse"].id)
        _refused("carton_arrived", set_lines, db, box, [line])


@pytest.mark.parametrize("values", [{"piece_count": 0}, {"upc": "12AB"}, {"color_id": None}, {"color_id": -1}])
def test_database_refuses(db, s, values):
    row = dict(box_id=_box(db, s).id, model_id=s["style"], color_id=s["black"], size_id=s["small"], piece_count=1)
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(models.BoxContent(**{**row, **values}))
        db.flush()


def test_database_refuses_the_same_line_twice(db, s):
    row = dict(box_id=_box(db, s).id, model_id=s["style"], color_id=s["black"], size_id=s["small"], piece_count=1)
    db.add(models.BoxContent(**row))
    db.flush()
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(models.BoxContent(**row))  # no UPC on either
        db.flush()


def test_read(client, db, s, auth_headers):
    h = auth_headers(role="Viewer")
    box = _box(db, s)
    set_lines(db, box, [Line(s["style"], s["black"], s["large"], 3),
                        Line(s["style"], s["black"], s["small"], 2, OLD)])
    got = client.get(f"/api/v1/boxes/{box.id}/contents", headers=h)
    assert got.status_code == 200, got.text
    assert {(r["piece_count"], r["upc"], r["old_upc"]) for r in got.json()} == {(2, OLD, True), (3, None, False)}
    # the same old UPC, saved with 13 digits before the buyer's list was entered
    db.query(models.BoxContent).filter_by(box_id=box.id, upc=OLD).update({"upc": "0" + OLD})
    again = client.get(f"/api/v1/boxes/{box.id}/contents", headers=h).json()
    assert [r["old_upc"] for r in again if r["upc"]] == [True]
    assert client.get("/api/v1/boxes/999999999/contents", headers=h).status_code == 404
