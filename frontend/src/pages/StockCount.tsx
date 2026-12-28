/**
 * Stock Count (item 36): spot checks, rack counts and full cycle counts.
 *
 * /stock-count            the counts here, newest first; a manager starts new
 *                         ones: random sample (share of the packs that match the
 *                         filters: racks, categories, clients, items / templates,
 *                         sizes, colors, variable values) or by rack (everything
 *                         on the chosen racks); "split into" = one count per
 *                         rack / category / client in one go. ?repeat=<id>
 *                         fills the form from an earlier count.
 * /stock-count/:countId   one count:
 *   - counters scan a pack label (or tap a row), enter what they counted (a
 *     missing pack = 0) and the checker's employee ID (the count's default
 *     checker fills the box). Rack counts: scan the rack label first; a pack
 *     found there that isn't listed is added. Count-by-weight items get the
 *     weigh calculator. Blind: counters never see the system quantity or rack.
 *   - managers see the results (system, difference, wrong rack, off %, "full
 *     recount needed" above the threshold), change the default checker, close
 *     the count once every pack is counted, or cancel it (reason).
 *   - re-racking while counting (needs `assign_racks`, like Assign to Rack):
 *     a rack count puts each saved pack on the scanned rack (switch, on by
 *     default); a sample count can put the selected pack on a rack (code typed
 *     or scanned). A wrong location is flagged on its own, never as "off"
 *     (off = quantity only).
 *   - admins fix after closing (an adjustment, and a move for a wrong rack;
 *     one pack, or Fix all).
 * Rules: backend/domains/stock_counts.py. Counting needs `count_stock`,
 * starting / closing / cancelling / results `manage_stock_counts`, fixing
 * `adjust_accessories`.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  AlertTriangle, ArrowLeft, CheckCircle2, ClipboardCheck, Loader2, Pencil, Plus, Repeat, ScanLine, X, XCircle,
} from "lucide-react";
import PageTransition from "@/components/PageTransition";
import Sidebar from "@/components/Sidebar";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Progress } from "@/components/ui/progress";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { fmtQty } from "@/components/accessory-items/AccessoryItemPicker";
import { WeighCalculator } from "@/components/accessory-items/WeightSamples";
import { useTranslation } from "@/hooks/useTranslation";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useWarehouse } from "@/hooks/useWarehouse";
import type { TranslationKey } from "@/lib/translations";
import { warehouseRackApi, type WarehouseRack } from "@/lib/api/warehouse-racks";
import { accessoryCategoryApi, type AccessoryCategory } from "@/lib/api/accessory-setup";
import {
  stockCountApi, type StockCount, type StockCountDetail, type StockCountFilters, type StockCountLine,
  type StockCountMode, type StockCountOptions, type StockCountSplit, type StockCountVariable,
} from "@/lib/api/stock-counts";

/** Server refusal code → translation key. Other messages are shown as sent. */
const STOCK_COUNT_ERRORS: Record<string, TranslationKey> = {
  no_packs: "scNone",
  no_racks: "scErrNoRacks",
  rack_in_count: "scErrRackInCount",
  closed: "scErrClosed",
  not_open: "scErrClosed",
  not_label: "scErrNotLabel",
  not_found: "scErrNotFound",
  not_in_count: "scNotInCount",
  in_other_count: "scErrOtherCount",
  scan_rack: "scErrScanRack",
  rack_not_in_count: "scErrRackNotInCount",
  rack_not_found: "scErrRackNotFound",
  rack_twice: "scErrRackTwice",
  whole_qty: "scErrWhole",
  no_checker: "scChecker",
  no_reason: "scErrReason",
  not_all_counted: "scErrNotAll",
  not_closed: "scErrNotClosed",
  no_difference: "scErrNoDiff",
  already_fixed: "scFixed",
  held: "scErrHeld",
  moved_since: "scErrMovedSince",
};

/** The last checker this browser used, for counts without a default. */
const LAST_CHECKER = "wms.stockCount.lastChecker";

type Message = { ok: boolean; text: string };

function useErrorText() {
  const { t } = useTranslation();
  return (e: unknown) => {
    const raw = e instanceof Error ? e.message : String(e);
    return STOCK_COUNT_ERRORS[raw] ? t(STOCK_COUNT_ERRORS[raw]) : raw;
  };
}

const when = (iso?: string | null) =>
  iso ? new Intl.DateTimeFormat("en-GB", { timeZone: "Africa/Cairo", dateStyle: "short", timeStyle: "short" }).format(new Date(iso)) : "";

function MessageLine({ message }: Readonly<{ message: Message | null }>) {
  if (!message) return null;
  return (
    <div className={`flex items-center gap-2 rounded-md px-3 py-2 text-sm ${message.ok
      ? "bg-green-50 text-green-800 dark:bg-green-950 dark:text-green-200"
      : "bg-red-50 text-red-800 dark:bg-red-950 dark:text-red-200"}`}>
      {message.ok ? <CheckCircle2 className="h-4 w-4 shrink-0" /> : <XCircle className="h-4 w-4 shrink-0" />}
      <span>{message.text}</span>
    </div>
  );
}

function StatusBadge({ status }: Readonly<{ status: string }>) {
  const { t } = useTranslation();
  if (status === "open") return <Badge className="bg-blue-600 hover:bg-blue-600">{t("scOpen")}</Badge>;
  if (status === "cancelled") return <Badge variant="outline" className="text-muted-foreground">{t("scCancelled")}</Badge>;
  return <Badge variant="secondary">{t("scClosed")}</Badge>;
}

