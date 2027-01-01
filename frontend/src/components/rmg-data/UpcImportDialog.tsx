/**
 * Import one client's UPCs from Excel.
 *
 * 1. Pick the client, download the blank sheet, upload it filled in. The
 *    server checks every row and saves nothing.
 * 2. Names we don't have ("NAVY") are listed once each: pick the matching
 *    style, color or size of ours and the rows are checked again. Nothing is
 *    ever created from the sheet.
 * 3. Import: only when no row has an error. Every row is saved or none.
 *
 * Rules: `backend/crud/sku_upc_import.py`.
 */
import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Download, Loader2, Upload, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Combobox } from "@/components/Combobox";
import {
  rmgDataApi,
  type RmgLists, type RmgOption, type UpcImportIn, type UpcImportMessage, type UpcImportResult,
  type UpcMatches, type UpcNameField,
} from "@/lib/api";
import type { TranslationKey } from "@/lib/translations";
import { useTranslation } from "@/hooks/useTranslation";
import { errorText, toCombo } from "./shared";

const FIELD_LABEL: Record<UpcNameField | "upc", TranslationKey> = {
  style: "rmgStyle", color: "color", size: "accSize", upc: "rmgUpc",
};
const NO_MATCHES: UpcMatches = { style: {}, color: {}, size: {} };
const MAX_SHOWN = 200; // rows with problems come first, so the rest are fine

