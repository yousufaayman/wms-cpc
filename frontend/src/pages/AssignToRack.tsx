/**
 * Assign to Rack (item 31): put things away by scanning, built for a handheld
 * scanner.
 *
 * 1. Scan a rack label (the rack code). It must be a rack of this warehouse;
 *    it stays selected at the top.
 * 2. Scan item labels one after another: dyed roll `<id>*F`, undyed roll
 *    `<id>*K`, pack `<id>*ACC`, tool `<id>*TL`. Each scan saves at once and
 *    adds a row (what it is, where it was before, Undo).
 * 3. Scanning another rack label switches the rack.
 * The side list "Not on a rack yet" shows what is in this warehouse with no
 * rack, so nothing is forgotten. Refusals show in red and save nothing.
 * Needs `assign_racks`; rules live in backend/crud/rack_assignments.py.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, Loader2, ScanLine, Undo2, XCircle } from "lucide-react";
import PageTransition from "@/components/PageTransition";
import Sidebar from "@/components/Sidebar";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useTranslation } from "@/hooks/useTranslation";
import type { TranslationKey } from "@/lib/translations";
import { useWarehouse } from "@/hooks/useWarehouse";
import type { WarehouseRack } from "@/lib/api/warehouse-racks";
import {
  ITEM_LABEL, rackAssignmentApi, type RackAssignment, type RackPlacedKind, type RackUnracked,
} from "@/lib/api/rack-assignments";

/** Server refusal code → translation key. Other messages are shown as sent. */
const RACK_ERRORS: Record<string, TranslationKey> = {
  not_label: "atrErrNotLabel",
  rack_not_found: "atrErrRackNotFound",
  rack_twice: "atrErrRackTwice",
  rack_other_warehouse: "atrErrRackNotFound",
  not_found: "atrErrNotFound",
  wrong_kind: "atrErrWrongKind",
  other_warehouse: "atrErrOtherWarehouse",
  issued: "atrErrIssued",
  empty: "atrErrEmpty",
  tool_out: "atrErrToolOut",
  already_here: "atrErrAlreadyHere",
};

const KIND_LABEL: Record<RackPlacedKind, TranslationKey> = {
  dyed_roll: "atrDyedRoll",
  undyed_roll: "atrUndyedRoll",
  pack: "atrPack",
  tool: "atrTool",
};

type Row = RackAssignment & { key: number; undone?: boolean };
type Message = { ok: boolean; text: string };

