"""Item 36: stock counts (spot check / cycle count).

1. Starting: a random share of the packs with stock (at least one), filtered
   by rack / category; one open count per warehouse; nothing to count refused.
2. Counting: blind for counters (no system quantity / difference sent), scan
   only packs of this count, checker required, whole units, a recount
   replaces, the system quantity is read when counted.
3. Results + closing: off % against the threshold, every pack counted before
   closing, closed = read-only.
4. Fixing (admin only, after closing): one adjustment of counted - system,
   linked on the line; fix all; nothing to fix / already fixed refused.
5. Gating: permissions, Fabric warehouse / accessories flag off refused, the
   database refuses a line that is two things at once.
"""
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend import models
from backend.core.config import settings
from backend.domains.posting import accessory as ledger
from backend.domains.posting.accessory import NewPack
from backend.tests.test_accessory_items import _create, setup  # noqa: F401  (fixture)
from backend.tests.test_accessory_packs import place  # noqa: F401  (fixture)

SC = "/api/v1/stock-counts/"


@pytest.fixture(autouse=True)
def accessories_on(monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_ACCESSORIES", True)


@pytest.fixture
def s(client, auth_headers, db, setup, place, make_user):
    """10 packs of an elastic (PCS, 5 on rack a1 / 5 on a2), 2 packs of a
    thread (other category, a1), 1 emptied pack, all in the Accessory warehouse."""
    mgr = auth_headers("W_Manager")
    elastic = _create(client, mgr, setup).json()["id"]
    thread = _create(client, mgr, setup, category_id=setup["thr"].id, base_uom_id=setup["cone"].id,
                     description="Thread 40/2").json()["id"]
    worker = make_user("W_Worker")
    new = [NewPack(elastic, Decimal(100), rack_id=place["a1" if i < 5 else "a2"].id) for i in range(10)]
    new += [NewPack(thread, Decimal(6), rack_id=place["a1"].id) for _ in range(2)]
    new.append(NewPack(elastic, Decimal(1)))
    _, packs = ledger.receive(db, worker.id, place["acc"].id, new)
    ledger.post(db, worker.id, [ledger.LedgerLine(packs[-1].id, "adjustment", Decimal(-1))], reason="emptied")
    db.commit()
    return {"mgr": mgr, "w": auth_headers(user=worker), "worker": worker, "admin": auth_headers("admin"), "wh": place["acc"],
            "place": place, "setup": setup, "packs": packs, "elastic": elastic, "thread": thread}


def _start(client, s, **over):
    return client.post(SC, json={"warehouse_id": s["wh"].id, **over}, headers=s["mgr"])


def _code(r, status_code, detail):
    assert r.status_code == status_code, r.text
    assert r.json()["detail"] == detail, r.text


def _true_qty(s, ln):
    return Decimal(100) if ln["accessory_item_id"] == s["elastic"] else Decimal(6)


def _count_all(client, s, count, qty=None):
    """Count every line; `qty(line) -> Decimal` (default: what the system holds)."""
    for ln in count["lines"]:
        counted = qty(ln) if qty else _true_qty(s, ln)
        r = client.put(f"{SC}lines/{ln['id']}", json={"counted_qty": str(counted), "checker": "E-7"}, headers=s["w"])
        assert r.status_code == 200, r.text


# ── 1. Starting ─────────────────────────────────────────────────────────────

def test_start_picks_a_random_share(client, s):
    r = _start(client, s, sample_pct=10)
    assert r.status_code == 201, r.text
    c = r.json()
    # 12 packs with stock (the emptied one is left out): 10% -> ceil(1.2) = 2
    assert len(c["lines"]) == 2 and c["status"] == "open"
    assert c["summary"] == {"total": 2, "counted": 0, "off": 0, "off_pct": "0", "needs_recount": False, "to_fix": 0}
    assert s["packs"][-1].id not in {ln["pack_id"] for ln in c["lines"]}
    _code(_start(client, s), 400, "count_open")


def test_start_filters_and_full_count(client, s):
    a1, setup = s["place"]["a1"], s["setup"]
    c = _start(client, s, sample_pct=100, rack_ids=[a1.id], category_ids=[setup["cat"].id]).json()
    assert len(c["lines"]) == 5
    assert {ln["rack_id"] for ln in c["lines"]} == {a1.id}
    assert {ln["accessory_item_id"] for ln in c["lines"]} == {s["elastic"]}
    assert a1.rack_code in c["scope"] and setup["cat"].code in c["scope"]


def test_start_nothing_to_count(client, s):
    _code(_start(client, s, rack_ids=[s["place"]["other"].id]), 400, "no_packs")


# ── 2. Counting ─────────────────────────────────────────────────────────────

def test_counting_is_blind_and_checked(client, db, s):
    c = _start(client, s, sample_pct=100, category_ids=[s["setup"]["thr"].id]).json()
    seen = client.get(f"{SC}{c['id']}", headers=s["w"]).json()
    assert seen["can_see_results"] is False
    assert all(ln["system_qty"] is None and ln["difference"] is None for ln in seen["lines"])
    assert seen["summary"]["off"] is None

    line = c["lines"][0]
    pack = line["pack_id"]
    scan = client.get(f"{SC}{c['id']}/scan", params={"barcode": f" {pack}*acc "}, headers=s["w"])
    assert scan.status_code == 200 and scan.json()["id"] == line["id"] and scan.json()["system_qty"] is None
    _code(client.get(f"{SC}{c['id']}/scan", params={"barcode": f"{s['packs'][0].id}*ACC"}, headers=s["w"]),
          400, "not_in_count")
    _code(client.get(f"{SC}{c['id']}/scan", params={"barcode": "R-12"}, headers=s["w"]), 400, "not_label")

    url = f"{SC}lines/{line['id']}"
    _code(client.put(url, json={"counted_qty": "5", "checker": "  "}, headers=s["w"]), 400, "no_checker")
    _code(client.put(url, json={"counted_qty": "5.5", "checker": "E-7"}, headers=s["w"]), 400, "whole_qty")
    first = client.put(url, json={"counted_qty": "5", "checker": "E-7"}, headers=s["w"]).json()
    assert first["counted_qty"] == "5.0000" and first["system_qty"] is None
    # Stock moves after the first count; a recount reads the new system quantity.
    ledger.post(db, s["worker"].id, [ledger.LedgerLine(pack, "adjustment", Decimal(-2))], reason="moved")
    db.commit()
    again = client.put(url, json={"counted_qty": "4", "checker": "E-8"}, headers=s["mgr"]).json()
    assert again["counted_qty"] == "4.0000" and again["checker"] == "E-8"
    assert Decimal(again["system_qty"]) == 4 and Decimal(again["difference"]) == 0 and again["off"] is False


# ── 3. Results + closing ────────────────────────────────────────────────────

def test_results_and_closing(client, s):
    c = _start(client, s, sample_pct=100, threshold_pct=10).json()   # 12 packs
    off_ids = {c["lines"][0]["id"], c["lines"][1]["id"]}               # 2 of 12 off = 16.67%
    _count_all(client, s, c, qty=lambda ln: Decimal(1) if ln["id"] in off_ids else _true_qty(s, ln))
    got = client.get(f"{SC}{c['id']}", headers=s["mgr"]).json()
    assert got["summary"]["off"] == 2 and got["summary"]["off_pct"] == "16.67"
    assert got["summary"]["needs_recount"] is True and got["summary"]["to_fix"] == 2
    assert {ln["id"] for ln in got["lines"] if ln["off"]} == off_ids

    assert client.post(f"{SC}{c['id']}/close", headers=s["w"]).status_code == 403   # counters can't close
    closed = client.post(f"{SC}{c['id']}/close", headers=s["mgr"])
    assert closed.status_code == 200 and closed.json()["status"] == "closed", closed.text
    ln = c["lines"][0]
    _code(client.put(f"{SC}lines/{ln['id']}", json={"counted_qty": "3", "checker": "E-7"}, headers=s["w"]), 400, "closed")
    _code(client.get(f"{SC}{c['id']}/scan", params={"barcode": f"{ln['pack_id']}*ACC"}, headers=s["w"]), 400, "closed")
    _code(client.post(f"{SC}{c['id']}/close", headers=s["mgr"]), 400, "not_open")
    # A new count can start once this one is closed.
    assert _start(client, s).status_code == 201


def test_close_needs_every_pack_counted(client, s):
    c = _start(client, s, sample_pct=100, category_ids=[s["setup"]["thr"].id]).json()
    ln = c["lines"][0]
    client.put(f"{SC}lines/{ln['id']}", json={"counted_qty": "6", "checker": "E-7"}, headers=s["w"])
    _code(client.post(f"{SC}{c['id']}/close", headers=s["mgr"]), 400, "not_all_counted")


# ── 4. Fixing ───────────────────────────────────────────────────────────────

def test_fix_posts_the_difference(client, db, s):
    c = _start(client, s, sample_pct=100, category_ids=[s["setup"]["thr"].id]).json()   # 2 thread packs of 6
    short, over = c["lines"]
    _count_all(client, s, c, qty=lambda ln: Decimal(4) if ln["id"] == short["id"] else Decimal(9))
    _code(client.post(f"{SC}lines/{short['id']}/fix", headers=s["admin"]), 400, "not_closed")
    client.post(f"{SC}{c['id']}/close", headers=s["mgr"])

    assert client.post(f"{SC}lines/{short['id']}/fix", headers=s["mgr"]).status_code == 403   # admin only
    fixed = client.post(f"{SC}lines/{short['id']}/fix", headers=s["admin"])
    assert fixed.status_code == 200, fixed.text
    assert fixed.json()["adjustment_posting_id"] and fixed.json()["fix_reversed"] is False
    assert ledger.pack_quantity(db, short["pack_id"]) == 4
    posting = db.get(models.AccessoryPosting, fixed.json()["adjustment_posting_id"])
    assert posting.reason == f"Stock count #{c['id']}"
    _code(client.post(f"{SC}lines/{short['id']}/fix", headers=s["admin"]), 400, "already_fixed")

    r = client.post(f"{SC}{c['id']}/fix-all", headers=s["admin"])
    assert r.status_code == 200 and r.json() == {"fixed": 1}
    assert ledger.pack_quantity(db, over["pack_id"]) == 9
    assert client.get(f"{SC}{c['id']}", headers=s["mgr"]).json()["summary"]["to_fix"] == 0


def test_nothing_to_fix(client, s):
    c = _start(client, s, sample_pct=100, category_ids=[s["setup"]["thr"].id]).json()
    _count_all(client, s, c)
    client.post(f"{SC}{c['id']}/close", headers=s["mgr"])
    _code(client.post(f"{SC}lines/{c['lines'][0]['id']}/fix", headers=s["admin"]), 400, "no_difference")
    assert client.post(f"{SC}{c['id']}/fix-all", headers=s["admin"]).json() == {"fixed": 0}


# ── 5. Gating ───────────────────────────────────────────────────────────────

def test_permissions_and_modules(client, auth_headers, monkeypatch, s):
    viewer = auth_headers("Viewer")
    assert client.get(SC, params={"warehouse_id": s["wh"].id}, headers=viewer).status_code == 403
    assert client.post(SC, json={"warehouse_id": s["wh"].id}, headers=s["w"]).status_code == 403   # counters can't start
    assert client.get(SC, params={"warehouse_id": s["wh"].id}, headers=s["w"]).status_code == 200
    assert client.post(SC, json={"warehouse_id": s["place"]["fab"].id}, headers=s["mgr"]).status_code == 400
    monkeypatch.setattr(settings, "FEATURE_ACCESSORIES", False)
    assert client.get(SC, params={"warehouse_id": s["wh"].id}, headers=s["mgr"]).status_code == 400


def test_database_refuses_a_line_that_is_two_things(client, db, s):
    c = _start(client, s, sample_pct=100, category_ids=[s["setup"]["thr"].id]).json()
    roll = db.execute(text("SELECT id FROM wms.dyed_fabric_rolls LIMIT 1")).scalar()
    pack = s["packs"][0]
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.execute(text("INSERT INTO wms.stock_count_lines (count_id) VALUES (:c)"), {"c": c["id"]})  # nothing
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.execute(text("INSERT INTO wms.stock_count_lines (count_id, pack_id, accessory_item_id, counted_qty)"
                            " VALUES (:c, :p, :i, 3)"), {"c": c["id"], "p": pack.id, "i": pack.accessory_item_id})
    if roll is not None:
        with pytest.raises(IntegrityError):
            with db.begin_nested():
                db.execute(text("INSERT INTO wms.stock_count_lines (count_id, pack_id, accessory_item_id, dyed_roll_id)"
                                " VALUES (:c, :p, :i, :r)"), {"c": c["id"], "p": pack.id, "i": pack.accessory_item_id, "r": roll})
