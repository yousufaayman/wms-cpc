import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Separator } from "@/components/ui/separator";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { ArrowLeftRight, Check, Lock, LockOpen, Plus, Loader2, Scissors, ScanBarcode, X, Printer, Recycle, Trash2 } from "lucide-react";
import PageTransition from "@/components/PageTransition";
import Sidebar from "@/components/Sidebar";
import { Combobox } from "@/components/Combobox";
import { useTranslation } from "@/hooks/useTranslation";
import {
  clientApi, colorApi, materialApi, logicalLocationApi,
  clientFabricCodeApi, lotApi, fabricRollApi, warehouseRackApi,
  type Client, type Color, type Material, type LogicalLocation,
  type ClientFabricCode, type Lot, type FabricRoll, type WarehouseRack,
} from "@/lib/api";
import { generateDyedRollLabel, sendZplToDevice } from "@/lib/zpl";
import { toast } from "sonner";

// ─── Types ────────────────────────────────────────────────────────────────────

type SupplierSource = "client" | "logical_location";

interface LockedDetails {
  lotId: number | null;
  lotNumber: string | null;
  fabricWidth: string;
  gsm: string;
  lengthUnit: "m" | "yd";
  /** Dyed roll this batch's rolls are a remnant/re-ingestion of, if any. */
  originalRollId: number | null;
}

// ─── Main component ───────────────────────────────────────────────────────────

