// What each warehouse type can see and use.
// Mirrors backend/core/warehouse_modules.py exactly. Keep the two in sync
// (backend/tests/test_warehouse_modules.py fails if they drift).
//
// Permissions (permissions.ts) answer "may this person do X?"; this file
// answers "does X exist in this warehouse?". The sidebar shows a link and a
// route opens only when both say yes.
import type { WarehouseType } from "./api";
import type { Features } from "./api/features";

export type WarehouseModule =
  | "dashboard"
  | "fabric_inventory"
  | "fabric_rolls"
  | "receipts"
  | "expected_deliveries"
  | "material_requests"
  | "warehouse_racks"
  | "logical_locations"
  | "analytics"
  | "accessory_inventory"
  | "receive_packs"
  | "pack_operations"
  | "accessory_items"
  | "returnable_tools"
  | "rack_assignment"
  | "needle_exchange"
  | "stock_count"
  | "rmg_inventory"
  | "carton_verification"
  | "carton_operations"
  | "shipments"
  | "company_stock"
  | "rmg_data";

type Feature = keyof Features;

// module -> feature flag it needs in that warehouse type (null = always on).
// A module missing from a type does not exist in that type.
export const WAREHOUSE_MODULES: Record<WarehouseType, Partial<Record<WarehouseModule, Feature | null>>> = {
  Fabric: {
    dashboard: null,
    fabric_inventory: null,
    receipts: null,
    expected_deliveries: null,
    material_requests: null,
    fabric_rolls: null,
    rack_assignment: null,
    warehouse_racks: null,
    logical_locations: null,
    analytics: null,
  },
  // Behind FEATURE_ACCESSORIES, except the set-up pages so the warehouse can
  // be prepared in advance. Analytics shows the accessory reports there (item 26).
  Accessory: {
    dashboard: null,
    accessory_inventory: "accessories",
    receive_packs: "accessories",
    pack_operations: "accessories",
    accessory_items: "accessories",
    returnable_tools: "accessories",
    rack_assignment: "accessories",
    needle_exchange: "needles",
    stock_count: "accessories", // item 36 (Fabric rolls: item 41)
    receipts: "accessories",
    expected_deliveries: "accessories",
    material_requests: "accessories",
    warehouse_racks: null,
    logical_locations: null,
    analytics: "accessories",
  },
  // RMG (finished cartons): behind FEATURE_RMG, except the set-up pages.
  // Shared pages (receipts, stock count, ...) join when their RMG item is built.
  RMG: {
    dashboard: null,
    rmg_inventory: "rmg",
    carton_verification: "rmg",
    carton_operations: "rmg",
    shipments: "rmg",
    company_stock: "rmg",
    rmg_data: "rmg",
    warehouse_racks: null,
    logical_locations: null,
  },
};

export function moduleEnabled(
  type: WarehouseType | null | undefined,
  module: WarehouseModule,
  features: Features,
): boolean {
  if (!type) return false;
  const modules = WAREHOUSE_MODULES[type];
  if (!modules || !(module in modules)) return false;
  const feature = modules[module];
  return feature == null || features[feature];
}
