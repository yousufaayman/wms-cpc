/**
 * Warehouse management (admin only): create, rename, change type, delete.
 *
 * Opened from the "Warehouse Management" button on the warehouse picker.
 * Each row shows the warehouse's type, how many racks it has and whether it
 * is in use (racks, rolls, packs, receipts, ... point at it). A warehouse in
 * use can be renamed, but it can't change type or be deleted: its stock and
 * documents would end up in the wrong kind of warehouse, or lose their
 * warehouse. The server checks the same rules, so its message wins.
 * An Accessory / RMG warehouse can only be created while its feature is switched on.
 */
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, Layout, Loader2, Pencil, Plus, Trash2, Warehouse as WarehouseIcon } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import PageTransition from "@/components/PageTransition";
import LanguageToggle from "@/components/LanguageToggle";
import { useFeatures } from "@/hooks/useFeatures";
import { useTranslation } from "@/hooks/useTranslation";
import { warehouseApi, type WarehouseAdminRow, type WarehouseType } from "@/lib/api";
import type { TranslationKey } from "@/lib/translations";
import { WAREHOUSE_TYPE_LABEL } from "@/lib/warehouseTypeLabels";

/** What uses a warehouse, as the server names it → its label. */
const USAGE_LABEL: Record<string, TranslationKey> = {
  racks: "whUseRacks",
  dyed_rolls: "whUseDyedRolls",
  undyed_rolls: "whUseUndyedRolls",
  packs: "whUsePacks",
  cartons: "whUseCartons",
  tools: "whUseTools",
  supplier_receipts: "whUseSupplierReceipts",
  internal_receipts: "whUseInternalReceipts",
  external_receipts: "whUseExternalReceipts",
  expected_deliveries: "whUseExpectedDeliveries",
  needle_exchanges: "whUseNeedleExchanges",
  stock_counts: "whUseStockCounts",
};

/** The dialog: a new warehouse (`row` null) or an existing one. */
type Editing = { row: WarehouseAdminRow | null; name: string; type: WarehouseType };

