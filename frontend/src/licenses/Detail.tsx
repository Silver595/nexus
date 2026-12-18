import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { label, useInventory } from "../assets/api";
import type { Page } from "../assets/api";
import { Selector } from "../people/Selector";
import { usePeopleQuery } from "../people/api";
import { useTask } from "../spreadsheets/api";
import { Pager } from "../spreadsheets/Pager";
import { licenseFields } from "./model";
import type { Allocation, Entitlement, LicenseEvent, Terms } from "./model";

const endpoint = "/licenses/entitlements";
const dateFields = [
  "purchased_on",
  "effective_on",
  "expires_on",
  "renewal_on",
] as const;
const termsFields = [
  "license_type",
  "quantity",
  "vendor",
  "invoice_reference",
  ...dateFields,
  "billing_frequency",
  "amount",
  "currency",
] as const;
const period = (value: string) => new Date(value).toLocaleString();

export function EntitlementPage() {
  const { id } = useParams();
  const location = useLocation();
  const backTo =
    typeof location.state?.backTo === "string" &&
    location.state.backTo.startsWith("/licenses?")
      ? location.state.backTo
      : "/licenses";
  const item = usePeopleQuery<Entitlement>(`${endpoint}/${id}`, !!id);
  return (
    <>
      <Link className="back-link" to={backTo}>
        Back to licenses
      </Link>
      {id && item.isPending && <p role="status">Loading entitlement…</p>}
      {id && item.isError && (
        <p role="alert">
          {item.error.message}{" "}
          <button onClick={() => void item.refetch()}>Retry</button>
        </p>
      )}
      {!id && (
        <>
          <h1>Add entitlement</h1>
          <EntitlementForm backTo={backTo} />
        </>
      )}
      {item.data && (
        <EntitlementDetail
          key={item.data.id}
          item={item.data}
          backTo={backTo}
        />
      )}
    </>
  );
}

function EntitlementDetail({
  item,
  backTo,
}: {
  item: Entitlement;
  backTo: string;
}) {
  const request = useInventory();
  const queries = useQueryClient();
  const [editor, setEditor] = useState<"edit" | "renew" | null>(null);
  const [notice, setNotice] = useState("");
  const task = useTask();
  const path = `${endpoint}/${item.id}`;
  return (
    <>
      <div className="page-heading">
        <h1>{item.reference}</h1>
        {!editor && (
          <div className="form-actions">
            {!item.archived_at && (
              <>
                <button type="button" onClick={() => setEditor("edit")}>
                  Edit entitlement
                </button>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => setEditor("renew")}
                >
                  Record renewal
                </button>
              </>
            )}
            <button
              type="button"
              className="secondary"
              disabled={!!task.pending}
              onClick={() => {
                const action = item.archived_at ? "restore" : "archive";
                if (
                  action === "archive" &&
                  !window.confirm("Archive this entitlement?")
                )
                  return;
                void task.run("Updating entitlement…", async () => {
                  const next = await request<Entitlement>(`${path}/${action}`, {
                    method: "POST",
                    body: { version: item.version },
                  });
                  queries.setQueryData(["inventory", "licenses", path], next);
                  void queries.invalidateQueries({
                    queryKey: ["inventory", "licenses"],
                  });
                  setNotice(
                    action === "archive"
                      ? "Entitlement archived."
                      : "Entitlement restored.",
                  );
                });
              }}
            >
              {item.archived_at ? "Restore entitlement" : "Archive entitlement"}
            </button>
          </div>
        )}
      </div>
      {task.error && <p role="alert">{task.error}</p>}
      {(task.pending || notice) && (
        <p role="status">{task.pending || notice}</p>
      )}
      {editor ? (
        <EntitlementForm
          key={editor}
          item={item}
          renew={editor === "renew"}
          backTo={backTo}
          done={(message) => {
            setEditor(null);
            setNotice(message);
          }}
        />
      ) : (
        <>
          <dl className="change-grid">
            <div>
              <dt>Software</dt>
              <dd>
                <Link to={`/licenses/catalog/${item.product_id}`}>
                  {item.product}
                </Link>
              </dd>
            </div>
            <div>
              <dt>Status</dt>
              <dd>{label(item.status)}</dd>
            </div>
            <div>
              <dt>Allocation model</dt>
              <dd>{label(item.allocation_model)}</dd>
            </div>
            <div>
              <dt>Assigned</dt>
              <dd>{item.allocated}</dd>
            </div>
            <div>
              <dt>Available</dt>
              <dd>{item.available ?? "Unmetered"}</dd>
            </div>
            {termsFields.map((key) => (
              <div key={key}>
                <dt>{licenseFields[key]}</dt>
                <dd>{formatTerm(key, item[key])}</dd>
              </div>
            ))}
            <div>
              <dt>License key</dt>
              <dd>
                {item.credential_id ? (
                  <Link to={`/credentials/${item.credential_id}`}>
                    Open linked credential
                  </Link>
                ) : (
                  "No credential linked"
                )}
              </dd>
            </div>
          </dl>
          <Assignments item={item} />
          <History id={item.id} />
        </>
      )}
    </>
  );
}

