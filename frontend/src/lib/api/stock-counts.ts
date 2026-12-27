import { api } from './client';

/**
 * Stock counts (item 36): spot checks and full cycle counts. A manager starts
 * a count (a random share of the packs with stock, optional racks /
 * categories); counters scan packs and enter what they counted (blind: the
 * server sends them no system quantity or difference); the manager closes
 * it; an admin fixes differences (one adjustment each). Refusals come back
 * as short codes (STOCK_COUNT_ERRORS in StockCount.tsx).
 * Rules: backend/domains/stock_counts.py.
 */
export type StockCountStatus = 'open' | 'closed';

export interface StockCountIn {
  warehouse_id: number;
  sample_pct: number;
  threshold_pct: number;
  rack_ids: number[];
  category_ids: number[];
  note?: string | null;
}

export interface StockCountSummary {
  total: number;
  counted: number;
  /** null for counters (blind count). */
  off: number | null;
  off_pct: string | null;
  needs_recount: boolean | null;
  to_fix: number | null;
}

export interface StockCount {
  id: number;
  warehouse_id: number;
  sample_pct: string;
  threshold_pct: string;
  scope?: string | null;
  status: StockCountStatus;
  note?: string | null;
  created_by: number;
  created_by_name?: string | null;
  created_at: string;
  closed_by?: number | null;
  closed_by_name?: string | null;
  closed_at?: string | null;
  summary: StockCountSummary;
}

export interface StockCountLine {
  id: number;
  count_id: number;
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
}

export interface StockCountDetail extends StockCount {
  lines: StockCountLine[];
  can_see_results: boolean;
}

export interface StockCountRecordIn {
  counted_qty: number;
  checker: string;
  counted_weight_kg?: number | null;
}

export const stockCountApi = {
  list: (warehouseId: number) => api.request<StockCount[]>(`/stock-counts/?warehouse_id=${warehouseId}`),
  start: (body: StockCountIn) => api.request<StockCountDetail>('/stock-counts/', 'POST', body),
  get: (id: number) => api.request<StockCountDetail>(`/stock-counts/${id}`),
  scan: (id: number, barcode: string) =>
    api.request<StockCountLine>(`/stock-counts/${id}/scan?barcode=${encodeURIComponent(barcode)}`),
  record: (lineId: number, body: StockCountRecordIn) =>
    api.request<StockCountLine>(`/stock-counts/lines/${lineId}`, 'PUT', body),
  close: (id: number) => api.request<StockCountDetail>(`/stock-counts/${id}/close`, 'POST'),
  fix: (lineId: number) => api.request<StockCountLine>(`/stock-counts/lines/${lineId}/fix`, 'POST'),
  fixAll: (id: number) => api.request<{ fixed: number }>(`/stock-counts/${id}/fix-all`, 'POST'),
};
