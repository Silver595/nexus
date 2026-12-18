import { useId, useRef, useState } from "react";
import { label } from "../assets/api";
import type { AssetListItem, Page } from "../assets/api";
import { params, useDebounced, usePeopleQuery } from "./api";

type Eligibility =
  | { kind: "assign"; reason: string }
  | { kind: "transfer"; reason: string }
  | { kind: "ineligible" | "excluded"; reason: string };

export function assetEligibility(
  item: AssetListItem,
  targetPersonId?: string,
  allowTransfer = true,
  exclude: string[] = [],
): Eligibility {
  if (exclude.includes(item.id)) {
    return { kind: "excluded", reason: "Already added to selection." };
  }
  if (item.tracking_mode === "quantity") {
    return {
      kind: "ineligible",
      reason: "Quantity-tracked stock records use stock movements.",
    };
  }
  if (item.archived_at) {
    return {
      kind: "ineligible",
      reason: "Archived assets must be restored before assignment.",
    };
  }
  if (item.holder_id) {
    if (targetPersonId && item.holder_id === targetPersonId) {
      return {
        kind: "ineligible",
        reason: `Already assigned to ${item.holder_name ?? "this person"}.`,
      };
    }
    if (allowTransfer) {
      return {
        kind: "transfer",
        reason: `Currently held by ${item.holder_name} (${item.holder_code}) — select to transfer`,
      };
    }
    return {
      kind: "ineligible",
      reason: `Currently held by ${item.holder_name} (${item.holder_code}); transfer individually.`,
    };
  }
  if (item.condition === "damaged" || item.condition === "non_functional") {
    return {
      kind: "ineligible",
      reason: `Condition is ${label(item.condition)}.`,
    };
  }
  if (item.status !== "available" && item.status !== "in_use") {
    return {
      kind: "ineligible",
      reason: `Status is ${label(item.status)}.`,
    };
  }
  return {
    kind: "assign",
    reason:
      item.status === "in_use"
        ? "In use with no named holder — eligible"
        : "Available — eligible",
  };
}