function formatTerm(key: keyof Terms, value: Terms[keyof Terms]) {
  if (value === null) return key === "quantity" ? "Unmetered" : "—";
  return key === "license_type" || key === "billing_frequency"
    ? label(String(value))
    : String(value);
}

function EntitlementForm({
  item,
  renew = false,
  done,
  backTo,
}: {
  item?: Entitlement;
  renew?: boolean;
  done?: (message: string) => void;
  backTo: string;
}) {
  const request = useInventory();
  const queries = useQueryClient();
  const navigate = useNavigate();
  const task = useTask();
  const [product, setProduct] = useState(item?.product_id ?? "");
  const [credential, setCredential] = useState(item?.credential_id ?? "");
  const [version, setVersion] = useState(item?.version);
  return (
    <form
      className="inventory-form"
      onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const values = Object.fromEntries(
          termsFields.map((key) => {
            const value = String(data.get(key) ?? "").trim();
            return [
              key,
              key === "quantity" && value ? Number(value) : value || null,
            ];
          }),
        );
        if (typeof values.currency === "string")
          values.currency = values.currency.toUpperCase();
        const body = renew
          ? { ...values, version }
          : {
              ...values,
              product_id: product,
              credential_id: credential || null,
              version,
              reference: String(data.get("reference")).trim(),
              allocation_model: data.get("allocation_model"),
            };
        void task.run("Saving entitlement…", async () => {
          const next = await request<Entitlement>(
            item ? `${endpoint}/${item.id}${renew ? "/renew" : ""}` : endpoint,
            {
              method: item && !renew ? "PATCH" : "POST",
              body,
            },
          );
          queries.setQueryData(
            ["inventory", "licenses", `${endpoint}/${next.id}`],
            next,
          );
          void queries.invalidateQueries({
            queryKey: ["inventory", "licenses"],
          });
          if (done) done(renew ? "Renewal recorded." : "Entitlement saved.");
          else
            void navigate(`/licenses/${next.id}`, {
              replace: true,
              state: { backTo },
            });
        });
      }}
    >
      <fieldset disabled={!!task.pending}>
        <legend>{renew ? "Renewal terms" : "Entitlement metadata"}</legend>
        {!renew && (
          <>
            <label>
              Entitlement reference
              <input
                name="reference"
                defaultValue={item?.reference}
                maxLength={64}
                readOnly={!!item}
                required
              />
            </label>
            <Selector
              label="Software product"
              path="/licenses/products"
              value={product}
              selected={item?.product}
              required
              choose={setProduct}
            />
            <label>
              Allocation model
              <select
                name="allocation_model"
                defaultValue={item?.allocation_model ?? "user"}
              >
                <option value="user">User</option>
                <option value="device">Device</option>
              </select>
            </label>
          </>
        )}
        <label>
          License type
          <select
            name="license_type"
            defaultValue={item?.license_type ?? "subscription"}
          >
            <option value="subscription">Subscription</option>
            <option value="perpetual">Perpetual</option>
          </select>
        </label>
        <label>
          Purchased quantity <small>Leave blank for unmetered capacity</small>
          <input
            name="quantity"
            type="number"
            min={1}
            max={1000000000}
            defaultValue={item?.quantity ?? ""}
          />
        </label>
        <label>
          Vendor
          <input
            name="vendor"
            maxLength={120}
            defaultValue={item?.vendor ?? ""}
          />
        </label>
        <label>
          Invoice reference
          <input
            name="invoice_reference"
            maxLength={120}
            defaultValue={item?.invoice_reference ?? ""}
          />
        </label>
        {dateFields.map((key) => (
          <label key={key}>
            {licenseFields[key]}
            <input name={key} type="date" defaultValue={item?.[key] ?? ""} />
          </label>
        ))}
        <label>
          Billing frequency
          <select
            name="billing_frequency"
            defaultValue={item?.billing_frequency ?? ""}
          >
            <option value="">None</option>
            {["monthly", "quarterly", "annual", "one_time", "other"].map(
              (value) => (
                <option key={value} value={value}>
                  {label(value)}
                </option>
              ),
            )}
          </select>
        </label>
        <label>
          Amount
          <input
            name="amount"
            inputMode="decimal"
            pattern="[0-9]{1,12}([.][0-9]{1,6})?"
            defaultValue={item?.amount ?? ""}
          />
        </label>
        <label>
          Currency
          <input
            name="currency"
            maxLength={3}
            pattern="[A-Za-z]{3}"
            placeholder="USD"
            defaultValue={item?.currency ?? ""}
          />
        </label>
        {!renew && (
          <Selector
            label="License credential"
            path="/credentials?credential_type=license"
            value={credential}
            choose={setCredential}
          />
        )}
      </fieldset>
      <div className="form-actions">
        <button disabled={!!task.pending}>
          {renew ? "Save renewal" : "Save entitlement"}
        </button>
        {done ? (
          <button type="button" className="secondary" onClick={() => done("")}>
            Cancel
          </button>
        ) : (
          <Link to={backTo}>Cancel</Link>
        )}
      </div>
      {task.error && (
        <p role="alert">
          {task.error}
          {item && (
            <>
              {" "}
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  if (version !== item.version) setVersion(item.version);
                  else
                    void queries.invalidateQueries({
                      queryKey: [
                        "inventory",
                        "licenses",
                        `${endpoint}/${item.id}`,
                      ],
                    });
                }}
              >
                {version !== item.version
                  ? "Use current revision and keep my edits"
                  : "Check current revision"}
              </button>
            </>
          )}
        </p>
      )}
      {task.pending && <p role="status">{task.pending}</p>}
    </form>
  );
}

