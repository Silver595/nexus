import { AllocationPanel } from "../people/Allocations";
import { AssetCredentials } from "../credentials/List";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useParams } from "react-router";
import {
  kinds,
  label,
  useCategories,
  useInventory,
  useInventorySave,
} from "./api";
import type { Activity, Asset, Page } from "./api";

export const specificationNames: Record<string, string> = {
  ram_gb: "RAM (GB)",
  storage_gb: "Storage (GB)",
  operating_system: "Operating system",
  processor: "Processor",
  storage_type: "Storage type",
  color: "Color",
  screen_size_inches: "Screen size (inches)",
  resolution: "Resolution",
  port_count: "Port count",
  management_ip: "Management IP",
  firmware_version: "Firmware version",
};

export function useAsset(id: string | undefined) {
  const request = useInventory();
  return useQuery({
    queryKey: ["inventory", "assets", id],
    enabled: !!id,
    retry: false,
    queryFn: ({ signal }) => request<Asset>(`/assets/${id}`, { signal }),
  });
}

export function AssetDetail() {
  const { id } = useParams();
  const { state } = useLocation();
  const assetQuery = useAsset(id);
  const categories = useCategories();
  const save = useInventorySave<Asset>("assets");
  const [notice, setNotice] = useState(state?.saved ? "Asset saved." : "");
  const asset = assetQuery.data;
  const backTo = state?.backTo ?? "/assets";

  return (
    <>
      <Link className="back-link" to={backTo}>
        Back to assets
      </Link>
      {assetQuery.isPending && <p role="status">Loading asset…</p>}
      {assetQuery.isError && (
        <p role="alert">
          {assetQuery.error.message}{" "}
          <button onClick={() => void assetQuery.refetch()}>Retry</button>
        </p>
      )}
      {asset && (
        <>
          <div className="page-heading">
            <div>
              <h1>{asset.name}</h1>
              <p>
                {asset.asset_code}
                {asset.archived_at && (
                  <span className="state archived">Archived</span>
                )}
              </p>
            </div>
            <div className="form-actions">
              {!asset.archived_at && (
                <Link
                  className="action"
                  to={`/assets/${id}/edit`}
                  state={{ backTo }}
                >
                  Edit asset
                </Link>
              )}
              <button
                className="secondary"
                type="button"
                disabled={save.pending}
                onClick={() => {
                  const operation = asset.archived_at ? "restore" : "archive";
                  if (
                    operation === "archive" &&
                    !window.confirm(
                      `Archive ${asset.asset_code}? You can restore it later.`,
                    )
                  )
                    return;
                  setNotice("");
                  void save.submit(
                    {
                      path: `/assets/${id}/${operation}`,
                      method: "POST",
                      body: { version: asset.version },
                    },
                    () =>
                      setNotice(
                        operation === "archive"
                          ? "Asset archived."
                          : "Asset restored.",
                      ),
                  );
                }}
              >
                {asset.archived_at ? "Restore asset" : "Archive asset"}
              </button>
            </div>
          </div>
          {notice && <p role="status">{notice}</p>}
          {save.error && (
            <p role="alert">
              {save.error.message}{" "}
              <button
                onClick={() => {
                  save.reset();
                  void assetQuery.refetch();
                }}
              >
                Reload asset
              </button>
            </p>
          )}
          <dl className="detail-grid">
            {Object.entries({
              Category: categories.data?.find(
                (category) => category.id === asset.category_id,
              )?.name,
              Manufacturer: asset.manufacturer,
              Model: asset.model,
              Status: label(asset.status),
              Condition: label(asset.condition),
              "Purchase date": asset.purchase_date,
              "Purchase amount":
                asset.purchase_cost !== null
                  ? `${asset.purchase_cost} ${asset.currency}`
                  : null,
              "Warranty expiry": asset.warranty_expiry,
              "Last updated": new Date(asset.updated_at).toLocaleString(),
            }).map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>{value ?? "—"}</dd>
              </div>
            ))}
          </dl>
          {categories.isError && (
            <p role="alert">
              Could not load categories.{" "}
              <button onClick={() => void categories.refetch()}>
                Retry categories
              </button>
            </p>
          )}
          {asset.description && (
            <section className="detail-section">
              <h2>Description</h2>
              <p className="preserve-lines">{asset.description}</p>
            </section>
          )}
          <section className="detail-section">
            <h2>Identifiers</h2>
            {asset.identifiers.length ? (
              <dl className="detail-grid">
                {asset.identifiers.map((value) => (
                  <div key={`${value.identifier_type}-${value.slot}`}>
                    <dt>
                      {kinds[value.identifier_type]}
                      {value.slot > 1 ? ` ${value.slot}` : ""}
                    </dt>
                    <dd>{value.identifier_value}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p>No identifiers recorded.</p>
            )}
          </section>
          <section className="detail-section">
            <h2>Specifications</h2>
            {Object.keys(asset.custom_attributes).length ? (
              <dl className="detail-grid">
                {Object.entries(asset.custom_attributes).map(([key, value]) => (
                  <div key={key}>
                    <dt>{specificationNames[key] ?? label(key)}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p>No specifications recorded.</p>
            )}
          </section>
          <AllocationPanel asset={asset} />
          <AssetCredentials id={asset.id} />
          <ActivityHistory id={asset.id} />
        </>
      )}
    </>
  );
}

const actions: Record<string, string> = {
  created: "Created",
  updated: "Updated",
  identifiers_changed: "Identifiers changed",
  archived: "Archived",
  restored: "Restored",
};

function ActivityHistory({ id }: { id: string }) {
  const request = useInventory();
  const [offset, setOffset] = useState(0);
  const limit = 20;
  const activity = useQuery({
    queryKey: ["inventory", "assets", id, "activity", offset],
    retry: false,
    queryFn: ({ signal }) =>
      request<Page<Activity>>(
        `/assets/${id}/activity?limit=${limit}&offset=${offset}`,
        { signal },
      ),
  });
  return (
    <section className="detail-section">
      <h2>Activity history</h2>
      {activity.isPending && <p role="status">Loading activity…</p>}
      {activity.isError && (
        <p role="alert">
          {activity.error.message}{" "}
          <button onClick={() => void activity.refetch()}>
            Retry activity
          </button>
        </p>
      )}
      {activity.data &&
        (activity.data.items.length === 0 ? (
          <p>No activity on this page.</p>
        ) : (
          <ul className="activity-list">
            {activity.data.items.map((entry) => (
              <li key={entry.id}>
                <time dateTime={entry.occurred_at}>
                  {new Date(entry.occurred_at).toLocaleString()}
                </time>
                <strong>{actions[entry.action] ?? label(entry.action)}</strong>
                {entry.metadata.import_id && (
                  <Link to={`/assets/imports/${entry.metadata.import_id}`}>
                    Import details
                  </Link>
                )}
                {entry.metadata.fields?.length ? (
                  <span>{entry.metadata.fields.map(label).join(", ")}</span>
                ) : null}
              </li>
            ))}
          </ul>
        ))}
      {activity.data &&
        (offset > 0 || offset + limit < activity.data.total) && (
          <nav className="pagination" aria-label="Activity pages">
            <button
              disabled={offset === 0}
              onClick={() => setOffset(offset - limit)}
            >
              Previous
            </button>
            <button
              disabled={
                offset + limit >= activity.data.total || offset >= 100_000
              }
              onClick={() => setOffset(offset + limit)}
            >
              Next
            </button>
          </nav>
        )}
    </section>
  );
}
