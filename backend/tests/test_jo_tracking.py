"""Item 42: issue to any job order, tracked only (until BOM integration).

Until accessory requirements come from BOM integration, an issue can take
any item to any job order that isn't archived. An item with no requirement
line on the JO is **tracked only**: no remaining, no over-issue reason. What
these tests prove:
1. a tracked-only line is accepted (no reason even for a big quantity),
   confirms, and shows in `/accessory-requirements/tracked` with issued /
   returned / out / pending; the dashboard's open job orders count it
2. returns of a tracked-only item: keyed on JO + item, only what is still
   out, only from a place it was issued to; the requirement path still works
3. archived job orders are invisible: no issue to one, no returns, not in
   the tracked list or the requirement list
4. the strict setting (`ACCESSORY_REQUIRE_REQUIREMENTS`) brings the old rule back
"""
from datetime import datetime, timezone
from decimal import Decimal

from backend.core.config import settings
from backend.tests.test_accessory_invariants import check_invariants
from backend.tests.test_accessory_issuing import (  # noqa: F401  (fixtures)
    REQS,
    _confirm,
    _issue,
    _jo,
    _scan,
    iss,
)
from backend.tests.test_accessory_items import accessories_on, setup  # noqa: F401  (fixtures)
from backend.tests.test_accessory_packs import place  # noqa: F401  (fixture)

OPS = "/api/v1/accessory-pack-ops"


def _tracked(client, s, **params):
    r = client.get(f"{REQS}tracked", params=params, headers=s["mgr"])
    assert r.status_code == 200, r.text
    return r.json()


def _returnable(client, s, jo=None):
    r = client.get(f"{OPS}/returns", params={"warehouse_id": s["wh"].id, "job_order_id": (jo or s["jo"]).job_order_id},
                   headers=s["worker"])
    return r


def _return_tracked(client, s, qty, **over):
    body = {"warehouse_id": s["wh"].id, "job_order_id": s["jo"].job_order_id, "accessory_item_id": s["other"],
            "qty": str(qty), "from_location_id": s["line"].id, "pack_id": s["other_pack"].id, **over}
    return client.post(f"{OPS}/returns", json=body, headers=s["worker"])


def test_tracked_only_issue_and_totals(client, db, iss):
    s = iss
    rid = _issue(client, s)
    # `other` is not on the JO's requirement list: accepted, no reason needed even for 45 of 50
    r = _scan(client, s, rid, 45, pack=s["other_pack"])
    assert r.status_code == 201, r.text
    line = r.json()
    assert line["jo_requirement_id"] is None and line["over_issue_reason"] is None

    (row,) = _tracked(client, s, job_order_id=s["jo"].job_order_id)
    assert row["accessory_item_id"] == s["other"]
    assert (Decimal(row["issued"]), Decimal(row["pending"])) == (0, 45)

    assert _confirm(client, s, rid).status_code == 200, "confirm skips the remaining check for tracked lines"
    (row,) = _tracked(client, s, job_order_id=s["jo"].job_order_id)
    assert (Decimal(row["issued"]), Decimal(row["returned"]), Decimal(row["out"]), Decimal(row["pending"])) == (45, 0, 45, 0)
    assert _tracked(client, s, search=row["item_code"])  # search by item code
    assert _tracked(client, s, search="no-such-thing-xyz") == []

    # The dashboard's open job orders count tracked items still out
    r = client.get(f"{REQS}open-job-orders", params={"warehouse_id": s["wh"].id, "limit": 50}, headers=s["mgr"])
    mine = [j for j in r.json() if j["job_order_id"] == s["jo"].job_order_id]
    assert mine and mine[0]["items_out"] == 1
    db.expire_all()
    check_invariants(db)


def test_tracked_only_returns(client, db, iss):
    s = iss
    rid = _issue(client, s)
    assert _scan(client, s, rid, 20, pack=s["other_pack"]).status_code == 201
    assert _confirm(client, s, rid).status_code == 200

    r = _returnable(client, s)
    assert r.status_code == 200, r.text
    (line,) = r.json()
    assert line["jo_requirement_id"] is None and line["accessory_item_id"] == s["other"]
    assert Decimal(line["out"]) == 20 and [loc["id"] for loc in line["locations"]] == [s["line"].id]

    r = _return_tracked(client, s, 21)
    assert r.status_code == 400 and "Only 20" in r.text
    elsewhere = _jo(db, None)  # nothing issued from there to this JO
    db.commit()
    r = _return_tracked(client, s, 5, job_order_id=elsewhere.job_order_id)
    assert r.status_code == 400 and "wasn't issued to" in r.text
    r = _return_tracked(client, s, 5, accessory_item_id=None)
    assert r.status_code == 400 and "requirement line or the item" in r.text

    r = _return_tracked(client, s, 8)
    assert r.status_code == 201, r.text
    (row,) = _tracked(client, s, job_order_id=s["jo"].job_order_id)
    assert (Decimal(row["issued"]), Decimal(row["returned"]), Decimal(row["out"])) == (20, 8, 12)
    db.expire_all()
    check_invariants(db)


def test_requirement_lines_still_work_next_to_tracked(client, db, iss):
    s = iss
    rid = _issue(client, s)
    assert _scan(client, s, rid, 10).status_code == 201  # on the list
    assert _scan(client, s, rid, 5, pack=s["other_pack"]).status_code == 201  # tracked only
    r = _scan(client, s, rid, 35)  # 10 + 35 > 40 needed: still needs a reason
    assert r.status_code == 400 and "over-issue needs a reason" in r.text
    assert _confirm(client, s, rid).status_code == 200
    lines = _returnable(client, s).json()
    assert [(line["jo_requirement_id"], Decimal(line["out"])) for line in lines] == [(s["req"].id, 10), (None, 5)]


def test_archived_job_orders_are_invisible(client, db, iss):
    s = iss
    rid = _issue(client, s)
    assert _scan(client, s, rid, 3, pack=s["other_pack"]).status_code == 201
    assert _confirm(client, s, rid).status_code == 200
    open_rid = _issue(client, s)  # an open issue to the JO, before it's archived
    s["jo"].archived_at = datetime.now(timezone.utc)
    db.commit()

    assert _tracked(client, s, job_order_id=s["jo"].job_order_id) == []
    r = client.get(REQS, params={"job_order_id": s["jo"].job_order_id}, headers=s["mgr"])
    assert r.json()["total"] == 0
    assert _returnable(client, s).status_code == 404
    assert _return_tracked(client, s, 1).status_code == 404
    r = client.post("/api/v1/internal-receipts/", json={
        "source_warehouse_id": s["wh"].id, "target_logical_location_id": s["line"].id,
        "job_order_id": s["jo"].job_order_id}, headers=s["mgr"])
    assert r.status_code == 404
    assert _scan(client, s, open_rid, 1).status_code == 404


def test_strict_setting_needs_a_requirement_line(client, db, iss, monkeypatch):
    s = iss
    monkeypatch.setattr(settings, "ACCESSORY_REQUIRE_REQUIREMENTS", True)
    rid = _issue(client, s)
    r = _scan(client, s, rid, 1, pack=s["other_pack"])
    assert r.status_code == 400 and "requirement list" in r.text
    assert _scan(client, s, rid, 1).status_code == 201
