"""Item 34: returnable tools, part 2 (check-out / check-in to a sewing line,
retire / lost on a line, history, by line, out too long).

A tool's holder is a sewing line (`core.production_phases`, type sewing).
out = out − in − lost (per line too); a `retired` row with a line = lost
on that line. Rules: `domains/accessories/tools.py`.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from backend import models
from backend.tests.test_accessory_items import accessories_on, setup  # noqa: F401  (fixtures)
from backend.tests.test_accessory_packs import place  # noqa: F401  (fixture)
from backend.tests.test_returnable_tools import TOOLS, _added, _line, t  # noqa: F401  (fixture t)


@pytest.fixture
def k(client, auth_headers, db, t, make_user):
    """Item-33 fixture + one piece, one pack of 10, a worker user and an admin."""
    worker = make_user("W_Worker")
    h = auth_headers(user=worker)
    piece = _added(client, t["h"], t, accessory_item_id=t["piece"], count=1)[0]["unit"]
    pack = _added(client, t["h"], t, accessory_item_id=t["pack"], qty="10")[0]["unit"]
    return {**t, "w": h, "worker": worker, "admin": auth_headers(role="admin"), "pc": piece["id"], "pk": pack["id"]}


def _out(client, h, unit_id, line, qty=None, note=None):
    body = {"unit_id": unit_id, "phase_id": line.phase_id, "note": note}
    if qty is not None:
        body["qty"] = str(qty)
    return client.post(f"{TOOLS}/check-out", json=body, headers=h)


def _in(client, h, unit_id, line=None, qty=None, rack_id=None):
    body = {"unit_id": unit_id, "phase_id": line.phase_id if line else None, "rack_id": rack_id}
    if qty is not None:
        body["qty"] = str(qty)
    return client.post(f"{TOOLS}/check-in", json=body, headers=h)


def _ok(r):
    assert r.status_code == 201, r.text
    return r.json()


def _unit(client, h, unit_id):
    return client.get(f"{TOOLS}/{unit_id}", headers=h).json()


def _nums(u):
    return [Decimal(u[k]) for k in ("owned", "out", "in_stock", "retired")]


def _retire(client, h, unit_id, reason="broken", qty=None, lost_on=None):
    body = {"reason": reason, "lost_on_phase_id": lost_on.phase_id if lost_on else None}
    if qty is not None:
        body["qty"] = str(qty)
    return client.post(f"{TOOLS}/units/{unit_id}/retire", json=body, headers=h)


# ── Lines ───────────────────────────────────────────────────────────────────

def test_only_sewing_lines(client, db, k):
    cutting = _line(db, kind="cutting")
    names = {r["phase_id"] for r in client.get(f"{TOOLS}/lines", headers=k["w"]).json()}
    assert {k["line"].phase_id, k["line2"].phase_id} <= names and cutting.phase_id not in names
    r = _out(client, k["w"], k["pc"], cutting)
    assert r.status_code == 400 and "not a sewing line" in r.json()["detail"]


# ── Check out ───────────────────────────────────────────────────────────────

def test_check_out_a_piece(client, k):
    out = _ok(_out(client, k["w"], k["pc"], k["line"], note="M-12"))
    assert _nums(out["unit"]) == [1, 1, 0, 0]
    assert [(h["phase_id"], Decimal(h["qty"])) for h in out["unit"]["held_by"]] == [(k["line"].phase_id, 1)]
    r = _out(client, k["w"], k["pc"], k["line2"])
    assert r.status_code == 400 and k["line"].phase_name in r.json()["detail"]
    assert _out(client, k["w"], k["pc"], k["line"], qty=2).status_code == 400  # a piece moves as one


def test_check_out_from_a_pack(client, k):
    _ok(_out(client, k["w"], k["pk"], k["line"], qty=6))
    _ok(_out(client, k["w"], k["pk"], k["line2"], qty=3))
    r = _out(client, k["w"], k["pk"], k["line"], qty=2)
    assert r.status_code == 400 and "Only 1" in r.json()["detail"]
    assert _out(client, k["w"], k["pk"], k["line"]).status_code == 400  # a pack needs a qty
    assert _out(client, k["w"], k["pk"], k["line"], qty="0.5").status_code == 400
    u = _unit(client, k["h"], k["pk"])
    assert _nums(u) == [10, 9, 1, 0]
    assert {h["phase_id"]: Decimal(h["qty"]) for h in u["held_by"]} == {k["line"].phase_id: 6, k["line2"].phase_id: 3}


# ── Check in ────────────────────────────────────────────────────────────────

def test_check_in_a_piece_needs_no_line_and_can_take_a_rack(client, k):
    assert "in the warehouse" in _in(client, k["w"], k["pc"]).json()["detail"]
    _ok(_out(client, k["w"], k["pc"], k["line"]))
    back = _ok(_in(client, k["w"], k["pc"], rack_id=k["place"]["a2"].id))
    assert _nums(back["unit"]) == [1, 0, 1, 0] and back["unit"]["held_by"] == []
    assert back["unit"]["rack_code"] == k["place"]["a2"].rack_code
    _ok(_out(client, k["w"], k["pc"], k["line"]))
    assert _in(client, k["w"], k["pc"], rack_id=k["place"]["other"].id).status_code == 400  # other warehouse


def test_check_in_a_pack_per_line(client, k):
    _ok(_out(client, k["w"], k["pk"], k["line"], qty=6))
    _ok(_out(client, k["w"], k["pk"], k["line2"], qty=3))
    assert "Which line" in _in(client, k["w"], k["pk"], qty=1).json()["detail"]
    r = _in(client, k["w"], k["pk"], k["line2"], qty=4)
    assert r.status_code == 400 and "holds only 3" in r.json()["detail"]
    _ok(_in(client, k["w"], k["pk"], k["line"], qty=2))
    u = _unit(client, k["h"], k["pk"])
    assert _nums(u) == [10, 7, 3, 0]
    assert {h["phase_id"]: Decimal(h["qty"]) for h in u["held_by"]} == {k["line"].phase_id: 4, k["line2"].phase_id: 3}


# ── Retire / lost ───────────────────────────────────────────────────────────

def test_retire_is_admin_only_with_a_reason(client, k, auth_headers):
    assert _retire(client, auth_headers(role="W_Manager"), k["pk"], qty=1).status_code == 403
    assert _retire(client, k["admin"], k["pk"], reason="  ", qty=1).status_code in (400, 422)
    _ok(_out(client, k["w"], k["pk"], k["line"], qty=8))
    r = _retire(client, k["admin"], k["pk"], qty=3)
    assert r.status_code == 400 and "check it in first" in r.json()["detail"]
    assert _nums(_ok(_retire(client, k["admin"], k["pk"], qty=2))["unit"]) == [8, 8, 0, 2]


def test_lost_on_a_line_ends_its_custody_and_is_recorded(client, k):
    _ok(_out(client, k["w"], k["pk"], k["line"], qty=5))
    _ok(_out(client, k["w"], k["pc"], k["line2"]))
    assert _retire(client, k["admin"], k["pk"], qty=6, lost_on=k["line"]).status_code == 400
    assert _retire(client, k["admin"], k["pk"], qty=1, lost_on=k["line2"]).status_code == 400  # holds none
    pack = _ok(_retire(client, k["admin"], k["pk"], reason="lost", qty=2, lost_on=k["line"]))["unit"]
    assert _nums(pack) == [8, 3, 5, 2]
    piece = _ok(_retire(client, k["admin"], k["pc"], reason="fell in the bin", lost_on=k["line2"]))["unit"]
    assert _nums(piece) == [0, 0, 0, 1] and piece["held_by"] == []
    assert _out(client, k["w"], k["pc"], k["line"]).status_code == 400  # retired piece can't move

    rows = client.get(f"{TOOLS}/retired", params={"warehouse_id": k["wh"].id}, headers=k["h"]).json()
    assert [(r["unit_id"], r["lost"], r["phase_name"], r["reason"], Decimal(r["qty"])) for r in rows] == [
        (k["pc"], True, k["line2"].phase_name, "fell in the bin", 1),
        (k["pk"], True, k["line"].phase_name, "lost", 2),
    ]
    assert rows[0]["created_by_name"] and rows[0]["item_code"]


# ── History, by line, out too long ──────────────────────────────────────────

def test_history_oldest_first(client, k):
    _ok(_out(client, k["w"], k["pk"], k["line"], qty=4, note="M-7"))
    _ok(_in(client, k["w"], k["pk"], k["line"], qty=1))
    rows = client.get(f"{TOOLS}/units/{k['pk']}/history", headers=k["h"]).json()
    assert [(r["movement_type"], Decimal(r["qty"]), r["phase_name"], r["note"]) for r in rows] == [
        ("added", 10, None, None), ("out", 4, k["line"].phase_name, "M-7"), ("in", 1, k["line"].phase_name, None),
    ]
    assert rows[1]["created_by"] == k["worker"].id


def _aged(db, unit_id, line, kind, qty, days_ago, user):
    db.add(models.ReturnableMovement(unit_id=unit_id, movement_type=kind, qty=qty, phase_id=line.phase_id,
                                     created_by=user.id,
                                     created_at=datetime.now(timezone.utc) - timedelta(days=days_ago)))
    db.flush()


def test_out_since_by_line_and_overdue(client, db, k):
    # Line 1: took 2 twenty days ago, 1 more five days ago (doesn't reset the clock).
    # Line 2: took 3 twenty days ago, gave all back ten days ago, took 1 again two days ago.
    _aged(db, k["pk"], k["line"], "out", 2, 20, k["worker"])
    _aged(db, k["pk"], k["line2"], "out", 3, 20, k["worker"])
    _aged(db, k["pk"], k["line2"], "in", 3, 10, k["worker"])
    _aged(db, k["pk"], k["line"], "out", 1, 5, k["worker"])
    _aged(db, k["pk"], k["line2"], "out", 1, 2, k["worker"])

    lines = {r["phase_id"]: r for r in client.get(f"{TOOLS}/by-line", params={"warehouse_id": k["wh"].id},
                                                  headers=k["h"]).json()}
    one, two = lines[k["line"].phase_id]["tools"][0], lines[k["line2"].phase_id]["tools"][0]
    assert Decimal(one["qty"]) == 3 and Decimal(two["qty"]) == 1

    late = client.get(f"{TOOLS}/overdue", params={"warehouse_id": k["wh"].id}, headers=k["h"]).json()
    assert [(r["phase_id"], Decimal(r["qty"]), r["days_out"]) for r in late] == [(k["line"].phase_id, 3, 20)]
    assert len(client.get(f"{TOOLS}/overdue", params={"warehouse_id": k["wh"].id, "days": 1},
                          headers=k["h"]).json()) == 2


# ── Undo, access ────────────────────────────────────────────────────────────

def test_undo_check_out_and_in(client, auth_headers, k):
    out = _ok(_out(client, k["w"], k["pk"], k["line"], qty=4))
    assert client.delete(f"{TOOLS}/movements/{out['movement_id']}",
                         headers=auth_headers(role="W_Worker")).status_code == 403  # someone else
    assert client.delete(f"{TOOLS}/movements/{out['movement_id']}", headers=k["w"]).status_code == 204
    assert _nums(_unit(client, k["h"], k["pk"]))[1] == 0

    out = _ok(_out(client, k["w"], k["pk"], k["line"], qty=4))
    back = _ok(_in(client, k["w"], k["pk"], k["line"], qty=1))
    r = client.delete(f"{TOOLS}/movements/{out['movement_id']}", headers=k["w"])
    assert r.status_code == 400 and "used since" in r.json()["detail"]
    assert client.delete(f"{TOOLS}/movements/{back['movement_id']}", headers=k["admin"]).status_code == 204
    retired = _ok(_retire(client, k["admin"], k["pk"], qty=1))
    assert client.delete(f"{TOOLS}/movements/{retired['movement_id']}", headers=k["admin"]).status_code == 400


def test_access(client, auth_headers, k):
    viewer = auth_headers(role="Viewer")
    assert _out(client, viewer, k["pc"], k["line"]).status_code == 403
    assert client.get(f"{TOOLS}/by-line", params={"warehouse_id": k["wh"].id}, headers=viewer).status_code == 200
    assert client.get(f"{TOOLS}/retired", params={"warehouse_id": k["wh"].id}, headers=viewer).status_code == 200
    assert _ok(_out(client, auth_headers(role="W_Manager"), k["pc"], k["line"]))
