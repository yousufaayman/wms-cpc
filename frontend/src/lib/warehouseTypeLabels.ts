// The label of each warehouse type (English + Arabic in translations.ts),
// shared by the warehouse picker and the warehouse management page.
import type { WarehouseType } from "@/lib/api";
import type { TranslationKey } from "@/lib/translations";

export const WAREHOUSE_TYPE_LABEL: Record<WarehouseType, TranslationKey> = {
  Fabric: "whTypeFabric",
  Accessory: "whTypeAccessory",
  RMG: "whTypeRmg",
};
