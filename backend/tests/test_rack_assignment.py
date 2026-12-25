"""Item 31: Assign to Rack (put-away) + the warehouse every roll now carries.

1. Rolls know their warehouse: ingestion saves it (the rack's, or the page's
   when no rack is picked; one of them is required; a rack of another
   warehouse is refused); the undyed PATCH keeps rack and warehouse together.
2. Scanning a rack label: by code (any case) or `<id>*R`, only racks of this
   warehouse, two racks with one code refused.
3. Putting things away: dyed / undyed roll, pack (with its move row), tool;
   Undo = back to no rack; every refusal code (other warehouse, issued,
   empty, out on a line, wrong kind for the warehouse, already there, not a
   label, unknown).
   Old rolls with no warehouse (NULL) keep working everywhere.
4. The "not on a rack yet" list per warehouse.
5. Who may use it, and the accessories switch.
"""
from decimal import Decimal

import pytest

from backend import models
from backend.core.config import settings
from backend.tests.test_accessory_items import accessories_on, setup  # noqa: F401  (fixtures)
from backend.tests.test_accessory_packs import _item, _pack, place  # noqa: F401
from backend.tests.test_fabric_regression import fab  # noqa: F401  (fixture)
from backend.tests.test_returnable_tools import _added, _line, _move, _tool_category, _tool_item

URL = "/api/v1/rack-assignments/"
DYED = "/api/v1/dyed-fabric-rolls/"
UNDYED = "/api/v1/undyed-fabric-rolls/"


def _dyed(client, h, fab, **extra):
    body = {"client_fabric_code_id": fab.code.id, "weight": 12.5, **extra}
    return client.post(DYED, json=body, headers=h)


def _undyed(client, h, fab, **extra):
    body = {"client_id": fab.client.client_id, "material_id": fab.mat.material_id, "weight": 8, **extra}
    return client.post(UNDYED, json=body, headers=h)


def _ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def _assign(client, h, warehouse, rack, barcode):
    rack_id = rack.id if rack is not None else None
    return client.post(URL, json={"warehouse_id": warehouse.id, "rack_id": rack_id, "barcode": barcode}, headers=h)


def _refused(r, code, http=400):
    assert r.status_code == http, r.text
    assert r.json()["detail"] == code


@pytest.fixture
def fab2(db, fab):
    """A second Fabric warehouse with a rack."""
    wh = models.Warehouse(name=f"{fab.wh.name}_b", type="Fabric")
    db.add(wh)
    db.flush()
    rack = models.WarehouseRack(warehouse_id=wh.id, rack_code=f"{fab.rack.rack_code}-B")
    db.add(rack)
    db.flush()
    return wh, rack


# ── 1. Rolls know their warehouse ───────────────────────────────────────────

def test_ingestion_saves_the_warehouse(client, auth_headers, fab, fab2, place):
    h = auth_headers("W_Manager")
    unracked = _ok(_dyed(client, h, fab, warehouse_id=fab.wh.id), 201)
    assert unracked["warehouse_id"] == fab.wh.id and unracked["rack_id"] is None
    racked = _ok(_undyed(client, h, fab, rack_id=fab.rack.id), 201)
    assert racked["warehouse_id"] == fab.wh.id  # taken from the rack

    assert _dyed(client, h, fab).status_code == 400  # no rack, no warehouse
    mismatch = _dyed(client, h, fab, rack_id=fab.rack.id, warehouse_id=fab2[0].id)
    assert mismatch.status_code == 400 and "another warehouse" in mismatch.json()["detail"]
    assert _undyed(client, h, fab, warehouse_id=place["acc"].id).status_code == 400  # not a Fabric warehouse


def test_undyed_patch_keeps_rack_and_warehouse_together(client, auth_headers, fab, fab2):
    h = auth_headers("W_Manager")
    roll = _ok(_undyed(client, h, fab, warehouse_id=fab.wh.id), 201)
    assert client.patch(f"{UNDYED}{roll['id']}", json={"rack_id": fab2[1].id}, headers=h).status_code == 400
    moved = _ok(client.patch(f"{UNDYED}{roll['id']}", json={"rack_id": fab.rack.id}, headers=h))
    assert moved["rack_id"] == fab.rack.id and moved["warehouse_id"] == fab.wh.id


# ── 2. Rack labels ──────────────────────────────────────────────────────────

def test_rack_scan(client, auth_headers, db, fab, fab2):
    h = auth_headers("W_Worker")

    def scan(code, wh=fab.wh):
        return client.get(f"{URL}rack", params={"warehouse_id": wh.id, "barcode": code}, headers=h)

    assert _ok(scan(fab.rack.rack_code.lower()))["id"] == fab.rack.id
    assert _ok(scan(f" {fab.rack.id}*r "))["id"] == fab.rack.id
    _refused(scan(fab2[1].rack_code), "rack_not_found", 404)  # rack of another warehouse
    _refused(scan(f"{fab2[1].id}*R"), "rack_not_found", 404)
    _refused(scan("NO-SUCH-RACK"), "rack_not_found", 404)

    db.add(models.WarehouseRack(warehouse_id=fab.wh.id, rack_code=fab.rack.rack_code))
    db.flush()
    _refused(scan(fab.rack.rack_code), "rack_twice")


