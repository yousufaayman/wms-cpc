import { api } from './client';
import type { WarehouseRack } from './warehouse-racks';

/**
 * Assign to Rack (item 31): the scanner page's calls. A worker scans a rack
 * label, then the labels of rolls (`<id>*F` / `<id>*K`), packs (`<id>*ACC`)
 * or tools (`<id>*TL`) they put on it. Each scan saves at once. Undo = the
 * same call with the previous rack (or `null` = back to "not on a rack").
 * Refusals come back as a short code (see RACK_ERRORS in AssignToRack.tsx).
 * All calls need `assign_racks`.
 */
export type RackPlacedKind = 'dyed_roll' | 'undyed_roll' | 'pack' | 'tool';

export interface RackPlaced {
  kind: RackPlacedKind;
  id: number;
  barcode: string;
  label: string;
  detail?: string | null;
  rack_id?: number | null;
  rack_code?: string | null;
}

export interface RackAssignment extends RackPlaced {
  previous_rack_id?: number | null;
  previous_rack_code?: string | null;
}

export interface RackUnracked {
  total: number;
  rows: RackPlaced[];
}

/** Item labels end like this; anything else is read as a rack label. */
export const ITEM_LABEL = /^\s*[1-9]\d*\*(F|K|ACC|TL)\s*$/i;

export const rackAssignmentApi = {
  scanRack: (warehouseId: number, barcode: string) =>
    api.request<WarehouseRack>(
      `/rack-assignments/rack?warehouse_id=${warehouseId}&barcode=${encodeURIComponent(barcode)}`,
    ),
  assign: (warehouseId: number, rackId: number | null, barcode: string) =>
    api.request<RackAssignment>('/rack-assignments/', 'POST', {
      warehouse_id: warehouseId, rack_id: rackId, barcode,
    }),
  unracked: (warehouseId: number) =>
    api.request<RackUnracked>(`/rack-assignments/unracked?warehouse_id=${warehouseId}`),
};
