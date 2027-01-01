/**
 * RMG Data → Pack Ratios: what one pack (set) of a style holds.
 *
 * The form is a grid: one column per size, one row per color. With no color
 * picked there is a single "All colors" row: each pack is one color, any of
 * them. With colors picked, the pack holds exactly those pieces together.
 * Client and style can't be changed after saving. Ratios are switched off,
 * never deleted. How many packs a carton holds is on the carton (item 6).
 */
import { useEffect, useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Combobox, MultiCombobox } from "@/components/Combobox";
import { rmgDataApi, type PackRatio, type PackRatioLine, type RmgLists, type RmgOption } from "@/lib/api";
import { useTranslation } from "@/hooks/useTranslation";
import { errorText, toCombo } from "./shared";

interface Form {
  editing: PackRatio | null;
  client: number | null;
  style: number | null;
  code: string;
  active: boolean;
  colors: number[];
  sizes: number[];
  qty: Record<string, string>; // "color:size" → typed quantity
}

const key = (color: number | null, size: number) => `${color ?? "all"}:${size}`;

/** "S 1, M 2" for any color, one such line per color otherwise. */
const ratioText = (r: PackRatio, allColors: string): string[] => {
  const byColor = new Map<string, string[]>();
  r.lines.forEach((l) => {
    const color = l.color_name ?? allColors;
    byColor.set(color, [...(byColor.get(color) ?? []), `${l.size_name} × ${l.qty}`]);
  });
  return [...byColor].map(([color, sizes]) => `${color}: ${sizes.join(", ")}`);
};

