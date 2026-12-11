import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Wrench } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { fmtQty } from "@/components/accessory-items/AccessoryItemPicker";
import { useTranslation } from "@/hooks/useTranslation";
import { returnableToolApi, type ReturnableOverdue } from "@/lib/api";
import WidgetCard from "../WidgetCard";
import { WidgetProps } from "../types";

const DAY_CHOICES = [7, 14, 30];

/** Item 34: returnable tools out on a sewing line for more than N days
    (7 by default; 14 / 30 to choose), longest first. A row opens the
    Returnable Tools page on the By line tab. */
const ToolsOutTooLongWidget = ({ warehouseId }: WidgetProps) => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [days, setDays] = useState(7);
  const [rows, setRows] = useState<ReturnableOverdue[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    setRows(null);
    setError(false);
    returnableToolApi.overdue(warehouseId, days).then(setRows).catch(() => setError(true));
  }, [warehouseId, days]);

  let body;
  if (error) {
    body = <p className="text-sm text-destructive text-center py-2">{t("widgetLoadFailed")}</p>;
  } else if (!rows) {
    body = <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-8 w-full" />)}</div>;
  } else if (rows.length === 0) {
    body = <p className="text-sm text-muted-foreground text-center py-2">{t("toolsNoneOut")}</p>;
  } else {
    body = (
      <ul className="divide-y">
        {rows.map((r) => (
          <li key={`${r.unit_id}-${r.phase_id}`}>
            <button type="button" className="w-full text-start py-1.5 hover:bg-muted rounded px-1 flex items-center gap-2"
              onClick={() => navigate(`/returnable-tools?warehouse=${warehouseId}&tab=lines`)}>
              <span className="font-mono text-xs w-16 shrink-0">{r.barcode}</span>
              <span className="text-sm flex-1 min-w-0 truncate">{r.item_code} · {r.item_description}</span>
              <span className="text-xs text-muted-foreground shrink-0">{r.phase_name} · {fmtQty(r.qty)}</span>
              <span className="text-xs font-semibold text-amber-700 dark:text-amber-400 shrink-0 w-10 text-end">{r.days_out}</span>
            </button>
          </li>
        ))}
      </ul>
    );
  }

  return (
    <WidgetCard
      title={t("toolsOverdueTitle")}
      icon={<Wrench className="h-4 w-4 text-primary" />}
      action={
        <Select value={String(days)} onValueChange={(v) => setDays(Number(v))}>
          <SelectTrigger className="h-8 w-36"><SelectValue /></SelectTrigger>
          <SelectContent>
            {DAY_CHOICES.map((d) => (
              <SelectItem key={d} value={String(d)}>{t("toolsOverdueDays", { days: String(d) })}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      }
    >
      {body}
    </WidgetCard>
  );
};

export default ToolsOutTooLongWidget;