const FabricRolls = () => {
  const [searchParams] = useSearchParams();
  const warehouseIdParam = searchParams.get("warehouse");
  const warehouseId = warehouseIdParam ? parseInt(warehouseIdParam) : undefined;
  const { t } = useTranslation();

  // ── Reference data ──────────────────────────────────────────────────────────
  const [clients, setClients] = useState<Client[]>([]);
  const [colors, setColors] = useState<Color[]>([]);
  const [materials, setMaterials] = useState<Material[]>([]);
  const [logicalLocations, setLogicalLocations] = useState<LogicalLocation[]>([]);
  const [refLoading, setRefLoading] = useState(true);

  // ── Step 1 – initialisation ──────────────────────────────────────────────────
  const [clientId, setClientId] = useState<number | null>(null);
  const [materialId, setMaterialId] = useState<number | null>(null);
  const [colorId, setColorId] = useState<number | null>(null);
  const [fabricCode, setFabricCode] = useState<ClientFabricCode | null>(null);
  const [cfcLoading, setCfcLoading] = useState(false);

  // Supplier
  const [supplierSource, setSupplierSource] = useState<SupplierSource>("client");
  const [supplierClientId, setSupplierClientId] = useState<number | null>(null);
  const [supplierLocationId, setSupplierLocationId] = useState<number | null>(null);

  // Remnant roll: pre-fills fabric identity/lot/width/gsm from an existing
  // dyed roll; supplier is entered fresh (see remnant lookup dialog below).
  const [originalRollId, setOriginalRollId] = useState<number | null>(null);
  const [pendingRemnantLotId, setPendingRemnantLotId] = useState<number | null>(null);
  const [remnantDialogOpen, setRemnantDialogOpen] = useState(false);
  const [remnantInput, setRemnantInput] = useState("");
  const [remnantLoading, setRemnantLoading] = useState(false);
  const [remnantError, setRemnantError] = useState<string | null>(null);

  // ── Step 2 – lock details ────────────────────────────────────────────────────
  const [lots, setLots] = useState<Lot[]>([]);
  const [lotsLoading, setLotsLoading] = useState(false);
  const [selectedLotId, setSelectedLotId] = useState<number | null>(null);
  const [newLotNumber, setNewLotNumber] = useState("");
  const [lotMode, setLotMode] = useState<"existing" | "new" | "none">("none");
  const [fabricWidthInput, setFabricWidthInput] = useState("");
  const [gsmInput, setGsmInput] = useState("");
  const [lengthUnit, setLengthUnit] = useState<"m" | "yd">("m");
  const [locked, setLocked] = useState(false);
  const [lockedDetails, setLockedDetails] = useState<LockedDetails | null>(null);
  const [lockLoading, setLockLoading] = useState(false);
  const [lockError, setLockError] = useState<string | null>(null);

  // ── Printer ──────────────────────────────────────────────────────────────────
  const [printers, setPrinters] = useState<BrowserPrint.Device[]>([]);
  const [printersLoading, setPrintersLoading] = useState(false);
  const [selectedPrinter, setSelectedPrinter] = useState<BrowserPrint.Device | null>(null);
  const [labelCopies, setLabelCopies] = useState("2");
  const [printError, setPrintError] = useState<string | null>(null);

  // ── Step 3 – roll entry (keyboard stepper: weight → length → lot → POST) ────
  const [weightInput, setWeightInput] = useState("");
  const [lengthInput, setLengthInput] = useState("");
  const [rollLotInput, setRollLotInput] = useState("");
  const [addLoading, setAddLoading] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);
  const [addErrorField, setAddErrorField] = useState<"weight" | "lot" | null>(null);
  const [sessionRolls, setSessionRolls] = useState<FabricRoll[]>([]);
  const [rollRackNames, setRollRackNames] = useState<Record<number, string>>({});
  const [swappingRollId, setSwappingRollId] = useState<number | null>(null);
  const [deletingRollId, setDeletingRollId] = useState<number | null>(null);
  const weightRef = useRef<HTMLInputElement>(null);
  const lengthRef = useRef<HTMLInputElement>(null);
  const lotRef = useRef<HTMLInputElement>(null);

  // Rack entry
  const [rackInput, setRackInput] = useState("");
  const [resolvedRack, setResolvedRack] = useState<WarehouseRack | null>(null);
  const [rackLoading, setRackLoading] = useState(false);
  const [rackError, setRackError] = useState<string | null>(null);

  // ── Load reference data ──────────────────────────────────────────────────────
  useEffect(() => {
    const load = async () => {
      setRefLoading(true);
      try {
        const [c, col, mat, ll] = await Promise.all([
          clientApi.getAll(),
          colorApi.getAll(),
          materialApi.getAll(),
          logicalLocationApi.getAll({ limit: 500 }),
        ]);
        setClients(c);
        setColors(col);
        setMaterials(mat);
        setLogicalLocations(ll);
      } catch (e) {
        console.error("Failed to load reference data", e);
      } finally {
        setRefLoading(false);
      }
    };
    load();
  }, []);

  // ── Load printers on mount ───────────────────────────────────────────────────
  useEffect(() => {
    if (typeof BrowserPrint === "undefined") return;
    setPrintersLoading(true);
    BrowserPrint.getLocalDevices(
      (devices) => { setPrinters(devices as BrowserPrint.Device[]); setPrintersLoading(false); },
      () => setPrintersLoading(false),
      "printer",
    );
  }, []);

  // ── Resolve / create ClientFabricCode when all 3 are set ────────────────────
  useEffect(() => {
    if (!clientId || !materialId || !colorId) {
      setFabricCode(null);
      return;
    }
    const resolve = async () => {
      setCfcLoading(true);
      try {
        const cfc = await clientFabricCodeApi.getOrCreate({ client_id: clientId, material_id: materialId, color_id: colorId });
        setFabricCode(cfc);
        setLots([]);
        setSelectedLotId(null);
        setNewLotNumber("");
        setLotMode("none");
        setLocked(false);
        setLockedDetails(null);
        setSessionRolls([]);
      } catch (e) {
        console.error("Failed to resolve fabric code", e);
        setFabricCode(null);
      } finally {
        setCfcLoading(false);
      }
    };
    resolve();
  }, [clientId, materialId, colorId]);

  // ── Load lots when fabric code changes ──────────────────────────────────────
  useEffect(() => {
    if (!fabricCode) return;
    const load = async () => {
      setLotsLoading(true);
      try {
        const data = await lotApi.getByFabricCode(fabricCode.id);
        setLots(data);
      } catch (e) {
        console.error("Failed to load lots", e);
      } finally {
        setLotsLoading(false);
      }
    };
    load();
  }, [fabricCode]);

  // ── Remnant roll: once lots finish loading, select the inherited lot ────────
  useEffect(() => {
    if (pendingRemnantLotId == null) return;
    const match = lots.find((l) => l.id === pendingRemnantLotId);
    if (match) {
      setSelectedLotId(match.id);
      setLotMode("existing");
      setPendingRemnantLotId(null);
    }
  }, [lots, pendingRemnantLotId]);

  // ── Prime the stepper whenever details lock: per-roll lot ← session lot ─────
  useEffect(() => {
    if (locked && lockedDetails) {
      setRollLotInput(lockedDetails.lotNumber ?? "");
      weightRef.current?.focus();
    }
  }, [locked, lockedDetails]);

  // ── Helpers ──────────────────────────────────────────────────────────────────
  const supplierName = (): string | null => {
    if (supplierSource === "client") {
      const c = clients.find((x) => x.id === supplierClientId);
      return c ? c.name : null;
    }
    const ll = logicalLocations.find((x) => x.id === supplierLocationId);
    return ll ? ll.name : null;
  };

  // Insert-and-select: create a material/color inline (backend get-or-creates by name).
  const createRef = async <T extends { id: number; name: string }>(
    api: { create: (name: string) => Promise<T> },
    setList: (fn: (prev: T[]) => T[]) => void,
    select: (id: number) => void,
    name: string,
  ) => {
    try {
      const created = await api.create(name);
      setList((prev) => (prev.some((x) => x.id === created.id) ? prev : [...prev, created]));
      select(created.id);
    } catch {
      toast.error(t('createFailed'));
    }
  };

  const canLock =
    fabricCode != null &&
    supplierName() != null &&
    !locked &&
    (lotMode !== "existing" || selectedLotId != null) &&
    (lotMode !== "new" || newLotNumber.trim() !== "");

  const handleLockDetails = async () => {
    if (!fabricCode) return;
    setLockLoading(true);
    setLockError(null);
    try {
      let resolvedLotId: number | null = null;
      let resolvedLotNumber: string | null = null;

      if (lotMode === "existing" && selectedLotId != null) {
        resolvedLotId = selectedLotId;
        resolvedLotNumber = lots.find((l) => l.id === selectedLotId)?.lot_number ?? null;
      } else if (lotMode === "new" && newLotNumber.trim()) {
        const lot = await lotApi.getOrCreate({
          client_fabric_code_id: fabricCode.id,
          lot_number: newLotNumber.trim(),
        });
        resolvedLotId = lot.id;
        resolvedLotNumber = lot.lot_number;
        setLots((prev) => (prev.some((l) => l.id === lot.id) ? prev : [...prev, lot]));
      }

      setLockedDetails({
        lotId: resolvedLotId,
        lotNumber: resolvedLotNumber,
        fabricWidth: fabricWidthInput,
        gsm: gsmInput,
        lengthUnit,
        originalRollId,
      });
      setLocked(true);
    } catch (e) {
      setLockError(e instanceof Error ? e.message : t('error'));
    } finally {
      setLockLoading(false);
    }
  };

  const handleRackByCode = async () => {
    const val = rackInput.trim();
    if (!val) return;
    setRackLoading(true);
    setRackError(null);
    setResolvedRack(null);
    try {
      const results = await warehouseRackApi.searchByCode(val, warehouseId);
      setResolvedRack(results[0]);
      setRackInput("");
    } catch (e) {
      setRackError(e instanceof Error ? e.message : t('error'));
    } finally {
      setRackLoading(false);
    }
  };

  const handleRackById = async (id: number) => {
    setRackLoading(true);
    setRackError(null);
    setResolvedRack(null);
    try {
      const rack = await warehouseRackApi.getById(id);
      setResolvedRack(rack);
      setRackInput("");
    } catch (e) {
      setRackError(e instanceof Error ? e.message : t('error'));
    } finally {
      setRackLoading(false);
    }
  };

  // ── Remnant roll lookup ──────────────────────────────────────────────────────
  const handleRemnantLookup = async (rollIdRaw: string) => {
    const rollId = parseInt(rollIdRaw, 10);
    if (isNaN(rollId)) return;
    setRemnantLoading(true);
    setRemnantError(null);
    try {
      const roll = await fabricRollApi.getById(rollId);
      if (roll.status !== "out") {
        setRemnantError(t('remnantSourceMustBeOut'));
        return;
      }
      const cfc = await clientFabricCodeApi.getById(roll.client_fabric_code_id);
      setSupplierClientId(null);
      setSupplierLocationId(null);
      setClientId(cfc.client_id);
      setMaterialId(cfc.material_id);
      setColorId(cfc.color_id);
      setFabricWidthInput(roll.fabric_width != null ? String(roll.fabric_width) : "");
      setGsmInput(roll.gsm != null ? String(roll.gsm) : "");
      setPendingRemnantLotId(roll.lot_id ?? null);
      setOriginalRollId(roll.id);
      setRemnantDialogOpen(false);
      setRemnantInput("");
    } catch (e) {
      setRemnantError(e instanceof Error ? e.message : t('rollNotFound'));
    } finally {
      setRemnantLoading(false);
    }
  };

  const handleRemnantChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const val = e.target.value;
    setRemnantError(null);
    if (val.endsWith("*F")) {
      handleRemnantLookup(val.slice(0, -2));
      return;
    }
    if (val.endsWith("*K")) {
      setRemnantError(t('invalidDyedRollBarcode'));
      setRemnantInput("");
      return;
    }
    setRemnantInput(val);
  };

  const handleRemnantKey = (e: React.KeyboardEvent<HTMLInputElement>) => {
    // Manual entry (bare id + Enter) has no suffix.
    if (e.key === "Enter") handleRemnantLookup(remnantInput);
  };

  const handleClearRemnant = () => {
    setOriginalRollId(null);
    setPendingRemnantLotId(null);
    setSelectedLotId(null);
    setLotMode("none");
  };

  const parseWeight = (): number | null => {
    const weight = parseFloat(weightInput);
    return isNaN(weight) || weight <= 0 ? null : weight;
  };

  const handleWeightEnter = () => {
    if (parseWeight() == null) {
      setAddError(t('error'));
      setAddErrorField("weight");
      weightRef.current?.focus();
      return;
    }
    setAddError(null);
    setAddErrorField(null);
    lengthRef.current?.focus();
  };

  const handleLengthEnter = () => {
    // Length is optional — always advance. Re-prime the lot with the locked
    // session value so any earlier per-roll override is discarded.
    setRollLotInput(lockedDetails?.lotNumber ?? "");
    lotRef.current?.focus();
    lotRef.current?.select();
  };

  // Fire-and-forget label print: never blocks the entry loop; a failure only
  // surfaces as a warning since the roll itself is already persisted.
  const printRollLabel = (roll: FabricRoll, lotNumber: string) => {
    if (!selectedPrinter || !lockedDetails) return;
    const copies = Math.max(1, parseInt(labelCopies, 10) || 2);
    const zpl = generateDyedRollLabel(
      {
        rollId: roll.id,
        fabricCode: fabricCode?.fabric_code ?? `#${fabricCode?.id ?? ""}`,
        client: clients.find((c) => c.id === clientId)?.name ?? "-",
        material: materials.find((m) => m.id === materialId)?.name ?? "-",
        color: colors.find((c) => c.id === colorId)?.name ?? "-",
        lot: lotNumber,
        weightKg: roll.weight,
        lengthM: roll.length,
        widthCm: lockedDetails.fabricWidth,
        gsm: lockedDetails.gsm,
        supplier: supplierName(),
      },
      copies,
    );
    sendZplToDevice(selectedPrinter, zpl).catch((err) => {
      console.error("Roll label print failed", err);
      setPrintError(t('printRollLabelFailed'));
    });
  };

  const handleAddRoll = async () => {
    if (!fabricCode || !lockedDetails || addLoading) return;
    const weight = parseWeight();
    if (weight == null) {
      setAddError(t('error'));
      setAddErrorField("weight");
      weightRef.current?.focus();
      return;
    }
    setAddLoading(true);
    setAddError(null);
    setAddErrorField(null);
    setPrintError(null);
    try {
      // Per-roll lot: whatever is in the lot field right now. Same text as the
      // locked lot reuses its id; anything else is resolved via get-or-create
      // for this fabric code (this roll only — the locked session lot is kept).
      const lotText = rollLotInput.trim();
      let lotId: number | undefined;
      if (lotText) {
        if (lotText === lockedDetails.lotNumber) {
          lotId = lockedDetails.lotId ?? undefined;
        } else {
          const lot = await lotApi.getOrCreate({
            client_fabric_code_id: fabricCode.id,
            lot_number: lotText,
          });
          lotId = lot.id;
          setLots((prev) => (prev.some((l) => l.id === lot.id) ? prev : [...prev, lot]));
        }
      }
      const roll = await fabricRollApi.create({
        client_fabric_code_id: fabricCode.id,
        lot_id: lotId,
        gsm: lockedDetails.gsm ? parseFloat(lockedDetails.gsm) : undefined,
        fabric_width: lockedDetails.fabricWidth ? parseFloat(lockedDetails.fabricWidth) : undefined,
        weight,
        length: lengthInput
          ? (lockedDetails.lengthUnit === "yd"
              ? parseFloat(lengthInput) * 0.9144
              : parseFloat(lengthInput))
          : undefined,
        supplier: supplierName() ?? undefined,
        received_date: new Date().toISOString(),
        rack_id: resolvedRack?.id ?? undefined,
        warehouse_id: warehouseId,
        original_roll_id: lockedDetails.originalRollId ?? undefined,
      });
      setSessionRolls((prev) => [roll, ...prev]);
      if (resolvedRack) {
        setRollRackNames((prev) => ({ ...prev, [roll.id]: resolvedRack.rack_code }));
      }
      printRollLabel(roll, lotText);
      setWeightInput("");
      setLengthInput("");
      setRollLotInput(lockedDetails.lotNumber ?? "");
      weightRef.current?.focus();
    } catch (e) {
      setAddError(e instanceof Error ? e.message : t('error'));
      setAddErrorField("lot");
      lotRef.current?.focus();
    } finally {
      setAddLoading(false);
    }
  };

  // Typo correction: weight and length were keyed into each other's field.
  // Swapped server-side (delivery ledger resynced), then the label reprinted
  // since the one already on the roll shows the wrong values.
  const handleSwapWeightLength = async (roll: FabricRoll) => {
    setSwappingRollId(roll.id);
    try {
      const updated = await fabricRollApi.swapWeightLength(roll.id);
      setSessionRolls((prev) =>
        prev.map((r) => (r.id === roll.id ? { ...r, weight: updated.weight, length: updated.length } : r)),
      );
      printRollLabel(updated, lots.find((l) => l.id === updated.lot_id)?.lot_number ?? "");
      toast.success(t('swapWeightLengthDone', { id: String(roll.id) }));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('error'));
    } finally {
      setSwappingRollId(null);
    }
  };

  const handleReprintLabel = (roll: FabricRoll) => {
    setPrintError(null);
    printRollLabel(roll, lots.find((l) => l.id === roll.lot_id)?.lot_number ?? "");
  };

  // Deletion is only offered for rolls added in the current session; once the
  // session is reset the list is cleared and the rolls can no longer be removed here.
  const handleDeleteRoll = async (roll: FabricRoll) => {
    setDeletingRollId(roll.id);
    try {
      await fabricRollApi.delete(roll.id);
      setSessionRolls((prev) => prev.filter((r) => r.id !== roll.id));
      toast.success(t('sessionRollDeleted', { id: String(roll.id) }));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t('error'));
    } finally {
      setDeletingRollId(null);
    }
  };

  const handleReset = () => {
    setClientId(null);
    setMaterialId(null);
    setColorId(null);
    setFabricCode(null);
    setSupplierClientId(null);
    setSupplierLocationId(null);
    setSelectedLotId(null);
    setNewLotNumber("");
    setLotMode("none");
    setFabricWidthInput("");
    setGsmInput("");
    setLengthUnit("m");
    setLocked(false);
    setLockedDetails(null);
    setOriginalRollId(null);
    setPendingRemnantLotId(null);
    setRemnantInput("");
    setRemnantError(null);
    setWeightInput("");
    setLengthInput("");
    setRollLotInput("");
    setSessionRolls([]);
    setLockError(null);
    setAddError(null);
    setAddErrorField(null);
    setRackInput("");
    setResolvedRack(null);
    setRackError(null);
    setRollRackNames({});
    setSelectedPrinter(null);
    setLabelCopies("2");
    setPrintError(null);
  };

  // ── Derived combobox items ────────────────────────────────────────────────────
  const clientItems = clients.map((c) => ({ id: c.id, label: c.name }));
  const colorItems = colors.map((c) => ({ id: c.id, label: c.name }));
  const materialItems = materials.map((m) => ({ id: m.id, label: m.name }));
  const locationItems = logicalLocations.map((l) => ({ id: l.id, label: l.name }));
  const lotItems = lots.map((l) => ({ id: l.id, label: l.lot_number }));

  // ─── Render ──────────────────────────────────────────────────────────────────
  return (
    <PageTransition>
      <div className="min-h-screen bg-background flex">
        <Sidebar />
        <main className="flex-1 min-w-0 p-4 md:p-8 space-y-6 overflow-auto">
          {/* Header */}
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <Scissors className="h-8 w-8 text-primary" />
              <h1 className="text-3xl font-bold text-primary">{t('dyedFabricRollProcessing')}</h1>
            </div>
            <Button variant="outline" onClick={handleReset}>{t('resetSession')}</Button>
          </div>

          {refLoading ? (
            <div className="flex items-center gap-2 text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
              {t('loadingReferenceData')}
            </div>
          ) : (
            <>
              {/* ── STEP 1: Initialisation ─────────────────────────────────── */}
              {locked ? (
                <Card className="border-muted/60">
                  <CardContent className="py-3 px-4">
                    <p className="text-xs text-muted-foreground mb-2">{t('step1IdentifyFabric')}</p>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                      <span className="font-medium">{clients.find(c => c.id === clientId)?.name ?? "—"}</span>
                      <span className="text-muted-foreground">·</span>
                      <span className="font-medium">{materials.find(m => m.id === materialId)?.name ?? "—"}</span>
                      <span className="text-muted-foreground">·</span>
                      <span className="font-medium">{colors.find(c => c.id === colorId)?.name ?? "—"}</span>
                      {fabricCode?.fabric_code && (
                        <Badge variant="secondary" className="text-xs">{fabricCode.fabric_code}</Badge>
                      )}
                      <span className="text-muted-foreground">·</span>
                      <span className="text-muted-foreground">{t('supplier')}:</span>
                      <span className="font-medium">{supplierName() ?? "—"}</span>
                    </div>
                  </CardContent>
                </Card>
              ) : (
                <Card>
                  <CardHeader className="flex flex-row items-center justify-between space-y-0">
                    <CardTitle className="text-base">{t('step1IdentifyFabric')}</CardTitle>
                    <Dialog open={remnantDialogOpen} onOpenChange={(open) => { setRemnantDialogOpen(open); if (!open) { setRemnantInput(""); setRemnantError(null); } }}>
                      <DialogTrigger asChild>
                        <Button variant="outline" size="sm" className="flex items-center gap-1.5">
                          <Recycle className="h-3.5 w-3.5" />
                          {t('remnantRoll')}
                        </Button>
                      </DialogTrigger>
                      <DialogContent className="max-w-md">
                        <DialogHeader>
                          <DialogTitle>{t('remnantRollDialogTitle')}</DialogTitle>
                        </DialogHeader>
                        <div className="space-y-3">
                          <p className="text-sm text-muted-foreground">{t('remnantRollDialogHint')}</p>
                          <div className="relative">
                            <ScanBarcode className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                            <Input
                              autoFocus
                              className="pl-9"
                              placeholder={t('scanRollId')}
                              value={remnantInput}
                              onChange={handleRemnantChange}
                              onKeyDown={handleRemnantKey}
                              disabled={remnantLoading}
                            />
                          </div>
                          {remnantLoading && (
                            <div className="flex items-center gap-2 text-sm text-muted-foreground">
                              <Loader2 className="h-3.5 w-3.5 animate-spin" /> {t('loading')}
                            </div>
                          )}
                          {remnantError && <p className="text-sm text-destructive">{remnantError}</p>}
                        </div>
                      </DialogContent>
                    </Dialog>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    {originalRollId != null && (
                      <div className="flex items-center gap-2">
                        <Badge variant="secondary" className="flex items-center gap-1.5">
                          <Recycle className="h-3 w-3" />
                          {t('remnantOfRoll', { id: String(originalRollId) })}
                        </Badge>
                        <Button variant="ghost" size="sm" onClick={handleClearRemnant} className="h-6 px-2 text-xs">
                          {t('clearRemnantLink')}
                        </Button>
                      </div>
                    )}
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                      <div className="space-y-1">
                        <Label>{t('client')} *</Label>
                        <Combobox items={clientItems} value={clientId} onSelect={setClientId} placeholder={t('selectClient')} />
                      </div>
                      <div className="space-y-1">
                        <Label>{t('material')} *</Label>
                        <Combobox
                          items={materialItems}
                          value={materialId}
                          onSelect={setMaterialId}
                          onCreate={(n) => createRef(materialApi, setMaterials, setMaterialId, n)}
                          placeholder={t('selectMaterial')}
                        />
                      </div>
                      <div className="space-y-1">
                        <Label>{t('color')} *</Label>
                        <Combobox
                          items={colorItems}
                          value={colorId}
                          onSelect={setColorId}
                          onCreate={(n) => createRef(colorApi, setColors, setColorId, n)}
                          placeholder={t('selectColor')}
                        />
                      </div>
                    </div>

                    {cfcLoading && (
                      <div className="flex items-center gap-2 text-sm text-muted-foreground">
                        <Loader2 className="h-3 w-3 animate-spin" /> {t('resolvingFabricCode')}
                      </div>
                    )}
                    {fabricCode && !cfcLoading && (
                      <div className="flex items-center gap-2">
                        <span className="text-sm text-muted-foreground">{t('fabricCodeColon')}</span>
                        <Badge variant="secondary">
                          {fabricCode.fabric_code ?? `#${fabricCode.id} ${t('noCodeAssigned')}`}
                        </Badge>
                      </div>
                    )}

                    <Separator />

                    <div className="space-y-3">
                      <Label>{t('supplier')} *</Label>
                      <div className="flex gap-2">
                        <Button size="sm" variant={supplierSource === "client" ? "default" : "outline"}
                          onClick={() => { setSupplierSource("client"); setSupplierLocationId(null); }}>
                          {t('client')}
                        </Button>
                        <Button size="sm" variant={supplierSource === "logical_location" ? "default" : "outline"}
                          onClick={() => { setSupplierSource("logical_location"); setSupplierClientId(null); }}>
                          {t('logicalLocation')}
                        </Button>
                      </div>
                      {supplierSource === "client" ? (
                        <Combobox items={clientItems} value={supplierClientId} onSelect={setSupplierClientId} placeholder={t('selectSupplierClient')} />
                      ) : (
                        <Combobox items={locationItems} value={supplierLocationId} onSelect={setSupplierLocationId} placeholder={t('selectLogicalLocation')} />
                      )}
                      {supplierName() && (
                        <p className="text-sm text-muted-foreground">
                          {t('supplier')}: <span className="font-medium text-foreground">{supplierName()}</span>
                        </p>
                      )}
                    </div>
                  </CardContent>
                </Card>
              )}

              {/* ── STEP 2: Lock Details ───────────────────────────────────── */}
              {fabricCode && (locked && lockedDetails ? (
                <Card className="border-green-500/50 bg-green-50/30">
                  <CardContent className="py-3 px-4">
                    <div className="flex flex-wrap items-center gap-2">
                      <Lock className="h-3.5 w-3.5 text-green-600 shrink-0" />
                      <span className="text-xs text-muted-foreground">{t('step2BatchDetails')}</span>
                      {lockedDetails.lotNumber && <Badge variant="outline" className="text-xs">{t('lotBadge', { lotNumber: lockedDetails.lotNumber })}</Badge>}
                      {lockedDetails.fabricWidth && <Badge variant="outline" className="text-xs">{t('widthBadge', { width: lockedDetails.fabricWidth })}</Badge>}
                      {lockedDetails.gsm && <Badge variant="outline" className="text-xs">{t('gsmBadge', { gsm: lockedDetails.gsm })}</Badge>}
                      <Badge variant="outline" className="text-xs">{t('lengthUnitLabel')}: {lockedDetails.lengthUnit === "yd" ? t('yardsShort') : t('metersShort')}</Badge>
                      <Badge variant="outline" className="text-xs">{t('supplierBadge', { supplier: supplierName() ?? '' })}</Badge>
                      {lockedDetails.originalRollId != null && (
                        <Badge variant="outline" className="text-xs gap-1">
                          <Recycle className="h-3 w-3" />
                          {t('remnantOfRoll', { id: String(lockedDetails.originalRollId) })}
                        </Badge>
                      )}
                      {selectedPrinter && (
                        <>
                          <Badge variant="outline" className="text-xs gap-1">
                            <Printer className="h-3 w-3" />{selectedPrinter.name}
                          </Badge>
                          <Badge variant="outline" className="text-xs">
                            {t('labelsPerRollBadge', { count: String(Math.max(1, parseInt(labelCopies, 10) || 2)) })}
                          </Badge>
                        </>
                      )}
                      {resolvedRack && (
                        <Badge variant="outline" className="text-xs gap-1">
                          <ScanBarcode className="h-3 w-3" />{resolvedRack.rack_code}
                        </Badge>
                      )}
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => { setLocked(false); setLockedDetails(null); setResolvedRack(null); setRackInput(""); setRackError(null); }}
                        className="ml-auto h-7 text-xs flex items-center gap-1"
                      >
                        <LockOpen className="h-3 w-3" />
                        {t('unlockDetails')}
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              ) : (
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">{t('step2BatchDetails')}</CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    {/* Lot */}
                    <div className="space-y-2">
                      <Label>{t('lotNumberOptional')}</Label>
                      {originalRollId != null ? (
                        <p className="text-sm text-muted-foreground">
                          {lotMode === "existing" && selectedLotId != null
                            ? t('lotBadge', { lotNumber: lotItems.find(l => l.id === selectedLotId)?.label ?? '' })
                            : t('remnantLotInherited')}
                        </p>
                      ) : (
                        <>
                          <div className="flex gap-2 flex-wrap">
                            <Button
                              size="sm"
                              variant={lotMode === "none" ? "default" : "outline"}
                              onClick={() => setLotMode("none")}
                              disabled={locked}
                            >
                              {t('noLot')}
                            </Button>
                            <Button
                              size="sm"
                              variant={lotMode === "existing" ? "default" : "outline"}
                              onClick={() => setLotMode("existing")}
                              disabled={locked || lots.length === 0}
                            >
                              {t('existingLots')} {lots.length > 0 && `(${lots.length})`}
                            </Button>
                            <Button
                              size="sm"
                              variant={lotMode === "new" ? "default" : "outline"}
                              onClick={() => setLotMode("new")}
                              disabled={locked}
                            >
                              {t('newLot')}
                            </Button>
                          </div>

                          {lotMode === "existing" && (
                            lotsLoading ? (
                              <div className="flex items-center gap-2 text-sm text-muted-foreground">
                                <Loader2 className="h-3 w-3 animate-spin" /> {t('loadingLots')}
                              </div>
                            ) : (
                              <Combobox
                                items={lotItems}
                                value={selectedLotId}
                                onSelect={setSelectedLotId}
                                placeholder={t('selectLot')}
                                disabled={locked}
                              />
                            )
                          )}

                          {lotMode === "new" && (
                            <Input
                              placeholder={t('enterNewLotNumber')}
                              value={newLotNumber}
                              onChange={(e) => setNewLotNumber(e.target.value)}
                              disabled={locked}
                            />
                          )}
                        </>
                      )}
                    </div>

                    {/* Width, GSM & Length Unit */}
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                      <div className="space-y-1">
                        <Label>{t('fabricWidthCm')}</Label>
                        <Input
                          type="number"
                          placeholder={t('widthExamplePlaceholder')}
                          value={fabricWidthInput}
                          onChange={(e) => setFabricWidthInput(e.target.value)}
                          disabled={locked}
                        />
                      </div>
                      <div className="space-y-1">
                        <Label>{t('gsmLabel')}</Label>
                        <Input
                          type="number"
                          placeholder={t('gsmExamplePlaceholder')}
                          value={gsmInput}
                          onChange={(e) => setGsmInput(e.target.value)}
                          disabled={locked}
                        />
                      </div>
                      <div className="space-y-1">
                        <Label>{t('lengthUnitLabel')}</Label>
                        <div className="flex gap-1">
                          <Button
                            size="sm"
                            variant={lengthUnit === "m" ? "default" : "outline"}
                            onClick={() => setLengthUnit("m")}
                            disabled={locked}
                          >
                            {t('metersShort')}
                          </Button>
                          <Button
                            size="sm"
                            variant={lengthUnit === "yd" ? "default" : "outline"}
                            onClick={() => setLengthUnit("yd")}
                            disabled={locked}
                          >
                            {t('yardsShort')}
                          </Button>
                        </div>
                      </div>
                    </div>

                    {/* Rack */}
                    <div className="space-y-2">
                      <Label className="flex items-center gap-1">
                        <ScanBarcode className="h-4 w-4" />
                        {t('rack')}
                      </Label>
                      {resolvedRack ? (
                        <div className="flex items-center gap-2">
                          <Badge className="text-sm px-3 py-1">{resolvedRack.rack_code}</Badge>
                          <span className="text-xs text-muted-foreground">{t('rackIdLabel', { id: resolvedRack.id })}</span>
                          <Button variant="ghost" size="sm" onClick={() => { setResolvedRack(null); setRackError(null); setRackInput(""); }} className="h-6 w-6 p-0">
                            <X className="h-3 w-3" />
                          </Button>
                        </div>
                      ) : (
                        <div className="flex gap-2">
                          <Input
                            placeholder={t('enterRackCode')}
                            value={rackInput}
                            onChange={(e) => {
                              const val = e.target.value;
                              if (val.endsWith("*R")) {
                                const id = parseInt(val.slice(0, -2));
                                if (!isNaN(id)) handleRackById(id);
                              } else {
                                setRackInput(val);
                              }
                            }}
                            onKeyDown={(e) => e.key === "Enter" && handleRackByCode()}
                            className="max-w-xs"
                          />
                          <Button variant="outline" onClick={handleRackByCode} disabled={rackLoading || !rackInput.trim()}>
                            {rackLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : t('confirm')}
                          </Button>
                        </div>
                      )}
                      {rackError && <p className="text-sm text-destructive">{rackError}</p>}
                    </div>

                    {lockError && (
                      <p className="text-sm text-destructive">{lockError}</p>
                    )}

                    {!locked && (
                      <div className="flex items-end gap-2 flex-wrap">
                        <div className="space-y-1">
                          <Label className="flex items-center gap-1 text-sm">
                            <Printer className="h-3.5 w-3.5" />
                            {t('selectPrinter')}
                          </Label>
                          <Select
                            value={selectedPrinter?.uid ?? ""}
                            onValueChange={(uid) => setSelectedPrinter(printers.find(p => p.uid === uid) ?? null)}
                          >
                            <SelectTrigger className="w-48">
                              <SelectValue placeholder={printersLoading ? t('loadingPrinters') : t('selectPrinter')} />
                            </SelectTrigger>
                            <SelectContent>
                              {printers.map(p => (
                                <SelectItem key={p.uid} value={p.uid}>{p.name}</SelectItem>
                              ))}
                              {!printersLoading && printers.length === 0 && (
                                <div className="px-2 py-1.5 text-sm text-muted-foreground">{t('noPrintersFound')}</div>
                              )}
                            </SelectContent>
                          </Select>
                        </div>
                        <div className="space-y-1">
                          <Label className="text-sm">{t('labelsPerRoll')}</Label>
                          <Input
                            type="number"
                            min={1}
                            value={labelCopies}
                            onChange={(e) => setLabelCopies(e.target.value)}
                            className="w-24"
                          />
                        </div>
                        <Button
                          onClick={handleLockDetails}
                          disabled={!canLock || lockLoading}
                          className="flex items-center gap-2"
                        >
                          {lockLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Lock className="h-4 w-4" />}
                          {t('lockDetails')}
                        </Button>
                      </div>
                    )}

                  </CardContent>
                </Card>
              ))}

              {/* ── STEP 3: Add Rolls ──────────────────────────────────────── */}
              {locked && (
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base flex items-center gap-2">
                      <Plus className="h-4 w-4" />
                      {t('step3AddRolls')}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-start">
                      <div className="space-y-1">
                        <Label>{t('weightKgRequired')}</Label>
                        <Input
                          ref={weightRef}
                          type="number"
                          placeholder={t('weightExamplePlaceholder')}
                          value={weightInput}
                          onChange={(e) => setWeightInput(e.target.value)}
                          onKeyDown={(e) => e.key === "Enter" && handleWeightEnter()}
                        />
                        {addError && addErrorField === "weight" && (
                          <p className="text-sm text-destructive">{addError}</p>
                        )}
                      </div>
                      <div className="space-y-1">
                        <Label>
                          {t('length')} ({lockedDetails.lengthUnit === "yd" ? t('yardsShort') : t('metersShort')})
                          {lockedDetails.lengthUnit === "yd" && (
                            <span className="ml-1 text-xs text-muted-foreground">{t('savedAsMetersHint')}</span>
                          )}
                        </Label>
                        <Input
                          ref={lengthRef}
                          type="number"
                          placeholder={t('lengthExamplePlaceholder')}
                          value={lengthInput}
                          onChange={(e) => setLengthInput(e.target.value)}
                          onKeyDown={(e) => e.key === "Enter" && handleLengthEnter()}
                        />
                      </div>
                      <div className="space-y-1">
                        <Label>{t('rollLotLabel')}</Label>
                        {lockedDetails.originalRollId != null ? (
                          <>
                            <Input
                              ref={lotRef}
                              readOnly
                              value={lockedDetails.lotNumber ?? t('remnantLotInherited')}
                              className="text-muted-foreground"
                              onKeyDown={(e) => e.key === "Enter" && handleAddRoll()}
                            />
                            <p className="text-xs text-muted-foreground">{t('remnantLotInherited')}</p>
                          </>
                        ) : (
                          <>
                            <Input
                              ref={lotRef}
                              placeholder={t('enterLotNumber')}
                              value={rollLotInput}
                              onChange={(e) => setRollLotInput(e.target.value)}
                              onKeyDown={(e) => e.key === "Enter" && handleAddRoll()}
                            />
                            <p className="text-xs text-muted-foreground">{t('rollLotHint')}</p>
                          </>
                        )}
                        {addError && addErrorField === "lot" && (
                          <p className="text-sm text-destructive">{addError}</p>
                        )}
                      </div>
                    </div>

                    {!selectedPrinter && (
                      <p className="text-xs text-muted-foreground flex items-center gap-1">
                        <Printer className="h-3.5 w-3.5" />
                        {t('noPrinterSelectedHint')}
                      </p>
                    )}
                    {printError && (
                      <p className="text-sm text-amber-600">{printError}</p>
                    )}

                    <Button
                      onClick={handleAddRoll}
                      disabled={addLoading || !weightInput}
                      className="flex items-center gap-2"
                    >
                      {addLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
                      {t('addRoll')}
                    </Button>

                    {/* Session rolls table */}
                    {sessionRolls.length > 0 && (
                      <div className="mt-4 space-y-2">
                        <p className="text-sm font-medium">
                          {t('rollsAddedThisSession', { count: String(sessionRolls.length) })}
                        </p>
                        <Table>
                          <TableHeader>
                            <TableRow>
                              <TableHead>{t('rollId')}</TableHead>
                              <TableHead>{t('weightKg')}</TableHead>
                              <TableHead>{t('length')} (m)</TableHead>
                              <TableHead>{t('rack')}</TableHead>
                              <TableHead>{t('status')}</TableHead>
                              <TableHead>{t('linkedDelivery')}</TableHead>
                              <TableHead />
                            </TableRow>
                          </TableHeader>
                          <TableBody>
                            {sessionRolls.map((roll) => (
                              <TableRow key={roll.id}>
                                <TableCell>
                                  <Badge variant="outline">#{roll.id}</Badge>
                                </TableCell>
                                <TableCell>{roll.weight}</TableCell>
                                <TableCell>{roll.length ?? "—"}</TableCell>
                                <TableCell>
                                  {rollRackNames[roll.id] ? (
                                    <Badge variant="outline">{rollRackNames[roll.id]}</Badge>
                                  ) : "—"}
                                </TableCell>
                                <TableCell>
                                  <Badge variant="secondary">{roll.status}</Badge>
                                </TableCell>
                                <TableCell>
                                  {roll.matched_delivery_id != null ? (
                                    <Badge variant="outline" className="gap-1 text-green-700 border-green-400">
                                      <Check className="h-3 w-3" />
                                      {t('matchedToDelivery', { id: String(roll.matched_delivery_id) })}
                                    </Badge>
                                  ) : "—"}
                                </TableCell>
                                <TableCell>
                                  <div className="flex items-center justify-end gap-1">
                                  <Button
                                    variant="ghost"
                                    size="sm"
                                    className="h-7 px-2 text-xs flex items-center gap-1"
                                    disabled={!selectedPrinter}
                                    title={!selectedPrinter ? t('noPrinterSelectedHint') : undefined}
                                    onClick={() => handleReprintLabel(roll)}
                                  >
                                    <Printer className="h-3 w-3" />
                                    {t('reprintLabel')}
                                  </Button>
                                  <AlertDialog>
                                    <AlertDialogTrigger asChild>
                                      <Button
                                        variant="ghost"
                                        size="sm"
                                        className="h-7 px-2 text-xs flex items-center gap-1"
                                        disabled={roll.length == null || swappingRollId === roll.id}
                                        title={roll.length == null ? t('swapWeightLengthNoLength') : undefined}
                                      >
                                        {swappingRollId === roll.id
                                          ? <Loader2 className="h-3 w-3 animate-spin" />
                                          : <ArrowLeftRight className="h-3 w-3" />}
                                        {t('swapWeightLength')}
                                      </Button>
                                    </AlertDialogTrigger>
                                    <AlertDialogContent>
                                      <AlertDialogHeader>
                                        <AlertDialogTitle>{t('swapWeightLengthTitle', { id: String(roll.id) })}</AlertDialogTitle>
                                        <AlertDialogDescription>
                                          {t('swapWeightLengthDescription', {
                                            weight: String(roll.weight),
                                            length: String(roll.length ?? ""),
                                          })}
                                          {selectedPrinter && ` ${t('swapWeightLengthReprintHint')}`}
                                        </AlertDialogDescription>
                                      </AlertDialogHeader>
                                      <AlertDialogFooter>
                                        <AlertDialogCancel>{t('cancel')}</AlertDialogCancel>
                                        <AlertDialogAction onClick={() => handleSwapWeightLength(roll)}>
                                          {t('swapWeightLength')}
                                        </AlertDialogAction>
                                      </AlertDialogFooter>
                                    </AlertDialogContent>
                                  </AlertDialog>
                                  <AlertDialog>
                                    <AlertDialogTrigger asChild>
                                      <Button
                                        variant="ghost"
                                        size="sm"
                                        className="h-7 px-2 text-xs flex items-center gap-1 text-destructive hover:text-destructive"
                                        disabled={deletingRollId === roll.id}
                                      >
                                        {deletingRollId === roll.id
                                          ? <Loader2 className="h-3 w-3 animate-spin" />
                                          : <Trash2 className="h-3 w-3" />}
                                        {t('delete')}
                                      </Button>
                                    </AlertDialogTrigger>
                                    <AlertDialogContent>
                                      <AlertDialogHeader>
                                        <AlertDialogTitle>{t('deleteSessionRollTitle', { id: String(roll.id) })}</AlertDialogTitle>
                                        <AlertDialogDescription>{t('deleteSessionRollDescription')}</AlertDialogDescription>
                                      </AlertDialogHeader>
                                      <AlertDialogFooter>
                                        <AlertDialogCancel>{t('cancel')}</AlertDialogCancel>
                                        <AlertDialogAction
                                          className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
                                          onClick={() => handleDeleteRoll(roll)}
                                        >
                                          {t('delete')}
                                        </AlertDialogAction>
                                      </AlertDialogFooter>
                                    </AlertDialogContent>
                                  </AlertDialog>
                                  </div>
                                </TableCell>
                              </TableRow>
                            ))}
                          </TableBody>
                        </Table>
                      </div>
                    )}
                  </CardContent>
                </Card>
              )}
            </>
          )}
        </main>
      </div>

    </PageTransition>
  );
};

export default FabricRolls;