# ── 3. Putting things away ──────────────────────────────────────────────────

def test_roll_assign_and_undo(client, auth_headers, db, fab):
    h = auth_headers("W_Worker")
    roll = _ok(_dyed(client, h, fab, warehouse_id=fab.wh.id), 201)
    other_rack = models.WarehouseRack(warehouse_id=fab.wh.id, rack_code=f"{fab.rack.rack_code}-2")
    db.add(other_rack)
    db.flush()

    put = _ok(_assign(client, h, fab.wh, fab.rack, f"{roll['id']}*f"))
    assert (put["kind"], put["barcode"], put["rack_code"]) == ("dyed_roll", f"{roll['id']}*F", fab.rack.rack_code)
    assert put["previous_rack_id"] is None and "12.5 kg" == put["detail"]
    _refused(_assign(client, h, fab.wh, fab.rack, f"{roll['id']}*F"), "already_here")

    moved = _ok(_assign(client, h, fab.wh, other_rack, f"{roll['id']}*F"))
    assert moved["previous_rack_code"] == fab.rack.rack_code

    undo = _ok(_assign(client, h, fab.wh, fab.rack, f"{roll['id']}*F"))  # undo the move = previous rack
    assert undo["rack_id"] == fab.rack.id
    back = _ok(_assign(client, h, fab.wh, None, f"{roll['id']}*F"))  # undo the first put = no rack
    assert back["rack_id"] is None
    stored = db.get(models.DyedFabricRoll, roll["id"])
    db.refresh(stored)
    assert stored.rack_id is None and stored.warehouse_id == fab.wh.id


def test_undyed_roll_and_roll_refusals(client, auth_headers, db, fab, fab2, place):
    h = auth_headers("W_Manager")
    roll = _ok(_undyed(client, h, fab, warehouse_id=fab.wh.id), 201)
    put = _ok(_assign(client, h, fab.wh, fab.rack, f"{roll['id']}*K"))
    assert put["kind"] == "undyed_roll" and fab.client.client_name in put["label"]

    _refused(_assign(client, h, fab2[0], fab2[1], f"{roll['id']}*K"), "other_warehouse")
    _refused(_assign(client, h, fab.wh, fab2[1], f"{roll['id']}*K"), "rack_other_warehouse")
    _refused(_assign(client, h, place["acc"], place["a1"], f"{roll['id']}*K"), "wrong_kind")

    issued = db.get(models.UndyedFabricRoll, roll["id"])
    issued.status = "out"
    db.flush()
    _refused(_assign(client, h, fab.wh, None, f"{roll['id']}*K"), "issued")

    _refused(_assign(client, h, fab.wh, fab.rack, "hello"), "not_label")
    _refused(_assign(client, h, fab.wh, fab.rack, f"{fab.rack.id}*R"), "not_label")
    _refused(_assign(client, h, fab.wh, fab.rack, "999999999*F"), "not_found", 404)


def test_pack_assign_writes_a_move(client, auth_headers, db, setup, place, make_user, fab):
    worker = make_user("W_Worker")
    h = auth_headers(user=worker)
    item = _item(client, auth_headers("W_Manager"), setup)
    pack = _pack(db, worker, item["id"], place["acc"])

    put = _ok(_assign(client, h, place["acc"], place["a1"], f"{pack.id}*acc"))
    assert put["kind"] == "pack" and item["code"] in put["label"] and put["rack_id"] == place["a1"].id
    moves = db.query(models.AccessoryPackMove).filter_by(pack_id=pack.id).all()
    assert [(m.from_rack_id, m.to_rack_id, m.moved_by) for m in moves] == [(None, place["a1"].id, worker.id)]

    _refused(_assign(client, h, place["acc2"], place["other"], f"{pack.id}*ACC"), "other_warehouse")
    _refused(_assign(client, h, fab.wh, fab.rack, f"{pack.id}*ACC"), "wrong_kind")
    pack.status = "empty"
    db.flush()
    _refused(_assign(client, h, place["acc"], place["a2"], f"{pack.id}*ACC"), "empty")


def test_tool_assign_and_out_on_a_line(client, auth_headers, db, setup, place, make_user):
    h = auth_headers("W_Manager")
    user = make_user()
    cat = _tool_category(db, setup, individual=True)
    piece_item = _tool_item(client, h, setup, cat)
    t = {"wh": place["acc"]}
    a, b = (o["unit"] for o in _added(client, h, t, accessory_item_id=piece_item["id"], count=2))

    put = _ok(_assign(client, h, place["acc"], place["a1"], a["barcode"]))
    assert put["kind"] == "tool" and put["rack_code"] == place["a1"].rack_code

    _move(db, b["id"], "out", Decimal(1), line=_line(db), user=user)
    _refused(_assign(client, h, place["acc"], place["a1"], b["barcode"]), "tool_out")


