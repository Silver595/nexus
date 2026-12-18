import {
  keepPreviousData,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useRef, useState } from "react";
import { InventoryError, label, useInventory, useInventorySave } from "./api";
import type { Asset, Page } from "./api";
import { useDebounced } from "../people/api";

type Movement = {
  id: string;
  asset_id: string;
  kind: "addition" | "withdrawal" | "adjustment" | "transfer";
  delta: number;
  balance: number;
  destination_balance: number | null;
  location_name: string | null;
  destination_location_name: string | null;
  occurred_at: string;
  reason: string;
};

type Destination = {
  id: string;
  asset_code: string;
  version: number;
  location_name: string;
};

export function Stock({ asset }: { asset: Asset }) {
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const [notice, setNotice] = useState("");
  const request = useInventory();
  const limit = 20;
  const history = useQuery({
    queryKey: ["inventory", "assets", asset.id, "movements", offset],
    queryFn: ({ signal }) =>
      request<Page<Movement>>(
        `/assets/${asset.id}/movements?offset=${offset}&limit=${limit}`,
        { signal },
      ),
    retry: false,
  });
  return (
    <section className="detail-section">
      <div className="page-heading">
        <h2>Stock movements</h2>
        {!asset.archived_at && !adding && (
          <button
            type="button"
            onClick={() => {
              setAdding(true);
              setNotice("");
            }}
          >
            Record movement
          </button>
        )}
      </div>
      <dl className="detail-grid">
        <div>
          <dt>Stock item key</dt>
          <dd>{asset.stock_key}</dd>
        </div>
        <div>
          <dt>Location</dt>
          <dd>{asset.stock_location_name ?? "—"}</dd>
        </div>
        <div>
          <dt>On hand</dt>
          <dd>{asset.stock_quantity}</dd>
        </div>
      </dl>
      {notice && <p role="status">{notice}</p>}
      {adding && (
        <MovementForm
          key={asset.id}
          asset={asset}
          onCancel={() => setAdding(false)}
          onSaved={() => {
            setAdding(false);
            setOffset(0);
            setNotice("Stock movement saved.");
          }}
        />
      )}
      {history.isPending && <p role="status">Loading movements…</p>}
      {history.isError && (
        <p role="alert">
          {history.error.message}{" "}
          <button type="button" onClick={() => void history.refetch()}>
            Retry movements
          </button>
        </p>
      )}
      {history.data?.total === 0 && <p>No movements recorded.</p>}
      {!!history.data?.items.length && (
        <div
          className="table-scroll"
          role="region"
          aria-label="Stock movement history"
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                <th scope="col">Recorded</th>
                <th scope="col">Movement</th>
                <th scope="col">Change</th>
                <th scope="col">Balance</th>
                <th scope="col">Locations</th>
                <th scope="col">Reason</th>
              </tr>
            </thead>
            <tbody>
              {history.data.items.map((movement) => {
                const received = movement.asset_id !== asset.id;
                const delta = received ? -movement.delta : movement.delta;
                return (
                  <tr key={movement.id}>
                    <td>
                      <time dateTime={movement.occurred_at}>
                        {new Date(movement.occurred_at).toLocaleString()}
                      </time>
                    </td>
                    <td>{label(movement.kind)}</td>
                    <td>{delta > 0 ? `+${delta}` : delta}</td>
                    <td>
                      {received
                        ? movement.destination_balance
                        : movement.balance}
                    </td>
                    <td>
                      {[
                        movement.location_name,
                        movement.destination_location_name,
                      ]
                        .filter(Boolean)
                        .join(" to ")}
                    </td>
                    <td>{movement.reason}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {history.data && (offset > 0 || offset + limit < history.data.total) && (
        <nav className="pagination" aria-label="Stock movement pages">
          <button
            type="button"
            disabled={!offset}
            onClick={() => setOffset(offset - limit)}
          >
            Previous
          </button>
          <button
            type="button"
            disabled={offset + limit >= history.data.total || offset >= 100000}
            onClick={() => setOffset(offset + limit)}
          >
            Next
          </button>
        </nav>
      )}
    </section>
  );
}

function MovementForm({
  asset,
  onCancel,
  onSaved,
}: {
  asset: Asset;
  onCancel: () => void;
  onSaved: () => void;
}) {
  const [kind, setKind] = useState<Movement["kind"]>("addition");
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [reloading, setReloading] = useState(false);
  const save = useInventorySave<Movement>("assets");
  const request = useInventory();
  const query = useDebounced(search);
  const client = useQueryClient();
  const attempt = useRef<{ draft: string; body: object } | null>(null);
  const targets = useQuery({
    queryKey: ["inventory", "assets", asset.id, "destinations", query],
    enabled: kind === "transfer",
    placeholderData: keepPreviousData,
    retry: false,
    queryFn: ({ signal }) =>
      request<Destination[]>(
        `/assets/${asset.id}/stock-destinations?q=${encodeURIComponent(query)}`,
        {
          signal,
        },
      ),
  });
  return (
    <form
      className="inventory-form"
      onSubmit={(event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const amount = Number(form.get("amount"));
        const reason = String(form.get("reason")).trim();
        const destination = targets.data?.find(
          (item) => item.id === form.get("destination"),
        );
        if (!amount || !reason || (kind === "transfer" && !destination)) {
          setError(
            "Enter a nonzero amount, a reason and a destination for a transfer.",
          );
          return;
        }
        setError("");
        const fields = {
          kind,
          amount,
          reason,
          destination_id: kind === "transfer" ? destination?.id : undefined,
        };
        const draft = JSON.stringify(fields);
        if (attempt.current?.draft !== draft) {
          attempt.current = {
            draft,
            body: {
              ...fields,
              operation_id: crypto.randomUUID(),
              version: asset.version,
              destination_version:
                kind === "transfer" ? destination?.version : undefined,
            },
          };
        }
        void save.submit(
          {
            path: `/assets/${asset.id}/movements`,
            method: "POST",
            body: attempt.current.body,
          },
          onSaved,
        );
      }}
    >
      <fieldset>
        <legend>Movement details</legend>
        <div className="field-grid">
          <label>
            Movement type
            <select
              value={kind}
              onChange={(event) =>
                setKind(event.target.value as Movement["kind"])
              }
            >
              {["addition", "withdrawal", "adjustment", "transfer"].map(
                (value) => (
                  <option key={value} value={value}>
                    {label(value)}
                  </option>
                ),
              )}
            </select>
          </label>
          <label>
            {kind === "adjustment" ? "Change in quantity" : "Quantity"}
            <input
              type="number"
              name="amount"
              min={kind === "adjustment" ? -1000000000 : 1}
              max={1000000000}
              step={1}
              required
            />
          </label>
          {kind === "transfer" && (
            <label>
              Search destination stock
              <input
                type="search"
                maxLength={128}
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </label>
          )}
          {kind === "transfer" && (
            <label>
              Destination stock record
              <select name="destination" required>
                <option value="">Choose a destination</option>
                {targets.data?.map((target) => (
                  <option key={target.id} value={target.id}>
                    {target.location_name} · {target.asset_code}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            Reason
            <input name="reason" required maxLength={200} />
          </label>
        </div>
        {kind === "transfer" && targets.isPending && (
          <p role="status">Loading destinations…</p>
        )}
        {kind === "transfer" && targets.isError && (
          <p role="alert">
            {targets.error.message}{" "}
            <button type="button" onClick={() => void targets.refetch()}>
              Retry destinations
            </button>
          </p>
        )}
        {kind === "transfer" && targets.data?.length === 0 && (
          <p>
            {query
              ? "No compatible destinations match this search."
              : "Create a compatible record at the receiving location before transferring stock."}
          </p>
        )}
      </fieldset>
      {(error || save.error) && (
        <p role="alert">{error || save.error?.message}</p>
      )}
      {save.error instanceof InventoryError &&
        save.error.code === "stale_version" && (
          <button
            type="button"
            className="secondary"
            disabled={reloading}
            onClick={() => {
              setReloading(true);
              void client
                .refetchQueries(
                  {
                    queryKey: ["inventory", "assets", asset.id],
                    type: "active",
                  },
                  { throwOnError: true },
                )
                .then(() => {
                  attempt.current = null;
                  setError("");
                  save.reset();
                })
                .catch(() => setError("Could not refresh balances. Try again."))
                .finally(() => setReloading(false));
            }}
          >
            Refresh balances
          </button>
        )}
      <div className="form-actions">
        <button disabled={save.pending || reloading}>Save movement</button>
        <button
          type="button"
          className="secondary"
          onClick={onCancel}
          disabled={save.pending}
        >
          Cancel movement
        </button>
      </div>
    </form>
  );
}
