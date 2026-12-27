/**
 * Stock Count (item 36): spot checks and full cycle counts.
 *
 * /stock-count            the counts here, newest first; a manager starts a
 *                         new one (share of packs, racks, categories, threshold)
 * /stock-count/:countId   one count:
 *   - counters scan a pack label (or tap a row), enter what they counted (a
 *     missing pack = 0) and the checker's employee ID; count-by-weight items
 *     get the weigh calculator. Blind: counters never see the system quantity.
 *   - managers see the results (system, difference, off %, "full recount
 *     needed" above the threshold) and close the count once every pack is counted.
 *   - admins fix differences after closing (one adjustment per pack, or Fix all).
 * Rules: backend/domains/stock_counts.py. Counting needs `count_stock`,
 * starting / closing / results `manage_stock_counts`, fixing `adjust_accessories`.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { AlertTriangle, ArrowLeft, CheckCircle2, ClipboardCheck, Loader2, ScanLine, XCircle } from "lucide-react";
import PageTransition from "@/components/PageTransition";
import Sidebar from "@/components/Sidebar";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Progress } from "@/components/ui/progress";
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
  stockCountApi, type StockCount, type StockCountDetail, type StockCountLine,
} from "@/lib/api/stock-counts";

/** Server refusal code → translation key. Other messages are shown as sent. */
const STOCK_COUNT_ERRORS: Record<string, TranslationKey> = {
  count_open: "scErrOpen",
  no_packs: "scNone",
  closed: "scErrClosed",
  not_open: "scErrClosed",
  not_label: "scErrNotLabel",
  not_in_count: "scNotInCount",
  whole_qty: "scErrWhole",
  no_checker: "scChecker",
  not_all_counted: "scErrNotAll",
  not_closed: "scErrNotClosed",
  no_difference: "scErrNoDiff",
  already_fixed: "scFixed",
  held: "scErrHeld",
};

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
  return status === "open"
    ? <Badge className="bg-blue-600 hover:bg-blue-600">{t("scOpen")}</Badge>
    : <Badge variant="secondary">{t("scClosed")}</Badge>;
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

// ── The list + starting a count ────────────────────────────────────────────

function CountList() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { can } = useCurrentUser();
  const { warehouseId } = useWarehouse();
  const [counts, setCounts] = useState<StockCount[] | null>(null);

  useEffect(() => {
    if (!warehouseId) return;
    stockCountApi.list(warehouseId).then(setCounts).catch(() => setCounts([]));
  }, [warehouseId]);

  const open = (id: number) => navigate(`/stock-count/${id}?warehouse=${warehouseId}`);
  const hasOpen = counts?.some((c) => c.status === "open") ?? false;

  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight">{t("stockCount")}</h1>
      {can("manage_stock_counts") && !hasOpen && counts !== null && <NewCount onStarted={open} />}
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
                        <div>{Number(c.sample_pct) >= 100 ? t("scFull") : `${t("scSpot")} · ${Number(c.sample_pct)}%`}</div>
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