function ResultBadge({ count }: Readonly<{ count: StockCount }>) {
  const { t } = useTranslation();
  const s = count.summary;
  if (s.off_pct === null || s.counted === 0) return null;
  return (
    <div className="space-y-1">
      <div className="text-sm">{t("scOffPct", { pct: s.off_pct })}</div>
      {s.needs_recount
        ? <Badge variant="destructive"><AlertTriangle className="h-3 w-3 me-1" />{t("scRecount")}</Badge>
        : <Badge variant="outline">{t("scWithin")}</Badge>}
    </div>
  );
}

function KindLabel({ count }: Readonly<{ count: StockCount }>) {
  const { t } = useTranslation();
  if (count.mode === "rack") return <>{t("scModeRack")}</>;
  return <>{Number(count.sample_pct) >= 100 ? t("scFull") : `${t("scSpot")} · ${Number(count.sample_pct)}%`}</>;
}

export default function StockCount() {
  const { countId } = useParams<{ countId?: string }>();
  return (
    <PageTransition>
      <div className="min-h-screen bg-background flex">
        <Sidebar />
        <main className="flex-1 p-4 md:p-8 min-w-0 space-y-6">
          {countId ? <CountView id={Number(countId)} /> : <CountList />}
        </main>
      </div>
    </PageTransition>
  );
}

// ── The list + starting counts ─────────────────────────────────────────────

