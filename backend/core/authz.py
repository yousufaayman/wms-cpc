from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..crud import user_roles
from ..models import User

# core.users / core.user_roles are shared across multiple systems (WMS, OPS,
# PLAN, ...). This app is WMS, which owns system_id 1 in core.systems. A
# user's role in another system must never grant (or be checked for) access
# here, so every role lookup below is scoped to WMS_SYSTEM_ID.
WMS_SYSTEM_ID = 1

ROLE_ADMIN = "admin"
ROLE_GEN_OPS = "gen_ops"
ROLE_W_MANAGER = "W_Manager"
ROLE_W_WORKER = "W_Worker"
ROLE_VIEWER = "Viewer"

WMS_ROLES = {ROLE_ADMIN, ROLE_GEN_OPS, ROLE_W_MANAGER, ROLE_W_WORKER, ROLE_VIEWER}

# ── Permissions ──────────────────────────────────────────────────────────────
# Fine-grained capabilities checked on top of the base "has a WMS role" gate
# (ensure_wt_or_admin, applied router-wide in api.py). Admin implicitly holds
# every permission (see has_permission) and is never listed below.
#
# Receipts: creating/updating/closing a receipt — including scanning items
# onto it, and creating one via the material-request fulfillment flow — is
# all PERM_CREATE_RECEIPTS. Confirming, reopening a closed receipt, and
# deleting a receipt are each separately gated and admin-only.
PERM_CREATE_RECEIPTS = "create_receipts"
PERM_CONFIRM_RECEIPTS = "confirm_receipts"
PERM_REOPEN_RECEIPTS = "reopen_receipts"
PERM_DELETE_RECEIPTS = "delete_receipts"

# Creating/editing/deleting dyed or undyed fabric rolls ("ingesting" fabric).
PERM_INGEST_FABRIC = "ingest_fabric"

# Expected deliveries: viewing is open to every role except Viewer (see
# PERM_OPERATIONS below); creating/altering/deleting one (or its items) is
# PERM_MANAGE_EXPECTED_DELIVERIES. Reopening a closed delivery stays
# admin-only (enforced inline in expected_deliveries.py, not via a permission
# here) since no role below admin was granted it.
PERM_MANAGE_EXPECTED_DELIVERIES = "manage_expected_deliveries"

# Warehouse racks / logical locations / analytics are all-or-nothing: unlike
# receipts or fabric rolls, a role either has full (read+write) access to the
# page or none at all.
PERM_WAREHOUSE_RACKS = "warehouse_racks"
PERM_LOGICAL_LOCATIONS = "logical_locations"
PERM_ANALYTICS = "analytics"

# Assign to Rack (item 31): put rolls, packs and tools on a rack by scanning,
# and move packs between racks.
PERM_ASSIGN_RACKS = "assign_racks"

# General operational access: viewing/creating material requests, and
# viewing expected deliveries. Granted to every role except Viewer, who is
# read-only and restricted to receipts, fabric inventory, and analytics.
PERM_OPERATIONS = "operations"

# Accessory warehouse (role matrix: development_DOCs/Tab 1.md, "Roles and
# permissions"). Viewing Accessory Inventory and accessory receipts needs no
# permission, as with fabric. Reclassify, merge-duplicate-items and reversals
# are admin-only: they get no permission and are checked with ensure_admin.
#   manage_accessory_items     create/edit items, templates, variants, trim refs
#   receive_accessories        receive packs against expected deliveries, labels
#                              (moving packs = assign_racks, item 31)
#   confirm_accessory_receipts confirm accessory issue receipts and send supplier
#                              returns (both post to the ledger);
#                              separate from confirm_receipts so W_Manager can
#                              confirm accessories while fabric stays admin-only.
#                              Receiving needs no confirm (D-7)
#   issue_accessories          issue to JOs, returns from the floor, split/merge packs,
#                              scan packs onto supplier returns
#   needle_exchange            needle exchanges (item 29)
#   needle_setup               a needle exchange for a new machine set-up, the
#                              only kind with no needles returned (D-3)
#   adjust_accessories         adjustments, write-offs, opening balance, fixing a
#                              stock count difference (admin only)
# Stock counts (item 36, warehouse-neutral):
#   count_stock                enter counts on an open stock count
#   manage_stock_counts        start / close a stock count, see the results
# JO accessory requirements are written by another system; WMS only reads
# them, so there is no permission to manage them.
PERM_MANAGE_ACCESSORY_ITEMS = "manage_accessory_items"
PERM_RECEIVE_ACCESSORIES = "receive_accessories"
PERM_CONFIRM_ACCESSORY_RECEIPTS = "confirm_accessory_receipts"
PERM_ISSUE_ACCESSORIES = "issue_accessories"
PERM_NEEDLE_EXCHANGE = "needle_exchange"
PERM_NEEDLE_SETUP = "needle_setup"
PERM_ADJUST_ACCESSORIES = "adjust_accessories"
PERM_COUNT_STOCK = "count_stock"
PERM_MANAGE_STOCK_COUNTS = "manage_stock_counts"