def test_old_rolls_without_a_warehouse_keep_working(client, auth_headers, db, fab):
    """warehouse_id is nullable: rolls from before item 31 may have none."""
    h = auth_headers("W_Manager")
    dyed = models.DyedFabricRoll(client_fabric_code_id=fab.code.id, weight=5, status="in")
    undyed = models.UndyedFabricRoll(client_id=fab.client.client_id, material_id=fab.mat.material_id,
                                     weight=4, status="in")
    db.add_all([dyed, undyed])
    db.flush()
    assert dyed.warehouse_id is None and undyed.warehouse_id is None

    assert _ok(client.get(f"{DYED}{dyed.id}", headers=h))["warehouse_id"] is None
    assert _ok(client.get(f"{UNDYED}{undyed.id}", headers=h))["warehouse_id"] is None
    listed = _ok(client.get(f"{URL}unracked", params={"warehouse_id": fab.wh.id}, headers=h))
    assert {f"{dyed.id}*F", f"{undyed.id}*K"} <= {r["barcode"] for r in listed["rows"]}

    put = _ok(_assign(client, h, fab.wh, fab.rack, f"{dyed.id}*F"))
    assert put["rack_id"] == fab.rack.id
    db.refresh(dyed)
    assert dyed.warehouse_id == fab.wh.id  # filled in on put-away

    patched = _ok(client.patch(f"{UNDYED}{undyed.id}", json={"rack_id": fab.rack.id}, headers=h))
    assert patched["warehouse_id"] == fab.wh.id
    edited = _ok(client.patch(f"{UNDYED}{undyed.id}", json={"remarks": "ok"}, headers=h))
    assert edited["remarks"] == "ok"


# ── 4. Not on a rack yet ────────────────────────────────────────────────────

def test_unracked_lists(client, auth_headers, db, setup, place, make_user, fab, fab2):
    h = auth_headers("W_Manager")
    waiting = _ok(_dyed(client, h, fab, warehouse_id=fab.wh.id), 201)
    _ok(_dyed(client, h, fab, rack_id=fab.rack.id), 201)  # on a rack
    _ok(_dyed(client, h, fab, warehouse_id=fab2[0].id), 201)  # another warehouse
    issued = _ok(_undyed(client, h, fab, warehouse_id=fab.wh.id), 201)
    db.get(models.UndyedFabricRoll, issued["id"]).status = "out"
    db.flush()

    def lst(wh):
        return _ok(client.get(f"{URL}unracked", params={"warehouse_id": wh.id}, headers=h))

    fabric = lst(fab.wh)
    assert fabric["total"] == 1 and [r["barcode"] for r in fabric["rows"]] == [f"{waiting['id']}*F"]

    user = make_user()
    item = _item(client, h, setup)
    pack = _pack(db, user, item["id"], place["acc"])
    _pack(db, user, item["id"], place["acc"], rack_id=place["a1"].id)
    gone = _pack(db, user, item["id"], place["acc"])
    gone.status = "empty"
    cat = _tool_category(db, setup, individual=True)
    tool = _added(client, h, {"wh": place["acc"]},
                  accessory_item_id=_tool_item(client, h, setup, cat)["id"], count=1)[0]["unit"]
    db.flush()

    acc = lst(place["acc"])
    assert acc["total"] == 2
    assert {r["barcode"] for r in acc["rows"]} == {f"{pack.id}*ACC", tool["barcode"]}


# ── 5. Access ───────────────────────────────────────────────────────────────

def test_access_and_switch(client, auth_headers, db, fab, setup, place, make_user, monkeypatch):
    roll = _ok(_dyed(client, auth_headers("W_Manager"), fab, warehouse_id=fab.wh.id), 201)
    for role in ("Viewer", "gen_ops"):
        assert _assign(client, auth_headers(role), fab.wh, fab.rack, f"{roll['id']}*F").status_code == 403
        assert client.get(f"{URL}unracked", params={"warehouse_id": fab.wh.id},
                          headers=auth_headers(role)).status_code == 403
    assert _assign(client, auth_headers("admin"), fab.wh, fab.rack, f"{roll['id']}*F").status_code == 200

    monkeypatch.setattr(settings, "FEATURE_ACCESSORIES", False)
    h = auth_headers("W_Worker")
    assert client.get(f"{URL}unracked", params={"warehouse_id": fab.wh.id}, headers=h).status_code == 200
    assert client.get(f"{URL}unracked", params={"warehouse_id": place["acc"].id}, headers=h).status_code == 400
