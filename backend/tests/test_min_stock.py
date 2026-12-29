"""Item 39: minimum stock per item.

1. Setting it: on create / edit (null clears), base unit, whole numbers for
   whole units, never on a template (nor turning an item with a minimum into
   one), variants may have one.
2. Levels: free = on hand - held; red below the minimum, amber up to 1.5x,
   green above; emptiest first; items without a minimum left out; one item.
3. Accessory Inventory "Below minimum" filter.
4. Excel import: the optional Minimum stock column.
"""
from decimal import Decimal

import pytest

from backend.core.config import settings
from backend.domains.accessories import stock_levels
from backend.domains.posting import accessory as ledger
from backend.domains.posting.accessory import NewPack
from backend.tests.test_accessory_item_import import _sheet, _upload, s as import_s  # noqa: F401  (fixture)
from backend.tests.test_accessory_items import ITEMS, _create, setup  # noqa: F401  (fixture)
from backend.tests.test_accessory_packs import place  # noqa: F401  (fixture)
from backend.tests.test_accessory_variants import _template, _variant

PACKS = "/api/v1/accessory-packs/"


@pytest.fixture(autouse=True)
def accessories_on(monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_ACCESSORIES", True)


@pytest.fixture
def h(auth_headers):
    return auth_headers("W_Manager")


def _bad(r, text):
    assert r.status_code == 400, r.text
    assert text in r.json()["detail"], r.text


# ── 1. Setting it ───────────────────────────────────────────────────────────

def test_set_and_clear_on_items(client, auth_headers, h, setup):
    r = _create(client, h, setup, min_stock="200")
    assert r.status_code == 201, r.text
    item = r.json()
    assert Decimal(item["min_stock"]) == 200
    _bad(_create(client, h, setup, min_stock="2.5"), "whole number")          # PCS = whole units
    assert _create(client, h, setup, min_stock="0").status_code == 422
    url = f"{ITEMS}{item['id']}"
    assert Decimal(client.patch(url, json={"min_stock": "150"}, headers=h).json()["min_stock"]) == 150
    assert client.patch(url, json={"description": "x"}, headers=h).json()["min_stock"] is not None   # untouched
    assert client.patch(url, json={"min_stock": None}, headers=h).json()["min_stock"] is None
    assert client.patch(url, json={"min_stock": "5"}, headers=auth_headers("W_Worker")).status_code == 403


def test_never_on_a_template(client, h, setup):
    t = _template(client, h, setup)
    _bad(client.patch(f"{ITEMS}{t['id']}", json={"min_stock": "10"}, headers=h), "template")
    v = _variant(client, h, t["id"], {"price": "1.00"}).json()
    r = client.patch(f"{ITEMS}{v['id']}", json={"min_stock": "10"}, headers=h)
    assert r.status_code == 200 and Decimal(r.json()["min_stock"]) == 10           # a variant may
    # An item with a minimum can't become a template.
    plain = _create(client, h, setup, min_stock="5").json()
    _bad(client.post(f"{ITEMS}{plain['id']}/fields", headers=h,
                     json={"label_en": "PO", "label_ar": "أمر", "field_type": "text"}), "minimum")
    _bad(client.post(f"{ITEMS}{plain['id']}/variants", headers=h, json={"values": {}, "color": "Red"}), "minimum")


# ── 2. Levels ───────────────────────────────────────────────────────────────

@pytest.fixture
def stocked(client, h, db, setup, place, make_user):
    """red: 90 of min 200; amber: 250 of 200; green: 400 of 200; none: no minimum."""
    worker = make_user("W_Worker")
    ids = {}
    for name, qty, minimum in (("red", 90, "200"), ("amber", 250, "200"), ("green", 400, "200"), ("none", 5, None)):
        ids[name] = _create(client, h, setup, description=f"Item {name}", min_stock=minimum).json()["id"]
        ledger.receive(db, worker.id, place["acc"].id, [NewPack(ids[name], Decimal(qty) / 2)] * 2)
    db.commit()
    return ids


def test_levels_ranked_and_coloured(client, h, place, stocked):
    r = client.get(f"{PACKS}stock-levels", params={"warehouse_id": place["acc"].id}, headers=h)
    assert r.status_code == 200, r.text
    mine = [x for x in r.json() if x["accessory_item_id"] in stocked.values()]
    assert [x["accessory_item_id"] for x in mine] == [stocked["red"], stocked["amber"], stocked["green"]]
    assert [x["status"] for x in mine] == ["red", "amber", "green"]
    assert [x["level_pct"] for x in mine] == ["45.0", "125.0", "200.0"]
    assert Decimal(mine[0]["free"]) == 90 and mine[0]["uom_code"]
    # Other warehouse: nothing there -> 0%.
    other = client.get(f"{PACKS}stock-levels", params={"warehouse_id": place["acc2"].id}, headers=h).json()
    assert {x["level_pct"] for x in other if x["accessory_item_id"] in stocked.values()} == {"0.0"}

    one = client.get(f"{PACKS}stock-levels/{stocked['amber']}", params={"warehouse_id": place["acc"].id}, headers=h)
    assert one.json()["status"] == "amber"
    assert client.get(f"{PACKS}stock-levels/{stocked['none']}", params={"warehouse_id": place["acc"].id},
                      headers=h).json() is None
    assert client.get(f"{PACKS}stock-levels", params={"warehouse_id": place["fab"].id}, headers=h).status_code == 400


def test_held_stock_counts_against_free(monkeypatch, db, place, stocked):
    real = stock_levels.pending_by_pack
    monkeypatch.setattr(stock_levels, "pending_by_pack",
                        lambda db, ids: {i: Decimal(40) for i in real(db, ids) or ids})
    row = stock_levels.item_level(db, place["acc"].id, stocked["amber"])       # 250 - 2 packs x 40 held
    assert row["free"] == 170 and row["status"] == "red"


def test_boundaries():
    assert stock_levels.status_of(Decimal(199), Decimal(200)) == "red"
    assert stock_levels.status_of(Decimal(200), Decimal(200)) == "amber"
    assert stock_levels.status_of(Decimal(299), Decimal(200)) == "amber"
    assert stock_levels.status_of(Decimal(300), Decimal(200)) == "green"


# ── 3. Accessory Inventory filter ───────────────────────────────────────────

def test_inventory_below_minimum_filter(client, h, place, stocked):
    r = client.get(f"{PACKS}stock", params={"warehouse_id": place["acc"].id, "group_by": "item", "below_min": True},
                   headers=h)
    assert r.status_code == 200, r.text
    keys = {row["key"] for row in r.json()["items"]}
    assert stocked["red"] in keys and not keys & {stocked["amber"], stocked["green"], stocked["none"]}


# ── 4. Excel import ─────────────────────────────────────────────────────────

def test_import_minimum_column(client, auth_headers, import_s):
    h = auth_headers(role="W_Manager")
    row = ["QEL · QEL", None, None, "Elastic", None, None, "Import Supplier Q1"]
    content = _sheet(row + ["M-1", None, 200], row + ["M-2", None, "2.5"], row + ["M-3", None, "abc"],
                     row + ["M-4", None, None])
    body = _upload(client, h, content).json()
    errs = [[m["code"] for m in r["errors"]] for r in body["rows"]]
    assert errs == [[], ["whole_number"], ["bad_number"], []]
    ok = _sheet(row + ["M-5", None, 200])
    created = _upload(client, h, ok, step="confirm")
    assert created.status_code == 201, created.text
    item = client.get(f"{ITEMS}{created.json()[0]['id']}", headers=h).json()
    assert Decimal(item["min_stock"]) == 200
