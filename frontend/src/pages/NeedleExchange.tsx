/**
 * Needle Exchange (item 29): one for one, logged for metal-contamination audits.
 *
 * 1. Pick the sewing line, the exchange type (Replacement, or New machine
 *    set-up for managers) and type / scan the operator's employee ID.
 * 2. Scan the needle pack (`<id>*ACC`): only needles of this warehouse with
 *    stock are accepted; the pack's item and what's left show.
 * 3. Part of the pack (enter how many) or the whole pack.
 * 4. Count the needles that came back: whole / broken with all fragments /
 *    broken with fragments missing. Confirm stays off until they add up to
 *    the needles issued (a set-up gets none back).
 * 5. Confirm saves the register row and takes the needles out of stock.
 * Today's exchanges are listed below; "fragments missing" shows in red.
 * Needs `needle_exchange`; rules live in backend/domains/accessories/needles.py.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Loader2, ScanLine, X, XCircle } from "lucide-react";
import PageTransition from "@/components/PageTransition";
import Sidebar from "@/components/Sidebar";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useTranslation } from "@/hooks/useTranslation";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useWarehouse } from "@/hooks/useWarehouse";
import type { TranslationKey } from "@/lib/translations";
import type { AccessoryPack } from "@/lib/api/accessory-packs";
import type { ProductionLine } from "@/lib/api/returnable-tools";
import { needleExchangeApi, type NeedleExchange as Exchange, type NeedleExchangeType } from "@/lib/api/needle-exchanges";

/** Server refusal code → translation key. Other messages are shown as sent. */
const NEEDLE_ERRORS: Record<string, TranslationKey> = {
  not_label: "nxErrNotNeedle",
  not_found: "nxErrNotNeedle",
  not_needle: "nxErrNotNeedle",
  other_warehouse: "nxErrOtherWarehouse",
  whole_unit: "nxErrWholeUnit",
  whole_qty: "nxErrWholeUnit",
  empty: "nxErrEmpty",
  too_many: "nxErrTooMany",
  must_match: "nxMustMatch",
  setup_returned: "nxSetupNone",
  setup_manager: "nxSetupManager",
  not_line: "toolsPickLine",
  no_receiver: "nxReceiver",
};

const PACK_LABEL = /^\s*[1-9]\d*\*ACC\s*$/i;

type Message = { ok: boolean; text: string };
type Counts = { whole: string; complete: string; missing: string };
const NO_COUNTS: Counts = { whole: "", complete: "", missing: "" };

const toInt = (v: string) => (/^\d+$/.test(v.trim()) ? Number(v.trim()) : v.trim() === "" ? 0 : Number.NaN);

