/**
 * Count by weight (item 32): the reusable pieces.
 *
 * - `useWeightSamples(itemId)`: an item's reference samples, newest first
 *   (the first one is the reference), with `reload`.
 * - `SampleForm`: "count N pieces, they weigh X kg" → saves a new sample.
 * - `WeightSamplesPanel`: on the Items page: the reference (weight per
 *   piece), the sample history, and "Weigh a new sample".
 * - `WeighCalculator`: on the issue screen, both ways: "need 500 PCS → weigh
 *   about 9.25 kg" and "weighed 9.3 kg → about 503 PCS" (Use fills the
 *   quantity box; the stock count also keeps the weight, item 36). Nothing is saved.
 * Stock always stays in the base unit; the server repeats every rule
 * (`backend/domains/accessories/weighing.py`).
 */
import { useCallback, useEffect, useState } from "react";
import { Scale } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useTranslation } from "@/hooks/useTranslation";
import { fmtQty } from "@/components/accessory-items/AccessoryItemPicker";
import { accessoryItemApi, estimateQty, weightFor, type WeightSample } from "@/lib/api/accessory-items";

const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));
const kg = (v: string | number) => fmtQty(v);

export function useWeightSamples(itemId: number | null | undefined) {
  const [samples, setSamples] = useState<WeightSample[] | null>(null);
  const reload = useCallback(() => {
    if (!itemId) { setSamples(null); return; }
    accessoryItemApi.weightSamples(itemId).then(setSamples).catch(() => setSamples([]));
  }, [itemId]);
  useEffect(() => { reload(); }, [reload]);
  return { samples, reference: samples?.[0] ?? null, reload };
}

/** The sample line people read: "100 PCS = 1.85 kg (0.0185 kg each)". */
export function SampleText({ sample, unit }: Readonly<{ sample: WeightSample; unit: string }>) {
  const { t } = useTranslation();
  return (
    <span>
      {fmtQty(sample.sample_qty)} {unit} = {kg(sample.sample_weight_kg)} kg
      <span className="text-muted-foreground"> · {t("cbwPerPiece")}: {Number(sample.weight_per_piece_kg)} kg</span>
    </span>
  );
}

