import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { InventoryError, label, useInventory } from "../assets/api";
import type { AssetListItem, Page } from "../assets/api";
import { CredentialForm, readSecrets, SecretInputs } from "./Forms";
import { VaultStatus } from "./List";
import {
  credentialState,
  fieldLabel,
  key,
  types,
  useTask,
  useVault,
} from "./model";
import type { Activity, Credential, LinkedAsset } from "./model";

export function NewCredential() {
  return (
    <>
      <Link className="back-link" to="/credentials">
        Back to credentials
      </Link>
      <h1>Add credential</h1>
      <VaultStatus />
      <CredentialForm />
    </>
  );
}

export function CredentialDetail() {
  const { id } = useParams();
  const request = useInventory();
  const query = useQuery({
    queryKey: [...key, "detail", id],
    retry: false,
    queryFn: ({ signal }) =>
      request<Credential>(`/credentials/${id}`, { signal }),
  });
  return (
    <>
      <Link className="back-link" to="/credentials">
        Back to credentials
      </Link>
      {query.isPending && <p role="status">Loading credential…</p>}
      {query.isError && (
        <p role="alert">
          {query.error.message}{" "}
          <button onClick={() => void query.refetch()}>Retry</button>
        </p>
      )}
      {query.data && <Detail key={query.data.id} record={query.data} />}
    </>
  );
}

function Detail({ record }: { record: Credential }) {
  const request = useInventory();
  const queries = useQueryClient();
  const task = useTask();
  const [editing, setEditing] = useState(false);
  const [replacing, setReplacing] = useState(false);
  const [notice, setNotice] = useState("");
  const [metadataVersion, setMetadataVersion] = useState(record.version);
  const operation = useRef<string | null>(null);
  const vault = useVault();
  const usable = vault.data?.status === "available";
  const id = record.id;
  const blocked = !!record.archived_at || !!record.pending_operation;
  const fields = record.pending_fields ?? types[record.credential_type][1];

  function refresh(saved?: Credential) {
    if (saved) queries.setQueryData([...key, "detail", id], saved);
    void queries.invalidateQueries({ queryKey: key });
  }

  return (
    <>
      <div className="page-heading">
        <h1>{record.name}</h1>
        <div className="form-actions">
          {!blocked && (
            <button
              className="secondary"
              type="button"
              onClick={() => {
                setMetadataVersion(record.version);
                setEditing(true);
              }}
            >
              Edit metadata
            </button>
          )}
          {!record.pending_operation && (
            <button
              className="secondary"
              type="button"
              disabled={task.pending}
              onClick={() => {
                const action = record.archived_at ? "restore" : "archive";
                if (
                  action === "archive" &&
                  !window.confirm(
                    "Archive this credential? Its secret and links will be retained.",
                  )
                )
                  return;
                void task.run(async () => {
                  const saved = await request<Credential>(
                    `/credentials/${id}/${action}`,
                    { method: "POST", body: { version: record.version } },
                  );
                  setReplacing(false);
                  setEditing(false);
                  refresh(saved);
                });
              }}
            >
              {record.archived_at ? "Restore credential" : "Archive credential"}
            </button>
          )}
        </div>
      </div>
      <VaultStatus />
      {notice && <p role="status">{notice}</p>}
      {task.error && <p role="alert">{task.error}</p>}
      <dl className="detail-grid">
        {Object.entries({
          Type: types[record.credential_type][0],
          Status: credentialState(record),
          Username: record.username,
          "Host or service": record.service,
          Expiry: record.expires_at,
          "Last updated": new Date(record.updated_at).toLocaleString(),
        }).map(([title, value]) => (
          <div key={title}>
            <dt>{title}</dt>
            <dd>{value ?? "—"}</dd>
          </div>
        ))}
      </dl>
      {record.description && <p>{record.description}</p>}
      {editing && (
        <CredentialForm
          existing={{ ...record, version: metadataVersion }}
          close={() => setEditing(false)}
        />
      )}
      <section className="detail-section">
        <h2>Stored secrets</h2>
        {record.pending_operation ? (
          <p>
            A vault write is pending. Check its outcome before accessing stored
            values.
          </p>
        ) : (
          <SecretAccess
            key={`${record.archived_at ?? ""}:${record.secret_version}:${usable}`}
            record={record}
            usable={usable}
          />
        )}
        <div className="form-actions">
          {!record.archived_at && (
            <button
              type="button"
              className="secondary"
              disabled={!usable || task.pending}
              onClick={() => setReplacing(true)}
            >
              {record.pending_operation
                ? "Resume secret operation"
                : "Replace stored values"}
            </button>
          )}
          <button
            type="button"
            className="secondary"
            disabled={!usable || task.pending}
            onClick={() =>
              void task.run(async () => {
                setNotice("");
                refresh(
                  await request<Credential>(`/credentials/${id}/reconcile`, {
                    method: "POST",
                  }),
                );
                setNotice("Vault version confirmed.");
              })
            }
          >
            {record.pending_operation
              ? "Reconcile pending write"
              : "Check stored version"}
          </button>
        </div>
        {replacing && !record.archived_at && (
          <form
            className="inventory-form"
            onSubmit={(event) => {
              event.preventDefault();
              const form = event.currentTarget;
              const data = new FormData(form);
              void task.run(async () => {
                const values = await readSecrets(data, fields);
                operation.current ??=
                  record.pending_operation ?? crypto.randomUUID();
                try {
                  const saved = await request<Credential>(
                    `/credentials/${id}/replace`,
                    {
                      method: "POST",
                      body: {
                        operation_id: operation.current,
                        version: record.version,
                        values,
                      },
                    },
                  );
                  form.reset();
                  operation.current = null;
                  setReplacing(false);
                  setNotice("Stored values updated.");
                  refresh(saved);
                } finally {
                  void queries.invalidateQueries({
                    queryKey: [...key, "detail", id],
                  });
                }
              });
            }}
          >
            <p>
              {record.pending_operation
                ? "Re-enter the fields from the pending request."
                : "Only values entered here will change. This does not change credentials on the external service."}
            </p>
            <SecretInputs fields={fields} />
            <div className="form-actions">
              <button disabled={!usable || task.pending}>
                {task.pending ? "Checking write…" : "Save stored values"}
              </button>
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  setReplacing(false);
                  operation.current = null;
                }}
              >
                Cancel
              </button>
            </div>
          </form>
        )}
      </section>
      <Associations record={record} />
      <History id={id} />
    </>
  );
}