function CountList() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { can } = useCurrentUser();
  const { warehouseId } = useWarehouse();
  const [params, setParams] = useSearchParams();
  const [counts, setCounts] = useState<StockCount[] | null>(null);
  const [message, setMessage] = useState<Message | null>(null);

  const reload = useCallback(() => {
    if (!warehouseId) return;
    stockCountApi.list(warehouseId).then(setCounts).catch(() => setCounts([]));
  }, [warehouseId]);
  useEffect(() => { reload(); }, [reload]);

  const open = (id: number, skipped = 0) =>
    navigate(`/stock-count/${id}?warehouse=${warehouseId}`, { state: { skipped } });
  const repeatId = Number(params.get("repeat")) || null;
  const repeat = repeatId ? counts?.find((c) => c.id === repeatId) ?? null : null;

  const started = (ids: number[], skipped: number) => {
    if (ids.length === 1) { open(ids[0], skipped); return; }
    const text = [t("scStartedN", { n: ids.length }), skipped ? t("scSkipped", { n: skipped }) : ""].filter(Boolean).join(" · ");
    setMessage({ ok: true, text });
    if (repeatId) setParams((p) => { p.delete("repeat"); return p; });
    reload();
  };

  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight">{t("stockCount")}</h1>
      {can("manage_stock_counts") && counts !== null && (
        <NewCount key={repeat?.id ?? "new"} from={repeat} onStarted={started} />
      )}
      <MessageLine message={message} />
      <Card>
        <CardContent className="pt-6">
          {counts === null ? <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
            : counts.length === 0 ? <p className="text-sm text-muted-foreground">{t("scNoCounts")}</p> : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>#</TableHead>
                    <TableHead>{t("scStarted")}</TableHead>
                    <TableHead>{t("scScope")}</TableHead>
                    <TableHead>{t("status")}</TableHead>
                    <TableHead>{t("scProgressHead")}</TableHead>
                    <TableHead>{t("scResult")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {counts.map((c) => (
                    <TableRow key={c.id} className="cursor-pointer" onClick={() => open(c.id)}>
                      <TableCell className="font-medium">{c.id}</TableCell>
                      <TableCell className="text-sm">
                        <div>{when(c.created_at)}</div>
                        <div className="text-xs text-muted-foreground">{c.created_by_name}</div>
                      </TableCell>
                      <TableCell className="text-sm">
                        <div><KindLabel count={c} /></div>
                        {c.scope && <div className="text-xs text-muted-foreground">{c.scope}</div>}
                      </TableCell>
                      <TableCell><StatusBadge status={c.status} /></TableCell>
                      <TableCell className="text-sm">{t("scProgress", { done: c.summary.counted, total: c.summary.total })}</TableCell>
                      <TableCell><ResultBadge count={c} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
        </CardContent>
      </Card>
    </>
  );
}

/** A box of checkboxes; nothing ticked = "all". */
function Chips<T>({ items, selected, onChange, keyOf, label, allLabel }: Readonly<{
  items: T[]; selected: (string | number)[]; onChange: (v: (string | number)[]) => void;
  keyOf: (x: T) => string | number; label: (x: T) => string; allLabel: string;
}>) {
  const toggle = (k: string | number) =>
    onChange(selected.includes(k) ? selected.filter((x) => x !== k) : [...selected, k]);
  return (
    <div className="max-h-40 overflow-y-auto rounded-md border p-2 space-y-1">
      <p className="text-xs text-muted-foreground">{selected.length === 0 ? allLabel : `${selected.length} ✓`}</p>
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {items.map((x) => (
          <label key={keyOf(x)} className="flex items-center gap-1.5 text-sm">
            <Checkbox checked={selected.includes(keyOf(x))} onCheckedChange={() => toggle(keyOf(x))} />
            {label(x)}
          </label>
        ))}
      </div>
    </div>
  );
}

const GENERIC = "generic";

function NewCount({ from, onStarted }: Readonly<{ from: StockCount | null; onStarted: (ids: number[], skipped: number) => void }>) {
  const { t, language } = useTranslation();
  const { warehouseId } = useWarehouse();
  const errorText = useErrorText();
  const f: StockCountFilters = from?.filters ?? { rack_ids: [] };
  const [mode, setMode] = useState<StockCountMode>(from?.mode ?? "sample");
  const [share, setShare] = useState(from ? String(Number(from.sample_pct)) : "10");
  const [threshold, setThreshold] = useState(from ? String(Number(from.threshold_pct)) : "2");
  const [split, setSplit] = useState<StockCountSplit>("none");
  const [racks, setRacks] = useState<WarehouseRack[]>([]);
  const [categories, setCategories] = useState<AccessoryCategory[]>([]);
  const [opts, setOpts] = useState<StockCountOptions | null>(null);
  const [rackIds, setRackIds] = useState<(string | number)[]>(f.rack_ids);
  const [categoryIds, setCategoryIds] = useState<(string | number)[]>(f.category_ids ?? []);
  const [clientKeys, setClientKeys] = useState<(string | number)[]>(
    [...(f.client_ids ?? []), ...(f.generic ? [GENERIC] : [])]);
  const [itemIds, setItemIds] = useState<(string | number)[]>(f.item_ids ?? []);
  const [itemSearch, setItemSearch] = useState("");
  const [sizes, setSizes] = useState<(string | number)[]>(f.sizes ?? []);
  const [colors, setColors] = useState<(string | number)[]>(f.colors ?? []);
  const [variables, setVariables] = useState<StockCountVariable[]>(f.variables ?? []);
  const [varTemplate, setVarTemplate] = useState("");
  const [varField, setVarField] = useState("");
  const [varValue, setVarValue] = useState("");
  const [checker, setChecker] = useState(from?.default_checker ?? "");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Message | null>(null);

  useEffect(() => {
    if (!warehouseId) return;
    warehouseRackApi.getAll(warehouseId, 0, 1000)
      .then((r) => setRacks([...r].sort((a, b) => a.rack_code.localeCompare(b.rack_code)))).catch(() => setRacks([]));
    // Returnable tools aren't packs: their categories can't be counted here.
    accessoryCategoryApi.getAll(true).then((c) => setCategories(c.filter((x) => !x.tracked))).catch(() => setCategories([]));
    stockCountApi.options(warehouseId).then(setOpts).catch(() => setOpts(null));
  }, [warehouseId]);

  const byRack = mode === "rack";
  const shareN = byRack ? 100 : Number(share);
  const thresholdN = Number(threshold);
  const ok = !!warehouseId && shareN > 0 && shareN <= 100 && thresholdN >= 0 && thresholdN <= 100
    && (!byRack || rackIds.length > 0) && !busy;

  const items = useMemo(() => {
    const q = itemSearch.trim().toLowerCase();
    const all = opts?.items ?? [];
    const shown = q ? all.filter((i) => i.code.toLowerCase().includes(q) || i.description.toLowerCase().includes(q)) : all;
    // Ticked ones stay visible while searching.
    return [...all.filter((i) => itemIds.includes(i.id) && !shown.includes(i)), ...shown].slice(0, 200);
  }, [opts, itemSearch, itemIds]);

  const template = opts?.templates.find((x) => String(x.id) === varTemplate);
  const field = template?.fields.find((x) => x.key === varField);
  const addVariable = () => {
    if (!template || !field || !varValue) return;
    const v = { template_id: template.id, field_key: field.key, value: varValue };
    if (!variables.some((x) => x.template_id === v.template_id && x.field_key === v.field_key && x.value === v.value)) {
      setVariables([...variables, v]);
    }
    setVarValue("");
  };
  const variableLabel = (v: StockCountVariable) => {
    const tpl = opts?.templates.find((x) => x.id === v.template_id);
    const fld = tpl?.fields.find((x) => x.key === v.field_key);
    const name = fld ? (language === "ar" ? fld.label_ar : fld.label_en) : v.field_key;
    return `${tpl?.code ?? v.template_id} · ${name} = ${v.value}`;
  };

  const start = async () => {
    if (!ok || !warehouseId) return;
    setBusy(true);
    try {
      const filters: StockCountFilters = byRack ? { rack_ids: rackIds.map(Number) } : {
        rack_ids: rackIds.map(Number),
        category_ids: categoryIds.map(Number),
        client_ids: clientKeys.filter((k) => k !== GENERIC).map(Number),
        generic: clientKeys.includes(GENERIC),
        item_ids: itemIds.map(Number),
        sizes: sizes.map(String),
        colors: colors.map(String),
        variables,
      };
      const r = await stockCountApi.start({
        warehouse_id: warehouseId, mode, sample_pct: shareN, threshold_pct: thresholdN, filters,
        split_by: split, default_checker: checker.trim() || null, note: note.trim() || null,
      });
      onStarted(r.counts.map((c) => c.id), r.skipped);
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  const splitChoices: StockCountSplit[] = byRack ? ["none", "rack"] : ["none", "rack", "category", "client"];
  const splitLabel: Record<StockCountSplit, TranslationKey> = {
    none: "scSplitNone", rack: "scSplitRack", category: "scSplitCategory", client: "scSplitClient",
  };

  return (
    <Card>
      <CardHeader className="pb-2"><CardTitle className="text-base">{t("scNew")}</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-1">
          <Label>{t("scMode")}</Label>
          <div className="flex gap-2">
            {(["sample", "rack"] as StockCountMode[]).map((m) => (
              <Button key={m} type="button" size="sm" variant={mode === m ? "default" : "outline"}
                onClick={() => { setMode(m); if (m === "rack" && !["none", "rack"].includes(split)) setSplit("none"); }}>
                {t(m === "rack" ? "scModeRack" : "scModeSample")}
              </Button>
            ))}
          </div>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {!byRack && (
            <div className="space-y-1">
              <Label>{t("scSharePct")}</Label>
              <Input type="number" min="1" max="100" value={share} onChange={(e) => setShare(e.target.value)} />
              <div className="flex gap-2">
                <Button type="button" variant="link" size="sm" className="h-auto p-0" onClick={() => setShare("10")}>{t("scSpot")} 10%</Button>
                <Button type="button" variant="link" size="sm" className="h-auto p-0" onClick={() => setShare("100")}>{t("scFull")}</Button>
              </div>
            </div>
          )}
          <div className="space-y-1">
            <Label>{t("scThresholdPct")}</Label>
            <Input type="number" min="0" max="100" step="0.5" value={threshold} onChange={(e) => setThreshold(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label>{t("scSplit")}</Label>
            <Select value={split} onValueChange={(v) => setSplit(v as StockCountSplit)}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                {splitChoices.map((x) => <SelectItem key={x} value={x}>{t(splitLabel[x])}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1">
            <Label>{t("scDefaultChecker")}</Label>
            <Input value={checker} maxLength={50} className="font-mono" onChange={(e) => setChecker(e.target.value)} />
          </div>
        </div>
        <div className="space-y-1">
          <Label>{t("note")}</Label>
          <Input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
        </div>

        <div className="grid gap-3 md:grid-cols-2">
          <div className="space-y-1">
            <Label>{t("scRacks")}</Label>
            <Chips items={racks} selected={rackIds} onChange={setRackIds} keyOf={(r) => r.id} label={(r) => r.rack_code}
              allLabel={byRack ? t("scErrNoRacks") : t("scAllRacks")} />
          </div>
          {!byRack && (
            <>
              <div className="space-y-1">
                <Label>{t("scCategories")}</Label>
                <Chips items={categories} selected={categoryIds} onChange={setCategoryIds} keyOf={(c) => c.id}
                  label={(c) => `${c.code} · ${language === "ar" ? c.name_ar : c.name_en}`} allLabel={t("scAllCategories")} />
              </div>
              <div className="space-y-1">
                <Label>{t("scClient")}</Label>
                <Chips
                  items={[...(opts?.generic ? [{ key: GENERIC as string | number, text: t("scGeneric") }] : []),
                    ...(opts?.clients ?? []).map((c) => ({ key: c.id as string | number, text: `${c.code} · ${c.name}` }))]}
                  selected={clientKeys} onChange={setClientKeys} keyOf={(x) => x.key} label={(x) => x.text}
                  allLabel={t("scAllClients")} />
              </div>
              <div className="space-y-1">
                <Label>{t("scItems")}</Label>
                <Input value={itemSearch} placeholder={t("scSearchItems")} onChange={(e) => setItemSearch(e.target.value)} />
                <Chips items={items} selected={itemIds} onChange={setItemIds} keyOf={(i) => i.id}
                  label={(i) => `${i.code}${i.template ? ` (${t("scTemplate")})` : ""} · ${i.description}`}
                  allLabel={t("scAllItems")} />
              </div>
              <div className="space-y-1">
                <Label>{t("scSize")}</Label>
                <Chips items={opts?.sizes ?? []} selected={sizes} onChange={setSizes} keyOf={(x) => x} label={(x) => x}
                  allLabel={t("scAny")} />
              </div>
              <div className="space-y-1">
                <Label>{t("scColor")}</Label>
                <Chips items={opts?.colors ?? []} selected={colors} onChange={setColors} keyOf={(x) => x} label={(x) => x}
                  allLabel={t("scAny")} />
              </div>
              {(opts?.templates.length ?? 0) > 0 && (
                <div className="space-y-2 md:col-span-2">
                  <Label>{t("scVariable")}</Label>
                  <div className="grid gap-2 sm:grid-cols-4 items-end">
                    <Select value={varTemplate} onValueChange={(v) => { setVarTemplate(v); setVarField(""); setVarValue(""); }}>
                      <SelectTrigger><SelectValue placeholder={t("scTemplate")} /></SelectTrigger>
                      <SelectContent>
                        {opts?.templates.map((x) => <SelectItem key={x.id} value={String(x.id)}>{x.code} · {x.description}</SelectItem>)}
                      </SelectContent>
                    </Select>
                    <Select value={varField} onValueChange={(v) => { setVarField(v); setVarValue(""); }} disabled={!template}>
                      <SelectTrigger><SelectValue placeholder={t("scField")} /></SelectTrigger>
                      <SelectContent>
                        {template?.fields.map((x) => (
                          <SelectItem key={x.key} value={x.key}>{language === "ar" ? x.label_ar : x.label_en}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <Select value={varValue} onValueChange={setVarValue} disabled={!field}>
                      <SelectTrigger><SelectValue placeholder={t("scValue")} /></SelectTrigger>
                      <SelectContent>
                        {field?.values.map((x) => <SelectItem key={x} value={x}>{x}</SelectItem>)}
                      </SelectContent>
                    </Select>
                    <Button type="button" variant="outline" disabled={!varValue} onClick={addVariable}>
                      <Plus className="h-4 w-4 me-1" />{t("scAddValue")}
                    </Button>
                  </div>
                  {variables.length > 0 && (
                    <div className="flex flex-wrap gap-2">
                      {variables.map((v) => (
                        <Badge key={`${v.template_id}|${v.field_key}|${v.value}`} variant="secondary" className="gap-1">
                          {variableLabel(v)}
                          <button type="button" onClick={() => setVariables(variables.filter((x) => x !== v))}>
                            <X className="h-3 w-3" />
                          </button>
                        </Badge>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </div>
        <div className="flex items-center gap-3">
          <Button onClick={start} disabled={!ok}>
            {busy ? <Loader2 className="h-4 w-4 me-2 animate-spin" /> : <ClipboardCheck className="h-4 w-4 me-2" />}
            {t("scStart")}
          </Button>
          <div className="flex-1"><MessageLine message={message} /></div>
        </div>
      </CardContent>
    </Card>
  );
}

// ── One count ──────────────────────────────────────────────────────────────

function CountView({ id }: Readonly<{ id: number }>) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const { can } = useCurrentUser();
  const { warehouseId } = useWarehouse();
  const errorText = useErrorText();
  const [count, setCount] = useState<StockCountDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selected, setSelected] = useState<StockCountLine | null>(null);
  const [rack, setRack] = useState<{ id: number; rack_code: string } | null>(null);
  const [rackScan, setRackScan] = useState("");
  const [scan, setScan] = useState("");
  const [qty, setQty] = useState("");
  const [weight, setWeight] = useState<number | null>(null);
  const [checker, setChecker] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const skipped = (location.state as { skipped?: number } | null)?.skipped ?? 0;
  const [message, setMessage] = useState<Message | null>(skipped ? { ok: true, text: "" } : null);
  const [confirmClose, setConfirmClose] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [editChecker, setEditChecker] = useState<string | null>(null);
  const [autoMove, setAutoMove] = useState(true);
  const [putRack, setPutRack] = useState("");
  const [allRacks, setAllRacks] = useState<WarehouseRack[]>([]);
  const scanRef = useRef<HTMLInputElement>(null);
  const rackRef = useRef<HTMLInputElement>(null);
  const qtyRef = useRef<HTMLInputElement>(null);

  const reload = useCallback(() => {
    stockCountApi.get(id).then((c) => { setCount(c); setLoadError(null); })
      .catch((e) => setLoadError(e instanceof Error ? e.message : String(e)));
  }, [id]);
  useEffect(() => { reload(); }, [reload]);

  // The checker box starts with the count's default (else this browser's last one).
  const defaultChecker = count?.default_checker ?? null;
  const loaded = count !== null;
  useEffect(() => {
    if (!loaded) return;
    setChecker((cur) => cur ?? (defaultChecker || localStorage.getItem(LAST_CHECKER) || ""));
  }, [loaded, defaultChecker]);

  const isOpen = count?.status === "open";
  const byRack = count?.mode === "rack";
  const canMove = can("assign_racks");
  const countWarehouse = count?.warehouse_id ?? null;
  // Sample counts: the racks a pack can be put on (typed or scanned code, or `<id>*R`).
  useEffect(() => {
    if (!countWarehouse || byRack || !canMove) return;
    warehouseRackApi.getAll(countWarehouse, 0, 1000).then(setAllRacks).catch(() => setAllRacks([]));
  }, [countWarehouse, byRack, canMove]);
  const putRackText = putRack.trim().toUpperCase();
  const putRackMatch = putRackText === "" ? null : allRacks.find((r) =>
    r.rack_code.toUpperCase() === putRackText || `${r.id}*R` === putRackText) ?? null;
  const canCount = isOpen && can("count_stock");
  const canManage = can("manage_stock_counts");
  const results = count?.can_see_results ?? false;
  const canFix = count?.status === "closed" && can("adjust_accessories");
  const checkerText = checker ?? "";

  // Grouped by rack so counters walk the racks in order; no rack last.
  const lines = useMemo(() => [...(count?.lines ?? [])].sort((a, b) =>
    ((a.found_rack_code ?? a.rack_code) ?? "￿").localeCompare((b.found_rack_code ?? b.rack_code) ?? "￿")
    || (a.pack_id ?? 0) - (b.pack_id ?? 0)), [count]);

  const pick = (line: StockCountLine) => {
    if (byRack && !rack) {
      setMessage({ ok: false, text: t("scErrScanRack") });
      return;
    }
    setSelected(line);
    setPutRack("");
    setQty(line.counted_qty != null ? String(Number(line.counted_qty)) : "");
    setWeight(null);
    setMessage(null);
    setTimeout(() => qtyRef.current?.focus(), 0);
  };

  const scanRackLabel = async (raw: string) => {
    const value = raw.trim();
    setRackScan("");
    if (!value) return;
    try {
      setRack(await stockCountApi.scanRack(id, value));
      setSelected(null);
      setMessage(null);
      setTimeout(() => scanRef.current?.focus(), 0);
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    }
  };

  const scanPack = async (raw: string) => {
    const value = raw.trim();
    setScan("");
    if (!value) return;
    try {
      pick(await stockCountApi.scan(id, value));
    } catch (e) {
      setSelected(null);
      setMessage({ ok: false, text: errorText(e) });
    }
  };

  const qtyN = qty.trim() === "" ? Number.NaN : Number(qty);
  const qtyOk = Number.isFinite(qtyN) && qtyN >= 0 && (!selected?.whole_units || Number.isInteger(qtyN));
  const canSave = !!selected && qtyOk && checkerText.trim() !== "" && (!byRack || !!rack)
    && (putRackText === "" || !!putRackMatch) && !busy;

  const save = async () => {
    if (!canSave || !selected) return;
    setBusy(true);
    try {
      const body = {
        counted_qty: qtyN, checker: checkerText.trim(), counted_weight_kg: selected.weighs ? weight : null,
        found_rack_id: byRack ? rack?.id ?? null : null,
        move_to_rack_id: !canMove ? null : byRack ? (autoMove ? rack?.id ?? null : null) : putRackMatch?.id ?? null,
      };
      const saved = selected.id === null
        ? await stockCountApi.addFound(id, { ...body, pack_id: selected.pack_id as number })
        : await stockCountApi.record(selected.id, body);
      localStorage.setItem(LAST_CHECKER, checkerText.trim());
      const moved = saved.moved_now
        ? ` · ${saved.moved_from_none ? t("scMovedHereNone") : t("scMovedHere", { rack: saved.moved_from_rack_code ?? "" })}`
        : "";
      setMessage({ ok: true, text: `${t("scSaved")}: ${saved.pack_id}*ACC = ${fmtQty(saved.counted_qty)} ${saved.uom_code ?? ""}${moved}` });
      setPutRack("");
      // Keep the checker and rack (the same pair counts a whole rack); clear the rest.
      setSelected(null);
      setQty("");
      setWeight(null);
      reload();
      setTimeout(() => scanRef.current?.focus(), 0);
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
      setMessage(null);
      reload();
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  if (loadError) return <p className="text-sm text-destructive">{loadError}</p>;
  if (!count) return <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />;
  const s = count.summary;
  const allCounted = s.counted === s.total;
  const shownMessage = message && message.text === "" ? { ok: true, text: t("scSkipped", { n: skipped }) } : message;

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="ghost" size="sm" onClick={() => navigate(`/stock-count?warehouse=${warehouseId}`)}>
          <ArrowLeft className="h-4 w-4 me-1 rtl:rotate-180" />{t("scBack")}
        </Button>
        <h1 className="text-3xl font-bold tracking-tight">{t("scCountNo", { id: count.id })}</h1>
        <StatusBadge status={count.status} />
        {canManage && (
          <Button variant="outline" size="sm" className="ms-auto"
            onClick={() => navigate(`/stock-count?warehouse=${warehouseId}&repeat=${count.id}`)}>
            <Repeat className="h-4 w-4 me-1" />{t("scRepeat")}
          </Button>
        )}
      </div>
      <div className="text-sm text-muted-foreground space-y-0.5">
        <div>
          <KindLabel count={count} />
          {count.scope ? ` · ${count.scope}` : ""} · {when(count.created_at)} · {count.created_by_name}
        </div>
        {count.note && <div>{count.note}</div>}
        {count.status === "closed" && <div>{t("scClosed")}: {when(count.closed_at)} · {count.closed_by_name}</div>}
        {count.status === "cancelled" && (
          <div className="text-foreground">
            {t("scCancelled")}: {when(count.closed_at)} · {count.closed_by_name} · {t("scCancelReason")}: {count.cancel_reason}
          </div>
        )}
        <div className="flex items-center gap-2">
          {t("scDefaultChecker")}: <span className="font-mono">{count.default_checker ?? "-"}</span>
          {isOpen && canManage && editChecker === null && (
            <Button variant="ghost" size="sm" className="h-6 px-1" title={t("scChangeChecker")}
              onClick={() => setEditChecker(count.default_checker ?? "")}>
              <Pencil className="h-3 w-3" />
            </Button>
          )}
          {editChecker !== null && (
            <>
              <Input value={editChecker} maxLength={50} className="h-7 w-40 font-mono" autoFocus
                onChange={(e) => setEditChecker(e.target.value)} />
              <Button size="sm" className="h-7" disabled={busy} onClick={() => act(async () => {
                const c = await stockCountApi.setChecker(count.id, editChecker.trim() || null);
                setEditChecker(null);
                if (c.default_checker) setChecker(c.default_checker);
              })}>{t("saveChanges")}</Button>
              <Button size="sm" variant="ghost" className="h-7" onClick={() => setEditChecker(null)}>{t("cancel")}</Button>
            </>
          )}
        </div>
      </div>

      <Card>
        <CardContent className="pt-6 space-y-2">
          <div className="text-sm">{t("scProgress", { done: s.counted, total: s.total })}</div>
          <Progress value={s.total ? (s.counted * 100) / s.total : 0} />
          {results && s.counted > 0 && (
            <div className="flex flex-wrap items-center gap-4 pt-2">
              <div className="text-sm">{t("scOff")}: <span className="font-semibold">{s.off}</span></div>
              {byRack && <div className="text-sm">{t("scWrongRack")}: <span className="font-semibold">{s.wrong_rack ?? 0}</span></div>}
              {byRack && <div className="text-sm">{t("scUnplanned")}: <span className="font-semibold">{s.unplanned ?? 0}</span></div>}
              <ResultBadge count={count} />
              <span className="text-xs text-muted-foreground">{t("scThresholdPct")}: {Number(count.threshold_pct)}%</span>
            </div>
          )}
          <div className="flex flex-wrap gap-2 pt-2">
            {isOpen && canManage && (
              <Button variant="outline" disabled={!allCounted || busy} onClick={() => setConfirmClose(true)}>{t("scClose")}</Button>
            )}
            {isOpen && canManage && (
              <Button variant="outline" className="text-destructive" disabled={busy}
                onClick={() => { setReason(""); setCancelOpen(true); }}>{t("scCancel")}</Button>
            )}
            {canFix && (s.to_fix ?? 0) > 0 && (
              <Button disabled={busy} onClick={() => act(() => stockCountApi.fixAll(count.id))}>{t("scFixAll")} ({s.to_fix})</Button>
            )}
          </div>
          {isOpen && canManage && !allCounted && <p className="text-xs text-muted-foreground">{t("scErrNotAll")}</p>}
        </CardContent>
      </Card>

      {canCount && (
        <Card>
          <CardContent className="pt-6 space-y-4">
            {byRack && (
              <div className="space-y-1">
                <Label>{t("scScanRack")}</Label>
                {rack ? (
                  <div className="flex items-center gap-3">
                    <Badge className="text-sm">{t("scCountingRack", { rack: rack.rack_code })}</Badge>
                    <Button variant="link" size="sm" className="h-auto p-0"
                      onClick={() => { setRack(null); setSelected(null); setTimeout(() => rackRef.current?.focus(), 0); }}>
                      {t("scChangeRack")}
                    </Button>
                    {canMove && (
                      <label className="flex items-center gap-2 text-sm ms-auto">
                        <Switch checked={autoMove} onCheckedChange={setAutoMove} />{t("scAutoMove")}
                      </label>
                    )}
                  </div>
                ) : (
                  <div className="relative md:w-1/2">
                    <ScanLine className="absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                    <Input ref={rackRef} autoFocus value={rackScan} className="ps-9 font-mono"
                      onChange={(e) => setRackScan(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); scanRackLabel(rackScan); } }} />
                  </div>
                )}
              </div>
            )}
            <div className="grid gap-3 md:grid-cols-2">
              <div className="space-y-1">
                <Label>{t("scScan")}</Label>
                <div className="relative">
                  <ScanLine className="absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                  <Input ref={scanRef} autoFocus={!byRack} value={scan} className="ps-9 font-mono" placeholder="1042*ACC"
                    disabled={byRack && !rack}
                    onChange={(e) => setScan(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); scanPack(scan); } }} />
                </div>
              </div>
              <div className="space-y-1">
                <Label>{t("scChecker")}</Label>
                <Input value={checkerText} maxLength={50} className="font-mono" onChange={(e) => setChecker(e.target.value)} />
              </div>
            </div>
            {selected && (
              <div className="rounded-md border p-3 space-y-3">
                <div>
                  <div className="font-medium flex items-center gap-2">
                    {selected.pack_id}*ACC · {selected.item_code}
                    {selected.unplanned && <Badge variant="outline">{t("scUnplanned")}</Badge>}
                  </div>
                  <div className="text-sm text-muted-foreground">
                    {selected.item_description}{selected.rack_code ? ` · ${selected.rack_code}` : ""}
                  </div>
                </div>
                <div className="grid gap-3 md:grid-cols-2 items-start">
                  <div className="space-y-1">
                    <Label>{t("scCounted")} ({selected.uom_code})</Label>
                    <Input ref={qtyRef} inputMode="decimal" value={qty}
                      onChange={(e) => { setQty(e.target.value); setWeight(null); }}
                      onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); save(); } }} />
                    <p className="text-xs text-muted-foreground">{t("scMissingIsZero")}</p>
                    {weight !== null && <p className="text-xs">{t("scCountedWeight")}: {fmtQty(weight)}</p>}
                  </div>
                  {!byRack && canMove && (
                    <div className="space-y-1">
                      <Label>{t("scPutOnRack")}</Label>
                      <Input value={putRack} maxLength={50} className="font-mono" placeholder={t("atrPlaceholder")}
                        onChange={(e) => setPutRack(e.target.value)}
                        onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (putRackMatch) qtyRef.current?.focus(); } }} />
                      {putRackText !== "" && (putRackMatch
                        ? <p className="text-xs text-muted-foreground">{putRackMatch.rack_code}</p>
                        : <p className="text-xs text-destructive">{t("scErrRackNotFound")}</p>)}
                    </div>
                  )}
                  {selected.weighs && selected.accessory_item_id && (
                    <WeighCalculator itemId={selected.accessory_item_id} unit={selected.uom_code ?? ""}
                      allowsDecimals={!selected.whole_units}
                      onUse={(q, kg) => { setQty(String(q)); setWeight(kg); }} />
                  )}
                </div>
                <div className="flex gap-2">
                  <Button onClick={save} disabled={!canSave}>
                    {busy && <Loader2 className="h-4 w-4 me-2 animate-spin" />}{t("scSave")}
                  </Button>
                  <Button variant="ghost" onClick={() => setSelected(null)}>{t("cancel")}</Button>
                </div>
              </div>
            )}
            <MessageLine message={shownMessage} />
          </CardContent>
        </Card>
      )}
      {!canCount && <MessageLine message={shownMessage} />}

      <Card>
        <CardContent className="pt-6">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{results || !byRack ? (byRack ? t("scSystemRack") : t("scRacks")) : t("scFoundOn")}</TableHead>
                {byRack && results && <TableHead>{t("scFoundOn")}</TableHead>}
                <TableHead>{t("scPack")}</TableHead>
                <TableHead className="text-end">{t("scCounted")}</TableHead>
                {results && <TableHead className="text-end">{t("scSystem")}</TableHead>}
                {results && <TableHead className="text-end">{t("scDiff")}</TableHead>}
                <TableHead>{t("scCountedBy")}</TableHead>
                {results && count.status === "closed" && <TableHead />}
              </TableRow>
            </TableHeader>
            <TableBody>
              {lines.map((ln) => {
                const diff = ln.difference != null ? Number(ln.difference) : null;
                const fixedSomething = !!ln.adjustment_posting_id || !!ln.pack_move_id;
                return (
                  <TableRow key={ln.id}
                    className={`${ln.off ? "bg-red-50 dark:bg-red-950/60" : ln.wrong_rack ? "bg-amber-50 dark:bg-amber-950/60" : ""} ${canCount ? "cursor-pointer" : ""} ${selected?.id === ln.id ? "ring-2 ring-inset ring-primary" : ""}`}
                    onClick={() => canCount && pick(ln)}>
                    <TableCell className="font-mono text-sm">
                      {results || !byRack ? (ln.rack_code ?? "-") : (ln.found_rack_code ?? "-")}
                    </TableCell>
                    {byRack && results && (
                      <TableCell className={`font-mono text-sm ${ln.wrong_rack ? "font-semibold text-amber-700 dark:text-amber-300" : ""}`}>
                        {ln.found_rack_code ?? "-"}
                        {ln.wrong_rack && <div className="font-sans text-xs">{t("scWrongRack")}</div>}
                      </TableCell>
                    )}
                    <TableCell>
                      <div className="font-medium">{ln.pack_id}*ACC · {ln.item_code}</div>
                      <div className="text-xs text-muted-foreground">{ln.item_description}</div>
                      {ln.unplanned && <Badge variant="outline" className="mt-1">{t("scUnplanned")}</Badge>}
                      {ln.moved_during_count && (
                        <Badge variant="outline" className="mt-1 ms-1">
                          {t("scMovedDuring")}{ln.moved_from_rack_code ? ` (${ln.moved_from_rack_code} → ${ln.found_rack_code ?? ""})` : ""}
                        </Badge>
                      )}
                    </TableCell>
                    <TableCell className="text-end">
                      {ln.counted_qty == null ? <span className="text-sm text-muted-foreground">{t("scNotCounted")}</span> : (
                        <>
                          <div>{fmtQty(ln.counted_qty)} {ln.uom_code}</div>
                          {ln.counted_weight_kg && <div className="text-xs text-muted-foreground">{fmtQty(ln.counted_weight_kg)} kg</div>}
                        </>
                      )}
                    </TableCell>
                    {results && <TableCell className="text-end">{ln.system_qty != null ? fmtQty(ln.system_qty) : ""}</TableCell>}
                    {results && (
                      <TableCell className={`text-end ${ln.off && diff ? "font-semibold text-red-700 dark:text-red-300" : ""}`}>
                        {diff === null ? "" : `${diff > 0 ? "+" : ""}${fmtQty(diff)}`}
                      </TableCell>
                    )}
                    <TableCell className="text-sm">
                      {ln.counted_by_name && <div>{ln.counted_by_name}</div>}
                      {ln.checker && <div className="text-xs text-muted-foreground font-mono">{t("scCheckerShort")}: {ln.checker}</div>}
                      {ln.counted_at && <div className="text-xs text-muted-foreground">{when(ln.counted_at)}</div>}
                    </TableCell>
                    {results && count.status === "closed" && (
                      <TableCell className="text-end space-y-1">
                        {fixedSomething && !ln.needs_fix && (
                          <Badge variant={ln.fix_reversed ? "secondary" : "outline"}>{t(ln.fix_reversed ? "scFixReversed" : "scFixed")}</Badge>
                        )}
                        {ln.needs_fix && canFix && ln.id !== null && (
                          <Button size="sm" variant="outline" disabled={busy}
                            onClick={(e) => { e.stopPropagation(); act(() => stockCountApi.fix(ln.id as number)); }}>
                            {ln.wrong_rack && !diff ? t("scMoveToFound") : t("scFix")}
                          </Button>
                        )}
                      </TableCell>
                    )}
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <AlertDialog open={confirmClose} onOpenChange={setConfirmClose}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("scClose")}</AlertDialogTitle>
            <AlertDialogDescription>{t("scCloseConfirm")}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("cancel")}</AlertDialogCancel>
            <AlertDialogAction onClick={() => act(() => stockCountApi.close(count.id))}>{t("scClose")}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AlertDialog open={cancelOpen} onOpenChange={setCancelOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("scCancel")}</AlertDialogTitle>
            <AlertDialogDescription>{t("scCancelConfirm")}</AlertDialogDescription>
          </AlertDialogHeader>
          <div className="space-y-1">
            <Label>{t("scCancelReason")}</Label>
            <Input value={reason} maxLength={300} autoFocus onChange={(e) => setReason(e.target.value)} />
          </div>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("cancel")}</AlertDialogCancel>
            <AlertDialogAction disabled={!reason.trim()}
              onClick={() => act(() => stockCountApi.cancel(count.id, reason.trim()))}>{t("scCancel")}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