export function SampleForm({ itemId, onSaved, compact = false }: Readonly<{
  itemId: number; onSaved: (s: WeightSample) => void; compact?: boolean;
}>) {
  const { t } = useTranslation();
  const [qty, setQty] = useState("");
  const [weight, setWeight] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ok = Number(qty) > 0 && Number(weight) > 0;

  const save = async () => {
    if (!ok) return;
    setSaving(true);
    setError(null);
    try {
      const s = await accessoryItemApi.addWeightSample(itemId, { sample_qty: Number(qty), sample_weight_kg: Number(weight) });
      setQty("");
      setWeight("");
      onSaved(s);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-2">
      <div className={`grid gap-2 ${compact ? "grid-cols-3" : "grid-cols-1 sm:grid-cols-3"} items-end`}>
        <div className="space-y-1">
          <Label className="text-xs">{t("cbwSampleQty")}</Label>
          <Input type="number" min="0" inputMode="decimal" value={qty} onChange={(e) => setQty(e.target.value)} />
        </div>
        <div className="space-y-1">
          <Label className="text-xs">{t("cbwSampleWeight")}</Label>
          <Input type="number" min="0" step="0.001" inputMode="decimal" value={weight} onChange={(e) => setWeight(e.target.value)} />
        </div>
        <Button variant="outline" disabled={!ok || saving} onClick={save}>
          <Scale className="h-4 w-4 me-2" />{t("cbwWeighNew")}
        </Button>
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}

export function WeightSamplesPanel({ itemId, unit, canWeigh }: Readonly<{
  itemId: number; unit: string; canWeigh: boolean;
}>) {
  const { t } = useTranslation();
  const { samples, reference, reload } = useWeightSamples(itemId);
  return (
    <div className="space-y-3 rounded-md border p-3">
      <div>
        <h4 className="text-sm font-medium">{t("cbwReferenceSample")}</h4>
        <p className="text-sm">
          {reference ? <SampleText sample={reference} unit={unit} /> : <span className="text-muted-foreground">{t("cbwNoSample")}</span>}
        </p>
      </div>
      {canWeigh && <SampleForm itemId={itemId} onSaved={reload} />}
      {samples && samples.length > 0 && (
        <div>
          <h4 className="text-sm font-medium mb-1">{t("cbwSampleHistory")}</h4>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("accTypeDate")}</TableHead>
                <TableHead className="text-end">{t("cbwSampleQty")}</TableHead>
                <TableHead className="text-end">{t("cbwSampleWeight")}</TableHead>
                <TableHead className="text-end">{t("cbwPerPiece")}</TableHead>
                <TableHead>{t("cbwMeasuredBy")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {samples.map((s) => (
                <TableRow key={s.id}>
                  <TableCell className="text-xs">{new Date(s.measured_at).toLocaleString()}</TableCell>
                  <TableCell className="text-end tabular-nums">{fmtQty(s.sample_qty)} {unit}</TableCell>
                  <TableCell className="text-end tabular-nums">{kg(s.sample_weight_kg)}</TableCell>
                  <TableCell className="text-end tabular-nums">{Number(s.weight_per_piece_kg)}</TableCell>
                  <TableCell className="text-xs">{s.measured_by_name ?? s.measured_by}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

/** Issue screen helper (nothing saved): pieces ↔ kg with the item's reference. */
export function WeighCalculator({ itemId, unit, allowsDecimals, onUse }: Readonly<{
  itemId: number; unit: string; allowsDecimals: boolean; onUse?: (qty: number, weighedKg: number) => void;
}>) {
  const { t } = useTranslation();
  const { reference } = useWeightSamples(itemId);
  const [need, setNeed] = useState("");
  const [weighed, setWeighed] = useState("");
  if (!reference) return <p className="text-xs text-muted-foreground">{t("cbwCountByWeight")}: {t("cbwNoSample")}</p>;
  const about = Number(weighed) > 0 ? estimateQty(Number(weighed), reference, allowsDecimals) : null;
  return (
    <div className="space-y-2 rounded-md border border-dashed p-2 text-sm">
      <div className="flex items-center gap-1 font-medium"><Scale className="h-4 w-4" />{t("cbwCountByWeight")}</div>
      <div className="text-xs text-muted-foreground"><SampleText sample={reference} unit={unit} /></div>
      <div className="grid grid-cols-2 gap-2">
        <div className="space-y-1">
          <Label className="text-xs">{t("quantity")} ({unit})</Label>
          <Input type="number" min="0" value={need} onChange={(e) => setNeed(e.target.value)} />
          {Number(need) > 0 && <p className="text-xs">{t("cbwWeighOut", { kg: weightFor(Number(need), reference) })}</p>}
        </div>
        <div className="space-y-1">
          <Label className="text-xs">{t("cbwWeighedKg")}</Label>
          <Input type="number" min="0" step="0.001" value={weighed} onChange={(e) => setWeighed(e.target.value)} />
          {about !== null && (
            <div className="flex items-center gap-2 text-xs">
              <span>{t("cbwAboutQty", { qty: fmtQty(about), unit })}</span>
              {onUse && about > 0 && (
                <Button variant="link" size="sm" className="h-auto p-0" onClick={() => onUse(about, Number(weighed))}>{t("cbwUse")}</Button>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

const isToday = (iso: string) => new Date(iso).toDateString() === new Date().toDateString();

export type WeighedPacksValue = { sampleId: number | null; weights: number[] };

/** Receive Packs (item 32): today's sample (or weigh one), then one weight
    per pack; each pack's estimated quantity shows as it is typed. Enter in
    the last box adds the next pack. `resetKey` changes after each Add. */
export function WeighedPacks({ itemId, unit, allowsDecimals, onChange, resetKey, onEnter }: Readonly<{
  itemId: number; unit: string; allowsDecimals: boolean; resetKey: number;
  onChange: (v: WeighedPacksValue) => void; onEnter?: () => void;
}>) {
  const { t } = useTranslation();
  const { reference, reload } = useWeightSamples(itemId);
  const [sample, setSample] = useState<WeightSample | null>(null);
  const [weighNew, setWeighNew] = useState(false);
  const [rows, setRows] = useState<string[]>([""]);

  // Today's reference is used without asking again (one sample per delivery).
  useEffect(() => {
    if (reference && isToday(reference.measured_at)) setSample(reference);
  }, [reference]);
  useEffect(() => { setRows([""]); }, [resetKey]);
  useEffect(() => {
    onChange({ sampleId: sample?.id ?? null, weights: rows.map(Number).filter((w) => w > 0) });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sample, rows]);

  const weights = rows.map(Number);
  const total = weights.filter((w) => w > 0).reduce((a, b) => a + b, 0);
  const totalQty = sample ? weights.filter((w) => w > 0).reduce((a, w) => a + estimateQty(w, sample, allowsDecimals), 0) : 0;
  const setRow = (i: number, v: string) => setRows((prev) => prev.map((r, j) => (j === i ? v : r)));

  return (
    <div className="space-y-3">
      <p className="text-sm text-muted-foreground">{t("cbwHint")}</p>
      <div className="rounded-md border p-3 space-y-2">
        <Label>{t("cbwReferenceSample")}</Label>
        {sample && !weighNew ? (
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <span>{t("cbwUseToday", { qty: `${fmtQty(sample.sample_qty)} ${unit}`, kg: kg(sample.sample_weight_kg) })}
              <span className="text-muted-foreground"> · {t("cbwPerPiece")}: {Number(sample.weight_per_piece_kg)} kg</span></span>
            <Button variant="link" size="sm" className="h-auto p-0" onClick={() => setWeighNew(true)}>{t("cbwWeighNew")}</Button>
          </div>
        ) : (
          <SampleForm itemId={itemId} compact onSaved={(s) => { setSample(s); setWeighNew(false); reload(); }} />
        )}
      </div>
      {sample && (
        <div className="space-y-2">
          <Label>{t("cbwPackWeight")} *</Label>
          {rows.map((row, i) => (
            <div key={i} className="flex items-center gap-2" dir="ltr">
              <span className="w-8 text-xs text-muted-foreground">{i + 1}.</span>
              <Input type="number" min="0" step="0.001" inputMode="decimal" className="w-36" value={row}
                autoFocus={i === rows.length - 1 && i > 0}
                onChange={(e) => setRow(i, e.target.value)}
                onKeyDown={(e) => {
                  if (e.key !== "Enter") return;
                  e.preventDefault();
                  if (e.ctrlKey && onEnter) { onEnter(); return; }
                  if (i === rows.length - 1 && Number(row) > 0) setRows((prev) => [...prev, ""]);
                }} />
              <span className="text-sm text-muted-foreground">
                {Number(row) > 0 ? `≈ ${fmtQty(estimateQty(Number(row), sample, allowsDecimals))} ${unit}` : ""}
              </span>
              {rows.length > 1 && (
                <Button variant="ghost" size="sm" onClick={() => setRows((prev) => prev.filter((_, j) => j !== i))}>×</Button>
              )}
            </div>
          ))}
          <Button variant="outline" size="sm" onClick={() => setRows((prev) => [...prev, ""])}>+ {t("cbwPackWeight")}</Button>
          <div className="text-sm" dir="ltr">
            {t("cbwTotalWeight")}: <span className="font-medium">{kg(Math.round(total * 10000) / 10000)}</span>
            {" · "}{t("cbwEstimated")}: <span className="font-medium">{fmtQty(totalQty)} {unit}</span>
          </div>
        </div>
      )}
    </div>
  );
}