export function RatioTab({ lists, clients }: Readonly<{ lists: RmgLists; clients: RmgOption[] }>) {
  const { t } = useTranslation();
  const [client, setClient] = useState<number | null>(null);
  const [includeOff, setIncludeOff] = useState(false);
  const [rows, setRows] = useState<PackRatio[]>([]);
  const [form, setForm] = useState<Form | null>(null);
  const [saving, setSaving] = useState(false);
  const [version, setVersion] = useState(0); // +1 = load the list again

  useEffect(() => {
    let stale = false;
    rmgDataApi.ratios({ client_id: client ?? undefined, include_off: includeOff })
      .then((r) => { if (!stale) setRows(r); })
      .catch((e) => { if (!stale) toast.error(errorText(e, t)); });
    return () => { stale = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client, includeOff, version]);

  const openForm = (editing: PackRatio | null) => setForm(editing ? {
    editing, client: editing.client_id, style: editing.style_id, code: editing.ratio_code, active: editing.active,
    colors: [...new Set(editing.lines.flatMap((l) => (l.color_id === null ? [] : [l.color_id])))],
    sizes: [...new Set(editing.lines.map((l) => l.size_id))],
    qty: Object.fromEntries(editing.lines.map((l) => [key(l.color_id, l.size_id), String(l.qty)])),
  } : { editing, client, style: null, code: "", active: true, colors: [], sizes: [], qty: {} });

  const gridColors: (number | null)[] = form?.colors.length ? form.colors : [null];
  // Columns in garment order, whatever order they were ticked in.
  const gridSizes = lists.sizes.filter((s) => form?.sizes.includes(s.id));
  const lines: PackRatioLine[] = form ? gridColors.flatMap((color_id) => gridSizes.flatMap((s) => {
    const qty = Number(form.qty[key(color_id, s.id)] || 0);
    return qty > 0 ? [{ color_id, size_id: s.id, qty }] : [];
  })) : [];
  const total = lines.reduce((sum, l) => sum + l.qty, 0);

  const save = async () => {
    if (!form || form.client === null || form.style === null) return;
    setSaving(true);
    try {
      const data = { ratio_code: form.code, active: form.active, lines };
      if (form.editing) await rmgDataApi.updateRatio(form.editing.id, data);
      else await rmgDataApi.createRatio({ ...data, client_id: form.client, style_id: form.style });
      toast.success(t("accSaved"));
      setForm(null);
      setVersion((v) => v + 1);
    } catch (e) {
      toast.error(errorText(e, t));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="w-full sm:w-56">
          <MultiCombobox items={toCombo(clients)} value={client === null ? [] : [client]} allLabel={t("allClients")}
            onChange={(ids) => setClient(ids.at(-1) ?? null)} />
        </div>
        <div className="flex items-center gap-2">
          <Switch id="ratio-off" checked={includeOff} onCheckedChange={setIncludeOff} />
          <Label htmlFor="ratio-off">{t("rmgShowOffRatios")}</Label>
        </div>
        <Button className="sm:ms-auto" onClick={() => openForm(null)}><Plus className="me-2 h-4 w-4" />{t("rmgAddRatio")}</Button>
      </div>

      <div className="border rounded-md overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("client")}</TableHead>
              <TableHead>{t("rmgStyle")}</TableHead>
              <TableHead>{t("rmgRatioCode")}</TableHead>
              <TableHead>{t("rmgPackRatio")}</TableHead>
              <TableHead>{t("rmgPiecesPerSet")}</TableHead>
              <TableHead>{t("status")}</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => (
              <TableRow key={r.id} className={r.active ? undefined : "text-muted-foreground"}>
                <TableCell>{r.client_name}</TableCell>
                <TableCell>{r.style_name}</TableCell>
                <TableCell className="font-medium">{r.ratio_code}</TableCell>
                <TableCell>{ratioText(r, t("rmgAllColors")).map((line) => <div key={line}>{line}</div>)}</TableCell>
                <TableCell>{r.pieces_per_set}</TableCell>
                <TableCell><Badge variant={r.active ? "outline" : "secondary"}>{t(r.active ? "accActive" : "accInactive")}</Badge></TableCell>
                <TableCell className="text-end">
                  <Button variant="ghost" size="icon" aria-label={t("accEdit")} title={t("accEdit")} onClick={() => openForm(r)}>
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

      <Dialog open={!!form} onOpenChange={(o) => { if (!o) setForm(null); }}>
        <DialogContent className="max-w-3xl max-h-[90vh] overflow-y-auto">
          <DialogHeader><DialogTitle>{t(form?.editing ? "rmgEditRatio" : "rmgAddRatio")}</DialogTitle></DialogHeader>
          {form && (
            <div className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-3">
                <div className="space-y-2">
                  <Label>{t("client")}</Label>
                  <Combobox items={toCombo(clients)} value={form.client} disabled={!!form.editing}
                    placeholder={t("selectClient")} onSelect={(id) => setForm({ ...form, client: id })} />
                </div>
                <div className="space-y-2">
                  <Label>{t("rmgStyle")}</Label>
                  <Combobox items={toCombo(lists.styles)} value={form.style} disabled={!!form.editing}
                    placeholder={t("rmgStyle")} onSelect={(id) => setForm({ ...form, style: id })} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="ratio-code">{t("rmgRatioCode")}</Label>
                  <Input id="ratio-code" maxLength={50} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
                </div>
                <div className="space-y-2">
                  <Label>{t("rmgPackColors")}</Label>
                  <MultiCombobox items={toCombo(lists.colors)} value={form.colors} allLabel={t("rmgAllColors")}
                    onChange={(colors) => setForm({ ...form, colors })} />
                </div>
                <div className="space-y-2">
                  <Label>{t("rmgSizes")}</Label>
                  <MultiCombobox items={toCombo(lists.sizes)} value={form.sizes} allLabel={t("rmgSizes")}
                    onChange={(sizes) => setForm({ ...form, sizes })} />
                </div>
              </div>
              <p className="text-sm text-muted-foreground">{t(form.colors.length ? "rmgPackColorsHint" : "rmgAllColorsHint")}</p>

              {gridSizes.length > 0 && (
                <div className="border rounded-md overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{t("color")}</TableHead>
                        {gridSizes.map((s) => <TableHead key={s.id} className="text-center">{s.name}</TableHead>)}
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {gridColors.map((color) => {
                        const name = color === null ? t("rmgAllColors") : lists.colors.find((c) => c.id === color)?.name;
                        return (
                          <TableRow key={color ?? "all"}>
                            <TableCell className="whitespace-nowrap">{name}</TableCell>
                            {gridSizes.map((s) => (
                              <TableCell key={s.id} className="p-2">
                                <Input className="w-16 mx-auto text-center" inputMode="numeric" aria-label={`${name} ${s.name}`}
                                  value={form.qty[key(color, s.id)] ?? ""}
                                  onChange={(e) => setForm({
                                    ...form,
                                    qty: { ...form.qty, [key(color, s.id)]: e.target.value.replace(/\D/g, "").slice(0, 4) },
                                  })} />
                              </TableCell>
                            ))}
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3">
                <span className="font-medium">{t("rmgPiecesPerSet")}: {total}</span>
                {form.editing && (
                  <div className="flex items-center gap-2">
                    <Label htmlFor="ratio-active">{t("accActive")}</Label>
                    <Switch id="ratio-active" checked={form.active} onCheckedChange={(active) => setForm({ ...form, active })} />
                  </div>
                )}
              </div>
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setForm(null)}>{t("cancel")}</Button>
                <Button onClick={save} disabled={saving || form.client === null || form.style === null}>{t("saveChanges")}</Button>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
