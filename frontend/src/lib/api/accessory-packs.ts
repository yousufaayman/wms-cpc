import { api } from './client';
import { toQuery, type AccessoryValueLine, type WeightSample } from './accessory-items';

/**
 * Accessory packs and stock (items 12–14). A pack holds one item; its label
 * barcode encodes `<id>*ACC` (`*ACC` is only the scan terminator; screens show
 * the bare id). How much it holds (`quantity`, in the item's base
 * unit) is the sum of its ledger rows. Packs are made by Receive Packs
 * (item 17) through `receive` (one call per Add; `undoReceive` cancels it).
 * Reading is open to every WMS role; 404 while FEATURE_ACCESSORIES is off.
 *
 * `stock` (item 14) = the Accessory Inventory roll-ups by item, client or rack.
 * A row's `key` is null for generic items (by client) or for packs waiting for
 * put-away (by rack). Totals come one per unit: pieces and metres are never
 * added together.
 */

export type PackStatus = 'active' | 'empty';
export type StockGroupBy = 'item' | 'client' | 'rack';

export interface AccessoryPack {
  id: number;
  accessory_item_id: number;
  item_code: string;
  item_description: string;
  item_color: string | null;
  item_size: string | null;
  value_lines: AccessoryValueLine[];
  uom_code: string;
  client_id: number | null;
  item_weighs?: boolean; // item 32: counted by weight
  warehouse_id: number;
  rack_id: number | null; // null = waiting for put-away
  rack_code: string | null;
  expected_delivery_item_id: number | null;
  supplier_type: 'client' | 'logical_location' | null;
  client_supplier_id: number | null;
  status: PackStatus;
  quantity: string; // decimal as text, base unit
  created_by: number;
  created_at: string;
  // Item 17: the delivery the pack came on; its batch = "B-<delivery id>"
  delivery_id: number | null;
  batch_no: string | null;
}

/** One Add on Receive Packs: `pack_count` packs of `qty_per_pack` (in
    `uom_id`, default the base unit). With `expected_delivery_item_id` every
    pack goes to that line; without it the server matches each pack to the
    oldest open line for the item from this supplier. */
export interface ReceivePacksIn {
  warehouse_id: number;
  accessory_item_id: number;
  supplier_type: 'client' | 'logical_location' | null;
  client_supplier_id: number | null;
  rack_id: number | null;
  expected_delivery_item_id: number | null;
  pack_count: number;
  qty_per_pack?: string | null; // counted items
  uom_id: number | null;
  /** Item 25: go-live stock; no supplier / delivery, recorded as the opening balance. */
  opening_stock?: boolean;
  /** Item 32, count-by-weight items: one weight per pack (kg) + today's sample. */
  pack_weights_kg?: number[];
  weight_sample_id?: number | null;
}

/** Item 32: the weighed estimate is more than the tolerance away from what the line(s) still expected. */
export interface ToleranceWarning {
  expected: string;
  estimated: string;
  difference: string;
  difference_pct: string;
  tolerance_pct: string;
}

export interface ReceivePacksOut {
  posting_id: number; // pass to undoReceive
  packs: AccessoryPack[];
  weight_sample?: WeightSample | null;
  tolerance_warning?: ToleranceWarning | null;
}

export interface AccessoryPackPage {
  items: AccessoryPack[];
  total: number;
}

/** Filters shared by the roll-ups and the pack list. The item fields mean the
    same as on the Items page's advanced search. */
export interface StockFilters {
  warehouse_id?: number;
  q?: string;
  code?: string;
  description?: string;
  color?: string;
  size?: string;
  ref_code?: string;
  ref_client_id?: number;
  ref_supplier_id?: number;
  base_uom_id?: number;
  category_id?: number;
  line_value?: string;
  template_id?: number;
  line?: string[]; // "key:text", one template line each
  client_id?: number;
  generic?: boolean; // items for no client
  rack_id?: number;
  unracked?: boolean; // waiting for put-away
  limit?: number;
  offset?: number;
}

export interface PackQuery extends StockFilters {
  accessory_item_id?: number;
  status?: PackStatus;
}

export interface StockQuery extends StockFilters {
  group_by: StockGroupBy;
  include_empty?: boolean;
  /** Item 39: only items below their minimum stock (by item). */
  below_min?: boolean;
  /** By item: one row per template holding its variants' stock. */
  group_variants?: boolean;
}

export interface StockTotal {
  uom_id: number;
  uom_code: string;
  qty: string;
}

