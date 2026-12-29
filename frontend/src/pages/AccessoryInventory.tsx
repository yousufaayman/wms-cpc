/**
 * Accessory Inventory (item 14): what's in stock in this Accessory warehouse.
 * Read-only: stock only changes through receiving, issuing and corrections.
 *
 * - Filter bar: the Items page's search bar (`ItemFilterBar` in stock mode):
 *   quick search + "Advanced search" (item code, reference code + its client /
 *   supplier, description, color, size, base unit, category, client, line
 *   value, template lines). Item filters are kept in the page link like on the
 *   Items page. Plus rack (or waiting for put-away) and "Show empty packs".
 *   The filters apply to every tab.
 * - Tabs By item / By client / By rack: totals from the `wms.accessory_stock`
 *   view, grouped on the server. A client or rack holding items in different
 *   units shows one total per unit ("1,200 PCS · 35 M"); they're never added.
 *   Clicking a row opens the Packs tab filtered to it.
 * - By item folds variants under their template, like the Items page: the
 *   template row holds all its variants' stock and a "▸ N variants" button
 *   opens them underneath. Clicking the template row shows all its packs.
 *   With a template chosen in the filters, its variants are listed flat.
 * - Packs: one row per pack (its id; the label barcode adds `*ACC`), its rack or "Waiting for
 *   put-away", and how much it holds. Clicking a pack shows its quantity
 *   history (every ledger row with the balance after it) and its rack moves.
 *   Admins get a Reverse button per action (item 21): it cancels the whole
 *   posting (all its rows, on every pack) after asking for a reason.
 * Anyone with a WMS role can look (Tab 1: "everyone, including Viewer").
 */
import { useSearchParams } from "react-router-dom";
import { Fragment, useEffect, useMemo, useState } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ChevronDown, ChevronRight, Loader2, Undo2, X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { toast } from "sonner";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { Combobox, type ComboItem } from "@/components/Combobox";
import PageTransition from "@/components/PageTransition";
import Sidebar from "@/components/Sidebar";
import {
  accessoryCategoryApi, accessoryItemApi, accessoryPackApi, accessoryPostingApi, clientApi, logicalLocationApi, uomApi, valueSummary,
  warehouseRackApi,
  type AccessoryCategory, type AccessoryItem, type AccessoryPack, type Client, type LogicalLocation,
  type PackLedgerEntry, type PackMove, type PackQuery, type StockGroupBy, type StockFilters, type StockRow,
  type StockTotal, type Uom, type WarehouseRack,
} from "@/lib/api";
import {
  GENERIC, ItemFilterBar, toItemQuery, useItemFilters,
} from "@/components/accessory-items/ItemFilters";
import { useWarehouse } from "@/hooks/useWarehouse";
import { useTranslation } from "@/hooks/useTranslation";
import type { TranslationKey } from "@/lib/translations";

const PAGE_SIZE = 50;
const ALL = "all";
const UNRACKED = "unracked";

type Tab = StockGroupBy | "packs";

/** 1200.5000 → "1,200.5" */
const fmtQty = (q: string | number) => Number(q).toLocaleString("en-US", { maximumFractionDigits: 4 });
const fmtTotals = (totals: StockTotal[]) => totals.map((x) => `${fmtQty(x.qty)} ${x.uom_code}`).join(" · ");
const fmtDate = (iso: string) => new Date(iso).toLocaleString();

/** Previous / Next with plain "2 / 5" numbers. */
function Pager({ page, total, onPage }: Readonly<{ page: number; total: number; onPage: (p: number) => void }>) {
  const { t } = useTranslation();
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  if (pages <= 1) return null;
  return (
    <div className="flex items-center justify-end gap-3 text-sm text-muted-foreground">
      <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>{t("previousPage")}</Button>
      <span dir="ltr">{page} / {pages}</span>
      <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>{t("nextPage")}</Button>
    </div>
  );
}

