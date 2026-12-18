import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { label, useInventory } from "../assets/api";
import { useTask } from "../spreadsheets/api";
import { AllocationPanel } from "./Allocations";
import { RelatedLicenses } from "../licenses/Related";
import { usePeopleQuery } from "./api";
import type { Person } from "./api";
import { Selector } from "./Selector";

const referenceFields = [
  ["department", "departments", "Department"],
  ["designation", "designations", "Designation"],
  ["location", "locations", "Location"],
] as const;

export function PersonDetail() {
  const { id } = useParams();
  const { state } = useLocation();
  const record = usePeopleQuery<Person>(`/people/${id}`, !!id);
  const person = record.data;
  const request = useInventory();
  const queries = useQueryClient();
  const task = useTask();
  const [notice, setNotice] = useState(state?.saved ? "Person saved." : "");
  return (
    <>
      <Link className="back-link" to={state?.backTo ?? "/people"}>
        Back to people
      </Link>
      {record.isPending && <p role="status">Loading person…</p>}
      {record.isError && (
        <p role="alert">
          {record.error.message}{" "}
          <button onClick={() => void record.refetch()}>Retry</button>
        </p>
      )}
      {person && (
        <>
          <div className="page-heading">
            <div>
              <h1>{person.full_name}</h1>
              <p>
                {person.person_code} ·{" "}
                {person.archived_at ? "Archived" : label(person.status)}
              </p>
            </div>
            <div className="form-actions">
              {!person.archived_at && (
                <Link className="action" to={`/people/${id}/edit`}>
                  Edit person
                </Link>
              )}
              <button
                className="secondary"
                disabled={!!task.pending}
                onClick={() => {
                  if (
                    !person.archived_at &&
                    !window.confirm(`Archive ${person.full_name}?`)
                  )
                    return;
                  const operation = person.archived_at ? "restore" : "archive";
                  setNotice("");
                  void task.run("Saving person…", async () => {
                    await request(`/people/${id}/${operation}`, {
                      method: "POST",
                      body: { version: person.version },
                    });
                    await queries.invalidateQueries({
                      queryKey: ["inventory", "people"],
                    });
                    setNotice(
                      person.archived_at
                        ? "Person restored."
                        : "Person archived.",
                    );
                  });
                }}
              >
                {person.archived_at ? "Restore person" : "Archive person"}
              </button>
            </div>
          </div>
          {notice && <p role="status">{notice}</p>}
          {task.pending && <p role="status">{task.pending}</p>}
          {task.error && <p role="alert">{task.error}</p>}
          <dl className="detail-grid">
            {[
              ["Email", person.email],
              ["Phone", person.phone],
              ["Department", person.department],
              ["Designation", person.designation],
              ["Location", person.location],
              ["Employment type", label(person.employment_type)],
              ["Joined", person.joined_at],
              ["Left", person.left_at],
              ["Notes", person.notes],
            ].map(([title, value]) => (
              <div key={title}>
                <dt>{title}</dt>
                <dd>{value ?? "—"}</dd>
              </div>
            ))}
          </dl>
          <AllocationPanel person={person} />
          <RelatedLicenses personId={person.id} />
        </>
      )}
    </>
  );
}

export function PersonEditor() {
  const { id } = useParams();
  const record = usePeopleQuery<Person>(`/people/${id}`, !!id);
  return (
    <>
      <Link className="back-link" to={id ? `/people/${id}` : "/people"}>
        {id ? "Back to person" : "Back to people"}
      </Link>
      <h1>{id ? "Edit person" : "Add person"}</h1>
      {id && record.isPending && <p role="status">Loading person…</p>}
      {id && record.isError && (
        <p role="alert">
          {record.error.message}{" "}
          <button onClick={() => void record.refetch()}>Retry</button>
        </p>
      )}
      {(!id || record.data) && (
        <PersonForm key={id ?? "new"} person={record.data} />
      )}
    </>
  );
}

function PersonForm({ person }: { person?: Person }) {
  const navigate = useNavigate();
  const queries = useQueryClient();
  const request = useInventory();
  const task = useTask();
  const [version] = useState(person?.version);
  const [references, setReferences] = useState({
    department: {
      id: person?.department_id ?? "",
      name: person?.department ?? "",
    },
    designation: {
      id: person?.designation_id ?? "",
      name: person?.designation ?? "",
    },
    location: { id: person?.location_id ?? "", name: person?.location ?? "" },
  });
  return (
    <form
      className="inventory-form"
      onSubmit={(event) => {
        event.preventDefault();
        const data = Object.fromEntries(new FormData(event.currentTarget));
        const body = {
          ...Object.fromEntries(
            Object.entries(data).map(([field, value]) => [
              field,
              value || null,
            ]),
          ),
          ...Object.fromEntries(
            referenceFields.map(([field]) => [
              `${field}_id`,
              references[field].id || null,
            ]),
          ),
          ...(person && { version }),
        };
        void task.run("Saving person…", async () => {
          const saved = await request<Person>(
            person ? `/people/${person.id}` : "/people",
            {
              method: person ? "PATCH" : "POST",
              body,
            },
          );
          await queries.invalidateQueries({
            queryKey: ["inventory", "people"],
          });
          void navigate(`/people/${saved.id}`, { state: { saved: true } });
        });
      }}
    >
      <fieldset disabled={!!task.pending}>
        <legend>Identity and contact</legend>
        <div className="field-grid">
          <label>
            Person code
            <input
              name="person_code"
              required
              maxLength={64}
              defaultValue={person?.person_code}
            />
          </label>
          <label>
            Full name
            <input
              name="full_name"
              required
              maxLength={120}
              autoComplete="off"
              defaultValue={person?.full_name}
            />
          </label>
          <label>
            Email
            <input
              name="email"
              type="email"
              maxLength={254}
              defaultValue={person?.email ?? ""}
            />
          </label>
          <label>
            Phone
            <input
              name="phone"
              type="tel"
              maxLength={50}
              defaultValue={person?.phone ?? ""}
            />
          </label>
        </div>
      </fieldset>
      <fieldset disabled={!!task.pending}>
        <legend>Affiliation</legend>
        <div className="field-grid">
          {referenceFields.map(([field, path, title]) => (
            <Selector
              key={field}
              label={title}
              path={`/people/references/${path}`}
              value={references[field].id}
              selected={references[field].name}
              choose={(id, item) =>
                setReferences({
                  ...references,
                  [field]: {
                    id,
                    name: item && "path" in item ? item.path : "",
                  },
                })
              }
            />
          ))}
          <label>
            Employment type
            <select
              name="employment_type"
              defaultValue={person?.employment_type ?? "other"}
            >
              <option value="other">Other</option>
              <option value="employee">Employee</option>
              <option value="contractor">Contractor</option>
            </select>
          </label>
          <label>
            Status
            <select name="status" defaultValue={person?.status ?? "active"}>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </select>
          </label>
          <label>
            Joined date
            <input
              name="joined_at"
              type="date"
              defaultValue={person?.joined_at ?? ""}
            />
          </label>
          <label>
            Left date
            <input
              name="left_at"
              type="date"
              defaultValue={person?.left_at ?? ""}
            />
          </label>
        </div>
      </fieldset>
      <label>
        Notes
        <textarea
          name="notes"
          maxLength={2000}
          defaultValue={person?.notes ?? ""}
        />
      </label>
      <div className="form-actions">
        <button disabled={!!task.pending}>Save person</button>
      </div>
      {task.pending && <p role="status">{task.pending}</p>}
      {task.error && <p role="alert">{task.error}</p>}
    </form>
  );
}
