import { api } from './client';
import { toQuery } from './accessory-items';

/**
 * Returnable tools (item 33): folders, presser feet, machine equipment.
 * Never used up: a tool is in the warehouse or out with a worker. Items in a
 * `tracked` category are tools; `individual` ones get one label per piece,
 * the others are kept in tracked packs with a quantity. Label barcode =
 * `<id>*TL`. Numbers: owned = added − retired, out = with workers,
 * in_stock = owned − out (all whole pieces, decimal text from the server).
 * Reading is open to every WMS role; adding needs `receive_accessories`.
 *
 * Item 34: tools go out to a **sewing line** (`core.production_phases`, type
 * sewing) and come back; check-out / check-in need `issue_accessories`.
 * Retire (lost / broken) is admin only: from stock, or lost on a line (ends
 * that line's custody). Undo works on Add / check-out / check-in rows while
 * they're the tool's latest.
 */

/** How much of a tool one sewing line holds, since when. */
export interface ReturnableHeld {
  phase_id: number;
  phase_name: string;
  qty: string;
  since: string;
}

export interface ProductionLine {
  phase_id: number;
  phase_name: string;
}

export type ReturnableMovementType = 'added' | 'out' | 'in' | 'retired';

export interface ReturnableMovement {
  id: number;
  unit_id: number;
  barcode: string;
  movement_type: ReturnableMovementType;
  qty: string;
  phase_id: number | null;
  phase_name: string | null;
  lost: boolean; // retired on a line
  note: string | null;
  reason: string | null;
  created_by: number;
  created_by_name: string | null;
  created_at: string;
}

export interface ReturnableRetired extends ReturnableMovement {
  item_code: string;
  item_description: string;
  uom_code: string;
  serial_no: string | null;
}

export interface ReturnableLineTool {
  unit_id: number;
  barcode: string;
  item_code: string;
  item_description: string;
  uom_code: string;
  is_individual: boolean;
  serial_no: string | null;
  qty: string;
  since: string;
}

export interface ReturnableLineHoldings {
  phase_id: number;
  phase_name: string;
  tools: ReturnableLineTool[];
}

export interface ReturnableOverdue extends ReturnableLineTool {
  phase_id: number;
  phase_name: string;
  days_out: number;
}

export interface ReturnableUnit {
  id: number;
  barcode: string; // "57*TL"
  accessory_item_id: number;
  item_code: string;
  item_description: string;
  item_color: string | null;
  item_size: string | null;
  uom_code: string;
  is_individual: boolean; // a piece (quantity 1) or a tracked pack
  warehouse_id: number;
  rack_id: number | null;
  rack_code: string | null;
  supplier_type: 'client' | 'logical_location' | null;
  client_supplier_id: number | null;
  supplier_name: string | null;
  serial_no: string | null;
  remarks: string | null;
  created_by: number;
  created_at: string;
  owned: string;
  in_stock: string;
  out: string;
  retired: string;
  held_by: ReturnableHeld[];
}

export interface ReturnableAddIn {
  warehouse_id: number;
  accessory_item_id: number;
  count?: number; // pieces (individual items)
  qty?: number; // a new tracked pack
  serial_nos?: (string | null)[];
  rack_id?: number | null;
  supplier_type?: 'client' | 'logical_location' | null;
  client_supplier_id?: number | null;
  remarks?: string | null;
}

/** One saved movement (Add, check-out, check-in, retire) and the tool after
    it; `movement_id` is what Undo cancels. */
export interface ReturnableAdded {
  movement_id: number;
  unit: ReturnableUnit;
}

export interface ReturnableSummaryRow {
  accessory_item_id: number;
  item_code: string;
  item_description: string;
  item_color: string | null;
  item_size: string | null;
  uom_code: string;
  is_individual: boolean;
  labels: number;
  owned: string;
  in_stock: string;
  out: string;
  retired: string;
}

export const returnableToolApi = {
  summary: (warehouseId: number, q?: string) =>
    api.request<ReturnableSummaryRow[]>(`/returnable-tools/summary${toQuery({ warehouse_id: warehouseId, q })}`),
  units: (warehouseId: number, itemId?: number) =>
    api.request<ReturnableUnit[]>(
      `/returnable-tools/units${toQuery({ warehouse_id: warehouseId, accessory_item_id: itemId })}`,
    ),
  get: (id: number) => api.request<ReturnableUnit>(`/returnable-tools/${id}`),
  scan: (barcode: string) =>
    api.request<ReturnableUnit>(`/returnable-tools/scan${toQuery({ barcode })}`),
  add: (body: ReturnableAddIn) => api.request<ReturnableAdded[]>('/returnable-tools/add', 'POST', body),
  topUp: (unitId: number, qty: number) =>
    api.request<ReturnableAdded>(`/returnable-tools/units/${unitId}/add`, 'POST', { qty }),
  undo: (movementId: number) =>
    api.request<void>(`/returnable-tools/movements/${movementId}`, 'DELETE'),
  // Item 34
  lines: () => api.request<ProductionLine[]>('/returnable-tools/lines'),
  checkOut: (body: { unit_id: number; phase_id: number; qty?: number; note?: string | null }) =>
    api.request<ReturnableAdded>('/returnable-tools/check-out', 'POST', body),
  checkIn: (body: { unit_id: number; phase_id?: number | null; qty?: number; rack_id?: number | null }) =>
    api.request<ReturnableAdded>('/returnable-tools/check-in', 'POST', body),
  retire: (unitId: number, body: { reason: string; qty?: number; lost_on_phase_id?: number | null }) =>
    api.request<ReturnableAdded>(`/returnable-tools/units/${unitId}/retire`, 'POST', body),
  history: (unitId: number) => api.request<ReturnableMovement[]>(`/returnable-tools/units/${unitId}/history`),
  byLine: (warehouseId: number) =>
    api.request<ReturnableLineHoldings[]>(`/returnable-tools/by-line${toQuery({ warehouse_id: warehouseId })}`),
  overdue: (warehouseId: number, days: number) =>
    api.request<ReturnableOverdue[]>(`/returnable-tools/overdue${toQuery({ warehouse_id: warehouseId, days })}`),
  retired: (warehouseId: number) =>
    api.request<ReturnableRetired[]>(`/returnable-tools/retired${toQuery({ warehouse_id: warehouseId })}`),
};
