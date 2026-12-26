"""Item 32: count by weight.

1. The switch: category default pre-fills new items (never KG items or
   tools), explicit KG / tool / variant refused, a variant follows its base.
2. Tolerance: admin only (create and edit), 0 < x <= 100.
3. Samples: who may weigh, `measured_by` = the login, newest first, weight per
   piece; refused on an item that doesn't weigh and on a base item.
4. Receiving: estimate + rounding (whole pieces for PCS, decimals for M),
   ledger keeps weight + sample, today's sample only, a new sample in the
   Add, a counted item refuses weights and a weighed one refuses a quantity,
   opening stock can be weighed, the pack says `item_weighs`.
5. Tolerance warning vs the delivery line: within / outside / per-item value.
"""
from datetime import timedelta
from decimal import Decimal

import pytest

from backend import models
from backend.tests.test_accessory_items import ITEMS, _category, _create, _uom, accessories_on, setup  # noqa: F401
from backend.tests.test_accessory_ledger import stock  # noqa: F401  (fixture)
from backend.tests.test_accessory_packs import place  # noqa: F401  (fixture)
from backend.tests.test_accessory_receive_packs import RECEIVE, _delivery, _line
from backend.tests.test_accessory_variants import _template, _variant


def _ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def _kg(db):
    kg = db.query(models.Uom).filter_by(code="KG").first()
    return kg or _uom(db, "KG")


def _weighing_item(client, h, setup, **over):
    return _ok(_create(client, h, setup, count_by_weight=True, **over), 201)


def _sample(client, h, item_id, qty="100", kg="1.85"):
    return client.post(f"{ITEMS}{item_id}/weight-samples", json={"sample_qty": qty, "sample_weight_kg": kg}, headers=h)


def _receive(client, h, s, item_id, **body):
    payload = {"warehouse_id": s["wh"].id, "accessory_item_id": item_id,
               "supplier_type": "logical_location", "client_supplier_id": s["supplier"].id, **body}
    return client.post(RECEIVE, json=payload, headers=h)


@pytest.fixture
def s(stock, setup):
    return {**stock, "supplier": setup["supplier"], "setup": setup}


# ── 1. The switch ───────────────────────────────────────────────────────────

def test_category_default_and_refusals(client, auth_headers, db, setup):
    h = auth_headers("W_Manager")
    pkg = _category(db, "QPK", setup["pcs"])
    pkg.default_count_by_weight = True
    db.flush()
    assert _ok(_create(client, h, setup, category_id=pkg.id), 201)["count_by_weight"] is True
    assert _ok(_create(client, h, setup, category_id=pkg.id, count_by_weight=False), 201)["count_by_weight"] is False
    kg = _kg(db)
    assert _ok(_create(client, h, setup, category_id=pkg.id, base_uom_id=kg.id), 201)["count_by_weight"] is False
    assert _create(client, h, setup, base_uom_id=kg.id, count_by_weight=True).status_code == 400

    plain = _ok(_create(client, h, setup), 201)
    assert plain["count_by_weight"] is False and plain["weighs"] is False
    on = _ok(client.patch(f"{ITEMS}{plain['id']}", json={"count_by_weight": True}, headers=h))
    assert on["weighs"] is True
    assert client.patch(f"{ITEMS}{plain['id']}", json={"base_uom_id": kg.id}, headers=h).status_code == 400

    cat = _ok(client.patch(f"/api/v1/accessory-categories/{setup['cat'].id}",
                           json={"default_count_by_weight": True}, headers=auth_headers("admin")))
    assert cat["default_count_by_weight"] is True


