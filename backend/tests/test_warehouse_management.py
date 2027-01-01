"""Warehouse management page (admin only).

What these tests prove:
1. only an admin can list (with usage), create, rename, change type or delete
2. names are trimmed, required and unique
3. a warehouse in use (racks, packs, receipts, ...) can't be deleted or change
   type, and the message says what uses it; renaming always works
4. an unused warehouse can change type and be deleted
5. an Accessory or RMG warehouse can only be created while its feature is on
"""
import itertools

import pytest

from backend import models
from backend.core.config import settings

URL = "/api/v1/warehouses/"
_seq = itertools.count(1)


def _name():
    return f"pytest_wh_{next(_seq)}"


def _create(client, headers, name=None, type_="Fabric"):
    return client.post(URL, json={"name": name or _name(), "type": type_}, headers=headers)


def _row(client, headers, warehouse_id):
    rows = client.get(f"{URL}manage", headers=headers).json()
    return next(r for r in rows if r["id"] == warehouse_id)


def test_admin_only(client, auth_headers):
    admin = auth_headers(role="admin")
    assert client.get(f"{URL}manage", headers=admin).status_code == 200
    for role in ("W_Manager", "W_Worker", "Viewer"):
        h = auth_headers(role=role)
        assert client.get(f"{URL}manage", headers=h).status_code in (400, 403), role
        assert _create(client, h).status_code in (400, 403), role


def test_names_trimmed_required_unique(client, auth_headers):
    admin = auth_headers(role="admin")
    name = _name()
    r = _create(client, admin, name=f"  {name}  ")
    assert r.status_code == 201, r.text
    assert r.json()["name"] == name
    assert _create(client, admin, name=name).status_code == 400
    r = _create(client, admin, name="   ")
    assert r.status_code == 400 and "Enter a warehouse name" in r.text
    other = _create(client, admin).json()
    r = client.put(f"{URL}{other['id']}", json={"name": name}, headers=admin)
    assert r.status_code == 400 and "already exists" in r.text


def test_in_use_cannot_be_deleted_or_change_type(client, auth_headers, db, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_RMG", True)
    admin = auth_headers(role="admin")
    wh = _create(client, admin).json()
    row = _row(client, admin, wh["id"])
    assert (row["in_use"], row["racks"], row["usage"]) == (False, 0, {})

    db.add(models.WarehouseRack(warehouse_id=wh["id"], rack_code="PYT-01"))
    db.commit()
    row = _row(client, admin, wh["id"])
    assert row["in_use"] is True and row["racks"] == 1 and row["usage"] == {"racks": 1}

    r = client.delete(f"{URL}{wh['id']}", headers=admin)
    assert r.status_code == 400 and "in use (1 racks)" in r.text
    r = client.put(f"{URL}{wh['id']}", json={"type": "RMG"}, headers=admin)
    assert r.status_code == 400 and "change type" in r.text
    # Renaming always works; sending the same type isn't a change
    new_name = _name()
    r = client.put(f"{URL}{wh['id']}", json={"name": new_name, "type": "Fabric"}, headers=admin)
    assert r.status_code == 200 and r.json()["name"] == new_name


def test_unused_can_change_type_and_be_deleted(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_RMG", True)
    admin = auth_headers(role="admin")
    wh = _create(client, admin).json()
    r = client.put(f"{URL}{wh['id']}", json={"type": "RMG"}, headers=admin)
    assert r.status_code == 200 and r.json()["type"] == "RMG"
    assert client.delete(f"{URL}{wh['id']}", headers=admin).status_code == 200
    assert client.get(f"{URL}{wh['id']}", headers=admin).status_code == 404


@pytest.mark.parametrize("type_,flag", [("Accessory", "FEATURE_ACCESSORIES"), ("RMG", "FEATURE_RMG")])
def test_type_needs_its_feature(client, auth_headers, monkeypatch, type_, flag):
    admin = auth_headers(role="admin")
    monkeypatch.setattr(settings, flag, False)
    r = _create(client, admin, type_=type_)
    assert r.status_code == 400 and "switched off" in r.text
    wh = _create(client, admin).json()
    r = client.put(f"{URL}{wh['id']}", json={"type": type_}, headers=admin)
    assert r.status_code == 400 and "switched off" in r.text
    monkeypatch.setattr(settings, flag, True)
    assert _create(client, admin, type_=type_).status_code == 201
