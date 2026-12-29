import { api } from './client';

// Warehouse types
export type WarehouseType = 'Fabric' | 'RMG' | 'Accessory';

export interface Warehouse {
  id: number;
  name: string;
  type: WarehouseType;
}

export interface WarehouseCreate {
  name: string;
  type: WarehouseType;
}

/** Management page: a warehouse with what uses it. `usage` = kind -> rows
    (racks, dyed_rolls, packs, ...). In use = can't be deleted or change type. */
export interface WarehouseAdminRow extends Warehouse {
  racks: number;
  usage: Record<string, number>;
  in_use: boolean;
}

export interface WarehouseUpdate {
  name?: string;
  type?: WarehouseType;
}

// Warehouse API functions
export const warehouseApi = {
  getAll: () => api.request<Warehouse[]>("/warehouses"),
  getById: (id: number) => api.request<Warehouse>(`/warehouses/${id}`),
  create: (warehouse: WarehouseCreate) => api.request<Warehouse>("/warehouses", "POST", warehouse),
  update: (id: number, warehouse: WarehouseUpdate) => api.request<Warehouse>(`/warehouses/${id}`, "PUT", warehouse),
  delete: (id: number) => api.request<Warehouse>(`/warehouses/${id}`, "DELETE"),
  /** Admin: every warehouse with its racks and what uses it. */
  manage: () => api.request<WarehouseAdminRow[]>("/warehouses/manage"),
};