export interface StockRow {
  key: number | null;
  code: string | null; // item code / client code / rack code
  name: string | null; // item description / client name
  color: string | null;
  size: string | null;
  value_lines: AccessoryValueLine[];
  client_name: string | null;
  item_count: number;
  pack_count: number;
  totals: StockTotal[];
  /** group_variants: > 0 = a template row summing this many variants in stock. */
  variant_count: number;
}

export interface StockPage {
  items: StockRow[];
  total: number;
}

/** One ledger row of a pack's history; `balance` = what the pack held after it. */
export interface PackLedgerEntry {
  id: number;
  posting_id: number;
  pack_id: number;
  entry_type: string;
  qty_delta: string;
  balance: string | null;
  job_order_id: number | null;
  job_order_number: string | null;
  /** Item 21: where an issue went / a return came back from. */
  location_name: string | null;
  reversal_of: number | null;
  is_reversed: boolean;
  reason: string | null;
  created_by: number;
  created_by_name: string | null;
  created_at: string;
  weighed_kg?: string | null; // item 32: the quantity was estimated from this weight
  weight_sample_id?: number | null;
  needle_exchange_id?: number | null; // item 29: issued by this needle exchange
}

export interface PackMove {
  id: number;
  pack_id: number;
  from_rack_code: string | null; // null = no rack
  to_rack_code: string | null;
  moved_by: number;
  moved_by_name: string | null;
  moved_at: string;
}

// ── Dashboard (item 24) ─────────────────────────────────────────────────────

/** Trim Code Lookup row: an item found by our code or a client / supplier code,
 *  with its stock in this warehouse (base unit; a template = sum of its variants). */
export interface LookupRow {
  accessory_item_id: number;
  code: string;
  description: string;
  color: string | null;
  size: string | null;
  value_lines: AccessoryValueLine[];
  uom_code: string;
  client_name: string | null;
  is_template: boolean;
  active: boolean;
  merged_into_code: string | null;
  refs: { ref_code: string; party: 'client' | 'supplier'; party_name: string | null }[];
  on_hand: string;
  pack_count: number;
  unracked: string; // of on_hand, waiting for put-away
}

/** Needs Attention counts. Deliveries count while open or `days` days after closing. */
export interface AttentionCounts {
  unracked_packs: number;
  over_received: number;
  closed_short: number;
  over_issue_receipts: number;
  days: number;
}

/** Item 39: an item with a minimum against its free stock here (base unit).
 *  red < minimum <= amber < 1.5 x minimum <= green. */
export interface StockLevel {
  accessory_item_id: number;
  code: string;
  description: string;
  template_id: number | null;
  uom_code: string | null;
  min_stock: string;
  on_hand: string;
  held: string;
  free: string;
  level_pct: string;
  status: 'red' | 'amber' | 'green';
}

export const accessoryPackApi = {
  /** Every item with a minimum, emptiest first. */
  stockLevels: (warehouseId: number) =>
    api.request<StockLevel[]>(`/accessory-packs/stock-levels${toQuery({ warehouse_id: warehouseId })}`),
  /** One item's level; null = it has no minimum. */
  stockLevel: (itemId: number, warehouseId: number) =>
    api.request<StockLevel | null>(`/accessory-packs/stock-levels/${itemId}${toQuery({ warehouse_id: warehouseId })}`),
  lookup: (warehouseId: number, code: string) =>
    api.request<LookupRow[]>(`/accessory-packs/lookup${toQuery({ warehouse_id: warehouseId, code })}`),
  attention: (warehouseId: number) =>
    api.request<AttentionCounts>(`/accessory-packs/attention${toQuery({ warehouse_id: warehouseId })}`),
  stock: (params: StockQuery) => api.request<StockPage>(`/accessory-packs/stock${toQuery({ ...params })}`),
  list: (params: PackQuery = {}) => api.request<AccessoryPackPage>(`/accessory-packs/${toQuery({ ...params })}`),
  get: (id: number) => api.request<AccessoryPack>(`/accessory-packs/${id}`),
  /** The pack behind a scanned label, e.g. "1042*ACC" (a bare id works too). */
  scan: (barcode: string) => api.request<AccessoryPack>(`/accessory-packs/scan${toQuery({ barcode })}`),
  ledger: (id: number) => api.request<PackLedgerEntry[]>(`/accessory-packs/${id}/ledger`),
  moves: (id: number) => api.request<PackMove[]>(`/accessory-packs/${id}/moves`),
  receive: (body: ReceivePacksIn) => api.request<ReceivePacksOut>('/accessory-packs/receive', 'POST', body),
  undoReceive: (postingId: number) => api.request<unknown>(`/accessory-packs/receive/${postingId}/undo`, 'POST'),
  /** Undo one received pack: back to 0, off its delivery line (receiver or admin, while unused). */
  undoReceivePack: (packId: number) => api.request<unknown>(`/accessory-packs/receive/pack/${packId}/undo`, 'POST'),
};

