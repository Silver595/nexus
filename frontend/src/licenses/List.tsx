import { useLayoutEffect, useRef } from "react";
import { Link, useSearchParams } from "react-router";
import { label } from "../assets/api";
import type { Page } from "../assets/api";
import { usePeopleQuery } from "../people/api";
import { useDownload } from "../spreadsheets/api";
import { Pager } from "../spreadsheets/Pager";
import type { Entitlement } from "./model";

const filters = {
  status: ["active", "upcoming", "due_soon", "expired", "archived"],
  license_type: ["subscription", "perpetual"],
  allocation_model: ["user", "device"],
  sort: ["product", "expiry", "renewal"],
};
let position: { search: string; top: number; left: number } | undefined;

export function Licenses() {
  const [params, setParams] = useSearchParams();
  const search = params.toString();
  const licenses = usePeopleQuery<Page<Entitlement>>(
    `/licenses/entitlements?${search}`,
  );
  const download = useDownload();
  const table = useRef<HTMLDivElement>(null);
  const restored = useRef(false);
  const backTo = `/licenses${search ? `?${search}` : ""}`;
  useLayoutEffect(() => {
    if (!licenses.data || restored.current) return;
    restored.current = true;
    if (position?.search === search) {
      window.scrollTo(0, position.top);
      if (table.current) table.current.scrollLeft = position.left;
    }
  }, [licenses.data, search]);

  function setFilter(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "offset") next.delete("offset");
    setParams(next);
  }

  return (
    <>
      <div className="page-heading">
        <h1>Licenses</h1>
        <div className="form-actions">
          <Link to="/licenses/catalog" className="action secondary">
            Software catalog
          </Link>
          <Link to="/licenses/imports" className="action secondary">
            Import
          </Link>
          <Link to="/licenses/new" state={{ backTo }} className="action">
            Add entitlement
          </Link>
        </div>
      </div>
      <div className="inventory-toolbar">
        <form
          className="search-form"
          key={params.get("q") ?? ""}
          onSubmit={(event) => {
            event.preventDefault();
            setFilter(
              "q",
              String(new FormData(event.currentTarget).get("q")).trim(),
            );
          }}
        >
          <label htmlFor="license-search">Search licenses</label>
          <div className="search-control">
            <input
              id="license-search"
              name="q"
              type="search"
              maxLength={128}
              defaultValue={params.get("q") ?? ""}
            />
            <button>Search</button>
          </div>
        </form>
        {Object.entries(filters).map(([key, options]) => (
          <label key={key}>
            {key === "sort" ? "Sort by" : label(key)}
            <select
              value={params.get(key) ?? ""}
              onChange={(event) => setFilter(key, event.target.value)}
            >
              <option value="">
                {key === "sort"
                  ? "Reference"
                  : key === "status"
                    ? "All unarchived"
                    : "All"}
              </option>
              {options.map((option) => (
                <option key={option} value={option}>
                  {label(option)}
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <div className="form-actions">
        {["xlsx", "csv"].map((format) => (
          <button
            key={format}
            className="secondary"
            disabled={!!download.pending}
            onClick={() => {
              const query = new URLSearchParams(params);
              query.delete("offset");
              query.set("format", format);
              void download.download(
                `/licenses/export?${query}`,
                `nexus-licenses.${format}`,
              );
            }}
          >
            Export {format.toUpperCase()}
          </button>
        ))}
      </div>
      {download.error && <p role="alert">{download.error}</p>}
      {download.pending && <p role="status">{download.pending}</p>}
      {licenses.isPending && <p role="status">Loading licenses…</p>}
      {licenses.isError && (
        <p role="alert">
          {licenses.error.message}{" "}
          <button onClick={() => void licenses.refetch()}>Retry</button>
        </p>
      )}
      {licenses.data && (
        <>
          <div
            className="table-scroll"
            role="region"
            aria-label="Licenses table"
            tabIndex={0}
            ref={table}
          >
            <table>
              <thead>
                <tr>
                  {[
                    "Reference",
                    "Software",
                    "License type",
                    "Allocation",
                    "Assigned",
                    "Available",
                    "Expiry",
                    "Renewal",
                    "Status",
                  ].map((heading) => (
                    <th scope="col" key={heading}>
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {licenses.data.items.map((item) => (
                  <tr key={item.id}>
                    <th scope="row">
                      <Link
                        to={`/licenses/${item.id}`}
                        state={{ backTo }}
                        onClick={() => {
                          position = {
                            search,
                            top: window.scrollY,
                            left: table.current?.scrollLeft ?? 0,
                          };
                        }}
                      >
                        {item.reference}
                      </Link>
                    </th>
                    <td>{item.product}</td>
                    <td>{label(item.license_type)}</td>
                    <td>{label(item.allocation_model)}</td>
                    <td>{item.allocated}</td>
                    <td>{item.available ?? "Unmetered"}</td>
                    <td>{item.expires_on ?? "—"}</td>
                    <td>{item.renewal_on ?? "—"}</td>
                    <td>{label(item.status)}</td>
                  </tr>
                ))}
                {!licenses.data.items.length && (
                  <tr>
                    <td colSpan={9}>No licenses match these filters.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <Pager
            offset={licenses.data.offset}
            limit={licenses.data.limit}
            total={licenses.data.total}
            label="License pages"
            change={(offset) => setFilter("offset", String(offset))}
          />
        </>
      )}
    </>
  );
}