def test_variant_follows_its_base(client, auth_headers, setup):
    h = auth_headers("W_Manager")
    base = _template(client, h, setup, count_by_weight=True)
    variant = _ok(_variant(client, h, base["id"], {"price": "1.00"}), 201)
    assert variant["weighs"] is True and variant["count_by_weight"] is False
    assert client.patch(f"{ITEMS}{variant['id']}", json={"count_by_weight": True}, headers=h).status_code == 400
    _ok(client.patch(f"{ITEMS}{variant['id']}", json={"count_by_weight": False}, headers=h))  # sent back unchanged
    _ok(client.patch(f"{ITEMS}{base['id']}", json={"count_by_weight": False}, headers=h))
    assert _ok(client.get(f"{ITEMS}{variant['id']}", headers=h))["weighs"] is False


# ── 2. Tolerance ────────────────────────────────────────────────────────────

def test_tolerance_is_admin_only(client, auth_headers, setup):
    mgr, admin = auth_headers("W_Manager"), auth_headers("admin")
    assert _create(client, mgr, setup, count_by_weight=True, weight_tolerance_pct=5).status_code == 403
    item = _ok(_create(client, admin, setup, count_by_weight=True, weight_tolerance_pct=5), 201)
    assert Decimal(item["tolerance_pct"]) == 5

    url = f"{ITEMS}{item['id']}"
    assert client.patch(url, json={"weight_tolerance_pct": 8}, headers=mgr).status_code == 403
    _ok(client.patch(url, json={"weight_tolerance_pct": 5, "description": "x"}, headers=mgr))  # unchanged = fine
    assert client.patch(url, json={"weight_tolerance_pct": 101}, headers=admin).status_code == 422
    cleared = _ok(client.patch(url, json={"weight_tolerance_pct": None}, headers=admin))
    assert cleared["weight_tolerance_pct"] is None


# ── 3. Samples ──────────────────────────────────────────────────────────────

def test_samples(client, auth_headers, db, setup, make_user):
    h = auth_headers("W_Manager")
    item = _weighing_item(client, h, setup)
    worker = make_user("W_Worker")
    first = _ok(_sample(client, auth_headers(user=worker), item["id"]), 201)
    assert first["measured_by"] == worker.id and Decimal(first["weight_per_piece_kg"]) == Decimal("0.0185")
    second = _ok(_sample(client, h, item["id"], qty="50", kg="0.95"), 201)
    history = _ok(client.get(f"{ITEMS}{item['id']}/weight-samples", headers=auth_headers("Viewer")))
    assert [x["id"] for x in history] == [second["id"], first["id"]]

    assert _sample(client, auth_headers("Viewer"), item["id"]).status_code == 403
    assert _sample(client, h, item["id"], qty="2.5").status_code == 400  # PCS: whole pieces
    plain = _ok(_create(client, h, setup), 201)
    assert _sample(client, h, plain["id"]).status_code == 400
    base = _template(client, h, setup, count_by_weight=True)
    assert _sample(client, h, base["id"]).status_code == 400


# ── 4. Receiving ────────────────────────────────────────────────────────────

