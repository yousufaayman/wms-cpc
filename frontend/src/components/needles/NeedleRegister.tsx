/**
 * The needle register (item 30): every needle exchange in a date range, for
 * supervisors and buyer audits (metal-contamination control).
 *
 * - Filters: from / to (Cairo days, at most 93), line, exchange type,
 *   returned condition, employee ID, hide reversed. Any WMS role can read it.
 * - Totals for what the filters show (reversed exchanges left out), and a
 *   "by needle" table: needles issued in the range + what's in stock now.
 * - Print: the browser's print (A4 landscape) of exactly what is shown,
 *   grouped by day, then line, with a total per line, optionally one page per
 *   line, and signature lines at the bottom. Printed in the current language.
 *
 * `NeedleExchangeTable` is the list itself, also used for today's exchanges
 * on the Exchange tab. Backend: GET /needle-exchanges/ and /needle-exchanges/stock.
 */
import { Fragment, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, Loader2, Printer } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { fmtQty } from "@/components/accessory-items/AccessoryItemPicker";
import { useTranslation } from "@/hooks/useTranslation";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useWarehouse } from "@/hooks/useWarehouse";
import type { TranslationKey } from "@/lib/translations";
import type { ProductionLine } from "@/lib/api/returnable-tools";
import {
  needleExchangeApi,
  type NeedleCondition,
  type NeedleExchange as Exchange,
  type NeedleExchangeType,
  type NeedleStock,
} from "@/lib/api/needle-exchanges";

const TZ = "Africa/Cairo";
const MAX_DAYS = 93;
const ALL = "all";

/** YYYY-MM-DD of an instant in Cairo. */
const cairoDay = (d: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(d);
const cairoTime = (d: Date) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit" }).format(d);
const daysBetween = (from: string, to: string) =>
  Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000) + 1;

const REGISTER_ERRORS: Record<string, TranslationKey> = {
  bad_range: "nxRangeTooLong",
  range_too_long: "nxRangeTooLong",
};

const CONDITIONS: { value: NeedleCondition; label: TranslationKey }[] = [
  { value: "missing", label: "nxCondMissing" },
  { value: "broken", label: "nxCondBroken" },
  { value: "whole", label: "nxCondWhole" },
];

interface Totals {
  exchanges: number;
  issued: number;
  whole: number;
  complete: number;
  missing: number;
  setups: number;
}

function totalsOf(rows: Exchange[]): Totals {
  const t: Totals = { exchanges: 0, issued: 0, whole: 0, complete: 0, missing: 0, setups: 0 };
  for (const r of rows) {
    if (r.is_reversed) continue;
    t.exchanges += 1;
    t.issued += r.qty_issued;
    t.whole += r.returned_whole;
    t.complete += r.returned_broken_complete;
    t.missing += r.returned_broken_missing;
    if (r.exchange_type === "machine_setup") t.setups += 1;
  }
  return t;
}

// ── The list (also today's exchanges on the Exchange tab) ──────────────────

