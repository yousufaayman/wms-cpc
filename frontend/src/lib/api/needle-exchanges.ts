import { api } from './client';
import type { AccessoryPack } from './accessory-packs';
import type { ProductionLine } from './returnable-tools';

/**
 * Needle Exchange (item 29): the page's calls. A sewing line gets new needles
 * only when it hands the old ones back (one for one). Scanning a needle pack
 * and saving an exchange need `needle_exchange`; a machine set-up (no needles
 * back) also needs `needle_setup`. Refusals come back as a short code (see
 * NEEDLE_ERRORS in NeedleExchange.tsx). Rules: backend/domains/accessories/needles.py.
 */
export type NeedleExchangeType = 'replacement' | 'machine_setup';

export interface NeedleExchangeIn {
  warehouse_id: number;
  phase_id: number;
  exchange_type: NeedleExchangeType;
  received_by: string;
  pack_id: number;
  whole_pack: boolean;
  qty_issued?: number | null;
  returned_whole: number;
  returned_broken_complete: number;
  returned_broken_missing: number;
  note?: string | null;
}

export interface NeedleExchange {
  id: number;
  warehouse_id: number;
  phase_id: number;
  phase_name?: string | null;
  exchange_type: NeedleExchangeType;
  received_by: string;
  pack_id: number;
  accessory_item_id: number;
  item_code?: string | null;
  item_description?: string | null;
  qty_issued: number;
  whole_pack: boolean;
  returned_whole: number;
  returned_broken_complete: number;
  returned_broken_missing: number;
  fragments_missing: boolean;
  note?: string | null;
  issued_by: number;
  issued_by_name?: string | null;
  issued_at: string;
  posting_id?: number | null;
  is_reversed: boolean;
}

/** Register filters (item 30). Dates are Cairo days (YYYY-MM-DD), both
    included, at most 93 days; refusals: `bad_range`, `range_too_long`. */
export type NeedleCondition = 'missing' | 'broken' | 'whole';
export interface NeedleRegisterFilters {
  date_from: string;
  date_to: string;
  phase_id?: number | null;
  exchange_type?: NeedleExchangeType | null;
  condition?: NeedleCondition | null;
  received_by?: string | null;
  hide_reversed?: boolean;
}

/** A needle item with stock in the warehouse (item 30). */
export interface NeedleStock {
  accessory_item_id: number;
  item_code: string;
  item_description?: string | null;
  on_hand: string;
  packs: number;
}

export const needleExchangeApi = {
  lines: () => api.request<ProductionLine[]>('/needle-exchanges/lines'),
  scanPack: (warehouseId: number, barcode: string) =>
    api.request<AccessoryPack>(
      `/needle-exchanges/pack?warehouse_id=${warehouseId}&barcode=${encodeURIComponent(barcode)}`,
    ),
  record: (body: NeedleExchangeIn) => api.request<NeedleExchange>('/needle-exchanges/', 'POST', body),
  /** One day's exchanges here, newest first (default today). */
  register: (warehouseId: number, day?: string) =>
    api.request<NeedleExchange[]>(
      `/needle-exchanges/?warehouse_id=${warehouseId}${day ? `&day=${day}` : ''}`,
    ),
  /** The register with filters (item 30), newest first. Any WMS role. */
  search: (warehouseId: number, f: NeedleRegisterFilters) => {
    const q = new URLSearchParams({ warehouse_id: String(warehouseId), date_from: f.date_from, date_to: f.date_to });
    if (f.phase_id) q.set('phase_id', String(f.phase_id));
    if (f.exchange_type) q.set('exchange_type', f.exchange_type);
    if (f.condition) q.set('condition', f.condition);
    if (f.received_by?.trim()) q.set('received_by', f.received_by.trim());
    if (f.hide_reversed) q.set('hide_reversed', 'true');
    return api.request<NeedleExchange[]>(`/needle-exchanges/?${q}`);
  },
  stock: (warehouseId: number) => api.request<NeedleStock[]>(`/needle-exchanges/stock?warehouse_id=${warehouseId}`),
};
