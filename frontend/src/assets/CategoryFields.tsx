import { useState } from "react";
import { fieldKinds, useInventorySave } from "./api";
import type { Category, CategoryField, FieldKind } from "./api";

export function CategoryFields({ category }: { category: Category }) {
  const [editing, setEditing] = useState<CategoryField | "new" | null>(null);
  const [notice, setNotice] = useState("");
  return (
    <section className="detail-section">
      <div className="page-heading">
        <h2>Category fields</h2>
        <button
          type="button"
          onClick={() => {
            setNotice("");
            setEditing("new");
          }}
          disabled={category.fields.length >= 24}
        >
          Add field
        </button>
      </div>
      {notice && <p role="status">{notice}</p>}
      {category.fields.length > 0 && (
        <div
          className="table-scroll"
          role="region"
          aria-label="Category field definitions"
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                <th scope="col">Label</th>
                <th scope="col">Key</th>
                <th scope="col">Type</th>
                <th scope="col">Order</th>
                <th scope="col">Requirement</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {category.fields.map((field) => (
                <tr key={field.id}>
                  <td>{field.label}</td>
                  <td>{field.key}</td>
                  <td>{fieldKinds[field.kind]}</td>
                  <td>{field.display_order}</td>
                  <td>
                    {field.retired_at
                      ? "Retired"
                      : field.required
                        ? "Required"
                        : "Optional"}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="secondary"
                      aria-label={`Edit field ${field.label}`}
                      onClick={() => {
                        setNotice("");
                        setEditing(field);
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
      {editing && (
        <FieldForm
          key={editing === "new" ? "new" : editing.id}
          category={category}
          field={editing === "new" ? undefined : editing}
          onCancel={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            setNotice("Category field saved.");
          }}
        />
      )}
    </section>
  );
}

function FieldForm({
  category,
  field,
  onCancel,
  onSaved,
}: {
  category: Category;
  field?: CategoryField;
  onCancel: () => void;
  onSaved: () => void;
}) {
  const [kind, setKind] = useState<FieldKind>(field?.kind ?? "text");
  const [revision] = useState(category.definition_revision);
  const save = useInventorySave<Category>("categories");
  const bounded = kind === "integer" || kind === "decimal" || kind === "date";
  return (
    <form
      className="inventory-form"
      onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const value = (key: string) => String(data.get(key) ?? "").trim();
        void save.submit(
          {
            path: `/categories/${category.id}/fields${field ? `/${field.id}` : ""}`,
            method: field ? "PATCH" : "POST",
            body: {
              revision,
              ...(!field && { key: value("key"), kind }),
              label: value("label"),
              display_order: Number(value("order")),
              required: data.has("required"),
              retired: !!field?.retired_at || data.has("retired"),
              rules: {
                max_length: value("length") ? Number(value("length")) : null,
                minimum: value("minimum") || null,
                maximum: value("maximum") || null,
                options: value("options")
                  .split(/\r?\n/)
                  .map((item) => item.trim())
                  .filter(Boolean),
              },
            },
          },
          onSaved,
        );
      }}
    >
      <fieldset>
        <legend>{field ? "Edit field" : "New field"}</legend>
        <div className="field-grid">
          <label>
            Field label
            <input
              name="label"
              maxLength={80}
              defaultValue={field?.label}
              required
            />
          </label>
          {!field && (
            <label>
              Field key
              <input name="key" pattern="[a-z][a-z0-9_]{0,39}" required />
            </label>
          )}
          {!field && (
            <label>
              Field type
              <select
                value={kind}
                onChange={(event) => setKind(event.target.value as FieldKind)}
              >
                {Object.entries(fieldKinds).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            Display order
            <input
              name="order"
              type="number"
              min="0"
              max="999"
              step="1"
              required
              defaultValue={field?.display_order ?? 0}
            />
          </label>
          {kind === "text" && (
            <label>
              Maximum length
              <input
                name="length"
                type="number"
                min="1"
                max="500"
                defaultValue={field?.rules.max_length ?? ""}
              />
            </label>
          )}
          {bounded && (
            <>
              <label>
                Minimum
                <input
                  name="minimum"
                  type={kind === "date" ? "date" : "text"}
                  maxLength={24}
                  defaultValue={field?.rules.minimum ?? ""}
                />
              </label>
              <label>
                Maximum
                <input
                  name="maximum"
                  type={kind === "date" ? "date" : "text"}
                  maxLength={24}
                  defaultValue={field?.rules.maximum ?? ""}
                />
              </label>
            </>
          )}
          {kind === "enum" && (
            <label>
              Choices, one per line
              <textarea
                name="options"
                rows={4}
                maxLength={2430}
                required
                defaultValue={field?.rules.options.join("\n")}
              />
            </label>
          )}
          <label>
            <input
              name="required"
              type="checkbox"
              defaultChecked={field?.required}
            />{" "}
            Required field
          </label>
          {field && !field.retired_at && (
            <label>
              <input name="retired" type="checkbox" /> Retire field and retain
              existing values
            </label>
          )}
        </div>
      </fieldset>
      {save.error && <p role="alert">{save.error.message}</p>}
      <div className="form-actions">
        <button disabled={save.pending}>Save field</button>
        <button
          type="button"
          className="secondary"
          onClick={onCancel}
          disabled={save.pending}
        >
          Cancel field edit
        </button>
      </div>
    </form>
  );
}