function NewCount({ onStarted }: Readonly<{ onStarted: (id: number) => void }>) {
  const { t, language } = useTranslation();
  const { warehouseId } = useWarehouse();
  const errorText = useErrorText();
  const [share, setShare] = useState("10");
  const [threshold, setThreshold] = useState("2");
  const [racks, setRacks] = useState<WarehouseRack[]>([]);
  const [categories, setCategories] = useState<AccessoryCategory[]>([]);
  const [rackIds, setRackIds] = useState<number[]>([]);
  const [categoryIds, setCategoryIds] = useState<number[]>([]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Message | null>(null);

  useEffect(() => {
    if (!warehouseId) return;
    warehouseRackApi.getAll(warehouseId, 0, 1000)
      .then((r) => setRacks([...r].sort((a, b) => a.rack_code.localeCompare(b.rack_code)))).catch(() => setRacks([]));
    // Returnable tools aren't packs: their categories can't be counted here.
    accessoryCategoryApi.getAll(true).then((c) => setCategories(c.filter((x) => !x.tracked))).catch(() => setCategories([]));
  }, [warehouseId]);

  const shareN = Number(share);
  const thresholdN = Number(threshold);
  const ok = !!warehouseId && shareN > 0 && shareN <= 100 && thresholdN >= 0 && thresholdN <= 100 && !busy;
  const toggle = (list: number[], set: (v: number[]) => void, id: number) =>
    set(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

  const start = async () => {
    if (!ok || !warehouseId) return;
    setBusy(true);
    try {
      const c = await stockCountApi.start({
        warehouse_id: warehouseId, sample_pct: shareN, threshold_pct: thresholdN,
        rack_ids: rackIds, category_ids: categoryIds, note: note.trim() || null,
      });
      onStarted(c.id);
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  const chips = <T extends { id: number }>(items: T[], selected: number[], set: (v: number[]) => void,
    label: (x: T) => string, allLabel: TranslationKey) => (
    <div className="max-h-40 overflow-y-auto rounded-md border p-2 space-y-1">
      <p className="text-xs text-muted-foreground">{selected.length === 0 ? t(allLabel) : `${selected.length} ✓`}</p>
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {items.map((x) => (
          <label key={x.id} className="flex items-center gap-1.5 text-sm">
            <Checkbox checked={selected.includes(x.id)} onCheckedChange={() => toggle(selected, set, x.id)} />
            {label(x)}
          </label>
        ))}
      </div>
    </div>
  );

  return (
    <Card>
      <CardHeader className="pb-2"><CardTitle className="text-base">{t("scNew")}</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-1">
            <Label>{t("scSharePct")}</Label>
            <Input type="number" min="1" max="100" value={share} onChange={(e) => setShare(e.target.value)} />
            <div className="flex gap-2">
              <Button type="button" variant="link" size="sm" className="h-auto p-0" onClick={() => setShare("10")}>{t("scSpot")} 10%</Button>
              <Button type="button" variant="link" size="sm" className="h-auto p-0" onClick={() => setShare("100")}>{t("scFull")}</Button>
            </div>
          </div>
          <div className="space-y-1">
            <Label>{t("scThresholdPct")}</Label>
            <Input type="number" min="0" max="100" step="0.5" value={threshold} onChange={(e) => setThreshold(e.target.value)} />
          </div>
          <div className="space-y-1 lg:col-span-2">
            <Label>{t("note")}</Label>
            <Input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
          </div>
        </div>
        <div className="grid gap-3 md:grid-cols-2">
          <div className="space-y-1">
            <Label>{t("scRacks")}</Label>
            {chips(racks, rackIds, setRackIds, (r) => r.rack_code, "scAllRacks")}
          </div>
          <div className="space-y-1">
            <Label>{t("scCategories")}</Label>
            {chips(categories, categoryIds, setCategoryIds,
              (c) => `${c.code} · ${language === "ar" ? c.name_ar : c.name_en}`, "scAllCategories")}
          </div>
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
  const { can } = useCurrentUser();
  const { warehouseId } = useWarehouse();
  const errorText = useErrorText();
  const [count, setCount] = useState<StockCountDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selected, setSelected] = useState<StockCountLine | null>(null);
  const [scan, setScan] = useState("");
  const [qty, setQty] = useState("");
  const [weight, setWeight] = useState<number | null>(null);
  const [checker, setChecker] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Message | null>(null);
  const [confirmClose, setConfirmClose] = useState(false);
  const scanRef = useRef<HTMLInputElement>(null);
  const qtyRef = useRef<HTMLInputElement>(null);

  const reload = useCallback(() => {
    stockCountApi.get(id).then((c) => { setCount(c); setLoadError(null); })
      .catch((e) => setLoadError(e instanceof Error ? e.message : String(e)));
  }, [id]);
  useEffect(() => { reload(); }, [reload]);

  const isOpen = count?.status === "open";
  const canCount = isOpen && can("count_stock");
  const results = count?.can_see_results ?? false;
  const canFix = !isOpen && can("adjust_accessories");

  // Grouped by rack so counters walk the racks in order; no rack last.
  const lines = useMemo(() => [...(count?.lines ?? [])].sort((a, b) =>
    (a.rack_code ?? "￿").localeCompare(b.rack_code ?? "￿") || (a.pack_id ?? 0) - (b.pack_id ?? 0)), [count]);

  const pick = (line: StockCountLine) => {
    setSelected(line);
    setQty(line.counted_qty != null ? String(Number(line.counted_qty)) : "");
    setWeight(null);
    setMessage(null);
    setTimeout(() => qtyRef.current?.focus(), 0);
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
  const canSave = !!selected && qtyOk && checker.trim() !== "" && !busy;

  const save = async () => {
    if (!canSave || !selected) return;
    setBusy(true);
    try {
      const saved = await stockCountApi.record(selected.id, {
        counted_qty: qtyN, checker: checker.trim(), counted_weight_kg: selected.weighs ? weight : null,
      });
      setMessage({ ok: true, text: `${t("scSaved")}: ${saved.pack_id}*ACC = ${fmtQty(saved.counted_qty)} ${saved.uom_code ?? ""}` });
      // Keep the checker (the same pair counts a whole rack); clear the rest.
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

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="ghost" size="sm" onClick={() => navigate(`/stock-count?warehouse=${warehouseId}`)}>
          <ArrowLeft className="h-4 w-4 me-1 rtl:rotate-180" />{t("scBack")}
        </Button>
        <h1 className="text-3xl font-bold tracking-tight">{t("scCountNo", { id: count.id })}</h1>
        <StatusBadge status={count.status} />
      </div>
      <div className="text-sm text-muted-foreground space-y-0.5">
        <div>
          {Number(count.sample_pct) >= 100 ? t("scFull") : `${t("scSpot")} · ${Number(count.sample_pct)}%`}
          {count.scope ? ` · ${count.scope}` : ""} · {when(count.created_at)} · {count.created_by_name}
        </div>
        {count.note && <div>{count.note}</div>}
        {count.closed_at && <div>{t("scClosed")}: {when(count.closed_at)} · {count.closed_by_name}</div>}
      </div>

      <Card>
        <CardContent className="pt-6 space-y-2">
          <div className="text-sm">{t("scProgress", { done: s.counted, total: s.total })}</div>
          <Progress value={s.total ? (s.counted * 100) / s.total : 0} />
          {results && s.counted > 0 && (
            <div className="flex flex-wrap items-center gap-4 pt-2">
              <div className="text-sm">{t("scOff")}: <span className="font-semibold">{s.off}</span></div>
              <ResultBadge count={count} />
              <span className="text-xs text-muted-foreground">{t("scThresholdPct")}: {Number(count.threshold_pct)}%</span>
            </div>
          )}
          <div className="flex flex-wrap gap-2 pt-2">
            {isOpen && can("manage_stock_counts") && (
              <Button variant="outline" disabled={!allCounted || busy} onClick={() => setConfirmClose(true)}>{t("scClose")}</Button>
            )}
            {canFix && (s.to_fix ?? 0) > 0 && (
              <Button disabled={busy} onClick={() => act(() => stockCountApi.fixAll(count.id))}>{t("scFixAll")} ({s.to_fix})</Button>
            )}
          </div>
          {isOpen && can("manage_stock_counts") && !allCounted && <p className="text-xs text-muted-foreground">{t("scErrNotAll")}</p>}
        </CardContent>
      </Card>

      {canCount && (
        <Card>
          <CardContent className="pt-6 space-y-4">
            <div className="grid gap-3 md:grid-cols-2">
              <div className="space-y-1">
                <Label>{t("scScan")}</Label>
                <div className="relative">
                  <ScanLine className="absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                  <Input ref={scanRef} autoFocus value={scan} className="ps-9 font-mono" placeholder="1042*ACC"
                    onChange={(e) => setScan(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); scanPack(scan); } }} />
                </div>
              </div>
              <div className="space-y-1">
                <Label>{t("scChecker")}</Label>
                <Input value={checker} maxLength={50} className="font-mono" onChange={(e) => setChecker(e.target.value)} />
              </div>
            </div>
            {selected && (
              <div className="rounded-md border p-3 space-y-3">
                <div>
                  <div className="font-medium">{selected.pack_id}*ACC · {selected.item_code}</div>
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
            <MessageLine message={message} />
          </CardContent>
        </Card>
      )}
      {!canCount && <MessageLine message={message} />}

      <Card>
        <CardContent className="pt-6">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("scRacks")}</TableHead>
                <TableHead>{t("scPack")}</TableHead>
                <TableHead className="text-end">{t("scCounted")}</TableHead>
                {results && <TableHead className="text-end">{t("scSystem")}</TableHead>}
                {results && <TableHead className="text-end">{t("scDiff")}</TableHead>}
                <TableHead>{t("scCountedBy")}</TableHead>
                {results && !isOpen && <TableHead />}
              </TableRow>
            </TableHeader>
            <TableBody>
              {lines.map((ln) => {
                const diff = ln.difference != null ? Number(ln.difference) : null;
                return (
                  <TableRow key={ln.id}
                    className={`${ln.off ? "bg-red-50 dark:bg-red-950/60" : ""} ${canCount ? "cursor-pointer" : ""} ${selected?.id === ln.id ? "ring-2 ring-inset ring-primary" : ""}`}
                    onClick={() => canCount && pick(ln)}>
                    <TableCell className="font-mono text-sm">{ln.rack_code ?? "-"}</TableCell>
                    <TableCell>
                      <div className="font-medium">{ln.pack_id}*ACC · {ln.item_code}</div>
                      <div className="text-xs text-muted-foreground">{ln.item_description}</div>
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
                      <TableCell className={`text-end ${ln.off ? "font-semibold text-red-700 dark:text-red-300" : ""}`}>
                        {diff === null ? "" : `${diff > 0 ? "+" : ""}${fmtQty(diff)}`}
                      </TableCell>
                    )}
                    <TableCell className="text-sm">
                      {ln.counted_by_name && <div>{ln.counted_by_name}</div>}
                      {ln.checker && <div className="text-xs text-muted-foreground font-mono">{t("scCheckerShort")}: {ln.checker}</div>}
                      {ln.counted_at && <div className="text-xs text-muted-foreground">{when(ln.counted_at)}</div>}
                    </TableCell>
                    {results && !isOpen && (
                      <TableCell className="text-end">
                        {ln.adjustment_posting_id
                          ? <Badge variant={ln.fix_reversed ? "secondary" : "outline"}>{t(ln.fix_reversed ? "scFixReversed" : "scFixed")}</Badge>
                          : diff ? (canFix && (
                            <Button size="sm" variant="outline" disabled={busy}
                              onClick={(e) => { e.stopPropagation(); act(() => stockCountApi.fix(ln.id)); }}>{t("scFix")}</Button>
                          )) : null}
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
    </>
  );
}
