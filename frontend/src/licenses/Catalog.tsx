import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { useInventory } from "../assets/api";
import type { Page } from "../assets/api";
import { usePeopleQuery } from "../people/api";
import { useTask } from "../spreadsheets/api";
import { Pager } from "../spreadsheets/Pager";
import { productLabel } from "./model";
import type { Product } from "./model";

export function Catalog() {
  const [params, setParams] = useSearchParams();
  const items = usePeopleQuery<Page<Product>>(`/licenses/products?${params}`);
  return (
    <>
      <Link className="back-link" to="/licenses">
        Back to licenses
      </Link>
      <div className="page-heading">
        <h1>Software catalog</h1>
        <Link to="/licenses/catalog/new" className="action">
          Add product
        </Link>
      </div>
      <form
        className="inventory-toolbar"
        key={params.get("q") ?? ""}
        onSubmit={(event) => {
          event.preventDefault();
          const q = String(new FormData(event.currentTarget).get("q")).trim();
          setParams({ q, status: params.get("status") ?? "active" });
        }}
      >
        <label>
          Search software
          <input
            name="q"
            type="search"
            maxLength={128}
            defaultValue={params.get("q") ?? ""}
          />
        </label>
        <button>Search</button>
        <label>
          Archive
          <select
            value={params.get("status") ?? "active"}
            onChange={(event) =>
              setParams({
                q: params.get("q") ?? "",
                status: event.target.value,
              })
            }
          >
            <option value="active">Active</option>
            <option value="archived">Archived</option>
            <option value="all">All products</option>
          </select>
        </label>
      </form>
      {items.isPending && <p role="status">Loading software…</p>}
      {items.isError && (
        <p role="alert">
          {items.error.message}{" "}
          <button onClick={() => void items.refetch()}>Retry</button>
        </p>
      )}
      {items.data && (
        <>
          <div
            className="table-scroll"
            role="region"
            aria-label="Software catalog table"
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  <th scope="col">Publisher</th>
                  <th scope="col">Product</th>
                  <th scope="col">Edition or plan</th>
                  <th scope="col">Version</th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {items.data.items.map((item) => (
                  <tr key={item.id}>
                    <td>{item.publisher}</td>
                    <th scope="row">
                      <Link to={`/licenses/catalog/${item.id}`}>
                        {item.name}
                      </Link>
                    </th>
                    <td>{item.edition || "—"}</td>
                    <td>{item.product_version || "—"}</td>
                    <td>{item.archived_at ? "Archived" : "Active"}</td>
                  </tr>
                ))}
                {!items.data.items.length && (
                  <tr>
                    <td colSpan={5}>
                      No software products match these filters.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <Pager
            offset={items.data.offset}
            limit={items.data.limit}
            total={items.data.total}
            label="Catalog pages"
            change={(offset) => {
              const next = new URLSearchParams(params);
              next.set("offset", String(offset));
              setParams(next);
            }}
          />
        </>
      )}
    </>
  );
}

export function ProductEditor() {
  const { id } = useParams();
  const item = usePeopleQuery<Product>(`/licenses/products/${id}`, !!id);
  if (id && item.isPending) return <p role="status">Loading product…</p>;
  if (id && item.isError)
    return (
      <p role="alert">
        {item.error.message}{" "}
        <button onClick={() => void item.refetch()}>Retry</button>
      </p>
    );
  return <ProductForm key={id ?? "new"} item={item.data} />;
}

function ProductForm({ item }: { item?: Product }) {
  const request = useInventory();
  const queries = useQueryClient();
  const navigate = useNavigate();
  const task = useTask();
  const [notice, setNotice] = useState("");
  const path = `/licenses/products${item ? "/" + item.id : ""}`;

  return (
    <>
      <Link className="back-link" to="/licenses/catalog">
        Back to software catalog
      </Link>
      <h1>{item ? productLabel(item) : "Add software product"}</h1>
      <form
        className="inventory-form"
        onSubmit={(event) => {
          event.preventDefault();
          const values = new FormData(event.currentTarget);
          const description = String(values.get("description") ?? "").trim();
          void task.run("Saving software…", async () => {
            const result = await request<Product>(path, {
              method: item ? "PATCH" : "POST",
              body: {
                ...Object.fromEntries(values),
                description: description || null,
                version: item?.version,
              },
            });
            queries.setQueryData(
              ["inventory", "licenses", `/licenses/products/${result.id}`],
              result,
            );
            void queries.invalidateQueries({
              queryKey: ["inventory", "licenses"],
            });
            setNotice("Software product saved.");
            if (!item)
              void navigate(`/licenses/catalog/${result.id}`, {
                replace: true,
              });
          });
        }}
      >
        <fieldset disabled={!!task.pending || !!item?.archived_at}>
          <label>
            Publisher
            <input
              name="publisher"
              defaultValue={item?.publisher}
              maxLength={120}
              required
            />
          </label>
          <label>
            Product name
            <input
              name="name"
              defaultValue={item?.name}
              maxLength={120}
              required
            />
          </label>
          <label>
            Edition or plan
            <input
              name="edition"
              defaultValue={item?.edition}
              maxLength={120}
            />
          </label>
          <label>
            Version
            <input
              name="product_version"
              defaultValue={item?.product_version}
              maxLength={80}
            />
          </label>
          <label>
            Description
            <textarea
              name="description"
              defaultValue={item?.description ?? ""}
              maxLength={1000}
            />
          </label>
        </fieldset>
        <div className="form-actions">
          {!item?.archived_at && (
            <button disabled={!!task.pending}>Save product</button>
          )}
          {item && (
            <button
              type="button"
              className="secondary"
              disabled={!!task.pending}
              onClick={() => {
                const action = item.archived_at ? "restore" : "archive";
                if (
                  action === "archive" &&
                  !window.confirm("Archive this software product?")
                )
                  return;
                void task.run("Updating software…", async () => {
                  const updated = await request<Product>(`${path}/${action}`, {
                    method: "POST",
                    body: { version: item.version },
                  });
                  queries.setQueryData(
                    ["inventory", "licenses", path],
                    updated,
                  );
                  void queries.invalidateQueries({
                    queryKey: ["inventory", "licenses"],
                  });
                  setNotice(
                    action === "archive"
                      ? "Software product archived."
                      : "Software product restored.",
                  );
                });
              }}
            >
              {item.archived_at ? "Restore product" : "Archive product"}
            </button>
          )}
        </div>
        {task.error && <p role="alert">{task.error}</p>}
        {(task.pending || notice) && (
          <p role="status">{task.pending || notice}</p>
        )}
      </form>
    </>
  );
}
