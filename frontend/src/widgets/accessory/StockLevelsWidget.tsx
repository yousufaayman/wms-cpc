import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Gauge } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { fmtQty } from "@/components/accessory-items/AccessoryItemPicker";
import { useTranslation } from "@/hooks/useTranslation";
import { accessoryPackApi, type StockLevel } from "@/lib/api";
import WidgetCard from "../WidgetCard";
import { WidgetProps } from "../types";

/** Bar and text colour per level: red = under the minimum, amber = up to
    1.5 × the minimum (near the red line), green = above that. */
const TONE: Record<StockLevel["status"], { bar: string; text: string }> = {
  red: { bar: "bg-red-500", text: "text-red-700 dark:text-red-400" },
  amber: { bar: "bg-amber-500", text: "text-amber-700 dark:text-amber-400" },
  green: { bar: "bg-green-500", text: "text-green-700 dark:text-green-400" },
};

/** The bar is full at 2 × the minimum; the minimum sits at its middle. */
const BAR_FULL_PCT = 200;

/** Item 39: every item with a minimum stock, emptiest first. Free stock =
    on hand minus what issue lines not confirmed yet hold back. A row opens
    the item in Accessory Inventory. */
const StockLevelsWidget = ({ warehouseId }: WidgetProps) => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [rows, setRows] = useState<StockLevel[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    setRows(null);
    setError(false);
    accessoryPackApi.stockLevels(warehouseId).then(setRows).catch(() => setError(true));
  }, [warehouseId]);

  const red = rows?.filter((r) => r.status === "red").length ?? 0;
  const open = (r: StockLevel) =>
    navigate(`/accessory-inventory?warehouse=${warehouseId}&tab=packs&code=${encodeURIComponent(r.code)}`);

  let body;
  if (error) {
    body = <p className="text-sm text-destructive text-center py-2">{t("widgetLoadFailed")}</p>;
  } else if (!rows) {
    body = <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-8 w-full" />)}</div>;
  } else if (rows.length === 0) {
    body = <p className="text-sm text-muted-foreground text-center py-2">{t("msNoMinimums")}</p>;
  } else {
    body = (
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
          <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-red-500" />{t("msBelowMin")}</span>
          <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-amber-500" />{t("msNearMin")}</span>
          <span className="ms-auto">{red > 0 ? t("msItemsBelow") + `: ${red}` : t("msNoneBelow")}</span>
        </div>
        <ul className="divide-y">
          {rows.map((r) => {
            const pct = Number(r.level_pct);
            const tone = TONE[r.status];
            return (
              <li key={r.accessory_item_id}>
                <button type="button" className="w-full text-start py-1.5 hover:bg-muted rounded px-1 space-y-1" onClick={() => open(r)}>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs shrink-0">{r.code}</span>
                    <span className="text-sm flex-1 min-w-0 truncate">{r.description}</span>
                    <span className={`text-xs font-semibold shrink-0 w-14 text-end ${tone.text}`} dir="ltr">{fmtQty(pct)}%</span>
                  </div>
                  <div className="relative h-1.5 rounded-full bg-muted overflow-hidden">
                    <div className={`h-full ${tone.bar}`} style={{ width: `${Math.min(pct, BAR_FULL_PCT) / BAR_FULL_PCT * 100}%` }} />
                    {/* the minimum (red line) */}
                    <div className="absolute inset-y-0 start-1/2 w-px bg-foreground/40" />
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {t("msFree")}: <span dir="ltr">{fmtQty(r.free)}</span> · {t("msMinimum")}: <span dir="ltr">{fmtQty(r.min_stock)} {r.uom_code ?? ""}</span>
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    );
  }

  return (
    <WidgetCard
      title={t("msStockLevels")}
      icon={<Gauge className="h-4 w-4 text-primary" />}
      action={red > 0 ? (
        <Button variant="outline" size="sm" className="h-8"
          onClick={() => navigate(`/accessory-inventory?warehouse=${warehouseId}&tab=item&below=1`)}>
          {t("msBelowMin")}
        </Button>
      ) : undefined}
    >
      {body}
    </WidgetCard>
  );
};

export default StockLevelsWidget;
