import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { itemLabel, params, useDebounced, usePeopleQuery } from "../people/api";
import { Selector } from "../people/Selector";
import { Pager } from "../spreadsheets/Pager";
import { taxBases, taxBasisLabels, useInventorySave } from "./api";
import type { Page, Procurement, TaxBasis, Vendor } from "./api";

export function ProcurementPage() {
  const [section, setSection] = useState<"procurements" | "vendors">(
    "procurements",
  );
  return (
    <>
      <Link className="back-link" to="/assets">
        Back to assets
      </Link>
      <div className="page-heading">
        <h1>Vendors and procurement</h1>
        <div className="form-actions">
          <button
            type="button"
            className={section === "procurements" ? "" : "secondary"}
            onClick={() => setSection("procurements")}
          >
            Procurement records
          </button>
          <button
            type="button"
            className={section === "vendors" ? "" : "secondary"}
            onClick={() => setSection("vendors")}
          >
            Vendors
          </button>
        </div>
      </div>
      {section === "procurements" ? (
        <ProcurementsSection />
      ) : (
        <VendorsSection />
      )}
    </>
  );
}

function ProcurementsSection() {
  const [search, setSearch] = useState("");
  const [archived, setArchived] = useState("active");
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Procurement | "new" | null>(null);
  const [notice, setNotice] = useState("");
  const save = useInventorySave<Procurement>("procurements");
  const queries = useQueryClient();
  const query = useDebounced(search);
  const limit = 25;
  const page = usePeopleQuery<Page<Procurement>>(
    `/procurements?${params({ q: query, archived, limit, offset })}`,
  );
  return (
    <section className="detail-section">
      <div className="page-heading">
        <h2>Procurement records</h2>
        {editing !== "new" && (
          <button
            type="button"
            onClick={() => {
              setNotice("");
              setEditing("new");
            }}
          >
            Add procurement record
          </button>
        )}
      </div>
      {notice && <p role="status">{notice}</p>}
      {save.error && <p role="alert">{save.error.message}</p>}
      {editing && (
        <ProcurementForm
          key={editing === "new" ? "new" : editing.id}
          procurement={editing === "new" ? undefined : editing}
          onDone={(saved) => {
            setNotice(`Procurement ${saved.invoice_reference} saved.`);
            setEditing(null);
            void queries.invalidateQueries({
              queryKey: ["inventory", "procurements"],
            });
          }}
          onCancel={() => setEditing(null)}
        />
      )}
      <div className="inventory-toolbar">
        <label>
          Search procurement
          <input
            type="search"
            maxLength={128}
            placeholder="Vendor or invoice reference"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setOffset(0);
            }}
          />
        </label>
        <label>
          Archive
          <select
            value={archived}
            onChange={(event) => {
              setArchived(event.target.value);
              setOffset(0);
            }}
          >
            <option value="active">Active</option>
            <option value="archived">Archived</option>
            <option value="all">All records</option>
          </select>
        </label>
      </div>
      {page.isPending && <p role="status">Loading procurement records…</p>}
      {page.isError && (
        <p role="alert">
          {page.error.message}{" "}
          <button onClick={() => void page.refetch()}>Retry</button>
        </p>
      )}
      {page.data?.items.length === 0 && (
        <p>No procurement records match this view.</p>
      )}
      {!!page.data?.items.length && (
        <div
          className="table-scroll"
          role="region"
          aria-label="Procurement records"
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                <th scope="col">Vendor</th>
                <th scope="col">Invoice reference</th>
                <th scope="col">Purchase date</th>
                <th scope="col">Currency</th>
                <th scope="col">Tax basis</th>
                <th scope="col">Status</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {page.data.items.map((item) => (
                <tr key={item.id}>
                  <td>{item.vendor_name}</td>
                  <td>{item.invoice_reference}</td>
                  <td>{item.purchase_date ?? "—"}</td>
                  <td>{item.currency ?? "—"}</td>
                  <td>
                    {item.tax_basis ? taxBasisLabels[item.tax_basis] : "—"}
                  </td>
                  <td>{item.archived_at ? "Archived" : "Active"}</td>
                  <td>
                    <div className="form-actions">
                      {!item.archived_at && (
                        <button
                          type="button"
                          className="secondary"
                          onClick={() => {
                            setNotice("");
                            setEditing(item);
                          }}
                        >
                          Edit
                        </button>
                      )}
                      <button
                        type="button"
                        className="secondary"
                        disabled={save.pending}
                        onClick={() => {
                          const action = item.archived_at
                            ? "restore"
                            : "archive";
                          if (
                            action === "archive" &&
                            !window.confirm(
                              `Archive invoice ${item.invoice_reference}?`,
                            )
                          )
                            return;
                          setNotice("");
                          void save.submit(
                            {
                              path: `/procurements/${item.id}/${action}`,
                              method: "POST",
                              body: { version: item.version },
                            },
                            () => {
                              setNotice(
                                action === "archive"
                                  ? `Procurement ${item.invoice_reference} archived.`
                                  : `Procurement ${item.invoice_reference} restored.`,
                              );
                              void queries.invalidateQueries({
                                queryKey: ["inventory", "procurements"],
                              });
                            },
                          );
                        }}
                      >
                        {item.archived_at ? "Restore" : "Archive"}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {page.data && (
        <Pager
          label="Procurement pages"
          limit={limit}
          offset={offset}
          total={page.data.total}
          change={setOffset}
        />
      )}
    </section>
  );
}

function VendorsSection() {
  const [search, setSearch] = useState("");
  const [archived, setArchived] = useState("active");
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Vendor | "new" | null>(null);
  const [notice, setNotice] = useState("");
  const save = useInventorySave<Vendor>("vendors");
  const queries = useQueryClient();
  const query = useDebounced(search);
  const limit = 25;
  const page = usePeopleQuery<Page<Vendor>>(
    `/vendors?${params({ q: query, archived, limit, offset })}`,
  );
  return (
    <section className="detail-section">
      <div className="page-heading">
        <h2>Vendors</h2>
        {editing !== "new" && (
          <button
            type="button"
            onClick={() => {
              setNotice("");
              setEditing("new");
            }}
          >
            Add vendor
          </button>
        )}
      </div>
      {notice && <p role="status">{notice}</p>}
      {save.error && <p role="alert">{save.error.message}</p>}
      {editing && (
        <VendorForm
          key={editing === "new" ? "new" : editing.id}
          vendor={editing === "new" ? undefined : editing}
          onDone={(saved) => {
            setNotice(`Vendor ${saved.name} saved.`);
            setEditing(null);
            void queries.invalidateQueries({
              queryKey: ["inventory", "vendors"],
            });
          }}
          onCancel={() => setEditing(null)}
        />
      )}
      <div className="inventory-toolbar">
        <label>
          Search vendors
          <input
            type="search"
            maxLength={128}
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setOffset(0);
            }}
          />
        </label>
        <label>
          Archive
          <select
            value={archived}
            onChange={(event) => {
              setArchived(event.target.value);
              setOffset(0);
            }}
          >
            <option value="active">Active</option>
            <option value="archived">Archived</option>
            <option value="all">All vendors</option>
          </select>
        </label>
      </div>
      {page.isPending && <p role="status">Loading vendors…</p>}
      {page.isError && (
        <p role="alert">
          {page.error.message}{" "}
          <button onClick={() => void page.refetch()}>Retry</button>
        </p>
      )}
      {page.data?.items.length === 0 && <p>No vendors match this view.</p>}
      {!!page.data?.items.length && (
        <div
          className="table-scroll"
          role="region"
          aria-label="Vendors"
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Contact</th>
                <th scope="col">Email</th>
                <th scope="col">Phone</th>
                <th scope="col">Status</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {page.data.items.map((item) => (
                <tr key={item.id}>
                  <td>{item.name}</td>
                  <td>{item.contact_name ?? "—"}</td>
                  <td>{item.email ?? "—"}</td>
                  <td>{item.phone ?? "—"}</td>
                  <td>{item.archived_at ? "Archived" : "Active"}</td>
                  <td>
                    <div className="form-actions">
                      {!item.archived_at && (
                        <button
                          type="button"
                          className="secondary"
                          onClick={() => {
                            setNotice("");
                            setEditing(item);
                          }}
                        >
                          Edit
                        </button>
                      )}
                      <button
                        type="button"
                        className="secondary"
                        disabled={save.pending}
                        onClick={() => {
                          const action = item.archived_at
                            ? "restore"
                            : "archive";
                          if (
                            action === "archive" &&
                            !window.confirm(`Archive vendor ${item.name}?`)
                          )
                            return;
                          setNotice("");
                          void save.submit(
                            {
                              path: `/vendors/${item.id}/${action}`,
                              method: "POST",
                              body: { version: item.version },
                            },
                            () => {
                              setNotice(
                                action === "archive"
                                  ? `Vendor ${item.name} archived.`
                                  : `Vendor ${item.name} restored.`,
                              );
                              void queries.invalidateQueries({
                                queryKey: ["inventory", "vendors"],
                              });
                            },
                          );
                        }}
                      >
                        {item.archived_at ? "Restore" : "Archive"}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {page.data && (
        <Pager
          label="Vendor pages"
          limit={limit}
          offset={offset}
          total={page.data.total}
          change={setOffset}
        />
      )}
    </section>
  );
}

export function VendorForm({
  vendor,
  inline = false,
  onDone,
  onCancel,
}: {
  vendor?: Vendor;
  inline?: boolean;
  onDone: (vendor: Vendor) => void;
  onCancel: () => void;
}) {
  const save = useInventorySave<Vendor>("vendors");
  const [name, setName] = useState(vendor?.name ?? "");
  const [contactName, setContactName] = useState(vendor?.contact_name ?? "");
  const [email, setEmail] = useState(vendor?.email ?? "");
  const [phone, setPhone] = useState(vendor?.phone ?? "");
  const [notes, setNotes] = useState(vendor?.notes ?? "");

  function submitVendor() {
    if (!name.trim()) return;
    void save.submit(
      {
        path: vendor ? `/vendors/${vendor.id}` : "/vendors",
        method: vendor ? "PATCH" : "POST",
        body: {
          name: name.trim(),
          contact_name: contactName.trim() || null,
          email: email.trim() || null,
          phone: phone.trim() || null,
          notes: notes.trim() || null,
          ...(vendor ? { version: vendor.version } : {}),
        },
      },
      onDone,
    );
  }

  const content = (
    <>
      <h3>{vendor ? "Edit vendor" : "New vendor"}</h3>
      <div className="field-grid">
        <label>
          Vendor name
          <input
            required
            maxLength={120}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <label>
          Contact name
          <input
            maxLength={120}
            value={contactName}
            onChange={(event) => setContactName(event.target.value)}
          />
        </label>
        <label>
          Email
          <input
            type="email"
            maxLength={254}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </label>
        <label>
          Phone
          <input
            type="tel"
            maxLength={50}
            value={phone}
            onChange={(event) => setPhone(event.target.value)}
          />
        </label>
        <label className="wide-field">
          Notes
          <textarea
            rows={2}
            maxLength={1000}
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
          />
        </label>
      </div>
      {save.error && <p role="alert">{save.error.message}</p>}
      <div className="form-actions">
        <button
          type={inline ? "button" : "submit"}
          disabled={save.pending || !name.trim()}
          onClick={inline ? submitVendor : undefined}
        >
          {save.pending ? "Saving…" : "Save vendor"}
        </button>
        <button
          type="button"
          className="secondary"
          disabled={save.pending}
          onClick={onCancel}
        >
          Cancel
        </button>
      </div>
    </>
  );

  if (inline) return <div className="inline-subform">{content}</div>;
  return (
    <form
      className="inventory-form"
      onSubmit={(event) => {
        event.preventDefault();
        submitVendor();
      }}
    >
      {content}
    </form>
  );
}

export function ProcurementForm({
  procurement,
  inline = false,
  onDone,
  onCancel,
}: {
  procurement?: Procurement;
  inline?: boolean;
  onDone: (procurement: Procurement) => void;
  onCancel: () => void;
}) {
  const save = useInventorySave<Procurement>("procurements");
  const queries = useQueryClient();
  const [vendor, setVendor] = useState({
    id: procurement?.vendor_id ?? "",
    name: procurement?.vendor_name ?? "",
  });
  const [creatingVendor, setCreatingVendor] = useState(false);
  const [invoiceRef, setInvoiceRef] = useState(
    procurement?.invoice_reference ?? "",
  );
  const [purchaseDate, setPurchaseDate] = useState(
    procurement?.purchase_date ?? "",
  );
  const [currency, setCurrency] = useState(procurement?.currency ?? "");
  const [taxBasis, setTaxBasis] = useState<TaxBasis | "">(
    procurement?.tax_basis ?? "",
  );
  const [notes, setNotes] = useState(procurement?.notes ?? "");

  function submitProcurement() {
    if (!vendor.id || !invoiceRef.trim()) return;
    void save.submit(
      {
        path: procurement ? `/procurements/${procurement.id}` : "/procurements",
        method: procurement ? "PATCH" : "POST",
        body: {
          vendor_id: vendor.id,
          invoice_reference: invoiceRef.trim(),
          purchase_date: purchaseDate || null,
          currency: currency.trim().toUpperCase() || null,
          tax_basis: taxBasis || null,
          notes: notes.trim() || null,
          ...(procurement ? { version: procurement.version } : {}),
        },
      },
      onDone,
    );
  }

  const content = (
    <>
      <h3>{procurement ? "Edit procurement" : "New procurement record"}</h3>
      <div className="field-grid">
        <div className="wide-field">
          <Selector
            label="Vendor"
            path="/vendors"
            value={vendor.id}
            selected={vendor.name}
            required
            choose={(id, item) =>
              setVendor({ id, name: item ? itemLabel(item) : "" })
            }
          />
          {!creatingVendor && (
            <button
              type="button"
              className="secondary"
              onClick={() => setCreatingVendor(true)}
            >
              New vendor
            </button>
          )}
        </div>
        {creatingVendor && (
          <div className="wide-field">
            <VendorForm
              inline
              onDone={(created) => {
                setVendor({ id: created.id, name: created.name });
                setCreatingVendor(false);
                void queries.invalidateQueries({
                  queryKey: ["inventory", "vendors"],
                });
              }}
              onCancel={() => setCreatingVendor(false)}
            />
          </div>
        )}
        <label>
          Invoice reference
          <input
            required
            maxLength={120}
            value={invoiceRef}
            onChange={(event) => setInvoiceRef(event.target.value)}
          />
        </label>
        <label>
          Purchase date
          <input
            type="date"
            value={purchaseDate}
            onChange={(event) => setPurchaseDate(event.target.value)}
          />
        </label>
        <label>
          Currency code
          <input
            maxLength={3}
            pattern="[A-Za-z]{3}"
            placeholder="e.g. INR"
            value={currency}
            onChange={(event) => setCurrency(event.target.value)}
          />
        </label>
        <label>
          Tax basis
          <select
            value={taxBasis}
            onChange={(event) =>
              setTaxBasis(event.target.value as TaxBasis | "")
            }
          >
            <option value="">Unspecified</option>
            {taxBases.map((option) => (
              <option key={option} value={option}>
                {taxBasisLabels[option]}
              </option>
            ))}
          </select>
        </label>
        <label className="wide-field">
          Notes
          <textarea
            rows={2}
            maxLength={1000}
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
          />
        </label>
      </div>
      {save.error && <p role="alert">{save.error.message}</p>}
      <div className="form-actions">
        <button
          type={inline ? "button" : "submit"}
          disabled={save.pending || !vendor.id || !invoiceRef.trim()}
          onClick={inline ? submitProcurement : undefined}
        >
          {save.pending ? "Saving…" : "Save procurement"}
        </button>
        <button
          type="button"
          className="secondary"
          disabled={save.pending}
          onClick={onCancel}
        >
          Cancel
        </button>
      </div>
    </>
  );

  if (inline) return <div className="inline-subform">{content}</div>;
  return (
    <form
      className="inventory-form"
      onSubmit={(event) => {
        event.preventDefault();
        submitProcurement();
      }}
    >
      {content}
    </form>
  );
}
