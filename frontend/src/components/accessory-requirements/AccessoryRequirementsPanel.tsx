/**
 * Material Requests page, accessory mode (item 19).
 *
 * Shows the accessory requirement lines of job orders, which the planning
 * system (POMS) writes. Read only: nothing here creates or changes a line.
 * Per line: needed / issued / returned / used / remaining in the item's base
 * unit, worked out on the server from the stock ledger, and a status badge.
 * Lines are grouped under their job order. Clicking a line opens its issue
 * history (the ledger rows counted against it).
 *
 * Item 21: a Return button per job order with stock out opens Pack Operations
 * on its Return tab with the JO picked.
 * Item 20: each job order has an Issue button (starts an issue receipt,
 * then the scan page); over-issued lines are shown in red, and their reason
 * shows in the history; a second tab holds the shortage report.
 * Item 42 (until BOM integration): below the lines, what job orders got with
 * no requirement line (tracked only): issued / returned / out per item.
 */
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AlertTriangle, Loader2, PackageMinus, Undo2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ValueChips, fmtQty } from "@/components/accessory-items/AccessoryItemPicker";
import { NewIssueDialog, type PresetJobOrder } from "@/components/accessory-issue/NewIssueForm";
import AccessoryShortages from "@/components/accessory-requirements/AccessoryShortages";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useTranslation } from "@/hooks/useTranslation";
import {
  accessoryRequirementApi,
  type AccessoryRequirement, type RequirementEntry, type RequirementStatus, type TrackedItem,
} from "@/lib/api";
import type { TranslationKey } from "@/lib/translations";
import { toast } from "sonner";

const PAGE_SIZE = 50;

const STATUS: Record<RequirementStatus, { label: TranslationKey; style: string }> = {
  not_started: { label: "accReqNotStarted", style: "bg-muted text-muted-foreground border-border" },
  partly_issued: { label: "accReqPartly", style: "bg-amber-100 text-amber-800 border-amber-300" },
  fully_issued: { label: "accReqFull", style: "bg-green-100 text-green-800 border-green-300" },
  over_issued: { label: "accReqOver", style: "bg-red-100 text-red-800 border-red-300" },
};

const fmtDate = (iso: string) => new Date(iso).toLocaleString();