export function AssetSelector({
  label: fieldLabel = "Asset",
  selected,
  targetPersonId,
  allowTransfer = true,
  exclude = [],
  onSelect,
  onClear,
}: {
  label?: string;
  selected: AssetListItem | null;
  targetPersonId?: string;
  allowTransfer?: boolean;
  exclude?: string[];
  onSelect: (item: AssetListItem, action: "assign" | "transfer") => void;
  onClear?: () => void;
}) {
  const inputId = useId();
  const listId = useId();
  const statusId = useId();
  const containerRef = useRef<HTMLDivElement>(null);
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [blockedNote, setBlockedNote] = useState("");
  const query = useDebounced(search);
  const results = usePeopleQuery<Page<AssetListItem>>(
    `/assets?${params({ q: query, archived: "active", limit: 25 })}`,
    open || !!query,
  );
  const items = results.data?.items ?? [];

  function activate(item: AssetListItem) {
    const eligibility = assetEligibility(
      item,
      targetPersonId,
      allowTransfer,
      exclude,
    );
    if (eligibility.kind === "ineligible" || eligibility.kind === "excluded") {
      setBlockedNote(
        `${item.asset_code} cannot be assigned: ${eligibility.reason}`,
      );
      return;
    }
    setBlockedNote("");
    setOpen(false);
    setActiveIndex(-1);
    onSelect(item, eligibility.kind);
  }

  const activeOptionId =
    open && activeIndex >= 0 && items[activeIndex]
      ? `${listId}-${items[activeIndex].id}`
      : undefined;

  return (
    <div
      className="asset-selector"
      ref={containerRef}
      onBlur={(event) => {
        if (
          !event.relatedTarget ||
          !containerRef.current?.contains(event.relatedTarget as Node)
        ) {
          setOpen(false);
        }
      }}
    >
      <label htmlFor={inputId}>{fieldLabel}</label>
      <div className="asset-combobox">
        <input
          id={inputId}
          type="search"
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-activedescendant={activeOptionId}
          aria-autocomplete="list"
          aria-describedby={statusId}
          maxLength={128}
          placeholder="Search code, name, model, serial or IMEI"
          value={search}
          onFocus={() => setOpen(true)}
          onChange={(event) => {
            setSearch(event.target.value);
            setBlockedNote("");
            setOpen(true);
            setActiveIndex(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") {
              event.preventDefault();
              setOpen(true);
              setActiveIndex((index) =>
                items.length ? Math.min(index + 1, items.length - 1) : -1,
              );
            } else if (event.key === "ArrowUp") {
              event.preventDefault();
              setOpen(true);
              setActiveIndex((index) => (index > 0 ? index - 1 : 0));
            } else if (event.key === "Home" && open && items.length) {
              event.preventDefault();
              setActiveIndex(0);
            } else if (event.key === "End" && open && items.length) {
              event.preventDefault();
              setActiveIndex(items.length - 1);
            } else if (event.key === "Escape") {
              setOpen(false);
              setActiveIndex(-1);
            } else if (event.key === "Enter" && open) {
              event.preventDefault();
              const target = items[activeIndex >= 0 ? activeIndex : 0];
              if (target) activate(target);
            }
          }}
        />
        {!open && (
          <button
            type="button"
            className="secondary"
            onClick={() => setOpen(true)}
          >
            Browse
          </button>
        )}
        {selected && onClear && (
          <button
            type="button"
            className="secondary"
            onClick={() => {
              onClear();
              setBlockedNote("");
            }}
          >
            Clear
          </button>
        )}
      </div>
      {selected && (
        <p className="asset-selected" role="status">
          Selected: <strong>{selected.asset_code}</strong> {selected.name}
          {selected.location_name ? ` · ${selected.location_name}` : ""}
          {selected.holder_name
            ? ` · Held by ${selected.holder_name}`
            : selected.status === "in_use"
              ? " · In use (no current holder)"
              : ` · ${label(selected.status)}`}
        </p>
      )}
      <div id={statusId} className="result-count" role="status">
        {results.isPending && open && "Searching assets…"}
        {results.data &&
          open &&
          (items.length === 0
            ? query
              ? `No assets match "${query}".`
              : "No active assets found."
            : results.data.total > 25
              ? `Showing 25 of ${results.data.total} assets. Type to narrow results.`
              : `${results.data.total} matching ${results.data.total === 1 ? "asset" : "assets"}.`)}
      </div>
      {results.isError && (
        <p role="alert">
          {results.error.message}{" "}
          <button type="button" onClick={() => void results.refetch()}>
            Retry asset search
          </button>
        </p>
      )}
      {blockedNote && <p role="alert">{blockedNote}</p>}
      {open && items.length > 0 && (
        <ul
          id={listId}
          role="listbox"
          aria-label={`${fieldLabel} options`}
          className="asset-listbox"
        >
          {items.map((item, index) => {
            const eligibility = assetEligibility(
              item,
              targetPersonId,
              allowTransfer,
              exclude,
            );
            const ineligible =
              eligibility.kind === "ineligible" ||
              eligibility.kind === "excluded";
            const active = index === activeIndex;
            const isSelected = selected?.id === item.id;
            return (
              <li
                key={item.id}
                id={`${listId}-${item.id}`}
                role="option"
                aria-selected={isSelected}
                aria-disabled={ineligible}
                className={[
                  "asset-option",
                  active ? "active" : "",
                  isSelected ? "selected" : "",
                  ineligible ? "ineligible" : "",
                  eligibility.kind === "transfer" ? "transfer" : "",
                ]
                  .filter(Boolean)
                  .join(" ")}
                onMouseDown={(event) => {
                  event.preventDefault();
                }}
                onClick={() => {
                  activate(item);
                }}
              >
                <div className="asset-option-title">
                  <strong>{item.asset_code}</strong> {item.name}
                  {item.model ? ` · ${item.model}` : ""}
                  {item.serial_number ? ` · S/N ${item.serial_number}` : ""}
                </div>
                <div className="asset-option-meta">
                  {item.category_name ? `${item.category_name} · ` : ""}
                  {label(item.status)} · {label(item.condition)}
                  {item.location_name ? ` · ${item.location_name}` : ""}
                </div>
                <div className="asset-option-reason">{eligibility.reason}</div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
