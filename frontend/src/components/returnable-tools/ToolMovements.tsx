/**
 * Returnable tools, part 2 (item 34): the screens that move tools.
 *
 * Tools go out to a **sewing line** (core.production_phases, type sewing)
 * and come back. Used by pages/ReturnableTools.tsx:
 *  - LineSession ("Line tools"): pick a sewing line, then scan labels. A
 *    piece in the warehouse goes out to the line; a piece on the line comes
 *    back; a piece on another line is refused. A tracked pack asks Out / In
 *    + how many. Shows what the line holds now; Undo per row while the tab
 *    is open.
 *  - ByLine: what each line holds now and since when.
 *  - LostRetired: the record of every retired tool (lost on a line / from stock).
 *  - HeldByCell, HistoryDialog, RetireDialog (admin): used by the units table.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { History, Loader2, Undo2 } from "lucide-react";
import { toast } from "sonner";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { fmtQty } from "@/components/accessory-items/AccessoryItemPicker";
import { useTranslation } from "@/hooks/useTranslation";
import {
  returnableToolApi,
  type ProductionLine, type ReturnableAdded, type ReturnableLineHoldings, type ReturnableLineTool, type ReturnableMovement,
  type ReturnableMovementType, type ReturnableRetired, type ReturnableUnit, type WarehouseRack,
} from "@/lib/api";

const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));
const day = (iso: string) => new Date(iso).toLocaleDateString();
const daysSince = (iso: string) => Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);

export function useLines() {
  const [lines, setLines] = useState<ProductionLine[]>([]);
  useEffect(() => { returnableToolApi.lines().then(setLines).catch(() => setLines([])); }, []);
  return lines;
}

/** "Sewing 4 · Sewing - 1 2" (a piece: just the line). */
export function HeldByCell({ unit }: Readonly<{ unit: ReturnableUnit }>) {
  if (unit.held_by.length === 0) return <span className="text-muted-foreground">-</span>;
  return (
    <span className="text-xs">
      {unit.held_by.map((h) => (unit.is_individual ? h.phase_name : `${h.phase_name} ${fmtQty(h.qty)}`)).join(" · ")}
    </span>
  );
}

type SessionRow = ReturnableAdded & { kind: "out" | "in"; qty: string; line: string };