export function NeedleExchangeTable({ rows, showDate = false }: { rows: Exchange[]; showDate?: boolean }) {
  const { t } = useTranslation();
  return (
    <Table>
      <TableHeader>
        <TableRow>
          {showDate && <TableHead>{t("nxWhen")}</TableHead>}
          <TableHead>{t("nxLine")}</TableHead>
          <TableHead>{t("atrItem")}</TableHead>
          <TableHead>{t("nxReceiver")}</TableHead>
          <TableHead className="text-end">{t("nxQtyIssued")}</TableHead>
          <TableHead>{t("nxReturned")}</TableHead>
          <TableHead>{t("issuedBy")}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((r) => {
          const at = new Date(r.issued_at);
          return (
            <TableRow key={r.id} className={`${r.fragments_missing ? "bg-red-50 dark:bg-red-950/60" : ""} ${r.is_reversed ? "opacity-50" : ""}`}>
              {showDate && (
                <TableCell className="text-sm whitespace-nowrap">
                  <div>{cairoDay(at)}</div>
                  <div className="text-xs text-muted-foreground">{cairoTime(at)}</div>
                </TableCell>
              )}
              <TableCell>
                <div>{r.phase_name}</div>
                {r.exchange_type === "machine_setup" && <Badge variant="outline" className="mt-1">{t("nxTypeSetup")}</Badge>}
                {r.is_reversed && <Badge variant="secondary" className="mt-1 ms-1">{t("nxReversed")}</Badge>}
              </TableCell>
              <TableCell>
                <div className="font-medium">{r.item_code}</div>
                <div className="text-xs text-muted-foreground">{r.item_description} · {r.pack_id}*ACC</div>
              </TableCell>
              <TableCell className="font-mono">{r.received_by}</TableCell>
              <TableCell className="text-end">
                {r.qty_issued}{r.whole_pack && <div className="text-xs text-muted-foreground">{t("nxWholePack")}</div>}
              </TableCell>
              <TableCell className="text-sm">
                <Returned r={r} />
                {r.note && <div className="text-xs text-muted-foreground">{r.note}</div>}
              </TableCell>
              <TableCell className="text-sm">
                <div>{r.issued_by_name}</div>
                {!showDate && <div className="text-xs text-muted-foreground">{cairoTime(at)}</div>}
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}

function Returned({ r }: { r: Exchange }) {
  const { t } = useTranslation();
  if (r.exchange_type === "machine_setup") return <>-</>;
  return (
    <div className="space-y-0.5">
      {r.returned_whole > 0 && <div>{t("nxWhole")}: {r.returned_whole}</div>}
      {r.returned_broken_complete > 0 && <div>{t("nxBrokenComplete")}: {r.returned_broken_complete}</div>}
      {r.returned_broken_missing > 0 && (
        <div className="font-semibold text-red-700 dark:text-red-300">
          <AlertTriangle className="inline h-3.5 w-3.5 me-1" />
          {t("nxBrokenMissing")}: {r.returned_broken_missing}
        </div>
      )}
    </div>
  );
}

// ── The register tab ───────────────────────────────────────────────────────

export default function NeedleRegister() {
  const { t } = useTranslation();
  const { warehouseId } = useWarehouse();
  const today = cairoDay(new Date());

  const [lines, setLines] = useState<ProductionLine[]>([]);
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState(today);
  const [lineId, setLineId] = useState(ALL);
  const [type, setType] = useState<string>(ALL);
  const [condition, setCondition] = useState<string>(ALL);
  const [employee, setEmployee] = useState("");
  const [hideReversed, setHideReversed] = useState(false);
  const [pagePerLine, setPagePerLine] = useState(false);
  const [rows, setRows] = useState<Exchange[] | null>(null);
  const [stock, setStock] = useState<NeedleStock[]>([]);
  const [error, setError] = useState<string | null>(null);

  const rangeOk = !!from && !!to && to >= from && daysBetween(from, to) <= MAX_DAYS;

  useEffect(() => { needleExchangeApi.lines().then(setLines).catch(() => setLines([])); }, []);
  useEffect(() => {
    if (!warehouseId) return;
    needleExchangeApi.stock(warehouseId).then(setStock).catch(() => setStock([]));
  }, [warehouseId]);

  useEffect(() => {
    if (!warehouseId || !rangeOk) return;
    let live = true;
    // Typing an employee ID waits a moment before searching.
    const timer = window.setTimeout(() => {
      setRows(null);
      setError(null);
      needleExchangeApi
        .search(warehouseId, {
          date_from: from,
          date_to: to,
          phase_id: lineId === ALL ? null : Number(lineId),
          exchange_type: type === ALL ? null : (type as NeedleExchangeType),
          condition: condition === ALL ? null : (condition as NeedleCondition),
          received_by: employee,
          hide_reversed: hideReversed,
        })
        .then((r) => { if (live) setRows(r); })
        .catch((e) => {
          if (!live) return;
          // Keep the raw code: translating here would put `t` (a new function
          // every render) in the deps and refetch in a loop.
          setError(e instanceof Error ? e.message : String(e));
          setRows([]);
        });
    }, 300);
    return () => { live = false; window.clearTimeout(timer); };
  }, [warehouseId, from, to, lineId, type, condition, employee, hideReversed, rangeOk]);

  const totals = useMemo(() => totalsOf(rows ?? []), [rows]);

  /** Needles issued in the range per item, next to what's in stock now. */
  const byNeedle = useMemo(() => {
    const map = new Map<number, { code: string; description: string; issued: number; onHand: number; packs: number }>();
    for (const s of stock) {
      map.set(s.accessory_item_id, {
        code: s.item_code, description: s.item_description ?? "", issued: 0, onHand: Number(s.on_hand), packs: s.packs,
      });
    }
    for (const r of rows ?? []) {
      if (r.is_reversed) continue;
      const e = map.get(r.accessory_item_id)
        ?? { code: r.item_code ?? "", description: r.item_description ?? "", issued: 0, onHand: 0, packs: 0 };
      e.issued += r.qty_issued;
      map.set(r.accessory_item_id, e);
    }
    return [...map.values()].sort((a, b) => a.code.localeCompare(b.code));
  }, [rows, stock]);

  const lineName = lines.find((l) => String(l.phase_id) === lineId)?.phase_name;
  const filterSummary = [
    lineId !== ALL && `${t("nxLine")}: ${lineName ?? lineId}`,
    type !== ALL && `${t("nxType")}: ${t(type === "machine_setup" ? "nxTypeSetup" : "nxTypeReplacement")}`,
    condition !== ALL && `${t("nxCondition")}: ${t(CONDITIONS.find((c) => c.value === condition)!.label)}`,
    employee.trim() && `${t("nxEmployeeId")}: ${employee.trim()}`,
    hideReversed && t("nxHideReversed"),
  ].filter(Boolean).join(" · ");

  const print = () => {
    document.body.classList.add("printing-register");
    const done = () => {
      document.body.classList.remove("printing-register");
      window.removeEventListener("afterprint", done);
    };
    window.addEventListener("afterprint", done);
    window.print();
  };

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="pt-6 space-y-4">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1">
              <Label>{t("dateFrom")}</Label>
              <Input type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>{t("dateTo")}</Label>
              <Input type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>{t("nxLine")}</Label>
              <Select value={lineId} onValueChange={setLineId}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>{t("nxAllLines")}</SelectItem>
                  {lines.map((l) => <SelectItem key={l.phase_id} value={String(l.phase_id)}>{l.phase_name}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label>{t("nxType")}</Label>
              <Select value={type} onValueChange={setType}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>{t("nxAllTypes")}</SelectItem>
                  <SelectItem value="replacement">{t("nxTypeReplacement")}</SelectItem>
                  <SelectItem value="machine_setup">{t("nxTypeSetup")}</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label>{t("nxCondition")}</Label>
              <Select value={condition} onValueChange={setCondition}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>{t("nxCondAny")}</SelectItem>
                  {CONDITIONS.map((c) => <SelectItem key={c.value} value={c.value}>{t(c.label)}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label>{t("nxEmployeeId")}</Label>
              <Input value={employee} maxLength={50} onChange={(e) => setEmployee(e.target.value)} className="font-mono" />
            </div>
            <div className="flex items-end gap-4 lg:col-span-2">
              <label className="flex items-center gap-2 text-sm h-10">
                <Checkbox checked={hideReversed} onCheckedChange={(v) => setHideReversed(v === true)} />
                {t("nxHideReversed")}
              </label>
              <label className="flex items-center gap-2 text-sm h-10">
                <Checkbox checked={pagePerLine} onCheckedChange={(v) => setPagePerLine(v === true)} />
                {t("nxPagePerLine")}
              </label>
              <Button className="ms-auto" onClick={print} disabled={!rows || rows.length === 0}>
                <Printer className="h-4 w-4 me-2" />{t("nxPrint")}
              </Button>
            </div>
          </div>
          {!rangeOk && <p className="text-sm text-destructive">{t("nxRangeTooLong")}</p>}
          {error && <p className="text-sm text-destructive">{REGISTER_ERRORS[error] ? t(REGISTER_ERRORS[error]) : error}</p>}
        </CardContent>
      </Card>

      <TotalsStrip totals={totals} />

      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-base">{t("nxRegisterTitle")}</CardTitle></CardHeader>
        <CardContent>
          {rows === null ? <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
            : rows.length === 0 ? <p className="text-sm text-muted-foreground">{t("nxNone")}</p>
              : <NeedleExchangeTable rows={rows} showDate />}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-base">{t("nxByNeedle")}</CardTitle></CardHeader>
        <CardContent>
          {byNeedle.length === 0 ? <p className="text-sm text-muted-foreground">{t("nxNone")}</p> : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("atrItem")}</TableHead>
                  <TableHead className="text-end">{t("nxQtyIssued")}</TableHead>
                  <TableHead className="text-end">{t("nxInStock")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {byNeedle.map((n) => (
                  <TableRow key={n.code}>
                    <TableCell>
                      <div className="font-medium">{n.code}</div>
                      <div className="text-xs text-muted-foreground">{n.description}</div>
                    </TableCell>
                    <TableCell className="text-end">{n.issued}</TableCell>
                    <TableCell className="text-end">{fmtQty(n.onHand)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {rows && rows.length > 0 && createPortal(
        <PrintView rows={rows} from={from} to={to} filterSummary={filterSummary} pagePerLine={pagePerLine} />,
        document.body,
      )}
    </div>
  );
}

function TotalsStrip({ totals }: { totals: Totals }) {
  const { t } = useTranslation();
  const tiles: { label: TranslationKey; value: number; red?: boolean }[] = [
    { label: "nxExchanges", value: totals.exchanges },
    { label: "nxQtyIssued", value: totals.issued },
    { label: "nxWhole", value: totals.whole },
    { label: "nxBrokenComplete", value: totals.complete },
    { label: "nxBrokenMissing", value: totals.missing, red: totals.missing > 0 },
    { label: "nxSetups", value: totals.setups },
  ];
  return (
    <div className="grid gap-3 grid-cols-2 md:grid-cols-3 xl:grid-cols-6">
      {tiles.map((x) => (
        <Card key={x.label} className={x.red ? "border-red-300 bg-red-50 dark:border-red-800 dark:bg-red-950/60" : ""}>
          <CardContent className="p-4">
            <div className={`text-xs ${x.red ? "text-red-700 dark:text-red-300" : "text-muted-foreground"}`}>{t(x.label)}</div>
            <div className={`text-2xl font-semibold ${x.red ? "text-red-700 dark:text-red-300" : ""}`}>{x.value}</div>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

// ── What gets printed ──────────────────────────────────────────────────────

/** Hidden on screen; shown only while printing (index.css, `printing-register`). */
function PrintView({ rows, from, to, filterSummary, pagePerLine }: {
  rows: Exchange[]; from: string; to: string; filterSummary: string; pagePerLine: boolean;
}) {
  const { t, language } = useTranslation();
  const { user } = useCurrentUser();
  const { warehouse } = useWarehouse();
  const totals = totalsOf(rows);

  // Oldest first on paper; grouped by line, then day (a page per line keeps
  // one line's days together), or by day, then line.
  const sorted = [...rows].sort((a, b) => a.issued_at.localeCompare(b.issued_at) || a.id - b.id);
  const groups = new Map<string, { title: string; rows: Exchange[] }>();
  for (const r of sorted) {
    const day = cairoDay(new Date(r.issued_at));
    const key = pagePerLine ? `${r.phase_name}\u0000${day}` : `${day}\u0000${r.phase_name}`;
    const title = pagePerLine ? `${r.phase_name} · ${day}` : `${day} · ${r.phase_name}`;
    if (!groups.has(key)) groups.set(key, { title, rows: [] });
    groups.get(key)!.rows.push(r);
  }
  const entries = [...groups.entries()].sort(([a], [b]) => a.localeCompare(b));
  const lineOf = (key: string) => key.split("\u0000")[0];

  const printed = t("nxPrintedBy", {
    user: user?.username ?? "",
    date: `${cairoDay(new Date())} ${cairoTime(new Date())}`,
  });

  const header = (
    <div className="nx-print-header">
      <h1>{t("nxRegisterTitle")}</h1>
      <div>{warehouse?.name} · {from === to ? from : `${from} → ${to}`}</div>
      {filterSummary && <div>{filterSummary}</div>}
      <div className="nx-print-muted">{printed}</div>
    </div>
  );

  const signatures = (
    <div className="nx-print-signs">
      {(["nxSignKeeper", "nxSignSupervisor", "nxSignQuality"] as TranslationKey[]).map((k) => (
        <div key={k}><div className="nx-print-sign-line" />{t(k)}</div>
      ))}
    </div>
  );

  return (
    <div className="print-root" dir={language === "ar" ? "rtl" : "ltr"}>
      {header}
      {entries.map(([key, g], i) => {
        const sub = totalsOf(g.rows);
        const newPage = pagePerLine && i > 0 && lineOf(key) !== lineOf(entries[i - 1][0]);
        const lastOfLine = !entries[i + 1] || lineOf(entries[i + 1][0]) !== lineOf(key);
        return (
          <Fragment key={key}>
            {newPage && <div className="nx-print-break" />}
            {newPage && header}
            <h2>{g.title}</h2>
            <table>
              <thead>
                <tr>
                  <th>{t("nxWhen")}</th>
                  <th>{t("atrItem")}</th>
                  <th>{t("nxReceiver")}</th>
                  <th>{t("nxQtyIssued")}</th>
                  <th>{t("nxWhole")}</th>
                  <th>{t("nxBrokenComplete")}</th>
                  <th>{t("nxBrokenMissing")}</th>
                  <th>{t("issuedBy")}</th>
                  <th>{t("note")}</th>
                </tr>
              </thead>
              <tbody>
                {g.rows.map((r) => {
                  const setup = r.exchange_type === "machine_setup";
                  return (
                    <tr key={r.id} className={`${r.fragments_missing ? "nx-print-missing" : ""} ${r.is_reversed ? "nx-print-reversed" : ""}`}>
                      <td>{cairoTime(new Date(r.issued_at))}</td>
                      <td>{r.item_code} <span className="nx-print-muted">{r.pack_id}*ACC</span></td>
                      <td>{r.received_by}</td>
                      <td>{r.qty_issued}</td>
                      <td>{setup ? "-" : r.returned_whole}</td>
                      <td>{setup ? "-" : r.returned_broken_complete}</td>
                      <td>{setup ? "-" : r.returned_broken_missing}</td>
                      <td>{r.issued_by_name}</td>
                      <td>
                        {[setup && t("nxTypeSetup"), r.is_reversed && t("nxReversed"), r.note].filter(Boolean).join(" · ")}
                      </td>
                    </tr>
                  );
                })}
                <tr className="nx-print-subtotal">
                  <td colSpan={3}>{t("nxSubtotal")}</td>
                  <td>{sub.issued}</td>
                  <td>{sub.whole}</td>
                  <td>{sub.complete}</td>
                  <td>{sub.missing}</td>
                  <td colSpan={2} />
                </tr>
              </tbody>
            </table>
            {pagePerLine && lastOfLine && signatures}
          </Fragment>
        );
      })}
      <h2>{t("nxTotals")}</h2>
      <table className="nx-print-totals">
        <tbody>
          <tr><td>{t("nxExchanges")}</td><td>{totals.exchanges}</td></tr>
          <tr><td>{t("nxQtyIssued")}</td><td>{totals.issued}</td></tr>
          <tr><td>{t("nxWhole")}</td><td>{totals.whole}</td></tr>
          <tr><td>{t("nxBrokenComplete")}</td><td>{totals.complete}</td></tr>
          <tr className={totals.missing > 0 ? "nx-print-missing" : ""}><td>{t("nxBrokenMissing")}</td><td>{totals.missing}</td></tr>
          <tr><td>{t("nxSetups")}</td><td>{totals.setups}</td></tr>
        </tbody>
      </table>
      {!pagePerLine && signatures}
    </div>
  );
}
