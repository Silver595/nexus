import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { useInventory } from "../assets/api";
import type { Page } from "../assets/api";
import { ImportFlow } from "./ImportFlow";
import { Pager } from "./Pager";
import { useDownload, useTask } from "./api";
import type { ImportTarget, Job } from "./api";

export function Transfers({ target = "assets" }: { target?: ImportTarget }) {
  const [offset, setOffset] = useState(0);
  const request = useInventory();
  const navigate = useNavigate();
  const queries = useQueryClient();
  const task = useTask();
  const download = useDownload();
  const limit = 25;
  const history = useQuery({
    queryKey: ["inventory", "imports", target, offset],
    retry: false,
    queryFn: ({ signal }) =>
      request<Page<Job>>(
        `/imports?limit=${limit}&offset=${offset}&target=${target}`,
        {
          signal,
        },
      ),
  });

  return (
    <>
      <Link className="back-link" to={`/${target}`}>
        Back to {target}
      </Link>
      <h1>Import {target}</h1>
      <p>
        Upload an XLSX workbook or UTF-8 CSV to register {target} or review
        changes to existing records.
      </p>
      {target === "licenses" && (
        <p>
          Upload only current license metadata. Remove historical snapshots,
          license keys and activation secrets before uploading.
        </p>
      )}
      <div className="form-actions">
        {(["xlsx", "csv"] as const).map((format) => (
          <button
            className="secondary"
            type="button"
            key={format}
            disabled={!!download.pending}
            onClick={() =>
              void download.download(
                `/${target}/import-template?format=${format}`,
                `nexus-import-template.${format}`,
              )
            }
          >
            Download {format.toUpperCase()} template
          </button>
        ))}
      </div>
      {download.error && <p role="alert">{download.error}</p>}
      {download.pending && <p role="status">{download.pending}</p>}
      <form
        className="inventory-form transfer-form"
        onSubmit={(event) => {
          event.preventDefault();
          const file = new FormData(event.currentTarget).get("spreadsheet");
          if (!(file instanceof File) || !file.name) return;
          void task.run("Uploading and checking the file…", async () => {
            const job = await request<Job>(
              `/imports?filename=${encodeURIComponent(file.name)}&target=${target}`,
              { method: "POST", upload: file },
            );
            queries.setQueryData(["inventory", "imports", job.id], job);
            void queries.invalidateQueries({
              queryKey: ["inventory", "imports"],
            });
            void navigate(`/${target}/imports/${job.id}`);
          });
        }}
      >
        <label>
          Spreadsheet
          <input type="file" name="spreadsheet" accept=".xlsx,.csv" required />
        </label>
        <div>
          <button disabled={!!task.pending}>Upload spreadsheet</button>
        </div>
        {task.error && <p role="alert">{task.error}</p>}
        {task.pending && <p role="status">{task.pending}</p>}
      </form>
      <section className="detail-section">
        <h2>Import history</h2>
        {history.isPending && <p role="status">Loading history…</p>}
        {history.isError && (
          <p role="alert">
            {history.error.message}{" "}
            <button onClick={() => void history.refetch()}>
              Retry history
            </button>
          </p>
        )}
        {history.data?.items.length === 0 && <p>No imports yet.</p>}
        {history.data && history.data.items.length > 0 && (
          <>
            <div
              className="table-scroll"
              role="region"
              aria-label="Import history table"
              tabIndex={0}
            >
              <table>
                <thead>
                  <tr>
                    <th scope="col">File</th>
                    <th scope="col">Worksheet</th>
                    <th scope="col">Status</th>
                    <th scope="col">Created</th>
                    <th scope="col">Updated</th>
                    <th scope="col">Failed</th>
                    <th scope="col">Uploaded</th>
                  </tr>
                </thead>
                <tbody>
                  {history.data.items.map((job) => (
                    <tr key={job.id}>
                      <td>
                        <Link to={`/${target}/imports/${job.id}`}>
                          {job.filename}
                        </Link>
                      </td>
                      <td>{job.configuration?.worksheet ?? "—"}</td>
                      <td>
                        {job.status === "ready"
                          ? "Ready for review"
                          : job.status}
                      </td>
                      <td>{job.counts.created ?? "—"}</td>
                      <td>{job.counts.updated ?? "—"}</td>
                      <td>{job.counts.failed ?? "—"}</td>
                      <td>
                        <time dateTime={job.created_at}>
                          {new Date(job.created_at).toLocaleString()}
                        </time>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager
              offset={offset}
              limit={limit}
              total={history.data.total}
              change={setOffset}
              label="Import history pages"
            />
          </>
        )}
      </section>
    </>
  );
}

export function TransferJob({ target = "assets" }: { target?: ImportTarget }) {
  const { id } = useParams();
  const request = useInventory();
  const job = useQuery({
    queryKey: ["inventory", "imports", id],
    retry: false,
    queryFn: ({ signal }) => request<Job>(`/imports/${id}`, { signal }),
  });
  return (
    <>
      <Link className="back-link" to={`/${target}/imports`}>
        Back to import history
      </Link>
      {job.isPending && <p role="status">Loading import…</p>}
      {job.isError && (
        <p role="alert">
          {job.error.message}{" "}
          <button onClick={() => void job.refetch()}>Retry</button>
        </p>
      )}
      {job.data && (job.data.target ?? "assets") !== target && (
        <p role="alert">This file belongs to a different import workspace.</p>
      )}
      {job.data && (job.data.target ?? "assets") === target && (
        <ImportFlow
          key={job.data.id}
          job={job.data}
          reload={() => void job.refetch()}
        />
      )}
    </>
  );
}

export function AssetExport() {
  const location = useLocation();
  const state = location.state as {
    selection?: string[];
    filters?: string;
    backTo?: string;
  } | null;
  const download = useDownload();
  const selection = state?.selection ?? [];
  const [scope, setScope] = useState(
    selection.length ? "selected" : state?.filters ? "filtered" : "active",
  );
  return (
    <>
      <Link className="back-link" to={state?.backTo ?? "/assets"}>
        Back to assets
      </Link>
      <h1>Export assets</h1>
      <form
        className="inventory-form transfer-form"
        onSubmit={(event) => {
          event.preventDefault();
          const format = new FormData(event.currentTarget).get("format");
          const layout = new FormData(event.currentTarget).get("layout");
          const filters = Object.fromEntries(
            new URLSearchParams(state?.filters),
          );
          delete filters.limit;
          delete filters.offset;
          void download.download("/assets/export", `nexus-assets.${format}`, {
            format,
            scope,
            filters,
            asset_ids: selection,
            layout,
          });
        }}
      >
        <label>
          Assets to export
          <select
            value={scope}
            onChange={(event) => setScope(event.target.value)}
          >
            <option value="active">All active assets</option>
            <option value="filtered" disabled={!state?.filters}>
              Currently filtered assets
            </option>
            <option value="selected" disabled={!selection.length}>
              Selected assets ({selection.length})
            </option>
            <option value="archived">Archived assets</option>
          </select>
        </label>
        <label>
          File format
          <select name="format">
            <option value="xlsx">Excel workbook (XLSX)</option>
            <option value="csv">CSV</option>
          </select>
        </label>
        <label>
          Export layout
          <select name="layout" defaultValue="roundtrip">
            <option value="roundtrip">Import-compatible workbook</option>
            <option value="inventory">Inventory report</option>
            <option value="legacy">Legacy template layout</option>
          </select>
        </label>
        <p>
          Exports include inventory values. Database and vault backups preserve
          history and secrets.
        </p>
        {scope === "filtered" && (
          <p>Exports every matching asset across all pages.</p>
        )}
        <div>
          <button disabled={!!download.pending}>Download export</button>
        </div>
        {download.error && <p role="alert">{download.error}</p>}
        {download.pending && <p role="status">{download.pending}</p>}
      </form>
    </>
  );
}
