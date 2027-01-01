"""RMG item 3: the hidden RMG pages.

What these tests prove:
1. FEATURE_RMG alone switches the RMG modules on and off, the set-up pages work
   either way, and no RMG module exists in another warehouse type
2. each RMG permission belongs to the approved roles
3. GET /features reports the flag

(The sidebar link and guarded route of every module: test_accessory_shell.py.
Backend = frontend copies: test_permissions_sync.py, test_warehouse_modules.py.)
"""
import pytest

from backend.core import authz
from backend.core import warehouse_modules as wm
from backend.core.config import settings

RMG_MODULES = {"rmg_inventory", "carton_verification", "carton_operations", "shipments", "company_stock", "rmg_data"}

# Approved 2027-01-01 (admin has everything).
EXPECTED = {
    "verify_cartons": {"W_Manager", "W_Worker"},
    "pull_cartons": {"W_Manager", "W_Worker"},
    "ship_out": {"W_Manager", "W_Worker"},
    "resolve_holds": {"W_Manager"},
    "manage_rmg_stock": {"W_Manager"},
    "manage_rmg_data": {"W_Manager", "gen_ops"},
    "adjust_rmg": set(),
}


@pytest.mark.parametrize("on", [True, False])
def test_rmg_modules_follow_the_flag(monkeypatch, on):
    monkeypatch.setattr(settings, "FEATURE_ACCESSORIES", True)
    monkeypatch.setattr(settings, "FEATURE_RMG", on)
    for module in RMG_MODULES:
        assert wm.module_enabled("RMG", module) is on, module
        assert not wm.module_enabled("Fabric", module)
        assert not wm.module_enabled("Accessory", module)
    for module in ("dashboard", "warehouse_racks", "logical_locations"):
        assert wm.module_enabled("RMG", module), module


@pytest.mark.parametrize("perm,roles", EXPECTED.items())
def test_rmg_role_matrix(perm, roles):
    assert {role for role, perms in authz.ROLE_PERMISSIONS.items() if perm in perms} == roles


@pytest.mark.parametrize("on", [True, False])
def test_features_endpoint_reports_rmg(client, auth_headers, monkeypatch, on):
    monkeypatch.setattr(settings, "FEATURE_RMG", on)
    r = client.get("/api/v1/features/", headers=auth_headers(role="Viewer"))
    assert r.status_code == 200 and r.json()["rmg"] is on, r.text
