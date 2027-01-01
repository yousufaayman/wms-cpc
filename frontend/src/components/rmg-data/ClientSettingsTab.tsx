/** RMG Data → Client Settings: how each client's cartons are checked at the
 * verification station when the PLM gave the carton no rule of its own. Saved as
 * soon as it is picked. Not set = carton, UPC and quantity. */
import { useState } from "react";
import { toast } from "sonner";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { rmgDataApi, type RmgClientSettings, type VerificationMethod } from "@/lib/api";
import type { TranslationKey } from "@/lib/translations";
import { useTranslation } from "@/hooks/useTranslation";
import { errorText } from "./shared";

const METHODS: Record<VerificationMethod, TranslationKey> = {
  uid_only: "rmgUidOnly",
  uid_upc_qty: "rmgUidUpcQty",
  every_piece: "rmgPieceScan",
};
const NOT_SET = "none"; // a Select item can't have an empty value

export function ClientSettingsTab({ clients, onSaved }: Readonly<{
  clients: RmgClientSettings[];
  onSaved: (client: RmgClientSettings) => void;
}>) {
  const { t } = useTranslation();
  const [saving, setSaving] = useState<number | null>(null);

  const save = async (client: RmgClientSettings, value: string) => {
    setSaving(client.id);
    try {
      onSaved(await rmgDataApi.setVerificationMethod(client.id, value === NOT_SET ? null : value as VerificationMethod));
      toast.success(t("accSaved"));
    } catch (e) {
      toast.error(errorText(e, t));
    } finally {
      setSaving(null);
    }
  };

  return (
    <div className="border rounded-md overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t("client")}</TableHead>
            <TableHead>{t("rmgVerificationMethod")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {clients.map((c) => (
            <TableRow key={c.id}>
              <TableCell className="font-medium">{c.name}</TableCell>
              <TableCell>
                <Select value={c.verification_method ?? NOT_SET} disabled={saving === c.id} onValueChange={(v) => save(c, v)}>
                  <SelectTrigger className="w-80 max-w-full" aria-label={`${c.name}: ${t("rmgVerificationMethod")}`}><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value={NOT_SET}>{t("rmgNotSet")}</SelectItem>
                    {(Object.keys(METHODS) as VerificationMethod[]).map((m) => (
                      <SelectItem key={m} value={m}>{t(METHODS[m])}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
