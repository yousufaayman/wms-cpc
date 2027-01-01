/**
 * RMG Data → UPCs: search, add, correct, import from Excel.
 *
 * Each style + color + size of a client has one active UPC. Adding another
 * one makes the previous one old (the form says so first). "Correct" is only
 * for a typing mistake: it changes the saved UPC itself.
 */
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, FileUp, Pencil, Plus } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Combobox, MultiCombobox } from "@/components/Combobox";
import { ItemPager } from "@/components/accessory-items/ItemFilters";
import { rmgDataApi, type RmgLists, type RmgOption, type SkuUpc } from "@/lib/api";
import { useTranslation } from "@/hooks/useTranslation";
import { UpcImportDialog } from "./UpcImportDialog";
import { errorText, toCombo } from "./shared";

const PAGE_SIZE = 50;

interface Form {
  editing: SkuUpc | null;
  client: number | null;
  style: number | null;
  color: number | null;
  size: number | null;
  upc: string;
}

export function UpcTab({ lists, clients }: Readonly<{ lists: RmgLists; clients: RmgOption[] }>) {
  const { t } = useTranslation();
  const [client, setClient] = useState<number | null>(null);
  const [search, setSearch] = useState("");
  const [includeOld, setIncludeOld] = useState(false);
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState<SkuUpc[]>([]);
  const [total, setTotal] = useState(0);
  const [form, setForm] = useState<Form | null>(null);
  const [current, setCurrent] = useState<SkuUpc | null>(null);
  const [saving, setSaving] = useState(false);
  const [importing, setImporting] = useState(false);
  const [version, setVersion] = useState(0); // +1 = load the list again

  useEffect(() => {
    let stale = false;
    const timer = setTimeout(async () => {
      try {
        const r = await rmgDataApi.upcs({
          client_id: client ?? undefined, q: search.trim(), include_old: includeOld,
          skip: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE,
        });
        if (!stale) { setRows(r.items); setTotal(r.total); }
      } catch (e) {
        if (!stale) toast.error(errorText(e, t));
      }
    }, 250);
    return () => { stale = true; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client, search, includeOld, page, version]);

  // The UPC the chosen item has now, to warn before replacing it.
  const { client: fClient, style: fStyle, color: fColor, size: fSize } = form ?? { client: null, style: null, color: null, size: null };
  useEffect(() => {
    setCurrent(null);
    if (fClient === null || fStyle === null || fColor === null || fSize === null) return;
    let stale = false;
    rmgDataApi.upcs({ client_id: fClient, style_id: fStyle, color_id: fColor, size_id: fSize })
      .then((r) => { if (!stale) setCurrent(r.items[0] ?? null); })
      .catch(() => undefined); // only a hint; saving still checks
    return () => { stale = true; };
  }, [fClient, fStyle, fColor, fSize]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const openForm = (editing: SkuUpc | null) => setForm(editing
    ? { editing, client: editing.client_id, style: editing.style_id, color: editing.color_id, size: editing.size_id, upc: editing.upc }
    : { editing, client, style: null, color: null, size: null, upc: "" });

  const complete = !!form && form.client !== null && form.style !== null && form.color !== null
    && form.size !== null && form.upc.trim() !== "";
  // An old UPC that is corrected stays old, so it replaces nothing.
  const replaces = current && form && current.id !== form.editing?.id && form.editing?.active !== false
    && current.upc !== form.upc.trim() ? current : null;

  const save = async () => {
    if (!form || !complete) return;
    setSaving(true);
    try {
      const data = { style_id: form.style!, color_id: form.color!, size_id: form.size!, upc: form.upc };
      const saved = form.editing
        ? await rmgDataApi.correctUpc(form.editing.id, data)
        : await rmgDataApi.addUpc({ ...data, client_id: form.client! });
      if (saved.check_digit_ok) toast.success(t("accSaved"));
      else toast.warning(`${t("accSaved")}. ${t("rmgCheckDigit")}: ${saved.upc}`);
      setForm(null);
      reload();
    } catch (e) {
      toast.error(errorText(e, t));
    } finally {
      setSaving(false);
    }
  };

  const picker = (label: string, field: "client" | "style" | "color" | "size", options: RmgOption[], disabled = false) => (
    <div className="space-y-2">
      <Label>{label}</Label>
      <Combobox items={toCombo(options)} value={form?.[field] ?? null} disabled={disabled} placeholder={label}
        onSelect={(id) => setForm((f) => f && { ...f, [field]: id })} />
    </div>
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="w-full sm:w-56">
          <MultiCombobox items={toCombo(clients)} value={client === null ? [] : [client]} allLabel={t("allClients")}
            onChange={(ids) => { setClient(ids.at(-1) ?? null); setPage(1); }} />
        </div>
        <Input className="w-full sm:w-64" placeholder={t("search")} value={search}
          onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        <div className="flex items-center gap-2">
          <Switch id="upc-old" checked={includeOld} onCheckedChange={(v) => { setIncludeOld(v); setPage(1); }} />
          <Label htmlFor="upc-old">{t("rmgShowOldUpcs")}</Label>
        </div>
        <div className="flex gap-2 sm:ms-auto">
          <Button variant="outline" onClick={() => setImporting(true)}>
            <FileUp className="me-2 h-4 w-4" />{t("accImportExcel")}
          </Button>
          <Button onClick={() => openForm(null)}><Plus className="me-2 h-4 w-4" />{t("rmgAddUpc")}</Button>
        </div>
      </div>

      <div className="border rounded-md overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("client")}</TableHead>
              <TableHead>{t("rmgStyle")}</TableHead>
              <TableHead>{t("color")}</TableHead>
              <TableHead>{t("accSize")}</TableHead>
              <TableHead>UPC</TableHead>
              <TableHead>{t("status")}</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((u) => (
              <TableRow key={u.id} className={u.active ? undefined : "text-muted-foreground"}>
                <TableCell>{u.client_name}</TableCell>
                <TableCell>{u.style_name}</TableCell>
                <TableCell>{u.color_name}</TableCell>
                <TableCell>{u.size_name}</TableCell>
                <TableCell className="font-mono" dir="ltr">{u.upc}</TableCell>
                <TableCell>
                  <div className="flex items-center gap-2">
                    <Badge variant={u.active ? "outline" : "secondary"}>{t(u.active ? "rmgActiveUpc" : "rmgOldUpc")}</Badge>
                    {!u.check_digit_ok && (
                      <span className="flex items-center gap-1 text-xs text-amber-600 dark:text-amber-400">
                        <AlertTriangle className="h-3.5 w-3.5" />{t("rmgCheckDigit")}
                      </span>
                    )}
                  </div>
                </TableCell>
                <TableCell className="text-end">
                  <Button variant="ghost" size="icon" aria-label={t("rmgCorrectUpc")} title={t("rmgCorrectUpc")} onClick={() => openForm(u)}>
                    <Pencil className="h-4 w-4" />
                  </Button>
                </TableCell>
              </TableRow>
            ))}
            {rows.length === 0 && (
              <TableRow><TableCell colSpan={7} className="text-center text-muted-foreground py-8">{t("noResults")}</TableCell></TableRow>
            )}
          </TableBody>
        </Table>
      </div>
      <ItemPager page={page} pageSize={PAGE_SIZE} total={total} onPage={setPage} />

      <Dialog open={!!form} onOpenChange={(o) => { if (!o) setForm(null); }}>
        <DialogContent className="max-h-[90vh] overflow-y-auto">
          <DialogHeader><DialogTitle>{t(form?.editing ? "rmgCorrectUpc" : "rmgAddUpc")}</DialogTitle></DialogHeader>
          {form && (
            <div className="space-y-4">
              {picker(t("client"), "client", clients, !!form.editing)}
              {picker(t("rmgStyle"), "style", lists.styles)}
              {picker(t("color"), "color", lists.colors)}
              {picker(t("accSize"), "size", lists.sizes)}
              <div className="space-y-2">
                <Label htmlFor="upc">UPC</Label>
                <Input id="upc" dir="ltr" inputMode="numeric" className="font-mono" value={form.upc}
                  onChange={(e) => setForm({ ...form, upc: e.target.value })}
                  onKeyDown={(e) => { if (e.key === "Enter") save(); }} />
              </div>
              {replaces && (
                <p className="flex items-center gap-2 text-sm text-amber-600 dark:text-amber-400">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  <span>{t("rmgReplacesUpc")}: <span className="font-mono" dir="ltr">{replaces.upc}</span></span>
                </p>
              )}
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setForm(null)}>{t("cancel")}</Button>
                <Button onClick={save} disabled={!complete || saving}>{t("saveChanges")}</Button>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      <UpcImportDialog open={importing} onOpenChange={setImporting} lists={lists} clients={clients}
        defaultClient={client} onImported={reload} />
    </div>
  );
}