export default function WarehouseManagement() {
  const navigate = useNavigate();
  const { t } = useTranslation();
  const { accessories, rmg } = useFeatures();
  const [rows, setRows] = useState<WarehouseAdminRow[] | null>(null);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [deleting, setDeleting] = useState<WarehouseAdminRow | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => {
    warehouseApi.manage().then(setRows).catch((e: Error) => { setRows([]); toast.error(e.message); });
  }, []);
  useEffect(load, [load]);

  const usageText = (row: WarehouseAdminRow) =>
    Object.entries(row.usage).map(([key, n]) => `${n} ${USAGE_LABEL[key] ? t(USAGE_LABEL[key]) : key}`).join(t("commaSeparator"));

  // Accessory / RMG only while their feature is on (an existing warehouse keeps its type).
  const types = (current: WarehouseType | null): WarehouseType[] =>
    (["Fabric", "Accessory", "RMG"] as WarehouseType[]).filter((x) =>
      x === current || (x === "Accessory" ? accessories : x === "RMG" ? rmg : true));

  const save = async () => {
    if (!editing || !editing.name.trim()) return;
    setSaving(true);
    try {
      if (editing.row) {
        await warehouseApi.update(editing.row.id, {
          name: editing.name.trim(),
          ...(editing.type !== editing.row.type ? { type: editing.type } : {}),
        });
        toast.success(t("whSaved"));
      } else {
        await warehouseApi.create({ name: editing.name.trim(), type: editing.type });
        toast.success(t("whCreated"));
      }
      setEditing(null);
      load();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!deleting) return;
    try {
      await warehouseApi.delete(deleting.id);
      toast.success(t("whDeleted"));
      load();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setDeleting(null);
    }
  };

  return (
    <PageTransition>
      <div className="min-h-screen bg-background">
        <div className="max-w-5xl mx-auto px-4 py-8">
          <div className="flex items-center justify-between mb-8">
            <Button variant="ghost" onClick={() => navigate("/warehouses")}>
              <ArrowLeft className="mr-2 h-4 w-4 rtl:mr-0 rtl:ml-2 rtl:rotate-180" />
              {t("backToWarehouses")}
            </Button>
            <LanguageToggle />
          </div>

          <h1 className="mb-6 flex items-center gap-2 text-3xl font-bold tracking-tight">
            <WarehouseIcon className="h-7 w-7 text-primary" />
            {t("warehouseManagement")}
          </h1>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between space-y-0">
              <CardTitle>{t("whWarehouses")}</CardTitle>
              <Button size="sm" onClick={() => setEditing({ row: null, name: "", type: "Fabric" })}>
                <Plus className="mr-2 h-4 w-4 rtl:mr-0 rtl:ml-2" />{t("whNew")}
              </Button>
            </CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t("whName")}</TableHead>
                    <TableHead>{t("whType")}</TableHead>
                    <TableHead className="text-right">{t("whRacks")}</TableHead>
                    <TableHead>{t("status")}</TableHead>
                    <TableHead />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows === null && (
                    <TableRow><TableCell colSpan={5} className="py-8 text-center"><Loader2 className="inline h-5 w-5 animate-spin" /></TableCell></TableRow>
                  )}
                  {rows?.map((row) => (
                    <TableRow key={row.id}>
                      <TableCell className="font-medium">{row.name}</TableCell>
                      <TableCell><Badge variant="outline">{t(WAREHOUSE_TYPE_LABEL[row.type])}</Badge></TableCell>
                      <TableCell className="text-right" dir="ltr">{row.racks}</TableCell>
                      <TableCell>
                        {row.in_use
                          ? <div><Badge variant="secondary">{t("whInUse")}</Badge><div className="mt-1 text-xs text-muted-foreground">{usageText(row)}</div></div>
                          : <Badge variant="outline" className="text-muted-foreground">{t("whNotInUse")}</Badge>}
                      </TableCell>
                      <TableCell>
                        <div className="flex justify-end gap-1">
                          <Button variant="ghost" size="sm" title={t("whRacks")}
                            onClick={() => navigate(`/manage-racks?warehouse=${row.id}`)}>
                            <Layout className="h-4 w-4" />
                          </Button>
                          <Button variant="ghost" size="sm" title={t("whEdit")}
                            onClick={() => setEditing({ row, name: row.name, type: row.type })}>
                            <Pencil className="h-4 w-4" />
                          </Button>
                          <Button variant="ghost" size="sm" disabled={row.in_use}
                            title={row.in_use ? t("whInUseHint", { what: usageText(row) }) : t("delete")}
                            onClick={() => setDeleting(row)}>
                            <Trash2 className="h-4 w-4" />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </div>
      </div>

      <Dialog open={editing !== null} onOpenChange={(open) => { if (!open) setEditing(null); }}>
        <DialogContent className="max-w-md">
          {editing && <>
            <DialogHeader>
              <DialogTitle>{editing.row ? t("whEdit") : t("whNew")}</DialogTitle>
            </DialogHeader>
            <div className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="wh-name">{t("whName")}</Label>
                <Input id="wh-name" maxLength={100} value={editing.name} autoFocus
                  onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                  onKeyDown={(e) => e.key === "Enter" && save()} />
              </div>
              <div className="space-y-1.5">
                <Label>{t("whType")}</Label>
                <Select value={editing.type} disabled={!!editing.row?.in_use}
                  onValueChange={(v) => setEditing({ ...editing, type: v as WarehouseType })}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {types(editing.row?.type ?? null).map((x) => (
                      <SelectItem key={x} value={x}>{t(WAREHOUSE_TYPE_LABEL[x])}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                {editing.row?.in_use && (
                  <p className="text-xs text-muted-foreground">{t("whInUseHint", { what: usageText(editing.row) })}</p>
                )}
              </div>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setEditing(null)}>{t("cancel")}</Button>
              <Button onClick={save} disabled={saving || !editing.name.trim()}>
                {saving && <Loader2 className="mr-2 h-4 w-4 animate-spin rtl:mr-0 rtl:ml-2" />}
                {editing.row ? t("saveChanges") : t("whNew")}
              </Button>
            </DialogFooter>
          </>}
        </DialogContent>
      </Dialog>

      <AlertDialog open={deleting !== null} onOpenChange={(open) => { if (!open) setDeleting(null); }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("whDeleteTitle", { name: deleting?.name ?? "" })}</AlertDialogTitle>
            <AlertDialogDescription>{t("whDeleteHint")}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("cancel")}</AlertDialogCancel>
            <AlertDialogAction onClick={remove}>{t("delete")}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </PageTransition>
  );
}
