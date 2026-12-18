import { useState } from "react";
import { Link } from "react-router";
import { label } from "../assets/api";
import type { Page } from "../assets/api";
import { usePeopleQuery } from "../people/api";
import { Pager } from "../spreadsheets/Pager";
import type { RelatedLicenseAllocation } from "./model";

export function RelatedLicenses({
  assetId,
  personId,
}: {
  assetId?: string;
  personId?: string;
}) {
  const [status, setStatus] = useState<"active" | "all">("active");
  const [offset, setOffset] = useState(0);
  const limit = 20;
  const target = assetId ? `asset_id=${assetId}` : `person_id=${personId}`;
  const licenses = usePeopleQuery<Page<RelatedLicenseAllocation>>(
    `/licenses/allocations?${target}&status=${status}&limit=${limit}&offset=${offset}`,
    !!(assetId || personId),
  );

  return (
    <section className="detail-section">
      <div className="page-heading">
        <h2>Software licenses</h2>
        <label>
          Show
          <select
            aria-label="License assignment filter"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value as "active" | "all");
              setOffset(0);
            }}
          >
            <option value="active">Active assignments</option>
            <option value="all">All license history</option>
          </select>
        </label>
      </div>
      {licenses.isPending && <p role="status">Loading license assignments…</p>}
      {licenses.isError && (
        <p role="alert">
          {licenses.error.message}{" "}
          <button type="button" onClick={() => void licenses.refetch()}>
            Retry licenses
          </button>
        </p>
      )}
      {licenses.data?.items.length === 0 && (
        <p>
          {status === "active"
            ? "No active software licenses assigned."
            : "No software license history recorded."}
        </p>
      )}
      {!!licenses.data?.items.length && (
        <div
          className="table-scroll"
          role="region"
          aria-label="Software license allocations"
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                <th scope="col">Reference</th>
                <th scope="col">Software</th>
                <th scope="col">Type</th>
                <th scope="col">Status</th>
                <th scope="col">Assigned</th>
                <th scope="col">Revoked</th>
                <th scope="col">Credential</th>
              </tr>
            </thead>
            <tbody>
              {licenses.data.items.map((entry) => (
                <tr key={entry.id}>
                  <td>
                    <Link to={`/licenses/${entry.entitlement_id}`}>
                      {entry.reference}
                    </Link>
                  </td>
                  <td>{entry.product}</td>
                  <td>{label(entry.license_type)}</td>
                  <td>{label(entry.status)}</td>
                  <td>
                    <time dateTime={entry.assigned_at}>
                      {new Date(entry.assigned_at).toLocaleDateString()}
                    </time>
                  </td>
                  <td>
                    {entry.revoked_at ? (
                      <time dateTime={entry.revoked_at}>
                        {new Date(entry.revoked_at).toLocaleDateString()}
                      </time>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td>
                    {entry.has_credential ? "Linked (open license)" : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {licenses.data && (
        <Pager
          label="Related license pages"
          limit={limit}
          offset={offset}
          total={licenses.data.total}
          change={setOffset}
        />
      )}
    </section>
  );
}