function StatusBadge({ status }: Readonly<{ status: RequirementStatus }>) {
  const { t } = useTranslation();
  const s = STATUS[status];
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium border whitespace-nowrap ${s.style}`}>
      {t(s.label)}
    </span>
  );
}

/** Item code, description, colour / size, variant values, other-client warning. */
function ItemCell({ r }: Readonly<{ r: AccessoryRequirement }>) {
  const { t } = useTranslation();
  const extra = [r.item_color, r.item_size].filter(Boolean).join(" · ");
  return (
    <div className="min-w-[14rem]">
      <div className="font-mono text-sm">{r.item_code}</div>
      <div className="text-sm">{r.item_description}{extra && <span className="text-muted-foreground"> · {extra}</span>}</div>
      <ValueChips values={r.value_lines} />
      {r.other_client && (
        <div className="mt-1 inline-flex items-center gap-1 text-xs text-red-700">
          <AlertTriangle className="h-3 w-3" /> {t("accReqOtherClient")}
        </div>
      )}
      {r.remarks && <div className="text-xs text-muted-foreground mt-0.5">{r.remarks}</div>}
    </div>
  );
}

function Qty({ value, unit, danger = false }: Readonly<{ value: string; unit: string; danger?: boolean }>) {
  return (
    <span dir="ltr" className={`whitespace-nowrap ${danger ? "text-red-700 font-medium" : ""}`}>
      {fmtQty(value)} <span className="text-xs text-muted-foreground">{unit}</span>
    </span>
  );
}

function HistoryDialog({ req, onClose }: Readonly<{ req: AccessoryRequirement | null; onClose: () => void }>) {
  const { t } = useTranslation();
  const [entries, setEntries] = useState<RequirementEntry[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!req) return;
    setLoading(true);
    accessoryRequirementApi.entries(req.id)
      .then(setEntries)
      .catch((e: Error) => toast.error(e.message))
      .finally(() => setLoading(false));
  }, [req]);

  return (
    <Dialog open={req !== null} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="max-w-4xl max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{t("accReqHistory")}</DialogTitle>
        </DialogHeader>
        {req && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="text-sm text-muted-foreground">{t("jobOrderNumber")}: <span className="font-medium text-foreground">{req.job_order_number}</span></div>
                <ItemCell r={req} />
              </div>
              <StatusBadge status={req.status} />
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-sm">
              {([
                ["accReqNeeded", req.qty_needed], ["accReqIssued", req.issued], ["accReqReturned", req.returned],
                ["accReqUsed", req.used], ["accReqRemaining", req.remaining],
              ] as [TranslationKey, string][]).map(([label, value]) => (
                <div key={label} className="rounded-md border px-3 py-2">
                  <div className="text-xs text-muted-foreground">{t(label)}</div>
                  <Qty value={value} unit={req.uom_code} danger={label === "accReqRemaining" && Number(value) < 0} />
                </div>
              ))}
            </div>
            {loading ? (
              <div className="py-6 text-center"><Loader2 className="h-5 w-5 animate-spin inline" /></div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t("accTypeDate")}</TableHead>
                    <TableHead>{t("accLineType")}</TableHead>
                    <TableHead>{t("accInvPack")}</TableHead>
                    <TableHead>{t("accIssueReceipt")}</TableHead>
                    <TableHead>{t("accInvFromTo")}</TableHead>
                    <TableHead className="text-right">{t("accInvChange")}</TableHead>
                    <TableHead>{t("accInvReason")}</TableHead>
                    <TableHead>{t("accInvBy")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {entries.length === 0 && (
                    <TableRow><TableCell colSpan={8} className="text-center text-muted-foreground py-6">—</TableCell></TableRow>
                  )}
                  {entries.map((e) => (
                    <TableRow
                      key={e.id}
                      className={e.is_reversed || e.reversal_of !== null ? "text-muted-foreground"
                        : e.over_issue_reason ? "bg-red-50 hover:bg-red-100/70 dark:bg-red-950/30" : undefined}
                    >
                      <TableCell className="whitespace-nowrap">{fmtDate(e.created_at)}</TableCell>
                      <TableCell>
                        {t(`accEntry_${e.entry_type}` as TranslationKey)}
                        {e.is_reversed && <Badge variant="outline" className="ml-2 rtl:ml-0 rtl:mr-2">{t("accInvReversed")}</Badge>}
                      </TableCell>
                      <TableCell className="font-mono">{e.pack_id}</TableCell>
                      <TableCell>
                        {e.internal_receipt_id !== null
                          ? <Link to={`/receipts/internal/${e.internal_receipt_id}`} className="text-primary hover:underline">#{e.internal_receipt_id}</Link>
                          : ""}
                      </TableCell>
                      <TableCell>{e.location_name ?? ""}</TableCell>
                      <TableCell className="text-right" dir="ltr">
                        {Number(e.qty_delta) > 0 ? "+" : ""}{fmtQty(e.qty_delta)}
                      </TableCell>
                      <TableCell>
                        {e.reason ?? ""}
                        {e.over_issue_reason && (
                          <span className="inline-flex items-start gap-1 text-red-700">
                            <AlertTriangle className="h-3 w-3 mt-0.5 shrink-0" />
                            <span><span className="font-medium">{t("accReqOver")}:</span> {e.over_issue_reason}</span>
                          </span>
                        )}
                      </TableCell>
                      <TableCell>{e.created_by_name ?? e.created_by}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function RequirementLines({ warehouseId }: Readonly<{ warehouseId: number | null }>) {
  const { t } = useTranslation();
  const { can } = useCurrentUser();
  const canIssue = can("issue_accessories") && can("create_receipts");
  const canReturn = can("issue_accessories");
  const [issueFor, setIssueFor] = useState<PresetJobOrder | null>(null);
  const [rows, setRows] = useState<AccessoryRequirement[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  // Dashboard links (item 24): ?search=<JO number>, ?issue=<JO id>&jo=<JO number> opens its issue
  const [searchParams, setSearchParams] = useSearchParams();
  const [search, setSearch] = useState(() => searchParams.get("search") ?? "");
  const [query, setQuery] = useState(() => (searchParams.get("search") ?? "").trim());
  const [status, setStatus] = useState<RequirementStatus | "all">("all");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<AccessoryRequirement | null>(null);

  // Opened from the dashboard's Issue button: open that JO's issue once, then drop the link params
  useEffect(() => {
    const jo = Number(searchParams.get("issue"));
    if (!jo || !canIssue) return;
    setIssueFor({ job_order_id: jo, job_order_number: searchParams.get("jo") ?? `#${jo}` });
    setSearchParams((prev) => { prev.delete("issue"); prev.delete("jo"); return prev; }, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Wait until typing stops before asking the server
  useEffect(() => {
    const id = setTimeout(() => { setQuery(search.trim()); setPage(1); }, 300);
    return () => clearTimeout(id);
  }, [search]);

  useEffect(() => {
    setLoading(true);
    accessoryRequirementApi.list({
      ...(warehouseId ? { warehouse_id: warehouseId } : {}),
      ...(query ? { search: query } : {}),
      ...(status === "all" ? {} : { status }),
      limit: PAGE_SIZE,
      offset: (page - 1) * PAGE_SIZE,
    })
      .then((r) => { setRows(r.items); setTotal(r.total); })
      .catch((e: Error) => toast.error(e.message))
      .finally(() => setLoading(false));
  }, [warehouseId, query, status, page]);

  // Rows come sorted by job order, so one pass groups them
  const groups: { key: number; number: string; client: string | null; rows: AccessoryRequirement[] }[] = [];
  for (const r of rows) {
    const last = groups.at(-1);
    if (last?.key === r.job_order_id) last.rows.push(r);
    else groups.push({ key: r.job_order_id, number: r.job_order_number, client: r.job_order_client_name, rows: [r] });
  }
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const from = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const to = Math.min(page * PAGE_SIZE, total);

  return (
    <div className="space-y-4">
      <div className="flex gap-3 flex-wrap">
        <Input placeholder={t("accReqSearch")} value={search} onChange={(e) => setSearch(e.target.value)} className="w-64" />
        <Select value={status} onValueChange={(v) => { setStatus(v as RequirementStatus | "all"); setPage(1); }}>
          <SelectTrigger className="w-44"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{t("allStatuses")}</SelectItem>
            {(Object.keys(STATUS) as RequirementStatus[]).map((s) => (
              <SelectItem key={s} value={s}>{t(STATUS[s].label)}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("accItemCode")}</TableHead>
                <TableHead className="text-right">{t("accReqNeeded")}</TableHead>
                <TableHead className="text-right">{t("accReqIssued")}</TableHead>
                <TableHead className="text-right">{t("accReqReturned")}</TableHead>
                <TableHead className="text-right">{t("accReqUsed")}</TableHead>
                <TableHead className="text-right">{t("accReqRemaining")}</TableHead>
                <TableHead>{t("status")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loading && (
                <TableRow><TableCell colSpan={7} className="text-center py-8"><Loader2 className="h-5 w-5 animate-spin inline" /></TableCell></TableRow>
              )}
              {!loading && rows.length === 0 && (
                <TableRow><TableCell colSpan={7} className="text-center text-muted-foreground py-8">{t("accReqEmpty")}</TableCell></TableRow>
              )}
              {!loading && groups.map((g) => [
                <TableRow key={`jo-${g.key}`} className="bg-muted/50 hover:bg-muted/50">
                  <TableCell colSpan={7} className="py-2 font-medium">
                    <div className="flex items-center justify-between gap-2">
                      <span>{g.number}{g.client && <span className="text-muted-foreground font-normal"> · {g.client}</span>}</span>
                      <div className="flex gap-2">
                        {canReturn && warehouseId !== null && g.rows.some((r) => Number(r.issued) > Number(r.returned)) && (
                          <Button size="sm" variant="outline" asChild>
                            <Link to={`/pack-operations?warehouse=${warehouseId}&tab=return&jo=${g.key}`}>
                              <Undo2 className="h-4 w-4 mr-1.5 rtl:mr-0 rtl:ml-1.5" />{t("opsReturnButton")}
                            </Link>
                          </Button>
                        )}
                        {canIssue && warehouseId !== null && (
                          <Button size="sm" variant="outline" onClick={() => setIssueFor({ job_order_id: g.key, job_order_number: g.number })}>
                            <PackageMinus className="h-4 w-4 mr-1.5 rtl:mr-0 rtl:ml-1.5" />{t("accIssueAction")}
                          </Button>
                        )}
                      </div>
                    </div>
                  </TableCell>
                </TableRow>,
                ...g.rows.map((r) => (
                  <TableRow
                    key={r.id}
                    className={`cursor-pointer ${r.status === "over_issued" ? "bg-red-50 hover:bg-red-100/70 dark:bg-red-950/30" : ""}`}
                    onClick={() => setOpen(r)}
                  >
                    <TableCell><ItemCell r={r} /></TableCell>
                    <TableCell className="text-right"><Qty value={r.qty_needed} unit={r.uom_code} /></TableCell>
                    <TableCell className="text-right"><Qty value={r.issued} unit={r.uom_code} /></TableCell>
                    <TableCell className="text-right"><Qty value={r.returned} unit={r.uom_code} /></TableCell>
                    <TableCell className="text-right"><Qty value={r.used} unit={r.uom_code} /></TableCell>
                    <TableCell className="text-right"><Qty value={r.remaining} unit={r.uom_code} danger={Number(r.remaining) < 0} /></TableCell>
                    <TableCell><StatusBadge status={r.status} /></TableCell>
                  </TableRow>
                )),
              ])}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {total > 0 && (
        <div className="flex items-center justify-between text-sm">
          <span className="text-muted-foreground">{t("paginationShowing", { from, to, total })}</span>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t("previousPage")}</Button>
            <Button variant="outline" size="sm" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>{t("nextPage")}</Button>
          </div>
        </div>
      )}

      {status === "all" && (
        <TrackedSection query={query} warehouseId={warehouseId} canIssue={canIssue} canReturn={canReturn}
          onIssue={(jo) => setIssueFor(jo)} />
      )}

      <HistoryDialog req={open} onClose={() => setOpen(null)} />
      <NewIssueDialog warehouseId={warehouseId} jobOrder={issueFor} onClose={() => setIssueFor(null)} />
    </div>
  );
}

export default function AccessoryRequirementsPanel({ warehouseId }: Readonly<{ warehouseId: number | null }>) {
  const { t } = useTranslation();
  const [searchParams] = useSearchParams(); // ?tab=shortages (dashboard link)
  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold">{t("accReqTitle")}</h2>
        <p className="text-sm text-muted-foreground">{t("accReqReadOnly")}</p>
      </div>
      <Tabs defaultValue={searchParams.get("tab") === "shortages" ? "shortages" : "lines"}>
        <TabsList>
          <TabsTrigger value="lines">{t("accReqTabLines")}</TabsTrigger>
          <TabsTrigger value="shortages">{t("accShortageTab")}</TabsTrigger>
        </TabsList>
        <TabsContent value="lines"><RequirementLines warehouseId={warehouseId} /></TabsContent>
        <TabsContent value="shortages"><AccessoryShortages warehouseId={warehouseId} /></TabsContent>
      </Tabs>
    </div>
  );
}

// ─── Item 42: issued with no requirement line (tracked only) ─────────────────

function TrackedSection({ query, warehouseId, canIssue, canReturn, onIssue }: Readonly<{
  query: string; warehouseId: number | null; canIssue: boolean; canReturn: boolean;
  onIssue: (jo: PresetJobOrder) => void;
}>) {
  const { t } = useTranslation();
  const [rows, setRows] = useState<TrackedItem[] | null>(null);

  useEffect(() => {
    setRows(null);
    accessoryRequirementApi.tracked({ search: query })
      .then(setRows)
      .catch((e: Error) => { setRows([]); toast.error(e.message); });
  }, [query]);

  if (!rows || rows.length === 0) return null;
  const groups: { key: number; number: string; client: string | null; rows: TrackedItem[] }[] = [];
  for (const r of rows) {
    const last = groups.at(-1);
    if (last?.key === r.job_order_id) last.rows.push(r);
    else groups.push({ key: r.job_order_id, number: r.job_order_number, client: r.client_name, rows: [r] });
  }

  return (
    <Card>
      <CardContent className="p-0 overflow-x-auto">
        <div className="px-4 pt-4 pb-2">
          <h3 className="text-base font-semibold">{t("joTrackedTitle")}</h3>
          <p className="text-xs text-muted-foreground">{t("joTrackedOnly")}</p>
        </div>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("accItemCode")}</TableHead>
              <TableHead className="text-right">{t("accReqNeeded")}</TableHead>
              <TableHead className="text-right">{t("accReqIssued")}</TableHead>
              <TableHead className="text-right">{t("accReqReturned")}</TableHead>
              <TableHead className="text-right">{t("joOut")}</TableHead>
              <TableHead className="text-right">{t("joPending")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {groups.map((g) => [
              <TableRow key={`tjo-${g.key}`} className="bg-muted/50 hover:bg-muted/50">
                <TableCell colSpan={6} className="py-2 font-medium">
                  <div className="flex items-center justify-between gap-2">
                    <span>{g.number}{g.client && <span className="text-muted-foreground font-normal"> · {g.client}</span>}</span>
                    <div className="flex gap-2">
                      {canReturn && warehouseId !== null && g.rows.some((r) => Number(r.out) > 0) && (
                        <Button size="sm" variant="outline" asChild>
                          <Link to={`/pack-operations?warehouse=${warehouseId}&tab=return&jo=${g.key}`}>
                            <Undo2 className="h-4 w-4 mr-1.5 rtl:mr-0 rtl:ml-1.5" />{t("opsReturnButton")}
                          </Link>
                        </Button>
                      )}
                      {canIssue && warehouseId !== null && (
                        <Button size="sm" variant="outline" onClick={() => onIssue({ job_order_id: g.key, job_order_number: g.number })}>
                          <PackageMinus className="h-4 w-4 mr-1.5 rtl:mr-0 rtl:ml-1.5" />{t("accIssueAction")}
                        </Button>
                      )}
                    </div>
                  </div>
                </TableCell>
              </TableRow>,
              ...g.rows.map((r) => (
                <TableRow key={`t-${r.job_order_id}-${r.accessory_item_id}`}>
                  <TableCell>
                    <div className="font-mono text-sm">{r.item_code}</div>
                    <div className="text-xs text-muted-foreground">{r.item_description}</div>
                  </TableCell>
                  <TableCell className="text-right text-muted-foreground">—</TableCell>
                  <TableCell className="text-right"><Qty value={r.issued} unit={r.uom_code} /></TableCell>
                  <TableCell className="text-right"><Qty value={r.returned} unit={r.uom_code} /></TableCell>
                  <TableCell className="text-right"><Qty value={r.out} unit={r.uom_code} /></TableCell>
                  <TableCell className="text-right">{Number(r.pending) > 0 ? <Qty value={r.pending} unit={r.uom_code} /> : "—"}</TableCell>
                </TableRow>
              )),
            ])}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}
