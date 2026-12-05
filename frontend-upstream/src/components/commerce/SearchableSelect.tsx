import { useMemo, useState, type ReactNode } from "react";
import { Check, ChevronsUpDown } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { cn } from "@/lib/utils";

export interface SearchableSelectOption {
  value: string;
  label: string;
  keywords?: string | undefined;
  hint?: string | undefined;
}

interface SearchableSelectProps {
  id: string;
  value: string;
  onValueChange: (value: string) => void;
  options: SearchableSelectOption[];
  placeholder: string;
  searchPlaceholder?: string | undefined;
  emptyText?: string | undefined;
  ariaInvalid?: boolean | undefined;
  disabled?: boolean | undefined;
  maxVisibleOptions?: number | undefined;
  footerAction?: ReactNode | undefined;
}

export function SearchableSelect({
  id,
  value,
  onValueChange,
  options,
  placeholder,
  searchPlaceholder = "Search...",
  emptyText = "No matching options.",
  ariaInvalid = false,
  disabled = false,
  maxVisibleOptions = 100,
  footerAction,
}: SearchableSelectProps) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");

  const selected = options.find(
    (opt) => opt.value.toLowerCase() === value.toLowerCase(),
  );

  const visibleOptions = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filtered = q
      ? options.filter((opt) =>
          `${opt.label} ${opt.value} ${opt.keywords ?? ""}`
            .toLowerCase()
            .includes(q),
        )
      : options;
    return filtered.slice(0, maxVisibleOptions);
  }, [options, search, maxVisibleOptions]);

  return (
    <Popover
      open={open}
      onOpenChange={(nextOpen) => {
        setOpen(nextOpen);
        if (!nextOpen) setSearch("");
      }}
    >
      <PopoverTrigger asChild>
        <Button
          id={id}
          type="button"
          variant="outline"
          role="combobox"
          aria-expanded={open}
          aria-invalid={ariaInvalid}
          disabled={disabled}
          className={cn(
            "h-11 w-full justify-between rounded-xl border border-input bg-card px-3.5 text-left text-[15px] font-normal hover:bg-card",
            !selected && "text-muted-foreground",
            ariaInvalid && "border-destructive",
          )}
        >
          <span className="truncate">
            {selected ? selected.label : placeholder}
          </span>
          <ChevronsUpDown className="ml-2 size-4 shrink-0 opacity-60" />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-[--radix-popover-trigger-width] p-0" align="start">
        <Command shouldFilter={false}>
          <CommandInput
            placeholder={searchPlaceholder}
            value={search}
            onValueChange={setSearch}
          />
          <CommandList>
            {visibleOptions.length === 0 ? (
              <CommandEmpty>{emptyText}</CommandEmpty>
            ) : (
              <CommandGroup>
                {visibleOptions.map((opt) => {
                  const isSelected =
                    opt.value.toLowerCase() === value.toLowerCase();
                  return (
                    <CommandItem
                      key={opt.value}
                      value={opt.value}
                      onSelect={() => {
                        onValueChange(opt.value);
                        setOpen(false);
                        setSearch("");
                      }}
                    >
                      <Check
                        className={cn(
                          "mr-2 size-4",
                          isSelected ? "opacity-100" : "opacity-0",
                        )}
                      />
                      <span className="flex-1 truncate">{opt.label}</span>
                      {opt.hint && (
                        <span className="ml-2 text-xs text-muted-foreground">
                          {opt.hint}
                        </span>
                      )}
                    </CommandItem>
                  );
                })}
              </CommandGroup>
            )}
          </CommandList>
          {footerAction && (
            <div className="border-t border-border p-1.5">{footerAction}</div>
          )}
        </Command>
      </PopoverContent>
    </Popover>
  );
}