function Assignments({ item }: { item: Entitlement }) {
  const request = useInventory();
  const queries = useQueryClient();
  const task = useTask();
  const [offset, setOffset] = useState(0);
  const [selection, setSelection] = useState("");
  const [form, setForm] = useState<"new" | Allocation | null>(null);
  const path = `${endpoint}/${item.id}`;
  const items = usePeopleQuery<Page<Allocation>>(
    `${path}/allocations?limit=25&offset=${offset}`,
  );
  const assignable = !["archived", "expired", "upcoming"].includes(item.status);
  const user = item.allocation_model === "user";
  function change(action: string, assignee_id?: string) {
    void task.run("Saving assignment…", async () => {
      const next = await request<Entitlement>(`${path}/allocations${action}`, {
        method: "POST",
        body: { version: item.version, assignee_id },
      });
      queries.setQueryData(["inventory", "licenses", path], next);
      void queries.invalidateQueries({ queryKey: ["inventory", "licenses"] });
      setForm(null);
      setSelection("");
      setOffset(0);
    });
  }
  return (
    <section className="detail-section">
      <h2>Assignments</h2>
      {assignable && item.available !== 0 && !form && (
        <button
          type="button"
          onClick={() => {
            setSelection("");
            setForm("new");
          }}
        >
          Assign {user ? "person" : "device"}
        </button>
      )}
      {form && (
        <form
          className="inventory-form"
          onSubmit={(event) => {
            event.preventDefault();
            if (selection)
              change(form === "new" ? "" : `/${form.id}/reassign`, selection);
          }}
        >
          <fieldset disabled={!!task.pending}>
            <legend>
              {form === "new" ? "New assignment" : `Reassign ${form.assignee}`}
            </legend>
            <Selector
              label={user ? "Person" : "Device"}
              path={
                user
                  ? "/people?status=active"
                  : "/assets?tracking_mode=individual"
              }
              value={selection}
              required
              choose={setSelection}
              exclude={
                form === "new" ? [] : [form.person_id ?? form.asset_id ?? ""]
              }
            />
            <div className="form-actions">
              <button>
                {form === "new" ? "Save assignment" : "Save reassignment"}
              </button>
              <button
                type="button"
                className="secondary"
                onClick={() => setForm(null)}
              >
                Cancel
              </button>
            </div>
          </fieldset>
        </form>
      )}
      {task.error && (
        <p role="alert">
          {task.error}{" "}
          <button
            type="button"
            className="secondary"
            onClick={() =>
              void queries.invalidateQueries({
                queryKey: ["inventory", "licenses"],
              })
            }
          >
            Refresh entitlement
          </button>
        </p>
      )}
      {task.pending && <p role="status">{task.pending}</p>}
      {items.isPending && <p role="status">Loading assignments…</p>}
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
            aria-label="License assignment history"
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  <th scope="col">Assignee</th>
                  <th scope="col">Assigned</th>
                  <th scope="col">Revoked</th>
                  <th scope="col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.data.items.map((row) => (
                  <tr key={row.id}>
                    <th scope="row">
                      <Link
                        to={
                          row.person_id
                            ? `/people/${row.person_id}`
                            : `/assets/${row.asset_id}`
                        }
                      >
                        {row.assignee}
                      </Link>
                    </th>
                    <td>{period(row.assigned_at)}</td>
                    <td>
                      {row.revoked_at ? period(row.revoked_at) : "Active"}
                    </td>
                    <td>
                      {!row.revoked_at && !item.archived_at && (
                        <div className="form-actions">
                          {assignable && (
                            <button
                              type="button"
                              className="secondary"
                              disabled={!!task.pending}
                              onClick={() => {
                                setSelection("");
                                setForm(row);
                              }}
                            >
                              Reassign
                            </button>
                          )}
                          <button
                            type="button"
                            className="secondary"
                            disabled={!!task.pending}
                            onClick={() => {
                              if (
                                window.confirm(
                                  `Revoke the license assignment for ${row.assignee}?`,
                                )
                              )
                                change(`/${row.id}/revoke`);
                            }}
                          >
                            Revoke
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
                {!items.data.items.length && (
                  <tr>
                    <td colSpan={4}>No assignments recorded.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
          <Pager
            offset={offset}
            limit={25}
            total={items.data.total}
            label="Assignment history pages"
            change={setOffset}
          />
        </>
      )}
    </section>
  );
}

function History({ id }: { id: string }) {
  const [offset, setOffset] = useState(0);
  const events = usePeopleQuery<Page<LicenseEvent>>(
    `${endpoint}/${id}/history?limit=25&offset=${offset}`,
  );
  return (
    <section className="detail-section">
      <h2>Renewals and activity</h2>
      {events.isPending && <p role="status">Loading activity…</p>}
      {events.isError && (
        <p role="alert">
          {events.error.message}{" "}
          <button onClick={() => void events.refetch()}>Retry</button>
        </p>
      )}
      {events.data && (
        <>
          <div
            className="table-scroll"
            role="region"
            aria-label="License activity history"
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  <th scope="col">When</th>
                  <th scope="col">Administrator</th>
                  <th scope="col">Action</th>
                  <th scope="col">Changed terms</th>
                </tr>
              </thead>
              <tbody>
                {events.data.items.map((event) => (
                  <tr key={event.id}>
                    <td>{period(event.occurred_at)}</td>
                    <td>{event.actor}</td>
                    <td>{label(event.action)}</td>
                    <td>
                      {event.details.previous && event.details.current && (
                        <details>
                          <summary>Previous and saved terms</summary>
                          <dl className="change-grid">
                            {termsFields.map((key) => (
                              <div key={key}>
                                <dt>{licenseFields[key]}</dt>
                                <dd>
                                  Previous:{" "}
                                  {formatTerm(
                                    key,
                                    event.details.previous?.[key] ?? null,
                                  )}
                                </dd>
                                <dd>
                                  Saved:{" "}
                                  {formatTerm(
                                    key,
                                    event.details.current?.[key] ?? null,
                                  )}
                                </dd>
                              </div>
                            ))}
                          </dl>
                        </details>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager
            offset={offset}
            limit={25}
            total={events.data.total}
            label="License activity pages"
            change={setOffset}
          />
        </>
      )}
    </section>
  );
}