function SecretAccess({
  record,
  usable,
}: {
  record: Credential;
  usable: boolean;
}) {
  const request = useInventory();
  const queries = useQueryClient();
  const task = useTask();
  const [reauth, setReauth] = useState(false);
  const [shown, setShown] = useState<{ field: string; value: string } | null>(
    null,
  );
  const [notice, setNotice] = useState("");
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => {
    if (!shown) return;
    const timeout = window.setTimeout(() => setShown(null), 20_000);
    return () => window.clearTimeout(timeout);
  }, [shown]);

  function access(field: string, purpose: "reveal" | "copy") {
    void task.run(async () => {
      setShown(null);
      setNotice("");
      controller.current = new AbortController();
      const signal = controller.current.signal;
      try {
        const { value } = await request<{ value: string }>(
          `/credentials/${record.id}/access`,
          {
            method: "POST",
            body: { field, purpose },
            signal,
          },
        );
        if (signal.aborted) return;
        if (purpose === "copy") {
          try {
            await navigator.clipboard.writeText(value);
            if (!signal.aborted) setNotice("Copied to clipboard.");
          } catch {
            throw new Error(
              "Clipboard access failed. Reveal the field to copy it manually.",
            );
          }
        } else setShown({ field, value });
        setReauth(false);
      } catch (error) {
        if (signal.aborted) return;
        if (error instanceof InventoryError && error.code === "reauth_required")
          setReauth(true);
        else throw error;
      } finally {
        void queries.invalidateQueries({
          queryKey: [...key, "activity", record.id],
        });
      }
    });
  }

  const locked = !usable || !!record.archived_at || !record.secret_version;
  return (
    <>
      {locked && (
        <p>
          {record.archived_at
            ? "Restore this credential to access its secrets."
            : "Secret access is locked while the vault is unavailable."}
        </p>
      )}
      <ul className="activity-list">
        {record.fields.map((field) => (
          <li key={field} className="secret-line">
            <span>{fieldLabel[field]}</span>
            {shown?.field === field ? (
              <pre className="secret-value">{shown.value}</pre>
            ) : (
              <span aria-label="Masked secret">••••••••</span>
            )}
            {shown?.field === field ? (
              <button
                className="secondary"
                type="button"
                onClick={() => setShown(null)}
                aria-label={`Hide ${fieldLabel[field]}`}
              >
                Hide
              </button>
            ) : (
              <button
                className="secondary"
                type="button"
                disabled={locked || task.pending}
                aria-label={`Reveal ${fieldLabel[field]}`}
                onClick={() => access(field, "reveal")}
              >
                Reveal
              </button>
            )}
            <button
              className="secondary"
              type="button"
              disabled={locked || task.pending}
              aria-label={`Copy ${fieldLabel[field]}`}
              onClick={() => access(field, "copy")}
            >
              Copy
            </button>
          </li>
        ))}
      </ul>
      {notice && <p role="status">{notice}</p>}
      {task.error && <p role="alert">{task.error}</p>}
      {reauth && (
        <form
          className="inventory-form"
          onSubmit={(event) => {
            event.preventDefault();
            const form = event.currentTarget;
            const password = String(new FormData(form).get("password") ?? "");
            form.reset();
            void task.run(async () => {
              await request("/credentials/reauthenticate", {
                method: "POST",
                body: { password },
              });
              setReauth(false);
              setNotice("Password confirmed. Choose a field to access.");
            });
          }}
        >
          <label>
            Current password
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              required
              maxLength={128}
            />
          </label>
          <div className="form-actions">
            <button disabled={task.pending}>Confirm password</button>
            <button
              className="secondary"
              type="button"
              onClick={() => {
                setReauth(false);
                task.clear();
              }}
            >
              Cancel
            </button>
          </div>
        </form>
      )}
    </>
  );
}