export function UpcImportDialog({ open, onOpenChange, lists, clients, defaultClient, onImported }: Readonly<{
  open: boolean;
  onOpenChange: (open: boolean) => void;
  lists: RmgLists;
  clients: RmgOption[];
  defaultClient: number | null;
  onImported: () => void;
}>) {
  const { t, language } = useTranslation();
  const [client, setClient] = useState<number | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<UpcImportResult | null>(null);
  const [matches, setMatches] = useState<UpcMatches>(NO_MATCHES);
  const [unknown, setUnknown] = useState<{ field: UpcNameField; name: string }[]>([]);
  const [busy, setBusy] = useState(false);

  const clear = () => { setResult(null); setMatches(NO_MATCHES); setUnknown([]); };

  useEffect(() => {
    if (open) setClient(defaultClient);
    else { setFile(null); clear(); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    try {
      await action();
    } catch (e) {
      toast.error(errorText(e, t));
    } finally {
      setBusy(false);
    }
  };

  const read = () => run(async () => {
    if (!file || client === null) return;
    clear();
    const r = await rmgDataApi.readUpcSheet(client, file);
    const names = new Map<string, { field: UpcNameField; name: string }>();
    r.rows.forEach((row) => row.errors.forEach((e) => {
      if (e.code === "unknown" && e.field && e.field !== "upc" && e.value)
        names.set(`${e.field}:${e.value.toLowerCase()}`, { field: e.field, name: e.value });
    }));
    setUnknown([...names.values()]);
    setResult(r);
  });

  const body = (m: UpcMatches): UpcImportIn => ({
    client_id: client!,
    rows: result!.rows.map(({ row, style, color, size, upc }) => ({ row, style, color, size, upc })),
    matches: m,
  });

  const match = (field: UpcNameField, name: string, id: number) => run(async () => {
    const next = { ...matches, [field]: { ...matches[field], [name]: id } };
    setMatches(next);
    setResult(await rmgDataApi.checkUpcRows(body(next)));
  });

  const confirm = () => run(async () => {
    const { imported } = await rmgDataApi.importUpcRows(body(matches));
    toast.success(t("rmgUpcsImported", { n: imported }));
    onImported();
    onOpenChange(false);
  });

  const message = (m: UpcImportMessage): string => {
    const field = m.field ? t(FIELD_LABEL[m.field]) : "";
    switch (m.code) {
      case "required": return t("accImportRequired", { field });
      case "unknown": return t("accImportUnknown", { field, value: m.value });
      case "bad_upc": return t("rmgBadUpc");
      case "upc_taken": return t("rmgUpcTaken");
      case "repeated": return `${t("rmgRowRepeated")} (${t("accImportRow")} ${m.row})`;
      case "zero_restored": return t("rmgZeroRestored");
      case "check_digit": return t("rmgCheckDigit");
      case "replaces": return `${t("rmgReplacesUpc")}: ${m.value}`;
    }
  };

  const shown = useMemo(() => {
    const weight = (r: UpcImportResult["rows"][number]) => (r.errors.length ? 0 : r.warnings.length ? 1 : 2);
    return [...(result?.rows ?? [])].sort((a, b) => weight(a) - weight(b) || a.row - b.row);
  }, [result]);
  const options: Record<UpcNameField, RmgOption[]> = { style: lists.styles, color: lists.colors, size: lists.sizes };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-5xl max-h-[90vh] overflow-y-auto">
        <DialogHeader><DialogTitle>{t("accImportExcel")}</DialogTitle></DialogHeader>
        <div className="space-y-4">
          <div className="grid gap-3 md:grid-cols-[14rem_1fr_auto_auto] md:items-end">
            <div className="space-y-1">
              <Label>{t("client")}</Label>
              <Combobox items={toCombo(clients)} value={client} placeholder={t("selectClient")} disabled={busy}
                onSelect={(id) => { setClient(id); clear(); }} />
            </div>
            <div className="space-y-1 min-w-0">
              <Label htmlFor="upc-file">{t("accImportUpload")}</Label>
              <Input id="upc-file" type="file" accept=".xlsx" disabled={busy}
                onChange={(e) => { setFile(e.target.files?.[0] ?? null); clear(); }} />
            </div>
            <Button onClick={read} disabled={!file || client === null || busy}>
              {busy ? <Loader2 className="me-2 h-4 w-4 animate-spin" /> : <Upload className="me-2 h-4 w-4" />}
              {t("accImportCheck")}
            </Button>
            <Button variant="outline" disabled={busy} onClick={() => run(() => rmgDataApi.downloadUpcTemplate(language))}>
              <Download className="me-2 h-4 w-4" />{t("accImportDownloadBlank")}
            </Button>
          </div>

          {unknown.length > 0 && (
            <div className="border rounded-md p-3 space-y-3">
              <p className="text-sm font-medium">{t("rmgMatchNames")}</p>
              {unknown.map(({ field, name }) => (
                <div key={`${field}:${name}`} className="grid gap-2 sm:grid-cols-[1fr_16rem] sm:items-center">
                  <span className="text-sm">{t(FIELD_LABEL[field])}: <b>{name}</b></span>
                  <Combobox items={toCombo(options[field])} value={matches[field][name] ?? null} disabled={busy}
                    placeholder={t(FIELD_LABEL[field])} onSelect={(id) => match(field, name, id)} />
                </div>
              ))}
            </div>
          )}

          {result && (
            <>
              <div className="flex flex-wrap gap-4 text-sm">
                <span className="flex items-center gap-1 text-green-700 dark:text-green-400">
                  <CheckCircle2 className="h-4 w-4" />{t("accImportRowsReady", { n: result.ok_count })}
                </span>
                {result.error_count > 0 && (
                  <span className="flex items-center gap-1 text-destructive">
                    <XCircle className="h-4 w-4" />{t("accImportRowsWithErrors", { n: result.error_count })}
                  </span>
                )}
              </div>
              <div className="border rounded-md overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead className="w-14">{t("accImportRow")}</TableHead>
                      <TableHead>{t("rmgStyle")}</TableHead>
                      <TableHead>{t("color")}</TableHead>
                      <TableHead>{t("accSize")}</TableHead>
                      <TableHead>{t("rmgUpc")}</TableHead>
                      <TableHead className="min-w-56" />
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {shown.slice(0, MAX_SHOWN).map((r) => (
                      <TableRow key={r.row} className={r.errors.length ? "bg-destructive/5" : undefined}>
                        <TableCell>{r.row}</TableCell>
                        <TableCell>{r.style}</TableCell>
                        <TableCell>{r.color}</TableCell>
                        <TableCell>{r.size}</TableCell>
                        <TableCell className="font-mono" dir="ltr">{r.upc}</TableCell>
                        <TableCell className="text-xs space-y-1">
                          {r.errors.map((m, i) => (
                            <div key={`e${i}`} className="flex items-start gap-1 text-destructive">
                              <XCircle className="h-3.5 w-3.5 mt-0.5 shrink-0" />{message(m)}
                            </div>
                          ))}
                          {r.warnings.map((m, i) => (
                            <div key={`w${i}`} className="flex items-start gap-1 text-amber-600 dark:text-amber-400">
                              <AlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" />{message(m)}
                            </div>
                          ))}
                          {!r.errors.length && !r.warnings.length && (
                            <CheckCircle2 className="h-4 w-4 text-green-600 dark:text-green-400" />
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
              {shown.length > MAX_SHOWN && (
                <p className="text-sm text-muted-foreground text-center" dir="ltr">{MAX_SHOWN} / {shown.length}</p>
              )}
            </>
          )}

          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => onOpenChange(false)}>{t("cancel")}</Button>
            <Button onClick={confirm} disabled={busy || !result || result.error_count > 0}>
              {t("rmgImportUpcs", { n: result?.ok_count ?? 0 })}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