function SessionTable({ rows, onUndo }: Readonly<{ rows: SessionRow[]; onUndo: (r: SessionRow) => void }>) {
  const { t } = useTranslation();
  if (rows.length === 0) return null;
  return (
    <Card>
      <CardContent className="pt-6">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("toolsLabel")}</TableHead>
              <TableHead>{t("accItemCode")}</TableHead>
              <TableHead>{t("toolsLine")}</TableHead>
              <TableHead className="text-right">{t("quantity")}</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => (
              <TableRow key={r.movement_id}>
                <TableCell>
                  <Badge variant={r.kind === "out" ? "default" : "secondary"} className="me-2">
                    {t(r.kind === "out" ? "toolsDirOut" : "toolsDirIn")}
                  </Badge>
                  <span className="font-mono">{r.unit.barcode}</span>
                </TableCell>
                <TableCell>
                  <div className="font-mono text-xs">{r.unit.item_code}</div>
                  <div className="text-xs text-muted-foreground">{r.unit.item_description}</div>
                </TableCell>
                <TableCell>{r.line}</TableCell>
                <TableCell className="text-right tabular-nums">{fmtQty(r.qty)} {r.unit.uom_code}</TableCell>
                <TableCell className="text-right">
                  <Button size="sm" variant="ghost" onClick={() => onUndo(r)} title={t("rpUndo")}>
                    <Undo2 className="h-4 w-4" />
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function useSession() {
  const { t } = useTranslation();
  const [rows, setRows] = useState<SessionRow[]>([]);
  const add = (row: SessionRow) => setRows((r) => [row, ...r]);
  const undo = async (row: SessionRow) => {
    try {
      await returnableToolApi.undo(row.movement_id);
      setRows((r) => r.filter((x) => x.movement_id !== row.movement_id));
      toast.success(t("toolsUndone"));
    } catch (e) {
      toast.error(errorText(e));
    }
  };
  return { rows, add, undo };
}

/** Scan box: Enter looks the label up and hands the tool over. */
function ToolScan({ onTool, disabled }: Readonly<{ onTool: (u: ReturnableUnit) => void; disabled?: boolean }>) {
  const { t } = useTranslation();
  const [value, setValue] = useState("");
  const ref = useRef<HTMLInputElement>(null);
  const scan = async () => {
    const code = value.trim();
    setValue("");
    if (!code) return;
    try {
      onTool(await returnableToolApi.scan(code));
    } catch (e) {
      toast.error(errorText(e));
    }
    ref.current?.focus();
  };
  return (
    <div className="space-y-1.5">
      <Label>{t("toolsScanTool")}</Label>
      <Input ref={ref} value={value} disabled={disabled} autoFocus placeholder="57*TL"
        onChange={(e) => setValue(e.target.value)} onKeyDown={(e) => e.key === "Enter" && scan()} />
    </div>
  );
}

type Direction = "out" | "in";

/** A pack: Out / In + how many. Default In when this line holds some of it. */
function PackPrompt({ unit, held, onConfirm, onCancel }: Readonly<{
  unit: ReturnableUnit; held: string; onConfirm: (dir: Direction, qty: number) => void; onCancel: () => void;
}>) {
  const { t } = useTranslation();
  const [dir, setDir] = useState<Direction>(Number(held) > 0 ? "in" : "out");
  const [qty, setQty] = useState("1");
  const max = dir === "out" ? unit.in_stock : held;
  const n = Number(qty);
  const ok = n > 0 && Number.isInteger(n) && n <= Number(max);
  return (
    <div className="rounded-md border p-3 space-y-3">
      <div className="text-sm">
        <span className="font-mono">{unit.barcode}</span> · {unit.item_code} · {unit.item_description}
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <div className="flex gap-1">
          {(["out", "in"] as Direction[]).map((d) => (
            <Button key={d} type="button" size="sm" variant={dir === d ? "default" : "outline"} onClick={() => setDir(d)}>
              {t(d === "out" ? "toolsDirOut" : "toolsDirIn")}
            </Button>
          ))}
        </div>
        <div className="space-y-1.5">
          <Label>{t("toolsQty")} ({t("toolsMax", { n: fmtQty(max) })})</Label>
          <Input type="number" min={1} max={Number(max)} step={1} value={qty} autoFocus className="w-32"
            onChange={(e) => setQty(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ok && onConfirm(dir, n)} />
        </div>
        <Button disabled={!ok} onClick={() => onConfirm(dir, n)}>{t("confirm")}</Button>
        <Button variant="ghost" onClick={onCancel}>{t("cancel")}</Button>
      </div>
    </div>
  );
}

/**
 * Line tools: pick a sewing line, then scan. The tool's state decides the
 * direction: in the warehouse -> out to this line; on this line -> back in;
 * on another line -> refused. A pack asks Out / In + how many.
 */
export function LineSession({ warehouseId, racks }: Readonly<{ warehouseId: number; racks: WarehouseRack[] }>) {
  const { t } = useTranslation();
  const lines = useLines();
  const session = useSession();
  const [lineId, setLineId] = useState<string>("");
  const [note, setNote] = useState("");
  const [rackId, setRackId] = useState("none");
  const [pending, setPending] = useState<ReturnableUnit | null>(null);
  const [onLine, setOnLine] = useState<ReturnableLineTool[] | null>(null);
  const line = lines.find((l) => String(l.phase_id) === lineId);

  const reload = useCallback(() => {
    if (!line) { setOnLine(null); return; }
    returnableToolApi.byLine(warehouseId)
      .then((all) => setOnLine(all.find((l) => l.phase_id === line.phase_id)?.tools ?? []))
      .catch((e) => toast.error(errorText(e)));
  }, [line, warehouseId]);
  useEffect(() => { reload(); }, [reload]);

  const move = async (unit: ReturnableUnit, dir: Direction, qty?: number) => {
    if (!line) return;
    try {
      const saved = dir === "out"
        ? await returnableToolApi.checkOut({ unit_id: unit.id, phase_id: line.phase_id, qty, note: note.trim() || null })
        : await returnableToolApi.checkIn({
          unit_id: unit.id, phase_id: line.phase_id, qty, rack_id: rackId === "none" ? null : Number(rackId),
        });
      session.add({ ...saved, kind: dir, qty: String(qty ?? 1), line: line.phase_name });
      toast.success(t(dir === "out" ? "toolsCheckedOut" : "toolsCheckedIn", { name: line.phase_name }));
    } catch (e) {
      toast.error(errorText(e));
    }
    setPending(null);
    reload();
  };

  const onTool = (unit: ReturnableUnit) => {
    if (!line) return;
    const here = unit.held_by.find((h) => h.phase_id === line.phase_id);
    if (!unit.is_individual) { setPending(unit); return; }
    if (here) { move(unit, "in"); return; }
    const elsewhere = unit.held_by[0];
    if (elsewhere) { toast.error(t("toolsAlreadyOut", { name: elsewhere.phase_name })); return; }
    move(unit, "out");
  };

  const undo = async (row: SessionRow) => { await session.undo(row); reload(); };
  const held = pending?.held_by.find((h) => h.phase_id === line?.phase_id)?.qty ?? "0";

  return (
    <div className="space-y-6">
      <Card>
        <CardContent className="pt-6 space-y-4">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <div className="space-y-1.5">
              <Label>{t("toolsLine")} *</Label>
              <Select value={lineId} onValueChange={(v) => { setLineId(v); setPending(null); }}>
                <SelectTrigger><SelectValue placeholder={t("toolsPickLine")} /></SelectTrigger>
                <SelectContent>
                  {lines.map((l) => <SelectItem key={l.phase_id} value={String(l.phase_id)}>{l.phase_name}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label>{t("toolsMachineNo")} ({t("optional")})</Label>
              <Input value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label>{t("toolsReturnRack")}</Label>
              <Select value={rackId} onValueChange={setRackId}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">{t("toolsKeepRack")}</SelectItem>
                  {racks.map((r) => <SelectItem key={r.id} value={String(r.id)}>{r.rack_code}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
          </div>
          {line && !pending && <div className="md:w-1/3"><ToolScan onTool={onTool} /></div>}
          {line && pending && (
            <PackPrompt key={pending.id} unit={pending} held={held}
              onConfirm={(dir, q) => move(pending, dir, q)} onCancel={() => setPending(null)} />
          )}
        </CardContent>
      </Card>
      <SessionTable rows={session.rows} onUndo={undo} />
      {line && (
        <Card>
          <CardHeader className="pb-2"><CardTitle className="text-base">{t("toolsOnLine")} · {line.phase_name}</CardTitle></CardHeader>
          <CardContent>
            {onLine === null ? <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
              : onLine.length === 0 ? <p className="text-sm text-muted-foreground">{t("toolsNoneOnLine")}</p>
              : <LineToolsTable tools={onLine} />}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function LineToolsTable({ tools }: Readonly<{ tools: ReturnableLineTool[] }>) {
  const { t } = useTranslation();
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{t("toolsLabel")}</TableHead>
          <TableHead>{t("accItemCode")}</TableHead>
          <TableHead>{t("toolsSerialNo")}</TableHead>
          <TableHead className="text-right">{t("quantity")}</TableHead>
          <TableHead>{t("toolsOutSince")}</TableHead>
          <TableHead className="text-right">{t("toolsDaysOut")}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {tools.map((tool) => (
          <TableRow key={tool.unit_id}>
            <TableCell className="font-mono">{tool.barcode}</TableCell>
            <TableCell>
              <div className="font-mono text-xs">{tool.item_code}</div>
              <div className="text-xs text-muted-foreground">{tool.item_description}</div>
            </TableCell>
            <TableCell>{tool.serial_no ?? "-"}</TableCell>
            <TableCell className="text-right tabular-nums">{fmtQty(tool.qty)} {tool.uom_code}</TableCell>
            <TableCell>{day(tool.since)}</TableCell>
            <TableCell className="text-right tabular-nums">{daysSince(tool.since)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function ByLine({ warehouseId }: Readonly<{ warehouseId: number }>) {
  const { t } = useTranslation();
  const [lines, setLines] = useState<ReturnableLineHoldings[] | null>(null);
  useEffect(() => {
    returnableToolApi.byLine(warehouseId).then(setLines).catch((e) => toast.error(errorText(e)));
  }, [warehouseId]);
  if (lines === null) return <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />;
  if (lines.length === 0) return <p className="text-sm text-muted-foreground">{t("toolsNoneOut")}</p>;
  return (
    <div className="space-y-4">
      {lines.map((line) => (
        <Card key={line.phase_id}>
          <CardHeader className="pb-2"><CardTitle className="text-base">{line.phase_name}</CardTitle></CardHeader>
          <CardContent>
            <LineToolsTable tools={line.tools} />
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

export function LostRetired({ warehouseId }: Readonly<{ warehouseId: number }>) {
  const { t } = useTranslation();
  const [rows, setRows] = useState<ReturnableRetired[] | null>(null);
  useEffect(() => {
    returnableToolApi.retired(warehouseId).then(setRows).catch((e) => toast.error(errorText(e)));
  }, [warehouseId]);
  if (rows === null) return <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />;
  if (rows.length === 0) return <p className="text-sm text-muted-foreground">{t("toolsNoneRetired")}</p>;
  return (
    <Card>
      <CardContent className="pt-6">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("accTypeDate")}</TableHead>
              <TableHead>{t("toolsLabel")}</TableHead>
              <TableHead>{t("accItemCode")}</TableHead>
              <TableHead>{t("toolsSerialNo")}</TableHead>
              <TableHead className="text-right">{t("quantity")}</TableHead>
              <TableHead>{t("toolsWhere")}</TableHead>
              <TableHead>{t("accInvReason")}</TableHead>
              <TableHead>{t("toolsRecordedBy")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => (
              <TableRow key={r.id}>
                <TableCell>{day(r.created_at)}</TableCell>
                <TableCell className="font-mono">{r.barcode}</TableCell>
                <TableCell>
                  <div className="font-mono text-xs">{r.item_code}</div>
                  <div className="text-xs text-muted-foreground">{r.item_description}</div>
                </TableCell>
                <TableCell>{r.serial_no ?? "-"}</TableCell>
                <TableCell className="text-right tabular-nums">{fmtQty(r.qty)} {r.uom_code}</TableCell>
                <TableCell>
                  {r.lost
                    ? <Badge variant="destructive">{t("toolsLostOn", { name: r.phase_name ?? "" })}</Badge>
                    : <Badge variant="outline">{t("toolsRetireFromStock")}</Badge>}
                </TableCell>
                <TableCell className="max-w-xs whitespace-normal">{r.reason}</TableCell>
                <TableCell>{r.created_by_name ?? r.created_by}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

const MOVE_LABEL: Record<ReturnableMovementType, "toolsMoveAdded" | "toolsMoveOut" | "toolsMoveIn" | "toolsMoveRetired"> = {
  added: "toolsMoveAdded", out: "toolsMoveOut", in: "toolsMoveIn", retired: "toolsMoveRetired",
};

export function HistoryButton({ unit }: Readonly<{ unit: ReturnableUnit }>) {
  const { t } = useTranslation();
  const [rows, setRows] = useState<ReturnableMovement[] | null>(null);
  const [open, setOpen] = useState(false);
  const show = () => {
    setOpen(true);
    setRows(null);
    returnableToolApi.history(unit.id).then(setRows).catch((e) => toast.error(errorText(e)));
  };
  return (
    <>
      <Button size="sm" variant="ghost" onClick={show} title={t("toolsHistory")}><History className="h-4 w-4" /></Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-3xl">
          <DialogHeader><DialogTitle>{t("toolsHistory")}: {unit.barcode} · {unit.item_code}</DialogTitle></DialogHeader>
          {rows === null ? <Loader2 className="h-5 w-5 animate-spin" /> : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("accTypeDate")}</TableHead>
                  <TableHead>{t("toolsKind")}</TableHead>
                  <TableHead className="text-right">{t("quantity")}</TableHead>
                  <TableHead>{t("toolsLine")}</TableHead>
                  <TableHead>{t("toolsMachineNo")} / {t("accInvReason")}</TableHead>
                  <TableHead>{t("toolsRecordedBy")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => (
                  <TableRow key={r.id}>
                    <TableCell>{new Date(r.created_at).toLocaleString()}</TableCell>
                    <TableCell>
                      {r.lost ? t("toolsLostOn", { name: r.phase_name ?? "" }) : t(MOVE_LABEL[r.movement_type])}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{fmtQty(r.qty)}</TableCell>
                    <TableCell>{r.phase_name ?? "-"}</TableCell>
                    <TableCell className="max-w-xs whitespace-normal">{r.reason ?? r.note ?? "-"}</TableCell>
                    <TableCell>{r.created_by_name ?? r.created_by}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}

/** Admin: retire from stock, or lost on a line that holds it. */
export function RetireButton({ unit, onDone }: Readonly<{ unit: ReturnableUnit; onDone: () => void }>) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [from, setFrom] = useState("stock");
  const [qty, setQty] = useState("1");
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const holder = unit.held_by.find((h) => String(h.phase_id) === from);
  const max = holder ? Number(holder.qty) : Number(unit.in_stock);
  const amount = unit.is_individual ? 1 : Number(qty);
  const ok = reason.trim() !== "" && Number.isInteger(amount) && amount >= 1 && amount <= max;
  if (Number(unit.owned) <= 0) return null;

  const save = async () => {
    setSaving(true);
    try {
      await returnableToolApi.retire(unit.id, {
        reason: reason.trim(), qty: unit.is_individual ? undefined : amount,
        lost_on_phase_id: holder ? holder.phase_id : null,
      });
      setOpen(false);
      onDone();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <Button size="sm" variant="ghost" className="text-destructive"
        onClick={() => { setFrom(unit.held_by.length && unit.is_individual ? String(unit.held_by[0].phase_id) : "stock"); setQty("1"); setReason(""); setOpen(true); }}>
        {t("toolsRetire")}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader><DialogTitle>{t("toolsRetireTitle", { label: unit.barcode })}</DialogTitle></DialogHeader>
          <div className="space-y-4">
            <div className="space-y-1.5">
              <Label>{t("toolsWhere")}</Label>
              <Select value={from} onValueChange={setFrom}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {Number(unit.in_stock) > 0 && <SelectItem value="stock">{t("toolsRetireFromStock")} ({fmtQty(unit.in_stock)})</SelectItem>}
                  {unit.held_by.map((h) => (
                    <SelectItem key={h.phase_id} value={String(h.phase_id)}>
                      {t("toolsLostOn", { name: h.phase_name })} ({fmtQty(h.qty)})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            {!unit.is_individual && (
              <div className="space-y-1.5">
                <Label>{t("quantity")} ({t("toolsMax")} {max})</Label>
                <Input type="number" min={1} max={max} step={1} value={qty} onChange={(e) => setQty(e.target.value)} />
              </div>
            )}
            <div className="space-y-1.5">
              <Label>{t("toolsRetireReason")} *</Label>
              <Input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
            </div>
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setOpen(false)}>{t("cancel")}</Button>
            <Button variant="destructive" disabled={!ok || saving} onClick={save}>{t("toolsRetire")}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
