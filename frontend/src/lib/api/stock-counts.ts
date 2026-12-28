import { api } from './client';

/**
 * Stock counts (item 36): spot checks, rack counts and full cycle counts. A
 * manager starts one or more counts (a random share of the matching packs,
 * or every pack on some racks; "split into" = one count per rack / category /
 * client); counters scan packs and enter what they counted (blind: the
 * server sends them no system quantity, difference or system rack); the
 * manager closes or cancels it; an admin fixes differences (an adjustment,
 * and a move for a pack found on the wrong rack). Refusals come back as
 * short codes (STOCK_COUNT_ERRORS in StockCount.tsx).
 * Rules: backend/domains/stock_counts.py.
 */
export type StockCountStatus = 'open' | 'closed' | 'cancelled';
export type StockCountMode = 'sample' | 'rack';
export type StockCountSplit = 'none' | 'rack' | 'category' | 'client';

export interface StockCountVariable {
  template_id: number;
  field_key: string;
  value: string;
}

/** Empty = everything. Different filters must all match; choices inside one are alternatives. */
export interface StockCountFilters {
  rack_ids: number[];
  category_ids?: number[];
  client_ids?: number[];
  /** Also items with no client. */
  generic?: boolean;
  /** Items or templates (a template = all its variants). */
  item_ids?: number[];
  sizes?: string[];
  colors?: string[];
  variables?: StockCountVariable[];
}

export interface StockCountIn {
  warehouse_id: number;
  mode: StockCountMode;
  sample_pct: number;
  threshold_pct: number;
  filters: StockCountFilters;
  split_by: StockCountSplit;
  default_checker?: string | null;
  note?: string | null;
}

/** One row per item with stock here: the page narrows each filter by the others. */
export interface StockCountOptions {
  items: {
    id: number; code: string; description: string; category_id: number; client_id: number | null;
    size: string | null; color: string | null; template_id: number | null;
    values: Record<string, string>; rack_ids: number[];
  }[];
  templates: {
    id: number; code: string; description: string;
    fields: { key: string; label_en: string; label_ar: string }[];
  }[];
  clients: { id: number; code: string; name: string }[];
}

export interface StockCountSummary {
  total: number;
  counted: number;
  /** null for counters (blind count). */
  off: number | null;
  off_pct: string | null;
  needs_recount: boolean | null;
  to_fix: number | null;
  wrong_rack?: number | null;
  unplanned?: number | null;
}

export interface StockCount {
  id: number;
  warehouse_id: number;
  sample_pct: string;
  threshold_pct: string;
  scope?: string | null;
  status: StockCountStatus;
  note?: string | null;
  mode: StockCountMode;
  filters?: StockCountFilters | null;
  default_checker?: string | null;
  cancel_reason?: string | null;
  created_by: number;
  created_by_name?: string | null;
  created_at: string;
  closed_by?: number | null;
  closed_by_name?: string | null;
  closed_at?: string | null;
  summary: StockCountSummary;
}

export interface StockCountLine {
  /** null = a pack found in a rack count that isn't listed yet (saving adds it). */
  id: number | null;
  count_id: number | null;
  unplanned: boolean;
  found_rack_id?: number | null;
  found_rack_code?: string | null;
  pack_id?: number | null;
  accessory_item_id?: number | null;
  item_code?: string | null;
  item_description?: string | null;
  uom_code?: string | null;
  whole_units: boolean;
  weighs: boolean;
  rack_id?: number | null;
  rack_code?: string | null;
  counted_qty?: string | null;
  counted_weight_kg?: string | null;
  counted_by_name?: string | null;
  checker?: string | null;
  counted_at?: string | null;
  /** Only for people who see results. */
  system_qty?: string | null;
  difference?: string | null;
  off?: boolean | null;
  adjustment_posting_id?: number | null;
  fix_reversed?: boolean | null;
  wrong_rack?: boolean | null;
  pack_move_id?: number | null;
  needs_fix?: boolean | null;
  /** Re-racked while counting; where it was before. */
  moved_during_count?: boolean;
  moved_from_rack_code?: string | null;
  /** Only in a save response: this save put it on the rack (was on no rack: moved_from_none). */
  moved_now?: boolean;
  moved_from_none?: boolean;
}

export interface StockCountDetail extends StockCount {
  lines: StockCountLine[];
  can_see_results: boolean;
}

export interface StockCountRecordIn {
  counted_qty: number;
  checker: string;
  counted_weight_kg?: number | null;
  /** Rack count: the rack it was found on (scanned first). */
  found_rack_id?: number | null;
  /** Re-rack as it's saved (needs assign_racks): rack count = the scanned rack; sample = any rack here. */
  move_to_rack_id?: number | null;
}

export const stockCountApi = {
  list: (warehouseId: number) => api.request<StockCount[]>(`/stock-counts/?warehouse_id=${warehouseId}`),
  options: (warehouseId: number) => api.request<StockCountOptions>(`/stock-counts/options?warehouse_id=${warehouseId}`),
  start: (body: StockCountIn) =>
    api.request<{ counts: StockCount[]; skipped: number }>('/stock-counts/', 'POST', body),
  get: (id: number) => api.request<StockCountDetail>(`/stock-counts/${id}`),
  setChecker: (id: number, defaultChecker: string | null) =>
    api.request<StockCountDetail>(`/stock-counts/${id}/checker`, 'PUT', { default_checker: defaultChecker }),
  cancel: (id: number, reason: string) =>
    api.request<StockCountDetail>(`/stock-counts/${id}/cancel`, 'POST', { reason }),
  scanRack: (id: number, barcode: string) =>
    api.request<{ id: number; rack_code: string }>(`/stock-counts/${id}/rack?barcode=${encodeURIComponent(barcode)}`),
  scan: (id: number, barcode: string) =>
    api.request<StockCountLine>(`/stock-counts/${id}/scan?barcode=${encodeURIComponent(barcode)}`),
  record: (lineId: number, body: StockCountRecordIn) =>
    api.request<StockCountLine>(`/stock-counts/lines/${lineId}`, 'PUT', body),
  addFound: (id: number, body: StockCountRecordIn & { pack_id: number }) =>
    api.request<StockCountLine>(`/stock-counts/${id}/found`, 'POST', body),
  close: (id: number) => api.request<StockCountDetail>(`/stock-counts/${id}/close`, 'POST'),
  fix: (lineId: number) => api.request<StockCountLine>(`/stock-counts/lines/${lineId}/fix`, 'POST'),
  fixAll: (id: number) => api.request<{ fixed: number }>(`/stock-counts/${id}/fix-all`, 'POST'),
};
