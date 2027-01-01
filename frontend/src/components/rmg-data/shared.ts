/** Small helpers shared by the RMG Data tabs. */
import type { RmgOption } from "@/lib/api";
import type { ComboItem } from "@/components/Combobox";
import type { TranslationKey } from "@/lib/translations";

export const toCombo = (options: RmgOption[]): ComboItem[] => options.map((o) => ({ id: o.id, label: o.name }));

/** Short codes the server answers with → the sentence to show. */
const ERRORS: Record<string, TranslationKey> = {
  bad_upc: "rmgBadUpc",
  upc_taken: "rmgUpcTaken",
  ratio_code_exists: "rmgRatioExists",
  ratio_code_required: "rmgRatioCodeRequired",
  ratio_needs_size: "rmgRatioNeedsSize",
  ratio_in_use: "rmgRatioInUse",
  not_import_sheet: "accImportNotSheet",
  no_rows: "accImportNoRows",
  too_many_rows: "rmgImportTooManyRows",
  too_big: "accImportTooBig",
  has_errors: "accImportHasErrors",
};

export const errorText = (e: unknown, t: (key: TranslationKey) => string): string => {
  const message = e instanceof Error ? e.message : "";
  return ERRORS[message] ? t(ERRORS[message]) : message || t("error");
};