export default function AccessoryInventory() {
  const { t, language } = useTranslation();
  const { warehouseId } = useWarehouse();

  // Filters (shared by every tab). Item filters live in the page link.
  const { filters: itemForm, update: updateItems, clear: clearItems, advanced } = useItemFilters();
  const [advancedOpen, setAdvancedOpen] = useState(advanced > 0);
  // Dashboard links (item 24): ?tab=packs|item|client|rack, ?rack=unracked
  const [linkParams] = useSearchParams();
  const [rackFilter, setRackFilter] = useState<string>(() => (linkParams.get("rack") === UNRACKED ? UNRACKED : ALL));
  const [showEmpty, setShowEmpty] = useState(false);
  // Item 39: ?below=1 from the Stock levels widget; By item only.
  const [belowMin, setBelowMin] = useState(() => linkParams.get("below") === "1");
  const [redItems, setRedItems] = useState<Set<number>>(new Set()); // item ids and template ids under their minimum
  const [itemFilter, setItemFilter] = useState<{ id: number; code: string } | null>(null); // from a By item click

  const [tab, setTab] = useState<Tab>(() => {
    const linked = linkParams.get("tab");
    return linked === "packs" || linked === "client" || linked === "rack" ? linked : "item";
  });
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState<StockRow[]>([]);
  const [packs, setPacks] = useState<AccessoryPack[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);

  const [clients, setClients] = useState<Client[]>([]);
  const [suppliers, setSuppliers] = useState<LogicalLocation[]>([]);
  const [categories, setCategories] = useState<AccessoryCategory[]>([]);
  const [uoms, setUoms] = useState<Uom[]>([]);
  const [templates, setTemplates] = useState<AccessoryItem[]>([]);
  const [racks, setRacks] = useState<WarehouseRack[]>([]);
  const [openPack, setOpenPack] = useState<AccessoryPack | null>(null);
  const [openTemplates, setOpenTemplates] = useState<Record<number, StockRow[]>>({}); // template id → its variant rows

  // The item filters as the server's fields; searched a moment after typing stops.
  const itemQueryText = useMemo(() => {
    const iq = toItemQuery(itemForm, PAGE_SIZE);
    const f: StockFilters = {
      q: iq.q, code: iq.code, description: iq.description, color: iq.color, size: iq.size, ref_code: iq.ref_code,
      ref_client_id: iq.ref_client_id, ref_supplier_id: iq.ref_supplier_id, base_uom_id: iq.base_uom_id,
      category_id: iq.category_id, line_value: iq.line_value, template_id: iq.template_id, line: iq.line,
      client_id: iq.client_id, generic: iq.generic_only,
    };
    return JSON.stringify(f);
  }, [itemForm]);
  const [itemQuery, setItemQuery] = useState(itemQueryText);
  useEffect(() => {
    const id = setTimeout(() => setItemQuery(itemQueryText), 300);
    return () => clearTimeout(id);
  }, [itemQueryText]);

  // Back to page 1 whenever the question changes.
  useEffect(() => setPage(1), [itemQuery, rackFilter, showEmpty, belowMin, itemFilter, tab]);

  // Item 39: which rows get the red "Below minimum" badge (a template when any variant is).
  useEffect(() => {
    if (warehouseId === null) return;
    accessoryPackApi.stockLevels(warehouseId)
      .then((levels) => {
        const red = new Set<number>();
        for (const l of levels.filter((x) => x.status === "red")) {
          red.add(l.accessory_item_id);
          if (l.template_id != null) red.add(l.template_id);
        }
        setRedItems(red);
      })
      .catch(() => setRedItems(new Set()));
  }, [warehouseId]);

  useEffect(() => {
    clientApi.getAll()
      .then((cls) => setClients([...cls].sort((a, b) => a.name.localeCompare(b.name))))
      .catch(() => setClients([]));
    // Lists for the Advanced search panel
    Promise.all([
      accessoryCategoryApi.getAll(), uomApi.getAll(), logicalLocationApi.getAll({ limit: 1000 }),
      accessoryItemApi.search({ kind: "template", active_only: false, limit: 500 }),
    ])
      .then(([cats, units, locations, tpl]) => {
        setCategories(cats);
        setUoms(units);
        setSuppliers(
          locations.filter((l) => l.location_type === "supplier").sort((a, b) => a.name.localeCompare(b.name)),
        );
        setTemplates(tpl.items);
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (warehouseId === null) return;
    (async () => {
      const all: WarehouseRack[] = [];
      for (let skip = 0; ; skip += 100) {
        const batch = await warehouseRackApi.getAll(warehouseId, skip, 100);
        all.push(...batch);
        if (batch.length < 100) break;
      }
      all.sort((a, b) => a.rack_code.localeCompare(b.rack_code));
      setRacks(all);
    })().catch(() => setRacks([]));
  }, [warehouseId]);

  const filters = useMemo((): StockFilters => {
    const f: StockFilters = { ...(JSON.parse(itemQuery) as StockFilters), warehouse_id: warehouseId ?? undefined };
    if (rackFilter === UNRACKED) f.unracked = true;
    else if (rackFilter !== ALL) f.rack_id = Number(rackFilter);
    return f;
  }, [warehouseId, itemQuery, rackFilter]);

  useEffect(() => {
    if (warehouseId === null) return;
    let cancelled = false;
    setLoading(true);
    setFailed(false);
    const paging = { limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE };
    const request = tab === "packs"
      ? accessoryPackApi.list({
          ...filters, ...paging, accessory_item_id: itemFilter?.id, status: showEmpty ? undefined : "active",
        } satisfies PackQuery)
      : accessoryPackApi.stock({
          ...filters, ...paging, group_by: tab, group_variants: tab === "item",
          // An item under its minimum may have only empty packs left: show those too.
          ...(tab === "item" && belowMin ? { below_min: true, include_empty: true } : { include_empty: showEmpty }),
        });
    setOpenTemplates({});
    request
      .then((res) => {
        if (cancelled) return;
        if (tab === "packs") setPacks(res.items as AccessoryPack[]);
        else setRows(res.items as StockRow[]);
        setTotal(res.total);
      })
      .catch(() => { if (!cancelled) setFailed(true); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [warehouseId, filters, tab, page, showEmpty, belowMin, itemFilter]);

  const categoryName = (c: AccessoryCategory) => `${c.code} · ${language === "ar" ? c.name_ar : c.name_en}`;

  const rackItems: ComboItem<string>[] = useMemo(() => [
    { id: ALL, label: `${t("rack")}: ${t("all")}` },
    { id: UNRACKED, label: t("accInvWaitingPutaway") },
    ...racks.map((r) => ({ id: String(r.id), label: r.rack_code })),
  ], [racks, t]);

  /** A roll-up row was clicked: show its packs. */
  const drill = (row: StockRow) => {
    // A template row: every pack of its variants (the template filter).
    if (tab === "item" && row.key !== null && row.variant_count > 0) updateItems({ template: String(row.key), lines: {} });
    else if (tab === "item" && row.key !== null) setItemFilter({ id: row.key, code: row.code ?? "" });
    if (tab === "client") updateItems({ client: row.key === null ? GENERIC : String(row.key) });
    if (tab === "rack") setRackFilter(row.key === null ? UNRACKED : String(row.key));
    setTab("packs");
  };

  const variantText = (color: string | null, size: string | null, lines: StockRow["value_lines"]) =>
    [color, size, valueSummary(lines, language)].filter(Boolean).join(" · ");

  /** Open / close the variants under a template row (same filters, that template). */
  const toggleTemplate = (row: StockRow) => {
    const id = row.key;
    if (id === null) return;
    if (openTemplates[id]) {
      setOpenTemplates(({ [id]: _closed, ...rest }) => rest);
      return;
    }
    accessoryPackApi.stock({ ...filters, group_by: "item", template_id: id, limit: 500,
      ...(belowMin ? { below_min: true, include_empty: true } : { include_empty: showEmpty }) })
      .then((res) => setOpenTemplates((prev) => ({ ...prev, [id]: res.items })))
      .catch(() => undefined);
  };

  /** One By item row; `nested` = a variant shown under its open template. */
  const itemCells = (row: StockRow, nested: boolean) => {
    const open = row.key !== null && openTemplates[row.key] !== undefined;
    return <>
      <TableCell className={`font-mono ${nested ? "ps-8" : ""}`}>{row.code}</TableCell>
      <TableCell>
        <div className="flex flex-wrap items-center gap-2">
          <span>{row.name}</span>
          {row.key !== null && redItems.has(row.key) && (
            <Badge variant="destructive">{t("msBelowMin")}</Badge>
          )}
          {row.variant_count > 0 && <>
            <Badge variant="secondary">{t("accTemplate")}</Badge>
            <Button
              variant="ghost" size="sm" className="h-6 px-1 text-xs"
              onClick={(e) => { e.stopPropagation(); toggleTemplate(row); }}
            >
              {open ? <ChevronDown className="me-1 h-3 w-3" /> : <ChevronRight className="me-1 h-3 w-3 rtl:rotate-180" />}
              {t("accVariantCount", { n: row.variant_count })}
            </Button>
          </>}
        </div>
        {variantText(row.color, row.size, row.value_lines) && (
          <div className="text-xs text-muted-foreground">{variantText(row.color, row.size, row.value_lines)}</div>
        )}
      </TableCell>
      <TableCell>{row.client_name ?? t("accInvGeneric")}</TableCell>
    </>;
  };

  const rollupTable = (by: StockGroupBy) => (
    <Table>
      <TableHeader>
        <TableRow>
          {by === "item" && <>
            <TableHead>{t("accItemCode")}</TableHead>
            <TableHead>{t("accDescription")}</TableHead>
            <TableHead>{t("client")}</TableHead>
          </>}
          {by === "client" && <TableHead>{t("client")}</TableHead>}
          {by === "rack" && <TableHead>{t("rack")}</TableHead>}
          {by !== "item" && <TableHead className="text-right">{t("accInvItemCount")}</TableHead>}
          <TableHead className="text-right">{t("accInvPackCount")}</TableHead>
          <TableHead className="text-right">{t("accInvOnHand")}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <Fragment key={row.key ?? "none"}>
          <TableRow className="cursor-pointer hover:bg-muted/50" onClick={() => drill(row)}>
            {by === "item" && itemCells(row, false)}
            {by === "client" && (
              <TableCell>{row.key === null ? <Badge variant="secondary">{t("accInvGeneric")}</Badge> : row.name}</TableCell>
            )}
            {by === "rack" && (
              <TableCell>
                {row.key === null
                  ? <Badge variant="outline" className="border-amber-500 text-amber-700">{t("accInvWaitingPutaway")}</Badge>
                  : <span className="font-mono">{row.code}</span>}
              </TableCell>
            )}
            {by !== "item" && <TableCell className="text-right">{row.item_count}</TableCell>}
            <TableCell className="text-right">{row.pack_count}</TableCell>
            <TableCell className="text-right font-medium" dir="ltr">{fmtTotals(row.totals)}</TableCell>
          </TableRow>
          {by === "item" && row.key !== null && openTemplates[row.key]?.map((v) => (
            <TableRow
              key={`v-${v.key}`} className="cursor-pointer bg-muted/20 hover:bg-muted/50"
              onClick={() => { if (v.key !== null) { setItemFilter({ id: v.key, code: v.code ?? "" }); setTab("packs"); } }}
            >
              {itemCells(v, true)}
              <TableCell className="text-right">{v.pack_count}</TableCell>
              <TableCell className="text-right font-medium" dir="ltr">{fmtTotals(v.totals)}</TableCell>
            </TableRow>
          ))}
          </Fragment>
        ))}
      </TableBody>
    </Table>
  );

  const packTable = (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{t("accInvPack")}</TableHead>
          <TableHead>{t("accItemCode")}</TableHead>
          <TableHead>{t("accDescription")}</TableHead>
          <TableHead>{t("rack")}</TableHead>
          <TableHead>{t("accBatch")}</TableHead>
          <TableHead className="text-right">{t("accInvOnHand")}</TableHead>
          <TableHead>{t("accStatus")}</TableHead>
          <TableHead>{t("accInvReceivedAt")}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {packs.map((p) => (
          <TableRow key={p.id} className="cursor-pointer hover:bg-muted/50" onClick={() => setOpenPack(p)}>
            <TableCell className="font-mono" dir="ltr">{p.id}</TableCell>
            <TableCell className="font-mono">{p.item_code}</TableCell>
            <TableCell>
              <div>{p.item_description}</div>
              {variantText(p.item_color, p.item_size, p.value_lines) && (
                <div className="text-xs text-muted-foreground">{variantText(p.item_color, p.item_size, p.value_lines)}</div>
              )}
            </TableCell>
            <TableCell>
              {p.rack_code
                ? <span className="font-mono">{p.rack_code}</span>
                : <Badge variant="outline" className="border-amber-500 text-amber-700">{t("accInvWaitingPutaway")}</Badge>}
            </TableCell>
            <TableCell className="font-mono" dir="ltr">{p.batch_no ?? "—"}</TableCell>
            <TableCell className="text-right font-medium" dir="ltr">{fmtQty(p.quantity)} {p.uom_code}</TableCell>
            <TableCell>
              <Badge variant={p.status === "active" ? "default" : "secondary"}>
                {t(p.status === "active" ? "accInvStatusActive" : "accInvStatusEmpty")}
              </Badge>
            </TableCell>
            <TableCell className="text-muted-foreground">{fmtDate(p.created_at)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );

  const empty = tab === "packs" ? packs.length === 0 : rows.length === 0;
  const body = (content: JSX.Element) => {
    if (loading) return <div className="text-center py-8">{t("loading")}</div>;
    if (failed || empty) return <div className="text-center py-8 text-muted-foreground">{t("accInvNoStock")}</div>;
    return <div className="space-y-4">{content}<Pager page={page} total={total} onPage={setPage} /></div>;
  };

  return (
    <PageTransition>
      <div className="min-h-screen bg-background flex">
        <Sidebar />
        <main className="flex-1 min-w-0 p-4 md:p-8">
          <div className="space-y-6">
            <h1 className="text-3xl font-bold tracking-tight">{t("accessoryInventory")}</h1>

            <Card>
              <CardContent className="pt-6 space-y-4">
                <ItemFilterBar
                  stock filters={itemForm} update={updateItems} clear={clearItems} advanced={advanced}
                  open={advancedOpen} setOpen={setAdvancedOpen}
                  categories={categories} categoryName={categoryName} clients={clients} suppliers={suppliers}
                  uoms={uoms} templates={templates}
                >
                  <div className="w-56">
                    <Combobox items={rackItems} value={rackFilter} onSelect={setRackFilter} placeholder={t("rack")} />
                  </div>
                  <div className="flex items-center gap-2">
                    <Switch id="acc-inv-empty" checked={showEmpty} onCheckedChange={setShowEmpty} />
                    <Label htmlFor="acc-inv-empty">{t("accInvShowEmpty")}</Label>
                  </div>
                  {tab === "item" && (
                    <div className="flex items-center gap-2">
                      <Switch id="acc-inv-below" checked={belowMin} onCheckedChange={setBelowMin} />
                      <Label htmlFor="acc-inv-below">{t("msBelowMin")}</Label>
                    </div>
                  )}
                </ItemFilterBar>

                <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)}>
                  <div className="flex flex-wrap items-center gap-3">
                    <TabsList className="flex-wrap h-auto">
                      <TabsTrigger value="item">{t("accInvByItem")}</TabsTrigger>
                      <TabsTrigger value="client">{t("accInvByClient")}</TabsTrigger>
                      <TabsTrigger value="rack">{t("accInvByRack")}</TabsTrigger>
                      <TabsTrigger value="packs">{t("accInvPacks")}</TabsTrigger>
                    </TabsList>
                    {tab === "packs" && itemFilter && (
                      <Badge variant="secondary" className="gap-1 font-mono">
                        {itemFilter.code}
                        <button type="button" onClick={() => setItemFilter(null)} aria-label="clear">
                          <X className="h-3 w-3" />
                        </button>
                      </Badge>
                    )}
                  </div>
                  <TabsContent value="item" className="mt-4">{body(rollupTable("item"))}</TabsContent>
                  <TabsContent value="client" className="mt-4">{body(rollupTable("client"))}</TabsContent>
                  <TabsContent value="rack" className="mt-4">{body(rollupTable("rack"))}</TabsContent>
                  <TabsContent value="packs" className="mt-4">{body(packTable)}</TabsContent>
                </Tabs>
              </CardContent>
            </Card>
          </div>
        </main>
      </div>
      <PackDialog pack={openPack} onClose={() => setOpenPack(null)} />
    </PageTransition>
  );
}

/** One pack: details, quantity history, rack moves. */
function PackDialog({ pack, onClose }: Readonly<{ pack: AccessoryPack | null; onClose: () => void }>) {
  const { t, language } = useTranslation();
  const [history, setHistory] = useState<PackLedgerEntry[]>([]);
  const [moves, setMoves] = useState<PackMove[]>([]);
  const [loading, setLoading] = useState(false);
  const { isAdmin } = useCurrentUser();
  const [reversing, setReversing] = useState<PackLedgerEntry | null>(null);
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    if (!pack) return;
    setLoading(true);
    Promise.all([accessoryPackApi.ledger(pack.id), accessoryPackApi.moves(pack.id)])
      .then(([h, m]) => { setHistory(h); setMoves(m); })
      .catch(() => { setHistory([]); setMoves([]); })
      .finally(() => setLoading(false));
  }, [pack, reload]);

  const reverse = async () => {
    if (!reversing || !reason.trim()) return;
    setSaving(true);
    try {
      await accessoryPostingApi.reverse(reversing.posting_id, reason.trim());
      toast.success(t("opsReversed"));
      setReversing(null);
      setReason("");
      setReload((n) => n + 1);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("error"));
    } finally {
      setSaving(false);
    }
  };

  const values = pack ? [pack.item_color, pack.item_size, valueSummary(pack.value_lines, language)].filter(Boolean).join(" · ") : "";

  return (
    <Dialog open={pack !== null} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="max-w-4xl max-h-[85vh] overflow-y-auto">
        {pack && <>
          <DialogHeader>
            <DialogTitle>
              {t("accInvPack")} <span className="font-mono" dir="ltr">{pack.id}</span>
            </DialogTitle>
          </DialogHeader>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-sm">
            <div>
              <div className="text-muted-foreground">{t("accItemCode")}</div>
              <div className="font-mono">{pack.item_code}</div>
            </div>
            <div className="col-span-1 md:col-span-3">
              <div className="text-muted-foreground">{t("accDescription")}</div>
              <div>{pack.item_description}</div>
              {values && <div className="text-xs text-muted-foreground">{values}</div>}
            </div>
            <div>
              <div className="text-muted-foreground">{t("accInvOnHand")}</div>
              <div className="font-medium" dir="ltr">{fmtQty(pack.quantity)} {pack.uom_code}</div>
            </div>
            <div>
              <div className="text-muted-foreground">{t("rack")}</div>
              <div>{pack.rack_code ?? t("accInvWaitingPutaway")}</div>
            </div>
            <div>
              <div className="text-muted-foreground">{t("accBatch")}</div>
              <div className="font-mono" dir="ltr">{pack.batch_no ?? "—"}</div>
            </div>
            <div>
              <div className="text-muted-foreground">{t("accStatus")}</div>
              <div>{t(pack.status === "active" ? "accInvStatusActive" : "accInvStatusEmpty")}</div>
            </div>
            <div>
              <div className="text-muted-foreground">{t("accInvReceivedAt")}</div>
              <div>{fmtDate(pack.created_at)}</div>
            </div>
          </div>

          <h3 className="font-semibold mt-4">{t("accInvHistory")}</h3>
          {loading ? <div className="py-4 text-center">{t("loading")}</div> : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("accTypeDate")}</TableHead>
                  <TableHead>{t("accLineType")}</TableHead>
                  <TableHead className="text-right">{t("accInvChange")}</TableHead>
                  <TableHead className="text-right">{t("accInvBalance")}</TableHead>
                  <TableHead>{t("accInvJobOrder")}</TableHead>
                  <TableHead>{t("accInvFromTo")}</TableHead>
                  <TableHead>{t("accInvReason")}</TableHead>
                  <TableHead>{t("accInvBy")}</TableHead>
                  {isAdmin && <TableHead />}
                </TableRow>
              </TableHeader>
              <TableBody>
                {history.map((e) => (
                  <TableRow key={e.id} className={e.is_reversed ? "text-muted-foreground" : undefined}>
                    <TableCell className="whitespace-nowrap">{fmtDate(e.created_at)}</TableCell>
                    <TableCell>
                      {t(`accEntry_${e.entry_type}` as TranslationKey)}
                      {e.is_reversed && <Badge variant="outline" className="ml-2 rtl:ml-0 rtl:mr-2">{t("accInvReversed")}</Badge>}
                    </TableCell>
                    <TableCell className="text-right" dir="ltr">
                      {Number(e.qty_delta) > 0 ? "+" : ""}{fmtQty(e.qty_delta)}
                      {e.weighed_kg && (
                        <div className="text-xs text-muted-foreground">{t("cbwWeighed")} {fmtQty(e.weighed_kg)} kg</div>
                      )}
                    </TableCell>
                    <TableCell className="text-right" dir="ltr">{e.balance === null ? "" : fmtQty(e.balance)}</TableCell>
                    <TableCell>{e.job_order_number ?? ""}</TableCell>
                    <TableCell>{e.location_name ?? ""}</TableCell>
                    <TableCell>{e.reason ?? ""}</TableCell>
                    <TableCell>{e.created_by_name ?? e.created_by}</TableCell>
                    {isAdmin && (
                      <TableCell>
                        {!e.is_reversed && e.reversal_of === null && (
                          <Button size="sm" variant="ghost" onClick={() => { setReversing(e); setReason(""); }}>
                            <Undo2 className="h-4 w-4 mr-1 rtl:mr-0 rtl:ml-1" />{t("opsReverse")}
                          </Button>
                        )}
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}

          {moves.length > 0 && <>
            <h3 className="font-semibold mt-4">{t("accInvMoves")}</h3>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("accInvFrom")}</TableHead>
                  <TableHead>{t("accInvTo")}</TableHead>
                  <TableHead>{t("accInvBy")}</TableHead>
                  <TableHead>{t("accTypeDate")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {moves.map((m) => (
                  <TableRow key={m.id}>
                    <TableCell className="font-mono">{m.from_rack_code ?? t("accInvNoRack")}</TableCell>
                    <TableCell className="font-mono">{m.to_rack_code ?? t("accInvNoRack")}</TableCell>
                    <TableCell>{m.moved_by_name ?? m.moved_by}</TableCell>
                    <TableCell className="text-muted-foreground whitespace-nowrap">{fmtDate(m.moved_at)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </>}
        </>}
        <Dialog open={reversing !== null} onOpenChange={(open) => { if (!open) setReversing(null); }}>
          <DialogContent className="sm:max-w-md">
            <DialogHeader><DialogTitle>{t("opsReverseTitle")}</DialogTitle></DialogHeader>
            <p className="text-sm text-muted-foreground">{t("opsReverseHint")}</p>
            <div className="space-y-1.5">
              <Label>{t("opsReasonRequired")}</Label>
              <Input value={reason} onChange={(ev) => setReason(ev.target.value)} maxLength={500} autoFocus />
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setReversing(null)}>{t("cancel")}</Button>
              <Button variant="destructive" onClick={reverse} disabled={saving || !reason.trim()}>
                {saving && <Loader2 className="h-4 w-4 animate-spin mr-1.5 rtl:mr-0 rtl:ml-1.5" />}{t("opsReverse")}
              </Button>
            </div>
          </DialogContent>
        </Dialog>
      </DialogContent>
    </Dialog>
  );
}
