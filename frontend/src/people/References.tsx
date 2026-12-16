import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { useInventory } from "../assets/api";
import type { Page } from "../assets/api";
import { Pager } from "../spreadsheets/Pager";
import { useTask } from "../spreadsheets/api";
import { params, referenceKinds, useDebounced, usePeopleQuery } from "./api";
import type { Reference, ReferenceKind } from "./api";
import { Selector } from "./Selector";

export function References() {
  const [kind, setKind] = useState<ReferenceKind>("departments");
  return (
    <>
      <Link className="back-link" to="/people">
        Back to people
      </Link>
      <h1>People reference data</h1>
      <label>
        Reference type
        <select
          value={kind}
          onChange={(event) => setKind(event.target.value as ReferenceKind)}
        >
          {Object.entries(referenceKinds).map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <ReferenceList key={kind} kind={kind} />
    </>
  );
}

function ReferenceList({ kind }: { kind: ReferenceKind }) {
  const [input, setInput] = useState("");
  const query = useDebounced(input);
  const [offset, setOffset] = useState(0);
  const [edit, setEdit] = useState<Reference | "new" | null>(null);
  const [notice, setNotice] = useState("");
  const limit = 25;
  const path = `/people/references/${kind}`;
  const records = usePeopleQuery<Page<Reference>>(
    `${path}?${params({ q: query, limit, offset, archived: "all" })}`,
  );
  const title = referenceKinds[kind].toLowerCase().slice(0, -1);
  return (
    <section className="detail-section">
      <div className="form-actions">
        <label>
          Search {referenceKinds[kind].toLowerCase()}
          <input
            type="search"
            value={input}
            maxLength={128}
            onChange={(event) => {
              setInput(event.target.value);
              setOffset(0);
            }}
          />
        </label>
        <button
          onClick={() => {
            setNotice("");
            setEdit("new");
          }}
        >
          Add {title}
        </button>
      </div>
      {notice && <p role="status">{notice}</p>}
      {edit && (
        <ReferenceForm
          key={edit === "new" ? "new" : edit.id}
          record={edit === "new" ? null : edit}
          path={path}
          kind={kind}
          done={(saved) => {
            setNotice(`Saved ${saved.path}.`);
            setEdit(null);
          }}
          cancel={() => setEdit(null)}
        />
      )}
      {records.isPending && <p role="status">Loading reference data…</p>}
      {records.isError && (
        <p role="alert">
          {records.error.message}{" "}
          <button onClick={() => void records.refetch()}>Retry</button>
        </p>
      )}
      {records.data?.items.length === 0 && <p>No matching records.</p>}
      {!!records.data?.items.length && (
        <div
          className="table-scroll"
          role="region"
          aria-label={`${referenceKinds[kind]} table`}
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                {["Name", "Description", "State", "Actions"].map((text) => (
                  <th scope="col" key={text}>
                    {text}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {records.data.items.map((record) => (
                <tr key={record.id}>
                  <td>{record.path}</td>
                  <td>{record.description ?? "—"}</td>
                  <td>{record.archived_at ? "Archived" : "Active"}</td>
                  <td>
                    <button
                      className="secondary"
                      aria-label={`Edit ${record.path}`}
                      onClick={() => {
                        setNotice("");
                        setEdit(record);
                      }}
                    >
                      Edit
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {records.data && (
        <Pager
          label="Reference pages"
          limit={limit}
          offset={offset}
          total={records.data.total}
          change={setOffset}
        />
      )}
    </section>
  );
}

function ReferenceForm({
  record,
  path,
  kind,
  done,
  cancel,
}: {
  record: Reference | null;
  path: string;
  kind: ReferenceKind;
  done: (record: Reference) => void;
  cancel: () => void;
}) {
  const request = useInventory();
  const queries = useQueryClient();
  const task = useTask();
  const [parent, setParent] = useState(record?.parent_id ?? "");
  const [parentName, setParentName] = useState(
    record?.path.split(" / ").slice(0, -1).join(" / ") ?? "",
  );
  return (
    <form
      className="inventory-form detail-section"
      onSubmit={(event) => {
        event.preventDefault();
        const values = new FormData(event.currentTarget);
        const archived = values.get("archived") === "on";
        if (
          archived &&
          !record?.archived_at &&
          !window.confirm("Archive this reference record?")
        )
          return;
        void task.run("Saving reference…", async () => {
          const saved = await request<Reference>(
            record ? `${path}/${record.id}` : path,
            {
              method: record ? "PATCH" : "POST",
              body: {
                name: values.get("name"),
                description: values.get("description") || null,
                parent_id: parent || null,
                ...(record && { version: record.version, archived }),
              },
            },
          );
          await queries.invalidateQueries({
            queryKey: ["inventory", "people"],
          });
          done(saved);
        });
      }}
    >
      <label>
        Name
        <input
          name="name"
          required
          maxLength={120}
          defaultValue={record?.name}
        />
      </label>
      <label>
        Description
        <textarea
          name="description"
          maxLength={1000}
          defaultValue={record?.description ?? ""}
        />
      </label>
      {kind === "locations" && (
        <Selector
          label="Parent location"
          path={path}
          value={parent}
          selected={parentName}
          exclude={record ? [record.id] : []}
          choose={(id, item) => {
            setParent(id);
            setParentName(item && "path" in item ? item.path : "");
          }}
        />
      )}
      {record && (
        <label className="choice">
          <input
            name="archived"
            type="checkbox"
            defaultChecked={!!record.archived_at}
          />{" "}
          Archived
        </label>
      )}
      <div className="form-actions">
        <button disabled={!!task.pending}>Save reference</button>
        <button
          type="button"
          className="secondary"
          disabled={!!task.pending}
          onClick={cancel}
        >
          Cancel
        </button>
      </div>
      {task.pending && <p role="status">{task.pending}</p>}
      {task.error && <p role="alert">{task.error}</p>}
    </form>
  );
}