function Associations({ record }: { record: Credential }) {
  const request = useInventory();
  const queries = useQueryClient();
  const task = useTask();
  const id = record.id;
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [asset, setAsset] = useState("");
  const blocked = !!record.pending_operation || !!record.archived_at;
  const links = useQuery({
    queryKey: [...key, "links", id, offset],
    retry: false,
    queryFn: ({ signal }) =>
      request<Page<LinkedAsset>>(
        `/credentials/${id}/assets?limit=20&offset=${offset}`,
        { signal },
      ),
  });
  const options = useQuery({
    queryKey: [...key, "asset-options", search],
    retry: false,
    enabled: !!search && !blocked,
    queryFn: ({ signal }) =>
      request<Page<AssetListItem>>(
        `/assets?limit=25&q=${encodeURIComponent(search)}`,
        { signal },
      ),
  });

  function link(assetId: string, linked: boolean) {
    void task.run(async () => {
      const saved = await request<Credential>(
        `/credentials/${id}/assets/${assetId}`,
        { method: "POST", body: { version: record.version, linked } },
      );
      queries.setQueryData([...key, "detail", id], saved);
      void queries.invalidateQueries({ queryKey: key });
      setAsset("");
    });
  }

  return (
    <section className="detail-section">
      <h2>Linked assets</h2>
      {links.isPending && <p role="status">Loading assets…</p>}
      {links.isError && (
        <p role="alert">
          {links.error.message}{" "}
          <button onClick={() => void links.refetch()}>Retry</button>
        </p>
      )}
      {links.data?.items.length === 0 && <p>No assets linked.</p>}
      <ul className="activity-list">
        {links.data?.items.map((item) => (
          <li key={item.id}>
            <Link to={`/assets/${item.id}`}>
              {item.asset_code} {item.name}
            </Link>
            {!blocked && (
              <button
                type="button"
                className="secondary"
                disabled={task.pending}
                aria-label={`Unlink ${item.asset_code}`}
                onClick={() => link(item.id, false)}
              >
                Unlink
              </button>
            )}
          </li>
        ))}
      </ul>
      {links.data && (
        <Pager
          offset={offset}
          total={links.data.total}
          change={setOffset}
          name="Linked asset pages"
        />
      )}
      {!blocked && (
        <>
          <form
            className="inventory-toolbar association-search"
            onSubmit={(event) => {
              event.preventDefault();
              setSearch(
                String(new FormData(event.currentTarget).get("q") ?? "").trim(),
              );
              setAsset("");
            }}
          >
            <label>
              Find asset
              <input name="q" type="search" required maxLength={100} />
            </label>
            <button>Find</button>
          </form>
          {options.isFetching && <p role="status">Searching assets…</p>}
          {options.isError && <p role="alert">{options.error.message}</p>}
          {options.data?.items.length === 0 && <p>No active assets match.</p>}
          {!!options.data?.items.length && (
            <div className="inventory-toolbar">
              <label>
                Asset to link
                <select
                  value={asset}
                  onChange={(e) => setAsset(e.target.value)}
                >
                  <option value="">Choose an asset</option>
                  {options.data.items.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.asset_code} {item.name}
                    </option>
                  ))}
                </select>
              </label>
              <button
                disabled={!asset || task.pending}
                onClick={() => link(asset, true)}
              >
                Link asset
              </button>
            </div>
          )}
        </>
      )}
      {task.error && <p role="alert">{task.error}</p>}
    </section>
  );
}

