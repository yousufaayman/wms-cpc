"""RMG item 6: the carton table.

What these tests prove:
1. defaults of a carton the PLM writes, and every rule the database enforces
2. the scan rule: the carton's own, else the client's, else UID + UPC + qty
3. reading cartons; the old create / edit / delete calls are gone; feature flag
4. a ratio used by a carton can't change its lines, but can be switched off
"""
import itertools
from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from backend import models
from backend.core.config import settings
from backend.domains.rmg import cartons

_seq = itertools.count(1)


@pytest.fixture(autouse=True)
def rmg_on(monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_RMG", True)


@pytest.fixture
def s(db):
    n = next(_seq)
    client = models.Client(client_name=f"Carton Client {n}", client_code=f"C{n}")
    style = models.Model(model_name=f"CARTON-ST-{n}")
    size = models.Size(size_value=f"Carton S {n}")
    warehouse = models.Warehouse(name=f"Carton RMG {n}", type="RMG")
    db.add_all([client, style, size, warehouse])
    db.flush()
    jo = models.JobOrder(job_order_number=f"CARTON-JO-{n}", model_id=style.model_id, client_id=client.client_id)
    ratio = models.PackRatio(client_id=client.client_id, model_id=style.model_id, ratio_code="A",
                             lines=[models.PackRatioLine(size_id=size.size_id, qty=2)])
    db.add_all([jo, ratio])
    db.flush()
    return dict(client=client, style=style, size=size, warehouse=warehouse, jo=jo, ratio=ratio)


def _box(db, s, **values):
    values = {"client_id": s["client"].client_id, "packing_mode": "solid", **values}
    box = models.Box(barcode=f"UID-{next(_seq)}", **values)
    db.add(box)
    db.flush()
    return box


def test_defaults(db, s):
    box = _box(db, s)
    db.refresh(box)
    assert (box.owner, box.status, box.stock_category, box.origin) == ("client", "expected", "first", "packing")
    assert box.warehouse_id is None and box.created_by is None


@pytest.mark.parametrize("values", [
    {"client_id": None},  # only the company's own cartons have no buyer
    {"owner": "someone"},
    {"status": "in_stock"},  # arrived, but in no warehouse
    {"status": "lost"},
    {"stock_category": "third"},
    {"origin": "plm"},
    {"packing_mode": "loose"},
    {"packing_mode": "ratio"},  # which ratio, how many sets?
    {"packing_mode": "ratio", "sets_count": 3},
    {"sets_count": 3},  # sets without a ratio
    {"scan_requirement": "none"},
    {"gross_weight": 0},
    {"net_weight": 5, "height": -1},
])
def test_database_refuses(db, s, values):
    with pytest.raises(IntegrityError), db.begin_nested():
        _box(db, s, **values)


def test_database_accepts(db, s):
    _box(db, s, client_id=None, owner="company")
    _box(db, s, owner="company")  # released to us; the buyer stays known
    _box(db, s, packing_mode="ratio", pack_ratio_id=s["ratio"].id, sets_count=3)
    _box(db, s, status="in_stock", warehouse_id=s["warehouse"].id, gross_weight=12.5)
    _box(db, s, buyer_carton_number="1")
    _box(db, s, buyer_carton_number="1")  # the buyer's number may repeat


def test_uid_is_unique(db, s):
    box = _box(db, s)
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(models.Box(barcode=box.barcode, client_id=box.client_id, packing_mode="solid"))
        db.flush()


@pytest.mark.parametrize("own,client_rule,expected", [
    ("uid_only", "every_piece", "uid_only"),
    (None, "every_piece", "every_piece"),
    (None, None, "uid_upc_qty"),
])
def test_scan_rule(db, s, own, client_rule, expected):
    s["client"].verification_method = client_rule
    box = _box(db, s, scan_requirement=own)
    assert cartons.scan_rule(box) == expected


def test_scan_rule_without_a_client(db, s):
    assert cartons.scan_rule(_box(db, s, client_id=None, owner="company")) == "uid_upc_qty"


def test_read(client, db, s, auth_headers):
    h = auth_headers(role="Viewer")
    s["jo"].archived_at = datetime.now(timezone.utc)
    box = _box(db, s, job_order_id=s["jo"].job_order_id)
    _box(db, s, status="in_stock", warehouse_id=s["warehouse"].id)
    got = client.get(f"/api/v1/boxes/barcode/{box.barcode}", headers=h)
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["job_order_number"] == s["jo"].job_order_number and body["job_order_archived"] is True
    assert body["client"]["id"] == s["client"].client_id and body["scan_rule"] == "uid_upc_qty"
    assert client.get(f"/api/v1/boxes/{box.id}", headers=h).json() == body
    listed = client.get("/api/v1/boxes/", params={"status": "in_stock", "client_id": s["client"].client_id}, headers=h)
    assert [b["warehouse_id"] for b in listed.json()] == [s["warehouse"].id]
    assert client.get("/api/v1/boxes/barcode/nope", headers=h).status_code == 404


def test_no_open_writes_and_flag(client, db, s, auth_headers, monkeypatch):
    h = auth_headers(role="admin")
    box = _box(db, s)
    for path in ("boxes", "box-contents"):
        assert client.post(f"/api/v1/{path}/", json={}, headers=h).status_code == 405
        assert client.put(f"/api/v1/{path}/{box.id}", json={}, headers=h).status_code == 405
        assert client.delete(f"/api/v1/{path}/{box.id}", headers=h).status_code == 405
    monkeypatch.setattr(settings, "FEATURE_RMG", False)
    assert client.get("/api/v1/boxes/", headers=h).status_code == 404


def test_used_ratio_keeps_its_lines(client, db, s, auth_headers):
    h = auth_headers(role="W_Manager")
    url = f"/api/v1/rmg-data/pack-ratios/{s['ratio'].id}"
    body = {"ratio_code": "A", "active": True, "lines": [{"size_id": s["size"].size_id, "qty": 2}]}
    _box(db, s, packing_mode="ratio", pack_ratio_id=s["ratio"].id, sets_count=3)
    changed = client.put(url, json={**body, "lines": [{"size_id": s["size"].size_id, "qty": 5}]}, headers=h)
    assert changed.status_code == 409 and changed.json()["detail"] == "ratio_in_use"
    off = client.put(url, json={**body, "active": False}, headers=h)
    assert off.status_code == 200 and off.json()["active"] is False, off.text


def test_warehouse_with_cartons_cant_be_deleted(client, db, s, auth_headers):
    _box(db, s, status="in_stock", warehouse_id=s["warehouse"].id)
    r = client.delete(f"/api/v1/warehouses/{s['warehouse'].id}", headers=auth_headers(role="admin"))
    assert r.status_code == 400 and "1 cartons" in r.json()["detail"], r.text
