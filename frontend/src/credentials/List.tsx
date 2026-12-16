import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { label, useInventory } from "../assets/api";
import type { Page } from "../assets/api";
import { credentialState, key, types, useTask, useVault } from "./model";
import type { Credential } from "./model";

export function VaultStatus() {
  const vault = useVault();
  const state = vault.data?.status;
  return (
    <div className="vault-status">
      <p role="status">
        Vault{" "}
        {vault.isPending
          ? "checking…"
          : vault.isError
            ? "status unavailable"
            : label(state ?? "unavailable")}
        {vault.data?.mode === "synthetic" && " (synthetic credentials only)"}
      </p>
      <button
        className="secondary"
        type="button"
        disabled={vault.isFetching}
        onClick={() => void vault.refetch()}
      >
        Refresh vault status
      </button>
    </div>
  );
}

export function CredentialsList() {
  const request = useInventory();
  const [params, setParams] = useSearchParams();
  const task = useTask();
  const [check, setCheck] = useState("");
  const offset = Number(params.get("offset") ?? 0);
  const limit = 50;
  const query = useQuery({
    queryKey: [...key, params.toString()],
    retry: false,
    queryFn: ({ signal }) =>
      request<Page<Credential>>(`/credentials?${params}&limit=${limit}`, {
        signal,
      }),
  });

  function change(field: string, value: string) {
    const next = new URLSearchParams(params);
    if (field !== "offset") next.delete("offset");
    if (value) next.set(field, value);
    else next.delete(field);
    setParams(next);
  }
  return (
    <>
      <div className="page-heading">
        <h1>Credentials</h1>
        <Link className="action" to="/credentials/new">
          Add credential
        </Link>
      </div>
      <VaultStatus />
      <div className="inventory-toolbar">
        <form
          className="search-form"
          key={params.get("q") ?? ""}
          onSubmit={(event) => {
            event.preventDefault();
            change(
              "q",
              String(new FormData(event.currentTarget).get("q") ?? "").trim(),
            );
          }}
        >
          <label htmlFor="credential-search">Search metadata</label>
          <div className="search-control">
            <input
              id="credential-search"
              type="search"
              name="q"
              maxLength={100}
              defaultValue={params.get("q") ?? ""}
            />
            <button>Search</button>
          </div>
        </form>
        <label>
          Credential type
          <select
            value={params.get("credential_type") ?? ""}
            onChange={(e) => change("credential_type", e.target.value)}
          >
            <option value="">All types</option>
            {Object.entries(types).map(([value, [name]]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Archive
          <select
            value={params.get("state") ?? ""}
            onChange={(e) => change("state", e.target.value)}
          >
            <option value="">Active</option>
            <option value="archived">Archived</option>
            <option value="all">All credentials</option>
          </select>
        </label>
        <label>
          Sort by
          <select
            value={params.get("sort") ?? ""}
            onChange={(e) => change("sort", e.target.value)}
          >
            <option value="">Last updated</option>
            <option value="name">Name</option>
            <option value="expiry">Expiry date</option>
          </select>
        </label>
      </div>
      {query.isPending && <p role="status">Loading credentials…</p>}
      {query.isError && (
        <p role="alert">
          {query.error.message}{" "}
          <button onClick={() => void query.refetch()}>Retry</button>
        </p>
      )}
      {query.data && (
        <>
          <p className="result-count" role="status">
            {query.data.total
              ? `${query.data.total} credentials`
              : "No credentials match this view."}
          </p>
          {!!query.data.items.length && (
            <div
              className="table-scroll"
              tabIndex={0}
              role="region"
              aria-label="Credential results"
            >
              <table>
                <thead>
                  <tr>
                    {[
                      "Name",
                      "Type",
                      "Username",
                      "Host or service",
                      "Expiry",
                      "Last updated",
                      "Status",
                    ].map((item) => (
                      <th scope="col" key={item}>
                        {item}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {query.data.items.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <Link to={`/credentials/${item.id}`}>{item.name}</Link>
                      </td>
                      <td>{types[item.credential_type][0]}</td>
                      <td>{item.username ?? "—"}</td>
                      <td>{item.service ?? "—"}</td>
                      <td>{item.expires_at ?? "—"}</td>
                      <td>{new Date(item.updated_at).toLocaleDateString()}</td>
                      <td>{credentialState(item)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {(offset > 0 || offset + limit < query.data.total) && (
            <nav className="pagination" aria-label="Credential pages">
              <button
                disabled={offset === 0}
                onClick={() =>
                  change("offset", String(Math.max(0, offset - limit)))
                }
              >
                Previous
              </button>
              <button
                disabled={offset + limit >= query.data.total}
                onClick={() => change("offset", String(offset + limit))}
              >
                Next
              </button>
            </nav>
          )}
        </>
      )}
      <section className="detail-section">
        <button
          className="secondary"
          disabled={task.pending}
          onClick={() =>
            void task.run(async () => {
              setCheck("");
              const result = await request<{
                orphaned: number;
                missing: number;
                pending: number;
              }>("/credentials/vault/check", { method: "POST" });
              setCheck(
                `Pending operations ${result.pending}, missing vault references ${result.missing}, unlinked vault references ${result.orphaned}.`,
              );
            })
          }
        >
          Check vault references
        </button>
        {check && <p role="status">{check}</p>}
        {task.error && <p role="alert">{task.error}</p>}
      </section>
    </>
  );
}

export function AssetCredentials({ id }: { id: string }) {
  const request = useInventory();
  const queries = useQueryClient();
  const task = useTask();
  const vault = useVault();
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [selecting, setSelecting] = useState(false);
  const linked = useQuery({
    queryKey: [...key, "asset", id, offset],
    retry: false,
    queryFn: ({ signal }) =>
      request<Page<Credential>>(
        `/credentials?asset_id=${id}&state=all&limit=20&offset=${offset}`,
        { signal },
      ),
  });
  const options = useQuery({
    queryKey: [...key, "options", search],
    retry: false,
    enabled: selecting && !!search,
    queryFn: ({ signal }) =>
      request<Page<Credential>>(
        `/credentials?q=${encodeURIComponent(search)}&limit=25`,
        { signal },
      ),
  });

  return (
    <section className="detail-section">
      <h2>Credentials</h2>
      <p>
        Vault{" "}
        {vault.data?.status ??
          (vault.isError ? "status unavailable" : "checking…")}
      </p>
      {linked.isPending && <p role="status">Loading links…</p>}
      {linked.isError && (
        <p role="alert">
          {linked.error.message}{" "}
          <button onClick={() => void linked.refetch()}>Retry</button>
        </p>
      )}
      {linked.data &&
        (linked.data.items.length ? (
          <ul className="activity-list">
            {linked.data.items.map((item) => (
              <li key={item.id}>
                <Link to={`/credentials/${item.id}`}>{item.name}</Link>
                <span>{types[item.credential_type][0]}</span>
                <span>{credentialState(item)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p>No credentials linked.</p>
        ))}
      {linked.data && (offset > 0 || offset + 20 < linked.data.total) && (
        <nav className="pagination" aria-label="Linked credential pages">
          <button disabled={!offset} onClick={() => setOffset(offset - 20)}>
            Previous
          </button>
          <button
            disabled={offset + 20 >= linked.data.total}
            onClick={() => setOffset(offset + 20)}
          >
            Next
          </button>
        </nav>
      )}
      <div className="form-actions">
        <Link className="action secondary" to={`/credentials/new?asset=${id}`}>
          Create linked credential
        </Link>
        <button className="secondary" onClick={() => setSelecting(!selecting)}>
          {selecting ? "Close credential search" : "Link existing credential"}
        </button>
      </div>
      {selecting && (
        <div className="inventory-form">
          <form
            className="inventory-toolbar"
            onSubmit={(event) => {
              event.preventDefault();
              setSearch(
                String(new FormData(event.currentTarget).get("q") ?? "").trim(),
              );
            }}
          >
            <label>
              Find credential
              <input name="q" type="search" maxLength={100} required />
            </label>
            <button>Find</button>
          </form>
          {options.isFetching && <p role="status">Searching credentials…</p>}
          {options.isError && <p role="alert">{options.error.message}</p>}
          {options.data?.items.length === 0 && (
            <p>No active credentials match.</p>
          )}
          {options.data?.items.map((item) => (
            <div key={item.id} className="form-actions">
              <span>{item.name}</span>
              <button
                className="secondary"
                disabled={task.pending || !!item.pending_operation}
                onClick={() =>
                  void task.run(async () => {
                    await request(`/credentials/${item.id}/assets/${id}`, {
                      method: "POST",
                      body: { version: item.version, linked: true },
                    });
                    void queries.invalidateQueries({ queryKey: key });
                    setSelecting(false);
                  })
                }
              >
                Link {item.name}
              </button>
            </div>
          ))}
          {task.error && <p role="alert">{task.error}</p>}
        </div>
      )}
    </section>
  );
}