# RMG warehouse (development_DOCs/RMG/CONTEXT.md, section 5). Viewing RMG
# Inventory, Shipments and Company Stock needs no permission. Putting cartons
# on racks = assign_racks. Reversals are admin-only (ensure_admin).
#   verify_cartons    run the verification station
#   pull_cartons      take pieces out (AQL, samples) and return them
#   ship_out          scan cartons at loading, against the shipment plan
#   resolve_holds     recount a held carton, or send it back to packing
#   manage_rmg_stock  re-box, regrade, reallocate, release to company stock,
#                     create company cartons
#   manage_rmg_data   UPCs, pack ratios, packing lists, and the Excel imports
#                     that stand in for the PLM
#   adjust_rmg        adjustments, write-offs, contents corrections, opening
#                     balance (admin only)
PERM_VERIFY_CARTONS = "verify_cartons"
PERM_PULL_CARTONS = "pull_cartons"
PERM_SHIP_OUT = "ship_out"
PERM_RESOLVE_HOLDS = "resolve_holds"
PERM_MANAGE_RMG_STOCK = "manage_rmg_stock"
PERM_MANAGE_RMG_DATA = "manage_rmg_data"
PERM_ADJUST_RMG = "adjust_rmg"

ROLE_PERMISSIONS = {
    ROLE_W_MANAGER: {
        PERM_CREATE_RECEIPTS,
        PERM_INGEST_FABRIC,
        PERM_ASSIGN_RACKS,
        PERM_MANAGE_EXPECTED_DELIVERIES,
        PERM_WAREHOUSE_RACKS,
        PERM_LOGICAL_LOCATIONS,
        PERM_ANALYTICS,
        PERM_OPERATIONS,
        PERM_MANAGE_ACCESSORY_ITEMS,
        PERM_RECEIVE_ACCESSORIES,
        PERM_CONFIRM_ACCESSORY_RECEIPTS,
        PERM_ISSUE_ACCESSORIES,
        PERM_NEEDLE_EXCHANGE,
        PERM_NEEDLE_SETUP,
        PERM_COUNT_STOCK,
        PERM_MANAGE_STOCK_COUNTS,
        PERM_VERIFY_CARTONS,
        PERM_PULL_CARTONS,
        PERM_SHIP_OUT,
        PERM_RESOLVE_HOLDS,
        PERM_MANAGE_RMG_STOCK,
        PERM_MANAGE_RMG_DATA,
    },
    ROLE_W_WORKER: {
        PERM_CREATE_RECEIPTS,
        PERM_INGEST_FABRIC,
        PERM_ASSIGN_RACKS,
        PERM_OPERATIONS,
        PERM_RECEIVE_ACCESSORIES,
        PERM_ISSUE_ACCESSORIES,
        PERM_NEEDLE_EXCHANGE,
        PERM_COUNT_STOCK,
        PERM_VERIFY_CARTONS,
        PERM_PULL_CARTONS,
        PERM_SHIP_OUT,
    },
    ROLE_GEN_OPS: {
        PERM_MANAGE_EXPECTED_DELIVERIES,
        PERM_LOGICAL_LOCATIONS,
        PERM_ANALYTICS,
        PERM_OPERATIONS,
        PERM_MANAGE_RMG_DATA,
    },
    ROLE_VIEWER: {
        PERM_ANALYTICS,
    },
}


def _wms_role(db: Session, user: User) -> Optional[str]:
    role = user_roles.get_user_role_by_user_and_system(
        db, user_id=user.id, system_id=WMS_SYSTEM_ID
    )
    return role.role if role else None


def user_has_admin_role(db: Session, user: User) -> bool:
    return _wms_role(db, user) == ROLE_ADMIN


def has_permission(db: Session, user: User, permission: str) -> bool:
    role = _wms_role(db, user)
    if role == ROLE_ADMIN:
        return True
    return permission in ROLE_PERMISSIONS.get(role, set())


def ensure_superuser(db: Session, user: User) -> User:
    if not user_has_admin_role(db, user):
        raise HTTPException(
            status_code=400,
            detail="The user doesn't have enough privileges",
        )
    return user


def ensure_admin(db: Session, user: User) -> User:
    if not user_has_admin_role(db, user):
        raise HTTPException(
            status_code=403,
            detail="Requires the admin role",
        )
    return user


def ensure_permission(db: Session, user: User, permission: str) -> User:
    if not has_permission(db, user, permission):
        raise HTTPException(
            status_code=403,
            detail=f"Requires the '{permission}' permission",
        )
    return user


def ensure_wt_or_admin(db: Session, user: User) -> User:
    if _wms_role(db, user) not in WMS_ROLES:
        raise HTTPException(
            status_code=403,
            detail="Requires an assigned WMS role",
        )
    return user