function Pager({
  offset,
  total,
  change,
  name,
}: {
  offset: number;
  total: number;
  change: (offset: number) => void;
  name: string;
}) {
  if (!offset && total <= 20) return null;
  return (
    <nav className="pagination" aria-label={name}>
      <button disabled={!offset} onClick={() => change(offset - 20)}>
        Previous
      </button>
      <button
        disabled={offset + 20 >= total}
        onClick={() => change(offset + 20)}
      >
        Next
      </button>
    </nav>
  );
}

function History({ id }: { id: string }) {
  const [offset, setOffset] = useState(0);
  const request = useInventory();
  const activity = useQuery({
    queryKey: [...key, "activity", id, offset],
    retry: false,
    queryFn: ({ signal }) =>
      request<Page<Activity>>(
        `/credentials/${id}/activity?limit=20&offset=${offset}`,
        { signal },
      ),
  });
  return (
    <section className="detail-section">
      <h2>Credential activity</h2>
      {activity.isPending && <p role="status">Loading activity…</p>}
      {activity.isError && (
        <p role="alert">
          {activity.error.message}{" "}
          <button onClick={() => void activity.refetch()}>Retry</button>
        </p>
      )}
      {activity.data?.items.length === 0 && <p>No activity recorded.</p>}
      <ul className="activity-list">
        {activity.data?.items.map((item) => (
          <li key={item.id}>
            <time dateTime={item.created_at}>
              {new Date(item.created_at).toLocaleString()}
            </time>
            <strong>
              {item.event_type === "clipboard_access"
                ? "Clipboard retrieval"
                : label(item.event_type)}
            </strong>
            {item.field && <span>{fieldLabel[item.field]}</span>}
            <span>{label(item.outcome)}</span>
          </li>
        ))}
      </ul>
      {activity.data && (
        <Pager
          offset={offset}
          total={activity.data.total}
          change={setOffset}
          name="Credential activity pages"
        />
      )}
    </section>
  );
}