export default function NeedleExchange() {
  const { t } = useTranslation();
  const { can } = useCurrentUser();
  const { warehouseId } = useWarehouse();
  const canSetup = can("needle_setup");

  const [lines, setLines] = useState<ProductionLine[]>([]);
  const [lineId, setLineId] = useState("");
  const [type, setType] = useState<NeedleExchangeType>("replacement");
  const [receiver, setReceiver] = useState("");
  const [scan, setScan] = useState("");
  const [pack, setPack] = useState<AccessoryPack | null>(null);
  const [whole, setWhole] = useState(false);
  const [qty, setQty] = useState("1");
  const [counts, setCounts] = useState<Counts>(NO_COUNTS);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Message | null>(null);
  const [alert, setAlert] = useState(false);
  const [rows, setRows] = useState<Exchange[] | null>(null);
  const scanRef = useRef<HTMLInputElement>(null);

  const errorText = useCallback((e: unknown) => {
    const raw = e instanceof Error ? e.message : String(e);
    return NEEDLE_ERRORS[raw] ? t(NEEDLE_ERRORS[raw]) : raw;
  }, [t]);

  useEffect(() => { needleExchangeApi.lines().then(setLines).catch(() => setLines([])); }, []);
  const reload = useCallback(() => {
    if (!warehouseId) return;
    needleExchangeApi.register(warehouseId).then(setRows).catch(() => setRows([]));
  }, [warehouseId]);
  useEffect(() => { reload(); }, [reload]);

  const left = pack ? Number(pack.quantity) : 0;
  const issued = whole ? left : toInt(qty);
  const returned = toInt(counts.whole) + toInt(counts.complete) + toInt(counts.missing);
  const setup = type === "machine_setup";
  const countsOk = setup ? returned === 0 : returned === issued;
  const qtyOk = Number.isInteger(issued) && issued >= 1 && issued <= left;
  const canConfirm = !!warehouseId && !!lineId && receiver.trim() !== "" && !!pack && qtyOk && countsOk && !busy;

  const scanPack = async (raw: string) => {
    const value = raw.trim();
    setScan("");
    if (!value || !warehouseId) return;
    setBusy(true);
    try {
      const found = await needleExchangeApi.scanPack(warehouseId, value);
      setPack(found);
      setWhole(false);
      setQty("1");
      setMessage(null);
    } catch (e) {
      setPack(null);
      setMessage({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
    if (!canConfirm || !pack || !warehouseId) return;
    setBusy(true);
    try {
      const saved = await needleExchangeApi.record({
        warehouse_id: warehouseId,
        phase_id: Number(lineId),
        exchange_type: type,
        received_by: receiver.trim(),
        pack_id: pack.id,
        whole_pack: whole,
        qty_issued: whole ? null : issued,
        returned_whole: setup ? 0 : toInt(counts.whole),
        returned_broken_complete: setup ? 0 : toInt(counts.complete),
        returned_broken_missing: setup ? 0 : toInt(counts.missing),
        note: note.trim() || null,
      });
      setMessage({ ok: true, text: `${t("nxSaved")}: ${saved.qty_issued} × ${saved.item_code ?? ""}` });
      setAlert(saved.fragments_missing);
      // Keep the line (the next exchange is often the same line); clear the rest.
      setReceiver("");
      setPack(null);
      setWhole(false);
      setQty("1");
      setCounts(NO_COUNTS);
      setNote("");
      setType("replacement");
      reload();
      setTimeout(() => scanRef.current?.focus(), 0);
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  const countInput = (key: keyof Counts, label: TranslationKey, danger = false) => (
    // Labels wrap to different heights; keep every input on the same baseline.
    <div className="flex h-full flex-col justify-between gap-1">
      <Label className={`leading-tight ${danger ? "text-red-700 dark:text-red-300" : ""}`}>{t(label)}</Label>
      <Input inputMode="numeric" value={counts[key]} disabled={setup} placeholder="0"
        className={danger && toInt(counts[key]) > 0 ? "border-red-500 bg-red-50 dark:bg-red-950" : ""}
        onChange={(e) => setCounts((c) => ({ ...c, [key]: e.target.value }))} />
    </div>
  );

  return (
    <PageTransition>
      <div className="min-h-screen bg-background flex">
        <Sidebar />
        <main className="flex-1 p-4 md:p-8 min-w-0 space-y-6">
          <h1 className="text-3xl font-bold tracking-tight">{t("needleExchange")}</h1>

          {alert && (
            <div className="flex items-center gap-3 rounded-md border border-red-300 bg-red-50 px-4 py-3 text-red-800 dark:bg-red-950 dark:text-red-200">
              <AlertTriangle className="h-5 w-5 shrink-0" />
              <span className="font-semibold flex-1">{t("nxMissingAlert")}</span>
              <Button variant="ghost" size="icon" onClick={() => setAlert(false)}><X className="h-4 w-4" /></Button>
            </div>
          )}

          <Card>
            <CardContent className="pt-6 space-y-5">
              <div className="grid gap-4 md:grid-cols-3">
                <div className="space-y-1">
                  <Label>{t("nxLine")}</Label>
                  <Select value={lineId} onValueChange={setLineId}>
                    <SelectTrigger><SelectValue placeholder={t("toolsPickLine")} /></SelectTrigger>
                    <SelectContent>
                      {lines.map((l) => <SelectItem key={l.phase_id} value={String(l.phase_id)}>{l.phase_name}</SelectItem>)}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1">
                  <Label>{t("nxType")}</Label>
                  <div className="flex gap-2">
                    <Button type="button" className="flex-1" variant={setup ? "outline" : "default"}
                      onClick={() => setType("replacement")}>{t("nxTypeReplacement")}</Button>
                    <Button type="button" className="flex-1" variant={setup ? "default" : "outline"} disabled={!canSetup}
                      onClick={() => { setType("machine_setup"); setCounts(NO_COUNTS); }}>{t("nxTypeSetup")}</Button>
                  </div>
                  {!canSetup && <p className="text-xs text-muted-foreground">{t("nxSetupManager")}</p>}
                </div>
                <div className="space-y-1">
                  <Label>{t("nxReceiver")}</Label>
                  <Input value={receiver} maxLength={50} onChange={(e) => setReceiver(e.target.value)} />
                </div>
              </div>

              <div className="space-y-2">
                <Label>{t("nxScanPack")}</Label>
                <div className="relative">
                  <ScanLine className="absolute start-3 top-1/2 h-5 w-5 -translate-y-1/2 text-muted-foreground" />
                  <Input ref={scanRef} value={scan} disabled={!warehouseId} placeholder="1042*ACC" className="h-12 ps-10 text-lg"
                    onChange={(e) => (PACK_LABEL.test(e.target.value) ? scanPack(e.target.value) : setScan(e.target.value))}
                    onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); scanPack(scan); } }} />
                  {busy && <Loader2 className="absolute end-3 top-1/2 h-5 w-5 -translate-y-1/2 animate-spin text-muted-foreground" />}
                </div>
                {pack && (
                  <div className="rounded-md border bg-muted/40 px-3 py-2 text-sm">
                    <span className="font-mono">{pack.id}*ACC</span> · <span className="font-medium">{pack.item_code}</span>
                    {" "}{pack.item_description}
                    <span className="text-muted-foreground"> · {t("nxLeftInPack", { qty: `${left} ${pack.uom_code}` })}</span>
                  </div>
                )}
              </div>

              {pack && (
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="space-y-2">
                    <Label>{t("nxQtyIssued")}</Label>
                    <div className="flex gap-2">
                      <Button type="button" variant={whole ? "outline" : "default"} onClick={() => setWhole(false)}>
                        {t("nxPartial")}
                      </Button>
                      <Button type="button" variant={whole ? "default" : "outline"} onClick={() => setWhole(true)}>
                        {t("nxWholePack")}
                      </Button>
                    </div>
                    {whole ? <div className="text-2xl font-bold">{left}</div> : (
                      <Input inputMode="numeric" value={qty} onChange={(e) => setQty(e.target.value)}
                        className={qtyOk ? "" : "border-red-500"} />
                    )}
                    {!whole && Number.isInteger(issued) && issued > left && (
                      <p className="text-sm text-red-700">{t("nxErrTooMany")}</p>
                    )}
                  </div>
                  <div className="space-y-2">
                    <Label>{t("nxReturned")}</Label>
                    {setup ? <p className="text-sm text-muted-foreground">{t("nxSetupNone")}</p> : (
                      <>
                        <div className="grid gap-3 sm:grid-cols-3">
                          {countInput("whole", "nxWhole")}
                          {countInput("complete", "nxBrokenComplete")}
                          {countInput("missing", "nxBrokenMissing", true)}
                        </div>
                        <p className={`text-sm font-medium ${countsOk ? "text-green-700 dark:text-green-300" : "text-amber-700 dark:text-amber-300"}`}>
                          {t("nxReturnedOf", { returned: Number.isNaN(returned) ? "-" : returned, issued: qtyOk ? issued : "-" })}
                          {!countsOk && ` · ${t("nxMustMatch")}`}
                        </p>
                      </>
                    )}
                  </div>
                </div>
              )}

              <div className="flex flex-col gap-3 md:flex-row md:items-end">
                <div className="flex-1 space-y-1">
                  <Label>{t("note")}</Label>
                  <Input value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} />
                </div>
                <Button size="lg" disabled={!canConfirm} onClick={confirm}>
                  {busy && <Loader2 className="h-4 w-4 me-2 animate-spin" />}{t("nxConfirm")}
                </Button>
              </div>

              {message && (
                <div className={`flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium ${
                  message.ok ? "bg-green-50 text-green-800 dark:bg-green-950 dark:text-green-200"
                    : "bg-red-50 text-red-800 dark:bg-red-950 dark:text-red-200"}`}>
                  {message.ok ? <CheckCircle2 className="h-4 w-4 shrink-0" /> : <XCircle className="h-4 w-4 shrink-0" />}
                  <span>{message.text}</span>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-base">{t("nxToday")}</CardTitle></CardHeader>
            <CardContent>
              {rows === null ? <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
                : rows.length === 0 ? <p className="text-sm text-muted-foreground">{t("nxNone")}</p> : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{t("nxLine")}</TableHead>
                        <TableHead>{t("atrItem")}</TableHead>
                        <TableHead>{t("nxReceiver")}</TableHead>
                        <TableHead className="text-end">{t("nxQtyIssued")}</TableHead>
                        <TableHead>{t("nxReturned")}</TableHead>
                        <TableHead>{t("issuedBy")}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {rows.map((r) => (
                        <TableRow key={r.id} className={`${r.fragments_missing ? "bg-red-50 dark:bg-red-950/60" : ""} ${r.is_reversed ? "opacity-50" : ""}`}>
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
                            {r.exchange_type === "machine_setup" ? "-" : (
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
                            )}
                            {r.note && <div className="text-xs text-muted-foreground">{r.note}</div>}
                          </TableCell>
                          <TableCell className="text-sm">
                            <div>{r.issued_by_name}</div>
                            <div className="text-xs text-muted-foreground">
                              {new Date(r.issued_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                            </div>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
            </CardContent>
          </Card>
        </main>
      </div>
    </PageTransition>
  );
}