def test_receive_by_weight(client, auth_headers, db, s):
    h = auth_headers("W_Worker")
    item = _weighing_item(client, auth_headers("W_Manager"), s["setup"])
    sample = _ok(_sample(client, h, item["id"]), 201)  # 100 PCS = 1.85 kg

    out = _ok(_receive(client, h, s, item["id"], pack_weights_kg=["18.72", "9.25"],
                       weight_sample_id=sample["id"]), 201)
    assert [Decimal(p["quantity"]) for p in out["packs"]] == [Decimal(1012), Decimal(500)]  # 1011.89 → 1012
    assert all(p["item_weighs"] for p in out["packs"])
    assert out["weight_sample"]["id"] == sample["id"] and out["tolerance_warning"] is None  # no line: nothing to compare
    rows = db.query(models.AccessoryLedgerEntry).filter(
        models.AccessoryLedgerEntry.pack_id.in_([p["id"] for p in out["packs"]])).order_by(models.AccessoryLedgerEntry.id).all()
    assert [(r.weighed_kg, r.weight_sample_id) for r in rows] == [
        (Decimal("18.7200"), sample["id"]), (Decimal("9.2500"), sample["id"])]

    for body, text in [
        ({"pack_weights_kg": ["1"]}, "No sample"),
        ({"qty_per_pack": "10"}, "weigh each pack"),
        ({"pack_weights_kg": ["1"], "weight_sample_id": sample["id"], "qty_per_pack": "10"}, "weigh each pack"),
        ({"pack_weights_kg": ["0.001"], "weight_sample_id": sample["id"]}, "less than one"),
    ]:
        r = _receive(client, h, s, item["id"], **body)
        assert r.status_code == 400 and text in r.json()["detail"], (body, r.text)

    old = db.get(models.AccessoryWeightSample, sample["id"])
    old.measured_at = old.measured_at - timedelta(days=1)
    db.flush()
    r = _receive(client, h, s, item["id"], pack_weights_kg=["1"], weight_sample_id=sample["id"])
    assert r.status_code == 400 and "today" in r.json()["detail"]

    fresh = _ok(_receive(client, h, s, item["id"], pack_weights_kg=["3.7"],
                         new_sample={"sample_qty": "200", "sample_weight_kg": "3.7"}), 201)
    assert Decimal(fresh["packs"][0]["quantity"]) == 200 and fresh["weight_sample"]["measured_by"] is not None

    counted = _receive(client, h, s, s["item"], pack_weights_kg=["1"], weight_sample_id=sample["id"])
    assert counted.status_code == 400 and "isn't counted by weight" in counted.json()["detail"]


def test_decimal_unit_and_opening_stock(client, auth_headers, db, s):
    h = auth_headers("W_Manager")
    s["setup"]["m"].allows_decimals = True
    db.flush()
    item = _weighing_item(client, h, s["setup"], base_uom_id=s["setup"]["m"].id)
    sample = _ok(_sample(client, h, item["id"], qty="10", kg="0.3"), 201)
    out = _ok(client.post(RECEIVE, json={
        "warehouse_id": s["wh"].id, "accessory_item_id": item["id"], "opening_stock": True,
        "pack_weights_kg": ["1"], "weight_sample_id": sample["id"]}, headers=h), 201)
    assert Decimal(out["packs"][0]["quantity"]) == Decimal("33.3333")  # metres keep decimals


# ── 5. Tolerance warning ────────────────────────────────────────────────────

def test_tolerance_warning_against_the_line(client, auth_headers, db, s):
    h = auth_headers("W_Worker")
    admin = auth_headers("admin")
    item = _weighing_item(client, auth_headers("W_Manager"), s["setup"])
    sample = _ok(_sample(client, h, item["id"], qty="100", kg="1"), 201)  # 0.01 kg each
    line = _line(db, _delivery(db, s["wh"], s["supplier"]), item["id"], 1000)

    near = _ok(_receive(client, h, s, item["id"], pack_weights_kg=["5", "5.2"], weight_sample_id=sample["id"],
                        expected_delivery_item_id=line.id), 201)
    assert near["tolerance_warning"] is None  # 1020 vs 1000 = 2% ≤ 3%

    line2 = _line(db, _delivery(db, s["wh"], s["supplier"]), item["id"], 1000)
    far = _ok(_receive(client, h, s, item["id"], pack_weights_kg=["11"], weight_sample_id=sample["id"],
                       expected_delivery_item_id=line2.id), 201)
    w = far["tolerance_warning"]
    assert (Decimal(w["expected"]), Decimal(w["estimated"]), Decimal(w["difference_pct"]), Decimal(w["tolerance_pct"])) == (
        Decimal(1000), Decimal(1100), Decimal(10), Decimal(3))

    _ok(client.patch(f"{ITEMS}{item['id']}", json={"weight_tolerance_pct": 15}, headers=admin))
    line3 = _line(db, _delivery(db, s["wh"], s["supplier"]), item["id"], 1000)
    ok = _ok(_receive(client, h, s, item["id"], pack_weights_kg=["11"], weight_sample_id=sample["id"],
                      expected_delivery_item_id=line3.id), 201)
    assert ok["tolerance_warning"] is None
