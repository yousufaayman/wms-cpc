"""Item 36: stock counts (spot check, rack count, cycle count).

1. Starting: a random share of the packs with stock (at least one), filtered
   by rack / category / client / item / size / color / variable value;
   several open counts at once (a pack in at most one, skipped packs
   reported); split per rack / category / client; nothing to count refused.
2. Counting: blind for counters (no system quantity / difference sent), scan
   only packs of this count, checker required, whole units, a recount
   replaces, the system quantity is read when counted; the default checker.
3. Rack counts: scan a rack first, every pack of the racks listed, a pack
   found that wasn't listed is added, wrong rack found and fixed by a move.
4. Results + closing + cancelling: off % against the threshold, every pack
   counted before closing, closed / cancelled = read-only, cancel frees packs.
5. Fixing (admin only, after closing): one adjustment of counted - system,
   linked on the line; fix all; nothing to fix / already fixed refused.
6. Gating: permissions, Fabric warehouse / accessories flag off refused, the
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
from backend.tests.test_accessory_variants import _template, _variant

SC = "/api/v1/stock-counts/"


@pytest.fixture(autouse=True)
def accessories_on(monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_ACCESSORIES", True)


@pytest.fixture
def s(client, auth_headers, db, setup, place, make_user):
    """10 packs of an elastic (PCS, 5 on rack a1 / 5 on a2), 2 packs of a
    thread (other category, client item, size L, color Red, a1), 1 emptied
    pack, all in the Accessory warehouse."""
    mgr = auth_headers("W_Manager")
    elastic = _create(client, mgr, setup).json()["id"]
    thread = _create(client, mgr, setup, category_id=setup["thr"].id, base_uom_id=setup["cone"].id,
                     description="Thread 40/2", client_id=setup["client"].id, size="L", color="Red").json()["id"]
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


def _one(client, s, **over):
    """Start one count and return its detail."""
    r = _start(client, s, **over)
    assert r.status_code == 201, r.text
    assert len(r.json()["counts"]) == 1
    return client.get(f"{SC}{r.json()['counts'][0]['id']}", headers=s["mgr"]).json()


def _code(r, status_code, detail):
    assert r.status_code == status_code, r.text
    assert r.json()["detail"] == detail, r.text


def _true_qty(s, ln):
    return Decimal(100) if ln["accessory_item_id"] == s["elastic"] else Decimal(6)


def _count_all(client, s, count, qty=None, **extra):
    """Count every line; `qty(line) -> Decimal` (default: what the system holds)."""
    for ln in count["lines"]:
        counted = qty(ln) if qty else _true_qty(s, ln)
        r = client.put(f"{SC}lines/{ln['id']}", json={"counted_qty": str(counted), "checker": "E-7", **extra},
                       headers=s["w"])
        assert r.status_code == 200, r.text


THR = lambda s: {"filters": {"category_ids": [s["setup"]["thr"].id]}}  # noqa: E731  (the 2 thread packs)


# ── 1. Starting ─────────────────────────────────────────────────────────────

def test_start_picks_a_random_share(client, s):
    c = _one(client, s, sample_pct=10)
    # Per item (the emptied pack is left out): elastic 10 packs -> 1, thread 2 packs -> ceil(0.2) = 1
    assert len(c["lines"]) == 2 and c["status"] == "open" and c["mode"] == "sample"
    assert {ln["accessory_item_id"] for ln in c["lines"]} == {s["elastic"], s["thread"]}
    assert c["summary"] == {"total": 2, "counted": 0, "off": 0, "off_pct": "0", "needs_recount": False,
                            "to_fix": 0, "wrong_rack": 0, "unplanned": 0}
    assert s["packs"][-1].id not in {ln["pack_id"] for ln in c["lines"]}


def test_sample_takes_every_item(client, db, s):
    """A small item (one pack) is never skipped; big ones get their share."""
    label = _create(client, s["mgr"], s["setup"], description="Care label").json()["id"]
    ledger.receive(db, s["worker"].id, s["wh"].id, [NewPack(label, Decimal(90))])
    db.commit()
    c = _one(client, s, sample_pct=30)
    per_item = {}
    for ln in c["lines"]:
        per_item[ln["accessory_item_id"]] = per_item.get(ln["accessory_item_id"], 0) + 1
    assert per_item == {s["elastic"]: 3, s["thread"]: 1, label: 1}   # ceil(3.0), ceil(0.6), at least 1


def test_several_open_counts_skip_taken_packs(client, s):
    first = _one(client, s, sample_pct=100, **THR(s))
    r = _start(client, s, sample_pct=100)
    assert r.status_code == 201, r.text
    assert r.json()["skipped"] == 2
    second = client.get(f"{SC}{r.json()['counts'][0]['id']}", headers=s["mgr"]).json()
    assert len(second["lines"]) == 10
    assert not {ln["pack_id"] for ln in first["lines"]} & {ln["pack_id"] for ln in second["lines"]}
    _code(_start(client, s, **THR(s)), 400, "no_packs")   # all taken


def test_start_filters_and_full_count(client, s):
    a1, setup = s["place"]["a1"], s["setup"]
    c = _one(client, s, sample_pct=100, filters={"rack_ids": [a1.id], "category_ids": [setup["cat"].id]})
    assert len(c["lines"]) == 5
    assert {ln["rack_id"] for ln in c["lines"]} == {a1.id}
    assert {ln["accessory_item_id"] for ln in c["lines"]} == {s["elastic"]}
    assert a1.rack_code in c["scope"] and setup["cat"].code in c["scope"]
    assert c["filters"]["rack_ids"] == [a1.id]


@pytest.mark.parametrize("filters, n", [
    (lambda s: {"client_ids": [s["setup"]["client"].id]}, 2),
    (lambda s: {"generic": True}, 10),
    (lambda s: {"client_ids": [s["setup"]["client"].id], "generic": True}, 12),
    (lambda s: {"sizes": ["L"]}, 2),
    (lambda s: {"colors": ["Red", "Blue"]}, 2),
    (lambda s: {"colors": ["Blue"]}, 0),
    (lambda s: {"item_ids": [s["elastic"]]}, 10),
    (lambda s: {"item_ids": [s["elastic"]], "sizes": ["L"]}, 0),   # filters must all match
])
def test_item_detail_and_client_filters(client, s, filters, n):
    r = _start(client, s, sample_pct=100, filters=filters(s))
    if n == 0:
        _code(r, 400, "no_packs")
    else:
        assert r.status_code == 201, r.text
        assert r.json()["counts"][0]["summary"]["total"] == n


def test_template_and_variable_value_filters(client, db, s):
    setup = s["setup"]
    t = _template(client, s["mgr"], setup, description="Price ticket")
    v1 = _variant(client, s["mgr"], t["id"], {"price": "34.99", "po_number": "45127"}).json()["id"]
    v2 = _variant(client, s["mgr"], t["id"], {"price": "34.99", "po_number": "99999"}).json()["id"]
    ledger.receive(db, s["worker"].id, s["wh"].id, [NewPack(v1, Decimal(50)), NewPack(v2, Decimal(50))])
    db.commit()
    by_template = _start(client, s, sample_pct=100, filters={"item_ids": [t["id"]]}).json()["counts"][0]
    assert by_template["summary"]["total"] == 2
    client.post(f"{SC}{by_template['id']}/cancel", json={"reason": "test"}, headers=s["mgr"])
    var = {"template_id": t["id"], "field_key": "po_number", "value": "45127"}
    c = _one(client, s, sample_pct=100, filters={"variables": [var]})
    assert [ln["accessory_item_id"] for ln in c["lines"]] == [v1]
    assert "po_number=45127" in c["scope"]

    opts = client.get(f"{SC}options", params={"warehouse_id": s["wh"].id}, headers=s["mgr"]).json()
    rows = {i["id"]: i for i in opts["items"]}
    thread = rows[s["thread"]]
    assert (thread["size"], thread["color"], thread["client_id"]) == ("L", "Red", setup["client"].id)
    assert thread["rack_ids"] == [s["place"]["a1"].id] and thread["category_id"] == setup["thr"].id
    assert rows[s["elastic"]]["rack_ids"] == sorted([s["place"]["a1"].id, s["place"]["a2"].id])
    assert rows[v1]["template_id"] == t["id"] and rows[v1]["values"]["po_number"] == "45127"
    assert rows[v1]["rack_ids"] == []                                      # waiting for put-away
    assert t["id"] not in rows                                             # templates hold no stock
    assert [x["key"] for x in next(x for x in opts["templates"] if x["id"] == t["id"])["fields"]] == ["price", "po_number"]
    assert [c["id"] for c in opts["clients"]] == [setup["client"].id]
    assert client.get(f"{SC}options", params={"warehouse_id": s["wh"].id}, headers=s["w"]).status_code == 403


def test_split_into_one_count_per_group(client, s):
    r = _start(client, s, sample_pct=100, split_by="rack", default_checker=" E-1 ")
    assert r.status_code == 201, r.text
    counts = r.json()["counts"]
    assert sorted(c["summary"]["total"] for c in counts) == [5, 7]      # a1: 5 elastic + 2 thread, a2: 5
    assert all(c["default_checker"] == "E-1" for c in counts)
    for c in counts:
        client.post(f"{SC}{c['id']}/cancel", json={"reason": "redo"}, headers=s["mgr"])
    by_client = _start(client, s, sample_pct=100, split_by="client").json()["counts"]
    assert sorted(c["summary"]["total"] for c in by_client) == [2, 10]
    assert any("Generic" in (c["scope"] or "") for c in by_client)


def test_start_nothing_to_count(client, s):
    _code(_start(client, s, filters={"rack_ids": [s["place"]["other"].id]}), 400, "no_packs")
    _code(_start(client, s, mode="rack", split_by="category", filters={"rack_ids": [s["place"]["a1"].id]}),
          400, "bad_split")


# ── 2. Counting ─────────────────────────────────────────────────────────────

def test_counting_is_blind_and_checked(client, db, s):
    c = _one(client, s, sample_pct=100, **THR(s))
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


def test_default_checker(client, s):
    c = _one(client, s, sample_pct=100, default_checker="E-1", **THR(s))
    assert c["default_checker"] == "E-1"
    url = f"{SC}{c['id']}/checker"
    assert client.put(url, json={"default_checker": "E-2"}, headers=s["w"]).status_code == 403
    assert client.put(url, json={"default_checker": " E-2 "}, headers=s["mgr"]).json()["default_checker"] == "E-2"
    assert client.put(url, json={"default_checker": ""}, headers=s["mgr"]).json()["default_checker"] is None


# ── 3. Rack counts ──────────────────────────────────────────────────────────

def test_rack_count(client, db, s):
    a1, a2 = s["place"]["a1"], s["place"]["a2"]
    c = _one(client, s, mode="rack", sample_pct=10, filters={"rack_ids": [a1.id], "category_ids": [99]})
    assert c["mode"] == "rack" and Decimal(c["sample_pct"]) == 100
    assert c["filters"] == {"rack_ids": [a1.id]}                 # racks only
    assert len(c["lines"]) == 7                                   # everything on a1
    _code(_start(client, s, mode="rack", filters={"rack_ids": [a1.id]}), 400, "rack_in_count")
    _code(_start(client, s, mode="rack"), 400, "no_racks")

    # Blind: counters don't see the system's rack in a rack count.
    assert all(ln["rack_code"] is None for ln in client.get(f"{SC}{c['id']}", headers=s["w"]).json()["lines"])
    rack = client.get(f"{SC}{c['id']}/rack", params={"barcode": a1.rack_code.lower()}, headers=s["w"])
    assert rack.status_code == 200 and rack.json()["id"] == a1.id
    _code(client.get(f"{SC}{c['id']}/rack", params={"barcode": a2.rack_code}, headers=s["w"]), 400, "rack_not_in_count")

    listed = c["lines"][0]
    _code(client.put(f"{SC}lines/{listed['id']}", json={"counted_qty": "1", "checker": "E-7"}, headers=s["w"]),
          400, "scan_rack")
    _code(client.put(f"{SC}lines/{listed['id']}", json={"counted_qty": "1", "checker": "E-7", "found_rack_id": a2.id},
                     headers=s["w"]), 400, "rack_not_in_count")

    # A pack from a2 found on a1: not listed, comes back unsaved, then added.
    stray = next(p for p in s["packs"] if p.rack_id == a2.id)
    scan = client.get(f"{SC}{c['id']}/scan", params={"barcode": f"{stray.id}*ACC"}, headers=s["w"]).json()
    assert scan["id"] is None and scan["unplanned"] is True and scan["rack_code"] is None
    found = client.post(f"{SC}{c['id']}/found", json={"pack_id": stray.id, "counted_qty": "100", "checker": "E-7",
                                                       "found_rack_id": a1.id}, headers=s["w"])
    assert found.status_code == 201, found.text
    _count_all(client, s, c, found_rack_id=a1.id)

    got = client.get(f"{SC}{c['id']}", headers=s["mgr"]).json()
    assert got["summary"]["total"] == 8 and got["summary"]["unplanned"] == 1
    # Wrong location is flagged on its own, not as off.
    assert got["summary"]["wrong_rack"] == 1 and got["summary"]["off"] == 0 and got["summary"]["to_fix"] == 1
    stray_line = next(ln for ln in got["lines"] if ln["pack_id"] == stray.id)
    assert stray_line["wrong_rack"] and stray_line["off"] is False and stray_line["rack_id"] == a2.id and stray_line["found_rack_code"] == a1.rack_code

    client.post(f"{SC}{c['id']}/close", headers=s["mgr"])
    fixed = client.post(f"{SC}lines/{stray_line['id']}/fix", headers=s["admin"])
    assert fixed.status_code == 200, fixed.text
    assert fixed.json()["pack_move_id"] and fixed.json()["adjustment_posting_id"] is None
    db.expire_all()
    assert db.get(models.AccessoryPack, stray.id).rack_id == a1.id
    move = db.get(models.AccessoryPackMove, fixed.json()["pack_move_id"])
    assert (move.from_rack_id, move.to_rack_id) == (a2.id, a1.id)
    _code(client.post(f"{SC}lines/{stray_line['id']}/fix", headers=s["admin"]), 400, "already_fixed")


def test_rack_count_refuses_a_pack_in_another_count(client, s):
    a1, a2 = s["place"]["a1"], s["place"]["a2"]
    other = _one(client, s, sample_pct=100, filters={"rack_ids": [a2.id]})
    c = _one(client, s, mode="rack", filters={"rack_ids": [a1.id]})
    pack = other["lines"][0]["pack_id"]
    _code(client.get(f"{SC}{c['id']}/scan", params={"barcode": f"{pack}*ACC"}, headers=s["w"]), 400, "in_other_count")
    # A sample count never adds packs.
    _code(client.get(f"{SC}{other['id']}/scan", params={"barcode": f"{c['lines'][0]['pack_id']}*ACC"},
                     headers=s["w"]), 400, "not_in_count")


def test_wrong_rack_fix_refused_when_moved_since(client, db, s):
    a1, a2 = s["place"]["a1"], s["place"]["a2"]
    c = _one(client, s, mode="rack", split_by="rack", filters={"rack_ids": [a1.id]})
    ln = c["lines"][0]
    client.put(f"{SC}lines/{ln['id']}", json={"counted_qty": str(_true_qty(s, ln)), "checker": "E-7",
                                              "found_rack_id": a1.id}, headers=s["w"])
    # Make it a wrong-rack find: the system had it on no rack when counted.
    line = db.get(models.StockCountLine, ln["id"])
    line.rack_id = None
    db.commit()
    for other in c["lines"][1:]:
        client.put(f"{SC}lines/{other['id']}", json={"counted_qty": str(_true_qty(s, other)), "checker": "E-7",
                                                     "found_rack_id": a1.id}, headers=s["w"])
    client.post(f"{SC}{c['id']}/close", headers=s["mgr"])
    pack = db.get(models.AccessoryPack, ln["pack_id"])
    pack.rack_id = a2.id         # moved after the count
    db.commit()
    _code(client.post(f"{SC}lines/{ln['id']}/fix", headers=s["admin"]), 400, "moved_since")


def test_rerack_while_counting_a_rack(client, db, s):
    a1, a2 = s["place"]["a1"], s["place"]["a2"]
    c = _one(client, s, mode="rack", filters={"rack_ids": [a1.id]})
    stray = next(p for p in s["packs"] if p.rack_id == a2.id)
    body = {"pack_id": stray.id, "counted_qty": "100", "checker": "E-7", "found_rack_id": a1.id}
    _code(client.post(f"{SC}{c['id']}/found", json={**body, "move_to_rack_id": a2.id}, headers=s["w"]),
          400, "rack_not_in_count")
    r = client.post(f"{SC}{c['id']}/found", json={**body, "move_to_rack_id": a1.id}, headers=s["w"])
    assert r.status_code == 201, r.text
    assert r.json()["moved_now"] is True and r.json()["moved_from_rack_code"] == a2.rack_code
    db.expire_all()
    assert db.get(models.AccessoryPack, stray.id).rack_id == a1.id
    # Saving again on the same rack doesn't move it twice.
    again = client.post(f"{SC}{c['id']}/found", json={**body, "move_to_rack_id": a1.id}, headers=s["w"]).json()
    assert again["moved_now"] is False and again["moved_during_count"] is True
    _count_all(client, s, c, found_rack_id=a1.id, move_to_rack_id=a1.id)   # the listed ones are already on a1

    got = client.get(f"{SC}{c['id']}", headers=s["mgr"]).json()
    line = next(ln for ln in got["lines"] if ln["pack_id"] == stray.id)
    assert line["wrong_rack"] and line["off"] is False and line["moved_during_count"] and line["rack_id"] == a2.id
    assert line["needs_fix"] is False and got["summary"]["to_fix"] == 0 and got["summary"]["wrong_rack"] == 1
    assert sum(1 for ln in got["lines"] if ln["moved_during_count"]) == 1
    client.post(f"{SC}{c['id']}/close", headers=s["mgr"])
    assert client.get(f"{SC}{c['id']}", headers=s["mgr"]).json()["lines"][0]["needs_fix"] is False


def test_rerack_while_counting_a_sample(client, db, monkeypatch, s):
    a2, other = s["place"]["a2"], s["place"]["other"]
    c = _one(client, s, sample_pct=100, **THR(s))   # 2 thread packs on a1
    first, second = c["lines"]
    url = f"{SC}lines/{first['id']}"
    _code(client.put(url, json={"counted_qty": "6", "checker": "E-7", "move_to_rack_id": other.id}, headers=s["w"]),
          404, "rack_not_found")
    r = client.put(url, json={"counted_qty": "6", "checker": "E-7", "move_to_rack_id": a2.id}, headers=s["w"]).json()
    assert r["moved_now"] is True and r["moved_from_rack_code"] == s["place"]["a1"].rack_code
    # A recount without a rack keeps the move and the rack it was on before.
    r = client.put(url, json={"counted_qty": "6", "checker": "E-7"}, headers=s["mgr"]).json()
    assert r["moved_during_count"] is True and r["wrong_rack"] is True and r["rack_id"] == s["place"]["a1"].id
    # Counted as 0 = not found: not moved.
    z = client.put(f"{SC}lines/{second['id']}", json={"counted_qty": "0", "checker": "E-7", "move_to_rack_id": a2.id},
                   headers=s["w"]).json()
    assert z["moved_now"] is False and z["pack_move_id"] is None
    db.expire_all()
    assert db.get(models.AccessoryPack, first["pack_id"]).rack_id == a2.id
    assert db.get(models.AccessoryPack, second["pack_id"]).rack_id == s["place"]["a1"].id

    # Re-racking needs assign_racks.
    from backend.api.v1.endpoints import stock_counts as ep
    real = ep.has_permission
    monkeypatch.setattr(ep, "has_permission", lambda db, u, perm: perm != ep.PERM_ASSIGN_RACKS and real(db, u, perm))
    assert client.put(url, json={"counted_qty": "6", "checker": "E-7", "move_to_rack_id": a2.id},
                      headers=s["w"]).status_code == 403


# ── 4. Results + closing + cancelling ───────────────────────────────────────

def test_results_and_closing(client, s):
    c = _one(client, s, sample_pct=100, threshold_pct=10)            # 12 packs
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
    _code(client.post(f"{SC}{c['id']}/cancel", json={"reason": "x"}, headers=s["mgr"]), 400, "not_open")


def test_close_needs_every_pack_counted(client, s):
    c = _one(client, s, sample_pct=100, **THR(s))
    ln = c["lines"][0]
    client.put(f"{SC}lines/{ln['id']}", json={"counted_qty": "6", "checker": "E-7"}, headers=s["w"])
    _code(client.post(f"{SC}{c['id']}/close", headers=s["mgr"]), 400, "not_all_counted")


def test_cancel(client, s):
    c = _one(client, s, sample_pct=100, **THR(s))
    ln = c["lines"][0]
    client.put(f"{SC}lines/{ln['id']}", json={"counted_qty": "6", "checker": "E-7"}, headers=s["w"])
    url = f"{SC}{c['id']}/cancel"
    assert client.post(url, json={"reason": "wrong racks"}, headers=s["w"]).status_code == 403
    _code(client.post(url, json={"reason": "   "}, headers=s["mgr"]), 400, "no_reason")
    r = client.post(url, json={"reason": " wrong racks "}, headers=s["mgr"])
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["status"] == "cancelled" and got["cancel_reason"] == "wrong racks" and got["closed_by_name"]
    assert got["summary"]["counted"] == 1                        # what was counted is kept
    _code(client.put(f"{SC}lines/{ln['id']}", json={"counted_qty": "6", "checker": "E-7"}, headers=s["w"]), 400, "closed")
    _code(client.post(f"{SC}lines/{ln['id']}/fix", headers=s["admin"]), 400, "not_closed")
    # Its packs are free again.
    assert _start(client, s, sample_pct=100, **THR(s)).json()["skipped"] == 0


# ── 5. Fixing ───────────────────────────────────────────────────────────────

def test_fix_posts_the_difference(client, db, s):
    c = _one(client, s, sample_pct=100, **THR(s))   # 2 thread packs of 6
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
    c = _one(client, s, sample_pct=100, **THR(s))
    _count_all(client, s, c)
    client.post(f"{SC}{c['id']}/close", headers=s["mgr"])
    _code(client.post(f"{SC}lines/{c['lines'][0]['id']}/fix", headers=s["admin"]), 400, "no_difference")
    assert client.post(f"{SC}{c['id']}/fix-all", headers=s["admin"]).json() == {"fixed": 0}


# ── 6. Gating ───────────────────────────────────────────────────────────────

def test_permissions_and_modules(client, auth_headers, monkeypatch, s):
    viewer = auth_headers("Viewer")
    assert client.get(SC, params={"warehouse_id": s["wh"].id}, headers=viewer).status_code == 403
    assert client.post(SC, json={"warehouse_id": s["wh"].id}, headers=s["w"]).status_code == 403   # counters can't start
    assert client.get(SC, params={"warehouse_id": s["wh"].id}, headers=s["w"]).status_code == 200
    assert client.post(SC, json={"warehouse_id": s["place"]["fab"].id}, headers=s["mgr"]).status_code == 400
    monkeypatch.setattr(settings, "FEATURE_ACCESSORIES", False)
    assert client.get(SC, params={"warehouse_id": s["wh"].id}, headers=s["mgr"]).status_code == 400


def test_database_refuses_a_line_that_is_two_things(client, db, s):
    c = _one(client, s, sample_pct=100, **THR(s))
    roll = db.execute(text("SELECT id FROM wms.dyed_fabric_rolls LIMIT 1")).scalar()
    pack = s["packs"][0]
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.execute(text("INSERT INTO wms.stock_count_lines (count_id) VALUES (:c)"), {"c": c["id"]})  # nothing
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.execute(text("INSERT INTO wms.stock_count_lines (count_id, pack_id, accessory_item_id, counted_qty)"
                            " VALUES (:c, :p, :i, 3)"), {"c": c["id"], "p": pack.id, "i": pack.accessory_item_id})
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.execute(text("UPDATE wms.stock_counts SET status = 'cancelled', closed_by = created_by,"
                            " closed_at = now() WHERE id = :c"), {"c": c["id"]})   # no reason
    if roll is not None:
        with pytest.raises(IntegrityError):
            with db.begin_nested():
                db.execute(text("INSERT INTO wms.stock_count_lines (count_id, pack_id, accessory_item_id, dyed_roll_id)"
                                " VALUES (:c, :p, :i, :r)"), {"c": c["id"], "p": pack.id, "i": pack.accessory_item_id, "r": roll})
