/** RMG Data page (RMG item 5): UPCs, pack ratios, client settings. Backend: `endpoints/rmg_data.py`. */
import { toQuery } from './accessory-items';
import { api } from './client';

const BASE = '/rmg-data';

export interface RmgOption {
  id: number;
  name: string;
}

/** What the pickers offer; sizes come in garment order. */
export interface RmgLists {
  styles: RmgOption[];
  colors: RmgOption[];
  sizes: RmgOption[];
}

export type VerificationMethod = 'piece_scan' | 'size_count' | 'carton_total';

export interface RmgClientSettings extends RmgOption {
  verification_method: VerificationMethod | null;
}

export interface SkuUpcFields {
  style_id: number;
  color_id: number;
  size_id: number;
  upc: string;
}

export interface SkuUpc extends SkuUpcFields {
  id: number;
  client_id: number;
  client_name: string;
  style_name: string;
  color_name: string;
  size_name: string;
  /** false = an old UPC: still recognized in the warehouse, can't be received. */
  active: boolean;
  check_digit_ok: boolean;
}

export interface SkuUpcQuery {
  client_id?: number;
  style_id?: number;
  color_id?: number;
  size_id?: number;
  q?: string;
  include_old?: boolean;
  skip?: number;
  limit?: number;
}

export interface PackRatioLine {
  /** null on every line = the pack is one color, any color. */
  color_id: number | null;
  size_id: number;
  qty: number;
}

export interface PackRatioFields {
  ratio_code: string;
  active: boolean;
  lines: PackRatioLine[];
}

export interface PackRatio extends PackRatioFields {
  id: number;
  client_id: number;
  client_name: string;
  style_id: number;
  style_name: string;
  pieces_per_set: number;
  lines: (PackRatioLine & { color_name: string | null; size_name: string })[];
}

export type UpcNameField = 'style' | 'color' | 'size';

/** One problem on an import row; the screen turns the code into a sentence. */
export interface UpcImportMessage {
  code: 'required' | 'unknown' | 'bad_upc' | 'upc_taken' | 'repeated' | 'zero_restored' | 'check_digit' | 'replaces';
  field: UpcNameField | 'upc' | null;
  value: string | null;
  row: number | null;
}

export interface UpcImportRow {
  row: number;
  style: string | null;
  color: string | null;
  size: string | null;
  upc: string | null;
}

export interface UpcImportResult {
  rows: (UpcImportRow & { errors: UpcImportMessage[]; warnings: UpcImportMessage[] })[];
  ok_count: number;
  error_count: number;
}

/** Names of the sheet matched by hand to ours: `{ color: { NAVY: 12 } }`. */
export type UpcMatches = Record<UpcNameField, Record<string, number>>;

export interface UpcImportIn {
  client_id: number;
  rows: UpcImportRow[];
  matches: UpcMatches;
}

export const rmgDataApi = {
  lists: () => api.request<RmgLists>(`${BASE}/lists`),

  clients: () => api.request<RmgClientSettings[]>(`${BASE}/clients`),
  setVerificationMethod: (clientId: number, verification_method: VerificationMethod | null) =>
    api.request<RmgClientSettings>(`${BASE}/clients/${clientId}`, 'PATCH', { verification_method }),

  upcs: (query: SkuUpcQuery) =>
    api.request<{ items: SkuUpc[]; total: number }>(`${BASE}/upcs${toQuery({ ...query })}`),
  /** Saves it as the item's active UPC; the previous one becomes old. */
  addUpc: (data: SkuUpcFields & { client_id: number }) => api.request<SkuUpc>(`${BASE}/upcs`, 'POST', data),
  /** Fixes a typing mistake on a saved UPC. */
  correctUpc: (id: number, data: SkuUpcFields) => api.request<SkuUpc>(`${BASE}/upcs/${id}`, 'PUT', data),

  /** Import: read and check save nothing; confirm saves every row or none. */
  downloadUpcTemplate: (lang: string) =>
    api.downloadFile(`${BASE}/upcs/import/template?lang=${lang}`, `upc-import_${lang}.xlsx`),
  readUpcSheet: (clientId: number, file: File) =>
    api.upload<UpcImportResult>(`${BASE}/upcs/import/read?client_id=${clientId}`, file),
  checkUpcRows: (data: UpcImportIn) => api.request<UpcImportResult>(`${BASE}/upcs/import/check`, 'POST', data),
  importUpcRows: (data: UpcImportIn) =>
    api.request<{ imported: number }>(`${BASE}/upcs/import/confirm`, 'POST', data),

  ratios: (query: { client_id?: number; style_id?: number; include_off?: boolean }) =>
    api.request<PackRatio[]>(`${BASE}/pack-ratios${toQuery({ ...query })}`),
  createRatio: (data: PackRatioFields & { client_id: number; style_id: number }) =>
    api.request<PackRatio>(`${BASE}/pack-ratios`, 'POST', data),
  updateRatio: (id: number, data: PackRatioFields) =>
    api.request<PackRatio>(`${BASE}/pack-ratios/${id}`, 'PUT', data),
};
