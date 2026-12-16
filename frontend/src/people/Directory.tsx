import { useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router";
import { label } from "../assets/api";
import type { Page } from "../assets/api";
import { Pager } from "../spreadsheets/Pager";
import { useDownload } from "../spreadsheets/api";
import { params, useDebounced, usePeopleQuery } from "./api";
import type { PersonSummary } from "./api";
import { Selector } from "./Selector";

export function Directory() {
  const location = useLocation();
  const [search, setSearch] = useSearchParams();
  const [input, setInput] = useState(search.get("q") ?? "");
  const query = useDebounced(input);
  const [format, setFormat] = useState("xlsx");
  const [departmentLabel, setDepartmentLabel] = useState("");
  const [locationLabel, setLocationLabel] = useState("");
  const [designationLabel, setDesignationLabel] = useState("");
  const download = useDownload();
  const limit = 25;
  const offset = Number(search.get("offset")) || 0;
  const filters = params({
    q: query,
    archived: search.get("archived"),
    status: search.get("status"),
    department_id: search.get("department_id"),
    designation_id: search.get("designation_id"),
    location_id: search.get("location_id"),
    employment_type: search.get("employment_type"),
    sort_by: search.get("sort_by"),
    sort_dir: search.get("sort_dir"),
  });
  const people = usePeopleQuery<Page<PersonSummary>>(
    `/people?limit=${limit}&offset=${offset}&${filters}`,
  );

  function set(key: string, value: string) {
    const next = new URLSearchParams(search);
    if (key !== "offset") next.delete("offset");
    if (value) next.set(key, value);
    else next.delete(key);
    setSearch(next, { replace: true });
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>People</h1>
          {people.data && <p>{people.data.total} records</p>}
        </div>
        <div className="form-actions">
          <Link className="action" to="/people/new">
            Add person
          </Link>
          <Link className="action secondary" to="/people/references">
            Reference data
          </Link>
          <Link className="action secondary" to="/people/imports">
            Import people
          </Link>
          <Link className="action secondary" to="/people/reports">
            Allocation reports
          </Link>
        </div>
      </div>
      <div className="people-filters">
        <label>
          Search people
          <input
            type="search"
            value={input}
            maxLength={128}
            onChange={(event) => {
              setInput(event.target.value);
              set("q", event.target.value);
            }}
          />
        </label>
        <label>
          People state
          <select
            value={search.get("archived") ?? "active"}
            onChange={(event) => set("archived", event.target.value)}
          >
            <option value="active">Current records</option>
            <option value="archived">Archived</option>
            <option value="all">All records</option>
          </select>
        </label>
        <label>
          Status
          <select
            value={search.get("status") ?? ""}
            onChange={(event) => set("status", event.target.value)}
          >
            <option value="">All statuses</option>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
          </select>
        </label>
        <label>
          Employment type
          <select
            value={search.get("employment_type") ?? ""}
            onChange={(event) => set("employment_type", event.target.value)}
          >
            <option value="">All types</option>
            <option value="employee">Employee</option>
            <option value="contractor">Contractor</option>
            <option value="other">Other</option>
          </select>
        </label>
        <label>
          Sort by
          <select
            value={search.get("sort_by") ?? "full_name"}
            onChange={(event) => set("sort_by", event.target.value)}
          >
            <option value="full_name">Name</option>
            <option value="person_code">Person code</option>
            <option value="updated_at">Updated</option>
          </select>
        </label>
        <label>
          Sort direction
          <select
            value={search.get("sort_dir") ?? "asc"}
            onChange={(event) => set("sort_dir", event.target.value)}
          >
            <option value="asc">Ascending</option>
            <option value="desc">Descending</option>
          </select>
        </label>
      </div>
      <details className="detail-section">
        <summary>Reference filters</summary>
        <div className="people-filters">
          <Selector
            label="Department"
            path="/people/references/departments?archived=all"
            value={search.get("department_id") ?? ""}
            selected={departmentLabel}
            choose={(id, item) => {
              setDepartmentLabel(item && "path" in item ? item.path : "");
              set("department_id", id);
            }}
          />
          <Selector
            label="Designation"
            path="/people/references/designations?archived=all"
            value={search.get("designation_id") ?? ""}
            selected={designationLabel}
            choose={(id, item) => {
              setDesignationLabel(item && "path" in item ? item.path : "");
              set("designation_id", id);
            }}
          />
          <Selector
            label="Location"
            path="/people/references/locations?archived=all"
            value={search.get("location_id") ?? ""}
            selected={locationLabel}
            choose={(id, item) => {
              setLocationLabel(item && "path" in item ? item.path : "");
              set("location_id", id);
            }}
          />
        </div>
      </details>
      {people.isPending && <p role="status">Loading people…</p>}
      {people.isError && (
        <p role="alert">
          {people.error.message}{" "}
          <button onClick={() => void people.refetch()}>Retry</button>
        </p>
      )}
      {people.data?.items.length === 0 && <p>No people match these filters.</p>}
      {!!people.data?.items.length && (
        <div
          className="table-scroll"
          role="region"
          aria-label="People table"
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                {[
                  "Code",
                  "Name",
                  "Department",
                  "Designation",
                  "Location",
                  "Type",
                  "Status",
                ].map((title) => (
                  <th scope="col" key={title}>
                    {title}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {people.data.items.map((person) => (
                <tr key={person.id}>
                  <td>
                    <Link
                      to={`/people/${person.id}`}
                      state={{ backTo: location.pathname + location.search }}
                    >
                      {person.person_code}
                    </Link>
                  </td>
                  <td>{person.full_name}</td>
                  <td>{person.department ?? "—"}</td>
                  <td>{person.designation ?? "—"}</td>
                  <td>{person.location ?? "—"}</td>
                  <td>{label(person.employment_type)}</td>
                  <td>
                    {person.archived_at ? "Archived" : label(person.status)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {people.data && (
        <Pager
          label="People pages"
          limit={limit}
          offset={offset}
          total={people.data.total}
          change={(next) => set("offset", String(next))}
        />
      )}
      <form
        className="form-actions people-export"
        onSubmit={(event) => {
          event.preventDefault();
          void download.download(
            `/people/export?format=${format}&${filters}`,
            `nexus-people.${format}`,
          );
        }}
      >
        <label>
          Export format
          <select
            value={format}
            onChange={(event) => setFormat(event.target.value)}
          >
            <option value="xlsx">XLSX</option>
            <option value="csv">CSV</option>
          </select>
        </label>
        <button className="secondary" disabled={!!download.pending}>
          Export filtered people
        </button>
      </form>
      {download.error && <p role="alert">{download.error}</p>}
      {download.pending && <p role="status">{download.pending}</p>}
    </>
  );
}
