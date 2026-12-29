"""Item 29: needle exchanges.

1. Scanning: only a needle pack (NDL, whole-piece unit) of this warehouse with
   stock; everything else is refused with a code the page translates.
2. One for one: a replacement's returned counts add up to the needles issued;
   a machine set-up gets none back and needs `needle_setup` (W_Manager, admin).
3. Stock: one `issue` ledger row with no job order, pointing at the exchange;
   whole pack empties the pack; issued_by = the login.
4. Register: today's rows, newest first, fragments-missing flagged; an admin
   reversal puts the needles back and shows the row as reversed.
5. Gating: Viewer can't exchange, needles flag off = 404, Fabric warehouse
   refused, DB refuses a bad row written around the service, JO reports
   skip needle issues.
6. Register (item 30): date range (max 93 days), line / type / condition /
   employee ID filters, hide reversed, any role reads it; needle stock.
"""
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend import models
from backend.core.config import settings
from backend.domains.posting import accessory as ledger
from backend.domains.posting.accessory import NewPack
from backend.tests.test_accessory_items import _create, _uom, setup  # noqa: F401  (fixture)
from backend.tests.test_accessory_packs import place  # noqa: F401  (fixture)
from backend.tests.test_returnable_tools import _line

NX = "/api/v1/needle-exchanges/"