// ── Pack operations (item 21) ───────────────────────────────────────────────
// Returns from production, split, merge (issue_accessories), reclassify (admin).
// Quantities are typed in `uom_id` (omit = base unit). Each action is one
// posting: an admin undoes it with `accessoryPostingApi.reverse`.

/** A JO requirement line, or (item 42) a tracked-only item (`jo_requirement_id`
    null), with stock still out from this warehouse. */
export interface ReturnableLine {
  jo_requirement_id: number | null;
  job_order_id: number;
  accessory_item_id: number;
  item_code: string;
  item_description: string;
  uom_code: string;
  issued: string;
  returned: string;
  out: string; // issued - returned = the most that can come back
  last_location_id: number | null; // where the latest issue went
  /** Where this line's stock was issued to, latest first: the only "returned from" choices. */
  locations: { id: number; name: string }[];
}

export interface ReturnIn {
  warehouse_id: number;
  job_order_id: number;
  jo_requirement_id: number | null;
  /** Item 42: a tracked-only item (no requirement line). */
  accessory_item_id?: number | null;
  qty: string;
  uom_id?: number | null;
  from_location_id: number;
  pack_id: number | null; // null = new pack
  rack_id?: number | null;
  reason?: string | null;
}

export interface SplitIn {
  pack_count: number;
  qty: string;
  uom_id?: number | null;
  keep_rack: boolean;
  rack_id?: number | null;
}

export interface ReclassifyIn {
  target_item_id: number;
  qty?: string | null; // null = everything free
  uom_id?: number | null;
  reason: string;
  keep_rack: boolean;
  rack_id?: number | null;
}

/** Item 22 (admin): what was counted; the difference is posted. "0" = nothing left. */
export interface AdjustIn {
  counted: string;
  uom_id?: number | null;
  reason: string;
}

/** Item 22 (admin): damaged / obsolete stock out. qty null = everything free. */
export interface WriteOffIn {
  qty?: string | null;
  uom_id?: number | null;
  reason: string;
}

export interface PackFree {
  pack_id: number;
  quantity: string;
  held: string; // on open lines (issues not confirmed, supplier returns not sent)
  free: string;
}

export const packOpsApi = {
  returnable: (warehouseId: number, jobOrderId: number) =>
    api.request<ReturnableLine[]>(`/accessory-pack-ops/returns${toQuery({ warehouse_id: warehouseId, job_order_id: jobOrderId })}`),
  returnTrims: (body: ReturnIn) =>
    api.request<{ posting_id: number; pack: AccessoryPack; created: boolean }>('/accessory-pack-ops/returns', 'POST', body),
  free: (packId: number) => api.request<PackFree>(`/accessory-pack-ops/packs/${packId}/free`),
  split: (packId: number, body: SplitIn) =>
    api.request<{ posting_id: number; source: AccessoryPack; packs: AccessoryPack[] }>(`/accessory-pack-ops/packs/${packId}/split`, 'POST', body),
  merge: (packId: number, fromPackIds: number[]) =>
    api.request<{ posting_id: number; pack: AccessoryPack }>(`/accessory-pack-ops/packs/${packId}/merge`, 'POST', { from_pack_ids: fromPackIds }),
  reclassify: (packId: number, body: ReclassifyIn) =>
    api.request<{ posting_id: number; source: AccessoryPack; pack: AccessoryPack }>(`/accessory-pack-ops/packs/${packId}/reclassify`, 'POST', body),
  adjust: (packId: number, body: AdjustIn) =>
    api.request<{ posting_id: number; pack: AccessoryPack }>(`/accessory-pack-ops/packs/${packId}/adjust`, 'POST', body),
  writeOff: (packId: number, body: WriteOffIn) =>
    api.request<{ posting_id: number; pack: AccessoryPack }>(`/accessory-pack-ops/packs/${packId}/write-off`, 'POST', body),
};

/** Admin: cancel one whole action (all its rows on all its packs). */
export const accessoryPostingApi = {
  reverse: (postingId: number, reason: string) =>
    api.request<unknown>(`/accessory-postings/${postingId}/reverse`, 'POST', { reason }),
};