export default function AssignToRack() {
  const { t } = useTranslation();
  const { warehouseId } = useWarehouse();
  const [rack, setRack] = useState<WarehouseRack | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Message | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [unracked, setUnracked] = useState<RackUnracked | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const keyRef = useRef(0);

  const errorText = useCallback((e: unknown) => {
    const raw = e instanceof Error ? e.message : String(e);
    return RACK_ERRORS[raw] ? t(RACK_ERRORS[raw]) : raw;
  }, [t]);

  const reload = useCallback(() => {
    if (!warehouseId) return;
    rackAssignmentApi.unracked(warehouseId).then(setUnracked).catch(() => setUnracked(null));
  }, [warehouseId]);
  useEffect(() => { reload(); }, [reload]);

  const focus = () => setTimeout(() => inputRef.current?.focus(), 0);

  const handle = async (raw: string) => {
    const value = raw.trim();
    setInput("");
    if (!value || !warehouseId || busy) return;
    setBusy(true);
    try {
      if (!ITEM_LABEL.test(value)) {
        const found = await rackAssignmentApi.scanRack(warehouseId, value);
        setRack(found);
        setMessage({ ok: true, text: t("atrRackChanged", { rack: found.rack_code }) });
      } else if (!rack) {
        setMessage({ ok: false, text: t("atrErrNeedRack") });
      } else {
        const saved = await rackAssignmentApi.assign(warehouseId, rack.id, value);
        keyRef.current += 1;
        setRows((prev) => [{ ...saved, key: keyRef.current }, ...prev]);
        setMessage({ ok: true, text: `${saved.barcode} → ${saved.rack_code}` });
        reload();
      }
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
      focus();
    }
  };

  // Item labels end with their terminator, so they save without Enter
  // (scanners that send no Enter still work). Rack codes need Enter.
  const onChange = (value: string) => {
    if (ITEM_LABEL.test(value)) { handle(value); return; }
    setInput(value);
  };

  const undo = async (row: Row) => {
    if (!warehouseId) return;
    try {
      await rackAssignmentApi.assign(warehouseId, row.previous_rack_id ?? null, row.barcode);
      setRows((prev) => prev.map((r) => (r.key === row.key ? { ...r, undone: true } : r)));
      setMessage({ ok: true, text: `${row.barcode}: ${t("atrMovedBack")}` });
      reload();
    } catch (e) {
      setMessage({ ok: false, text: errorText(e) });
    }
    focus();
  };

  const done = rows.filter((r) => !r.undone).length;

  return (
    <PageTransition>
      <div className="min-h-screen bg-background flex">
        <Sidebar />
        <main className="flex-1 p-4 md:p-8 min-w-0 space-y-6">
          <div>
            <h1 className="text-3xl font-bold tracking-tight">{t("assignToRack")}</h1>
            <p className="text-muted-foreground text-sm">{t("atrScanHint")}</p>
          </div>

          <Card>
            <CardContent className="pt-6 space-y-4">
              <div className="rounded-lg border bg-muted/40 p-4 text-center">
                {rack ? (
                  <>
                    <div className="text-sm text-muted-foreground">{t("atrCurrentRack")}</div>
                    <div className="text-4xl font-bold tracking-wide font-mono">{rack.rack_code}</div>
                  </>
                ) : (
                  <div className="text-lg font-medium text-muted-foreground">{t("atrScanRackFirst")}</div>
                )}
              </div>
              <div className="relative">
                <ScanLine className="absolute start-3 top-1/2 h-5 w-5 -translate-y-1/2 text-muted-foreground" />
                <Input
                  ref={inputRef}
                  autoFocus
                  value={input}
                  disabled={!warehouseId}
                  placeholder={t("atrPlaceholder")}
                  className="h-12 ps-10 text-lg"
                  onChange={(e) => onChange(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); handle(input); } }}
                />
                {busy && <Loader2 className="absolute end-3 top-1/2 h-5 w-5 -translate-y-1/2 animate-spin text-muted-foreground" />}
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

          <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
            <Card className="xl:col-span-2">
              <CardHeader className="pb-2">
                <CardTitle className="text-base">{t("atrSession", { count: done })}</CardTitle>
              </CardHeader>
              <CardContent>
                {rows.length === 0 ? <p className="text-sm text-muted-foreground">-</p> : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{t("toolsLabel")}</TableHead>
                        <TableHead>{t("atrItem")}</TableHead>
                        <TableHead>{t("rack")}</TableHead>
                        <TableHead />
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {rows.map((row) => (
                        <TableRow key={row.key} className={row.undone ? "opacity-50" : ""}>
                          <TableCell>
                            <div className="font-mono">{row.barcode}</div>
                            <Badge variant="outline" className="mt-1">{t(KIND_LABEL[row.kind])}</Badge>
                          </TableCell>
                          <TableCell>
                            <div className="text-sm">{row.label}</div>
                            {row.detail && <div className="text-xs text-muted-foreground">{row.detail}</div>}
                          </TableCell>
                          <TableCell>
                            <div className="font-mono">{row.rack_code}</div>
                            <div className="text-xs text-muted-foreground">
                              {row.previous_rack_code
                                ? t("atrWasOn", { rack: row.previous_rack_code })
                                : t("atrWasNotRacked")}
                            </div>
                          </TableCell>
                          <TableCell className="text-end">
                            {row.undone ? (
                              <span className="text-xs text-muted-foreground">{t("atrMovedBack")}</span>
                            ) : (
                              <Button variant="ghost" size="sm" onClick={() => undo(row)}>
                                <Undo2 className="h-4 w-4 me-1" />{t("rpUndo")}
                              </Button>
                            )}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base">{t("atrNotRacked", { count: unracked?.total ?? 0 })}</CardTitle>
              </CardHeader>
              <CardContent>
                {unracked === null ? <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
                  : unracked.rows.length === 0 ? <p className="text-sm text-muted-foreground">-</p> : (
                    <ul className="divide-y max-h-[32rem] overflow-y-auto">
                      {unracked.rows.map((r) => (
                        <li key={r.barcode} className="py-2">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono text-sm">{r.barcode}</span>
                            <Badge variant="secondary">{t(KIND_LABEL[r.kind])}</Badge>
                          </div>
                          <div className="text-xs text-muted-foreground">
                            {r.label}{r.detail ? ` · ${r.detail}` : ""}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
              </CardContent>
            </Card>
          </div>
        </main>
      </div>
    </PageTransition>
  );
}
