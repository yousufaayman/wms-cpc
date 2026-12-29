import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Check, ChevronsUpDown, Plus } from "lucide-react";
import { useTranslation } from "@/hooks/useTranslation";

export interface ComboItem<T extends number | string = number> {
  id: T;
  label: string;
  /** Optional heading; items with the same group are listed under it, in order of first appearance. */
  group?: string;
}

/** Searchable single-select combobox — same UX as the roll-ingestion pages. */
export function Combobox<T extends number | string = number>({
  items, value, onSelect, placeholder, disabled = false, onCreate,
}: Readonly<{
  items: ComboItem<T>[];
  value: NoInfer<T> | null;
  onSelect: (id: NoInfer<T>) => void;
  placeholder: string;
  disabled?: boolean;
  /** When provided, typing a name with no exact match offers to create it. */
  onCreate?: (name: string) => Promise<void> | void;
}>) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const { t } = useTranslation();
  const selected = items.find((i) => i.id === value);
  const trimmed = query.trim();
  const canCreate = !!onCreate && trimmed !== "" &&
    !items.some((i) => i.label.trim().toLowerCase() === trimmed.toLowerCase());
  const groups = [...new Set(items.map((i) => i.group))];
  const renderItem = (item: ComboItem<T>) => (
    <CommandItem
      key={String(item.id)}
      value={`${item.label}\u200b${item.id}`} // unique even when two labels are equal
      onSelect={() => { onSelect(item.id); setOpen(false); }}
    >
      <Check className={`mr-2 h-4 w-4 ${value === item.id ? "opacity-100" : "opacity-0"}`} />
      {item.label}
    </CommandItem>
  );

  return (
    <Popover open={open} onOpenChange={o => { setOpen(o); if (!o) setQuery(""); }}>
      <PopoverTrigger asChild>
        <Button
          variant="outline"
          role="combobox"
          className="w-full min-w-0 justify-between font-normal"
          disabled={disabled}
        >
          <span className="truncate">{selected ? selected.label : placeholder}</span>
          <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-full p-0" align="start">
        <Command>
          <CommandInput placeholder={t('search')} value={query} onValueChange={setQuery} />
          <CommandList>
            <CommandEmpty>{t('noResults')}</CommandEmpty>
            {groups.filter((g) => g !== undefined).map((g) => (
              <CommandGroup key={g} heading={g}>
                {items.filter((i) => i.group === g).map(renderItem)}
              </CommandGroup>
            ))}
            <CommandGroup>
              {items.filter((i) => i.group === undefined).map(renderItem)}
              {canCreate && (
                <CommandItem
                  value={`__create__${trimmed}`}
                  onSelect={async () => { await onCreate!(trimmed); setOpen(false); setQuery(""); }}
                >
                  <Plus className="mr-2 h-4 w-4" />
                  {t('createNamed')} "{trimmed}"
                </CommandItem>
              )}
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}

/**
 * Searchable multi-select dropdown (item 36 Stock Count filters). Nothing
 * ticked = `allLabel` (no filter). The button shows the ticked labels; a
 * ticked value that's no longer offered stays listed so it can be unticked.
 */
export function MultiCombobox<T extends number | string = number>({
  items, value, onChange, allLabel, disabled = false,
}: Readonly<{
  items: ComboItem<T>[];
  value: NoInfer<T>[];
  onChange: (ids: NoInfer<T>[]) => void;
  allLabel: string;
  disabled?: boolean;
}>) {
  const [open, setOpen] = useState(false);
  const { t } = useTranslation();
  const toggle = (id: T) => onChange(value.includes(id) ? value.filter((x) => x !== id) : [...value, id]);
  const labels = value.map((id) => items.find((i) => i.id === id)?.label ?? String(id));
  const shown = labels.length === 0 ? allLabel
    : labels.length <= 2 ? labels.join(", ") : `${labels.slice(0, 2).join(", ")} +${labels.length - 2}`;
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="outline" role="combobox" className="w-full min-w-0 justify-between font-normal" disabled={disabled}>
          <span className={`truncate ${labels.length === 0 ? "text-muted-foreground" : ""}`}>{shown}</span>
          <ChevronsUpDown className="ms-2 h-4 w-4 shrink-0 opacity-50" />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-[--radix-popover-trigger-width] min-w-64 p-0" align="start">
        <Command>
          <CommandInput placeholder={t('search')} />
          <CommandList>
            <CommandEmpty>{t('noResults')}</CommandEmpty>
            <CommandGroup>
              {items.map((item) => (
                <CommandItem key={String(item.id)} value={`${item.label}\u200b${item.id}`} onSelect={() => toggle(item.id)}>
                  <Check className={`me-2 h-4 w-4 ${value.includes(item.id) ? "opacity-100" : "opacity-0"}`} />
                  {item.label}
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
          {value.length > 0 && (
            <div className="border-t p-1">
              <Button variant="ghost" size="sm" className="w-full" onClick={() => onChange([])}>{t('clearAll')}</Button>
            </div>
          )}
        </Command>
      </PopoverContent>
    </Popover>
  );
}
