import { useQuery } from "@tanstack/react-query";
import { useLayoutEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import {
  conditions,
  label,
  statuses,
  useCategories,
  useInventory,
} from "./api";
import type { AssetListItem, Page } from "./api";

const pageSize = 50;
let lastPosition: { search: string; top: number; left: number } | undefined;

export function AssetsList() {
  const [params, setParams] = useSearchParams();
  const request = useInventory();
  const [selection, setSelection] = useState<string[]>([]);
  const categories = useCategories();
  const search = params.toString();
  const query = useQuery({
    queryKey: ["inventory", "assets", search],
    staleTime: 15_000,
    retry: false,
    queryFn: ({ signal }) =>
      request<Page<AssetListItem>>(`/assets?${search}`, { signal }),
  });
  const table = useRef<HTMLDivElement>(null);
  const restored = useRef(false);
  useLayoutEffect(() => {
    if (restored.current || !query.data) return;
    restored.current = true;
    if (lastPosition?.search === search) {
      window.scrollTo(0, lastPosition.top);
      if (table.current) table.current.scrollLeft = lastPosition.left;
    }
  }, [query.data, search]);

  function setFilter(name: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    if (name !== "offset") next.delete("offset");
    setParams(next);
  }

  const filters = [
    {
      key: "category_id",
      name: "Category",
      empty: "All categories",
      values: categories.data?.map((c) => [c.id, c.path || c.name]) ?? [],
    },
    {
      key: "status",
      name: "Status",
      empty: "All statuses",
      values: statuses.map((v) => [v, label(v)]),
    },
    {
      key: "condition",
      name: "Condition",
      empty: "All conditions",
      values: conditions.map((v) => [v, label(v)]),
    },
    {
      key: "archived",
      name: "Archive",
      empty: "Active",
      values: [
        ["archived", "Archived"],
        ["all", "All assets"],
      ],
    },
  ];
  const page = query.data;
  const last = page ? Math.min(page.total, page.offset + page.items.length) : 0;
  const backTo = "/assets" + (search ? "?" + search : "");

  return (
    <>
      <div className="page-heading">
        <h1>Assets</h1>
        <div className="form-actions">
          <Link className="action secondary" to="/assets/procurement">
            Procurement
          </Link>
          <Link className="action secondary" to="/assets/imports">
            Import
          </Link>
          <Link
            className="action secondary"
            to="/assets/export"
            state={{ selection, filters: search, backTo }}
          >
            Export{selection.length ? ` (${selection.length} selected)` : ""}
          </Link>
          <Link className="action" to="/assets/new" state={{ backTo }}>
            Add asset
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
          <label htmlFor="asset-search">Search assets</label>
          <div className="search-control">
            <input
              id="asset-search"
              name="q"
              type="search"
              maxLength={128}
              placeholder="Name, code or identifier"
              defaultValue={params.get("q") ?? ""}
            />
            <button type="submit">Search</button>
          </div>
        </form>
        {filters.map(({ key, name, empty, values }) => (
          <label key={key}>
            {name}
            <select
              value={params.get(key) ?? ""}
              onChange={(event) => setFilter(key, event.target.value)}
            >
              <option value="">{empty}</option>
              {values.map(([value, caption]) => (
                <option key={value} value={value}>
                  {caption}
                </option>
              ))}
            </select>
          </label>
        ))}
        <label>
          Sort by
          <select
            value={params.get("sort_by") ?? ""}
            onChange={(event) => setFilter("sort_by", event.target.value)}
          >
            <option value="">Last updated</option>
            <option value="name">Name</option>
            <option value="asset_code">Asset code</option>
            <option value="manufacturer">Manufacturer</option>
            <option value="model">Model</option>
            <option value="status">Status</option>
            <option value="condition">Condition</option>
            <option value="created_at">Date added</option>
          </select>
        </label>
        <label>
          Order
          <select
            value={params.get("sort_dir") ?? "desc"}
            onChange={(event) => setFilter("sort_dir", event.target.value)}
          >
            <option value="desc">Descending</option>
            <option value="asc">Ascending</option>
          </select>
        </label>
        {search && (
          <button
            type="button"
            className="secondary"
            onClick={() => setParams({})}
          >
            Reset
          </button>
        )}
      </div>
      {categories.isError && (
        <p role="alert">
          Could not load categories.{" "}
          <button onClick={() => void categories.refetch()}>
            Retry categories
          </button>
        </p>
      )}
      {query.isError && (
        <p role="alert">
          {query.error.message}{" "}
          <button onClick={() => void query.refetch()}>Retry assets</button>
        </p>
      )}
      <p role="status" className="result-count">
        {query.isPending
          ? "Loading assets…"
          : page
            ? page.items.length
              ? `Showing ${page.offset + 1}–${last} of ${page.total} assets`
              : page.total
                ? "No assets on this page."
                : "No assets match this view."
            : ""}
      </p>
      {selection.length > 0 && (
        <p>
          <button className="secondary" onClick={() => setSelection([])}>
            Clear selection
          </button>
        </p>
      )}
      {page && page.items.length > 0 && (
        <div
          className="table-scroll"
          role="region"
          aria-label="Asset results"
          tabIndex={0}
          ref={table}
        >
          <table>
            <caption className="visually-hidden">Asset inventory</caption>
            <thead>
              <tr>
                <th scope="col">
                  <span className="visually-hidden">Select for export</span>
                </th>
                <th scope="col">Asset code</th>
                <th scope="col">Name</th>
                <th scope="col">Category</th>
                <th scope="col">Manufacturer</th>
                <th scope="col">Model</th>
                <th scope="col">Serial number</th>
                <th scope="col">Location</th>
                <th scope="col">Custodian</th>
                <th scope="col">Ownership</th>
                <th scope="col">Vendor / invoice</th>
                <th scope="col">Quantity</th>
                <th scope="col">Status</th>
                <th scope="col">Condition</th>
                <th scope="col">Last updated</th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((asset) => (
                <tr key={asset.id}>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Select ${asset.asset_code} for export`}
                      checked={selection.includes(asset.id)}
                      disabled={
                        selection.length >= 1000 &&
                        !selection.includes(asset.id)
                      }
                      onChange={(event) =>
                        setSelection(
                          event.target.checked
                            ? [...selection, asset.id]
                            : selection.filter((id) => id !== asset.id),
                        )
                      }
                    />
                  </td>
                  <td>
                    <Link
                      to={`/assets/${asset.id}`}
                      state={{ backTo }}
                      onClick={() => {
                        lastPosition = {
                          search,
                          top: window.scrollY,
                          left: table.current?.scrollLeft ?? 0,
                        };
                      }}
                    >
                      {asset.asset_code}
                    </Link>
                  </td>
                  <td>
                    {asset.name}
                    {asset.archived_at && (
                      <span className="state archived">Archived</span>
                    )}
                  </td>
                  <td>
                    {asset.category_path ??
                      asset.category_name ??
                      categories.data?.find((c) => c.id === asset.category_id)
                        ?.path ??
                      categories.data?.find((c) => c.id === asset.category_id)
                        ?.name ??
                      "—"}
                  </td>
                  <td>{asset.manufacturer ?? "—"}</td>
                  <td>{asset.model ?? "—"}</td>
                  <td>{asset.serial_number ?? "—"}</td>
                  <td>{asset.location_name ?? "—"}</td>
                  <td>
                    {asset.holder_id && asset.holder_name ? (
                      <Link to={`/people/${asset.holder_id}`}>
                        {asset.holder_name}
                      </Link>
                    ) : asset.status === "in_use" ? (
                      "In use (unassigned)"
                    ) : (
                      "—"
                    )}
                  </td>
                  <td>{asset.ownership ?? "—"}</td>
                  <td>
                    {asset.vendor_name
                      ? asset.invoice_reference
                        ? `${asset.vendor_name} · ${asset.invoice_reference}`
                        : asset.vendor_name
                      : (asset.invoice_reference ?? "—")}
                  </td>
                  <td>{asset.stock_quantity ?? "—"}</td>
                  <td>
                    <span className="state">{label(asset.status)}</span>
                  </td>
                  <td>{label(asset.condition)}</td>
                  <td>
                    <time dateTime={asset.updated_at}>
                      {new Date(asset.updated_at).toLocaleDateString()}
                    </time>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {page && (page.offset > 0 || last < page.total) && (
        <nav aria-label="Asset pages" className="pagination">
          <button
            type="button"
            disabled={page.offset === 0}
            onClick={() =>
              setFilter(
                "offset",
                page.offset > pageSize ? String(page.offset - pageSize) : "",
              )
            }
          >
            Previous
          </button>
          <button
            type="button"
            disabled={last >= page.total || page.offset >= 100_000}
            onClick={() => setFilter("offset", String(page.offset + pageSize))}
          >
            Next
          </button>
        </nav>
      )}
    </>
  );
}
