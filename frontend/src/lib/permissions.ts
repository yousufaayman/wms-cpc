// Mirrors backend/core/authz.py exactly. Keep the two in sync.
import type { WmsRole } from "./api";

export type Permission =
  | "create_receipts"
  | "confirm_receipts"
  | "reopen_receipts"
  | "delete_receipts"
  | "ingest_fabric"
  | "manage_expected_deliveries"
  | "warehouse_racks"
  | "logical_locations"
  | "analytics"
  | "assign_racks"
  | "operations"
  // Accessory warehouse (see authz.py for what each covers)
  | "manage_accessory_items"
  | "receive_accessories"
  | "confirm_accessory_receipts"
  | "issue_accessories"
  | "needle_exchange"
  | "needle_setup"
  | "adjust_accessories"
  // Stock counts (item 36)
  | "count_stock"
  | "manage_stock_counts"
  // RMG warehouse (see authz.py for what each covers)
  | "verify_cartons"
  | "pull_cartons"
  | "ship_out"
  | "resolve_holds"
  | "manage_rmg_stock"
  | "manage_rmg_data"
  | "adjust_rmg";

const ROLE_PERMISSIONS: Record<WmsRole, Set<Permission>> = {
  admin: new Set(), // admin bypasses the set entirely — see hasPermission
  W_Manager: new Set<Permission>([
    "create_receipts",
    "ingest_fabric",
    "assign_racks",
    "manage_expected_deliveries",
    "warehouse_racks",
    "logical_locations",
    "analytics",
    "operations",
    "manage_accessory_items",
    "receive_accessories",
    "confirm_accessory_receipts",
    "issue_accessories",
    "needle_exchange",
    "needle_setup",
    "count_stock",
    "manage_stock_counts",
    "verify_cartons",
    "pull_cartons",
    "ship_out",
    "resolve_holds",
    "manage_rmg_stock",
    "manage_rmg_data",
  ]),
  W_Worker: new Set<Permission>([
    "create_receipts",
    "ingest_fabric",
    "assign_racks",
    "operations",
    "receive_accessories",
    "issue_accessories",
    "needle_exchange",
    "count_stock",
    "verify_cartons",
    "pull_cartons",
    "ship_out",
  ]),
  gen_ops: new Set<Permission>([
    "manage_expected_deliveries",
    "logical_locations",
    "analytics",
    "operations",
    "manage_rmg_data",
  ]),
  Viewer: new Set<Permission>([
    "analytics",
  ]),
};

export function hasPermission(role: WmsRole | null, permission: Permission): boolean {
  if (role === "admin") return true;
  if (!role) return false;
  return ROLE_PERMISSIONS[role]?.has(permission) ?? false;
}