@pytest.fixture(autouse=True)
def needles_on(monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_ACCESSORIES", True)
    monkeypatch.setattr(settings, "FEATURE_NEEDLES", True)


def _ndl(db, uom):
    cat = db.query(models.AccessoryCategory).filter_by(code="NDL").first()
    if cat is None:
        cat = models.AccessoryCategory(code="NDL", name_en="Needles", name_ar="إبر", default_uom_id=uom.id)
        db.add(cat)
        db.flush()
    return cat


@pytest.fixture
def n(client, auth_headers, db, setup, place, make_user):
    """A needle item (PCS), a plain item, a sewing line, a worker and a pack
    of 10 needles in the Accessory warehouse."""
    mgr = auth_headers("W_Manager")
    ndl = _ndl(db, setup["pcs"])
    needle = _create(client, mgr, setup, category_id=ndl.id, base_uom_id=setup["pcs"].id, description="DBx1 Nm90").json()
    plain = _create(client, mgr, setup).json()
    worker = make_user("W_Worker")
    _, (pack,) = ledger.receive(db, worker.id, place["acc"].id, [NewPack(needle["id"], Decimal(10))])
    db.commit()
    return {"needle": needle["id"], "plain": plain["id"], "line": _line(db), "worker": worker,
            "w": auth_headers(user=worker), "mgr": mgr, "wh": place["acc"], "place": place, "pack": pack.id}


def _body(n, **over):
    return {"warehouse_id": n["wh"].id, "phase_id": n["line"].phase_id, "received_by": "E-1042",
            "pack_id": n["pack"], "qty_issued": 1, "returned_whole": 1, **over}


def _post(client, h, n, **over):
    return client.post(NX, json=_body(n, **over), headers=h)


def _code(r, status_code, detail):
    assert r.status_code == status_code, r.text
    assert r.json()["detail"] == detail, r.text


# ── 1. Scanning ─────────────────────────────────────────────────────────────

def test_scan_only_needle_packs_here_with_stock(client, db, n):
    url = f"{NX}pack"
    ok = client.get(url, params={"warehouse_id": n["wh"].id, "barcode": f" {n['pack']}*acc "}, headers=n["w"])
    assert ok.status_code == 200 and Decimal(ok.json()["quantity"]) == 10

    _code(client.get(url, params={"warehouse_id": n["wh"].id, "barcode": "hello"}, headers=n["w"]), 400, "not_label")
    _code(client.get(url, params={"warehouse_id": n["wh"].id, "barcode": "999999999*ACC"}, headers=n["w"]), 404, "not_found")
    _code(client.get(url, params={"warehouse_id": n["place"]["acc2"].id, "barcode": f"{n['pack']}*ACC"},
                     headers=n["w"]), 400, "other_warehouse")
    _, (plain,) = ledger.receive(db, n["worker"].id, n["wh"].id, [NewPack(n["plain"], Decimal(5))])
    db.commit()
    _code(client.get(url, params={"warehouse_id": n["wh"].id, "barcode": f"{plain.id}*ACC"}, headers=n["w"]),
          400, "not_needle")
    fab = client.get(url, params={"warehouse_id": n["place"]["fab"].id, "barcode": f"{n['pack']}*ACC"}, headers=n["w"])
    assert fab.status_code == 400


def test_needles_must_be_whole_pieces(client, auth_headers, db, setup, n):
    metres = _uom(db, "QNM")
    metres.allows_decimals = True
    db.flush()
    item = _create(client, n["mgr"], setup, category_id=_ndl(db, setup["pcs"]).id, base_uom_id=metres.id).json()
    _, (pack,) = ledger.receive(db, n["worker"].id, n["wh"].id, [NewPack(item["id"], Decimal(3))])
    db.commit()
    _code(_post(client, n["w"], n, pack_id=pack.id), 400, "whole_unit")


# ── 2 + 3. One for one, stock ───────────────────────────────────────────────

def test_replacement_is_one_for_one_and_posts_an_issue(client, db, n):
    _code(_post(client, n["w"], n, qty_issued=2, returned_whole=1), 400, "must_match")
    _code(_post(client, n["w"], n, qty_issued=11, returned_whole=11), 400, "too_many")

    r = _post(client, n["w"], n, qty_issued=3, returned_whole=1, returned_broken_complete=1, returned_broken_missing=1,
              received_by="  E-7  ", note=" line 3 machine 12 ")
    assert r.status_code == 201, r.text
    row = r.json()
    assert (row["qty_issued"], row["issued_by"], row["received_by"], row["note"]) == (3, n["worker"].id, "E-7",
                                                                                      "line 3 machine 12")
    assert row["fragments_missing"] is True and row["is_reversed"] is False and row["phase_name"] == n["line"].phase_name
    assert ledger.pack_quantity(db, n["pack"]) == 7

    entry = db.query(models.AccessoryLedgerEntry).filter_by(needle_exchange_id=row["id"]).one()
    assert (entry.entry_type, entry.qty_delta, entry.job_order_id, entry.posting_id) == (
        "issue", Decimal(-3), None, row["posting_id"])
    hist = client.get(f"/api/v1/accessory-packs/{n['pack']}/ledger", headers=n["w"]).json()
    assert any(h["needle_exchange_id"] == row["id"] and h["location_name"] == n["line"].phase_name for h in hist)


def test_whole_pack_empties_it(client, db, n):
    r = _post(client, n["w"], n, whole_pack=True, qty_issued=None, returned_whole=10)
    assert r.status_code == 201, r.text
    assert r.json()["qty_issued"] == 10 and r.json()["whole_pack"] is True
    assert db.get(models.AccessoryPack, n["pack"]).status == "empty"
    _code(_post(client, n["w"], n), 400, "empty")


def test_machine_setup_is_for_managers_and_returns_nothing(client, auth_headers, db, n):
    _code(_post(client, n["w"], n, exchange_type="machine_setup", returned_whole=0), 403, "setup_manager")
    _code(_post(client, n["mgr"], n, exchange_type="machine_setup", qty_issued=2, returned_whole=1), 400,
          "setup_returned")
    ok = _post(client, n["mgr"], n, exchange_type="machine_setup", qty_issued=2, returned_whole=0)
    assert ok.status_code == 201 and ok.json()["exchange_type"] == "machine_setup"
    assert _post(client, auth_headers("admin"), n, exchange_type="machine_setup", returned_whole=0).status_code == 201
    assert ledger.pack_quantity(db, n["pack"]) == 7


def test_line_receiver_and_permissions(client, auth_headers, db, n):
    _code(_post(client, n["w"], n, phase_id=_line(db, kind="cutting").phase_id), 400, "not_line")
    assert _post(client, n["w"], n, received_by="   ").json()["detail"] == "no_receiver"
    assert _post(client, n["w"], n, received_by="").status_code == 422
    assert _post(client, auth_headers("Viewer"), n).status_code == 403
    assert client.get(f"{NX}pack", params={"warehouse_id": n["wh"].id, "barcode": f"{n['pack']}*ACC"},
                      headers=auth_headers("Viewer")).status_code == 403


# ── 4. Register + reversal ──────────────────────────────────────────────────

def test_register_today_and_reversal(client, auth_headers, db, n):
    first = _post(client, n["w"], n).json()
    second = _post(client, n["w"], n, qty_issued=2, returned_whole=1, returned_broken_missing=1).json()
    rows = client.get(NX, params={"warehouse_id": n["wh"].id}, headers=auth_headers("Viewer")).json()
    assert [r["id"] for r in rows] == [second["id"], first["id"]]
    assert [r["fragments_missing"] for r in rows] == [True, False]
    assert client.get(NX, params={"warehouse_id": n["wh"].id, "day": "2020-01-01"}, headers=n["w"]).json() == []
    assert client.get(NX, params={"warehouse_id": n["place"]["acc2"].id}, headers=n["w"]).json() == []

    admin = auth_headers("admin")
    rev = client.post(f"/api/v1/accessory-postings/{second['posting_id']}/reverse", json={"reason": "wrong pack"},
                      headers=admin)
    assert rev.status_code == 201, rev.text
    assert ledger.pack_quantity(db, n["pack"]) == 9
    back = db.query(models.AccessoryLedgerEntry).filter_by(needle_exchange_id=second["id"]).count()
    assert back == 2  # the issue + its reversal, both linked to the exchange
    rows = client.get(NX, params={"warehouse_id": n["wh"].id}, headers=n["w"]).json()
    assert {r["id"]: r["is_reversed"] for r in rows} == {second["id"]: True, first["id"]: False}


# ── 5. Gating, database, reports ────────────────────────────────────────────

def test_needles_flag_off_is_404(client, monkeypatch, n):
    monkeypatch.setattr(settings, "FEATURE_NEEDLES", False)
    assert client.get(f"{NX}lines", headers=n["w"]).status_code == 404
    assert _post(client, n["w"], n).status_code == 404


def test_lines_are_sewing_lines(client, db, n):
    cutting = _line(db, kind="cutting")
    ids = [x["phase_id"] for x in client.get(f"{NX}lines", headers=n["w"]).json()]
    assert n["line"].phase_id in ids and cutting.phase_id not in ids


def test_database_refuses_a_bad_exchange_and_a_jo_less_issue(db, n):
    def insert(**over):
        row = {"warehouse_id": n["wh"].id, "phase_id": n["line"].phase_id, "exchange_type": "replacement",
               "received_by": "E-1", "pack_id": n["pack"], "accessory_item_id": n["needle"], "qty_issued": 2,
               "returned_whole": 1, "issued_by": n["worker"].id, **over}
        cols = ", ".join(row)
        with pytest.raises(IntegrityError):
            with db.begin_nested():
                db.execute(text(f"INSERT INTO wms.needle_exchanges ({cols}) VALUES ({', '.join(':' + c for c in row)})"),
                           row)

    insert()                                                  # 1 back for 2 issued
    insert(exchange_type="machine_setup", returned_whole=1, qty_issued=1)  # set-up with needles back
    insert(exchange_type="other", returned_whole=2)
    insert(accessory_item_id=n["plain"], returned_whole=2)    # item doesn't match the pack
    with pytest.raises(Exception):
        ledger.post(db, n["worker"].id, [ledger.LedgerLine(n["pack"], "issue", Decimal(-1))])


def test_jo_reports_skip_needle_issues(client, db, n):
    assert _post(client, n["w"], n).status_code == 201
    from backend.crud import accessory_analytics
    rows = accessory_analytics.issued_to_jos(db, n["wh"].id, None, None)
    assert all(r.get("job_order_id") is not None for r in rows)


# ── 6. The register: filters, range, stock (item 30) ────────────────────────

def test_register_filters(client, auth_headers, db, n):
    from datetime import datetime, timedelta
    from backend.domains.accessories.weighing import LOCAL_TZ

    other_line = _line(db)
    whole = _post(client, n["w"], n, received_by="E-1042").json()
    missing = _post(client, n["w"], n, qty_issued=2, returned_whole=1, returned_broken_missing=1,
                    phase_id=other_line.phase_id, received_by="E-77").json()
    complete = _post(client, n["w"], n, returned_whole=0, returned_broken_complete=1, received_by="E-1050").json()
    setup = _post(client, n["mgr"], n, exchange_type="machine_setup", returned_whole=0, received_by="E-9").json()
    # `whole` happened 10 days ago (Cairo).
    old = datetime.now(LOCAL_TZ) - timedelta(days=10)
    db.query(models.NeedleExchange).filter_by(id=whole["id"]).update({"issued_at": old})
    db.commit()
    today = datetime.now(LOCAL_TZ).date()
    viewer = auth_headers("Viewer")  # read-only roles may read the register

    def ids(**params):
        r = client.get(NX, params={"warehouse_id": n["wh"].id, **params}, headers=viewer)
        assert r.status_code == 200, r.text
        return {x["id"] for x in r.json()}

    assert ids() == {missing["id"], complete["id"], setup["id"]}             # default: today
    assert ids(day=old.date().isoformat()) == {whole["id"]}                  # item 29's ?day= still works
    span = {"date_from": (today - timedelta(days=10)).isoformat(), "date_to": today.isoformat()}
    assert ids(**span) == {whole["id"], missing["id"], complete["id"], setup["id"]}
    assert ids(**span, phase_id=other_line.phase_id) == {missing["id"]}
    assert ids(**span, exchange_type="machine_setup") == {setup["id"]}
    assert ids(**span, condition="missing") == {missing["id"]}
    assert ids(**span, condition="broken") == {missing["id"], complete["id"]}
    assert ids(**span, condition="whole") == {whole["id"]}                   # a set-up isn't "all whole"
    assert ids(**span, received_by="e-10") == {whole["id"], complete["id"]}  # part of it, case ignored
    assert ids(**span, received_by="%") == set()                             # LIKE wildcards are literal

    rev = client.post(f"/api/v1/accessory-postings/{missing['posting_id']}/reverse", json={"reason": "wrong"},
                      headers=auth_headers("admin"))
    assert rev.status_code == 201, rev.text
    assert missing["id"] in ids(**span)
    assert ids(**span, hide_reversed="true") == {whole["id"], complete["id"], setup["id"]}


def test_register_range_is_checked(client, n):
    def get(**params):
        return client.get(NX, params={"warehouse_id": n["wh"].id, **params}, headers=n["w"])

    _code(get(date_from="2026-03-02", date_to="2026-03-01"), 400, "bad_range")
    _code(get(date_from="2026-01-01", date_to="2026-04-04"), 400, "range_too_long")  # 94 days
    assert get(date_from="2026-01-01", date_to="2026-04-03").status_code == 200       # 93 days
    assert get(condition="nope").status_code == 422
    assert client.get(NX, params={"warehouse_id": n["place"]["fab"].id}, headers=n["w"]).status_code >= 400


def test_needle_stock(client, auth_headers, db, setup, n):
    # A second needle pack of the same item and an emptied one; a plain item's pack doesn't count.
    worker = n["worker"]
    _, (p2, p3) = ledger.receive(db, worker.id, n["wh"].id, [NewPack(n["needle"], Decimal(5)), NewPack(n["needle"], Decimal(1))])
    ledger.receive(db, worker.id, n["wh"].id, [NewPack(n["plain"], Decimal(50))])
    db.commit()
    assert _post(client, n["w"], n, pack_id=p3.id, whole_pack=True).status_code == 201
    r = client.get(f"{NX}stock", params={"warehouse_id": n["wh"].id}, headers=auth_headers("Viewer"))
    assert r.status_code == 200, r.text
    (row,) = r.json()
    assert row["accessory_item_id"] == n["needle"]
    assert Decimal(row["on_hand"]) == 15 and row["packs"] == 2
    assert client.get(f"{NX}stock", params={"warehouse_id": n["place"]["acc2"].id}, headers=n["w"]).json() == []
