import { useState } from "react";
import { itemLabel, params, useDebounced, usePeopleQuery } from "./api";
import type { Selectable, SelectionPage } from "./api";

export function Selector({
  label,
  path,
  value,
  selected,
  choose,
  exclude = [],
  required = false,
}: {
  label: string;
  path: string;
  value: string;
  selected?: string;
  choose: (id: string, item?: Selectable) => void;
  exclude?: string[];
  required?: boolean;
}) {
  const [input, setInput] = useState("");
  const query = useDebounced(input);
  const rows = usePeopleQuery<SelectionPage>(
    `${path}${path.includes("?") ? "&" : "?"}${params({ q: query, limit: 25 })}`,
  );
  const options =
    rows.data?.items.filter((item) => !exclude.includes(item.id)) ?? [];
  return (
    <div className="selector">
      <label>
        Search {label.toLowerCase()}
        <input
          type="search"
          value={input}
          maxLength={path.startsWith("/credentials") ? 100 : 128}
          onChange={(event) => setInput(event.target.value)}
        />
      </label>
      <label>
        {label}
        <select
          required={required}
          value={value}
          onChange={(event) => {
            const item = options.find(
              (option) => option.id === event.target.value,
            );
            choose(event.target.value, item);
          }}
        >
          <option value="">{required ? "Select a record" : "None"}</option>
          {value && !options.some((item) => item.id === value) && (
            <option value={value}>{selected || "Selected record"}</option>
          )}
          {options.map((item) => (
            <option key={item.id} value={item.id}>
              {itemLabel(item)}
            </option>
          ))}
        </select>
      </label>
      {rows.isError && (
        <p role="alert">
          {rows.error.message}{" "}
          <button type="button" onClick={() => void rows.refetch()}>
            Retry {label.toLowerCase()}
          </button>
        </p>
      )}
      {rows.data && rows.data.total > 25 && (
        <small>Search to narrow these results.</small>
      )}
    </div>
  );
}
