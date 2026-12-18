import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { params, useDebounced, usePeopleQuery } from "../people/api";
import { Pager } from "../spreadsheets/Pager";
import {
  label,
  profileFields,
  profileNumeric,
  useCategories,
  useInventorySave,
} from "./api";
import type { AssetModel, Category, Page } from "./api";
import { specificationNames } from "./Detail";
import { FieldInput } from "./FieldInput";

export function ModelsCatalog() {
  const categories = useCategories();
  const [search, setSearch] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [archived, setArchived] = useState("active");
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<AssetModel | "new" | null>(null);
  const [notice, setNotice] = useState("");
  const save = useInventorySave<AssetModel>("asset-models");
  const queries = useQueryClient();
  const query = useDebounced(search);
  const limit = 25;
  const models = usePeopleQuery<Page<AssetModel>>(
    `/asset-models?${params({ q: query, category_id: categoryId, archived, limit, offset })}`,
  );

  return (
    <>
      <Link className="back-link" to="/categories">
        Back to categories
      </Link>
      <div className="page-heading">
        <div>
          <h1>Model catalog</h1>
          <p>
            Reusable product templates for asset registration. Editing a model
            never alters existing assets.
          </p>
        </div>
        {editing !== "new" && (
          <button
            type="button"
            onClick={() => {
              setNotice("");
              setEditing("new");
            }}
          >
            Add model
          </button>
        )}
      </div>
      {notice && <p role="status">{notice}</p>}
      {save.error && <p role="alert">{save.error.message}</p>}
      {editing && categories.data && (
        <ModelForm
          key={editing === "new" ? "new" : editing.id}
          categories={categories.data}
          model={editing === "new" ? undefined : editing}
          onDone={(saved) => {
            setNotice(`Model ${saved.name} saved.`);
            setEditing(null);
            void queries.invalidateQueries({
              queryKey: ["inventory", "asset-models"],
            });
          }}
          onCancel={() => setEditing(null)}
        />
      )}
      <div className="inventory-toolbar">
        <label>
          Search models
          <input
            type="search"
            maxLength={128}
            placeholder="Name, manufacturer or category"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setOffset(0);
            }}
          />
        </label>
        <label>
          Category
          <select
            value={categoryId}
            onChange={(event) => {
              setCategoryId(event.target.value);
              setOffset(0);
            }}
          >
            <option value="">All categories</option>
            {categories.data?.map((category) => (
              <option key={category.id} value={category.id}>
                {category.path || category.name}
              </option>
            ))}
          </select>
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
            <option value="all">All models</option>
          </select>
        </label>
      </div>
      {models.isPending && <p role="status">Loading models…</p>}
      {models.isError && (
        <p role="alert">
          {models.error.message}{" "}
          <button onClick={() => void models.refetch()}>Retry</button>
        </p>
      )}
      {models.data?.items.length === 0 && <p>No models match this view.</p>}
      {!!models.data?.items.length && (
        <div
          className="table-scroll"
          role="region"
          aria-label="Asset models"
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                <th scope="col">Manufacturer</th>
                <th scope="col">Model</th>
                <th scope="col">Category</th>
                <th scope="col">Suggested name</th>
                <th scope="col">Tracking</th>
                <th scope="col">Status</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {models.data.items.map((item) => (
                <tr key={item.id}>
                  <td>{item.manufacturer ?? "—"}</td>
                  <td>{item.name}</td>
                  <td>{item.category_path}</td>
                  <td>{item.suggested_name ?? "—"}</td>
                  <td>{label(item.tracking_mode)}</td>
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
                            !window.confirm(`Archive model ${item.name}?`)
                          )
                            return;
                          setNotice("");
                          void save.submit(
                            {
                              path: `/asset-models/${item.id}/${action}`,
                              method: "POST",
                              body: { version: item.version },
                            },
                            () => {
                              setNotice(
                                action === "archive"
                                  ? `Model ${item.name} archived.`
                                  : `Model ${item.name} restored.`,
                              );
                              void queries.invalidateQueries({
                                queryKey: ["inventory", "asset-models"],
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
      {models.data && (
        <Pager
          label="Model catalog pages"
          limit={limit}
          offset={offset}
          total={models.data.total}
          change={setOffset}
        />
      )}
    </>
  );
}

export function ModelForm({
  categories,
  model,
  initialCategoryId = "",
  inline = false,
  onDone,
  onCancel,
}: {
  categories: Category[];
  model?: AssetModel;
  initialCategoryId?: string;
  inline?: boolean;
  onDone: (model: AssetModel) => void;
  onCancel: () => void;
}) {
  const save = useInventorySave<AssetModel>("asset-models");
  const [categoryId, setCategoryId] = useState(
    model?.category_id ?? initialCategoryId,
  );
  const [manufacturer, setManufacturer] = useState(model?.manufacturer ?? "");
  const [name, setName] = useState(model?.name ?? "");
  const [suggestedName, setSuggestedName] = useState(
    model?.suggested_name ?? "",
  );
  const [notes, setNotes] = useState(model?.notes ?? "");
  const [specs, setSpecs] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      Object.entries(model?.default_attributes ?? {}).map(([k, v]) => [
        k,
        String(v),
      ]),
    ),
  );
  const [dynamic, setDynamic] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      (categories.find((c) => c.id === model?.category_id)?.fields ?? [])
        .filter((f) => model?.default_field_values?.[f.key] !== undefined)
        .map((f) => [f.id, String(model?.default_field_values[f.key])]),
    ),
  );
  const category = categories.find((item) => item.id === categoryId);
  const profile = category?.attribute_profile ?? "general";
  const dynamicFields =
    category?.fields.filter((field) => !field.retired_at) ?? [];

  function submitModel() {
    if (!categoryId || !name.trim()) return;
    const attributes = Object.fromEntries(
      Object.entries(specs)
        .filter(([, item]) => item.trim())
        .map(([key, item]) => [
          key,
          key in profileNumeric ? Number(item) : item.trim(),
        ]),
    );
    const fieldValues = Object.fromEntries(
      dynamicFields.flatMap((field) => {
        const entered = dynamic[field.id]?.trim();
        if (!entered) return [];
        return [
          [
            field.key,
            field.kind === "integer"
              ? Number(entered)
              : field.kind === "boolean"
                ? entered === "true"
                : entered,
          ],
        ];
      }),
    );
    void save.submit(
      {
        path: model ? `/asset-models/${model.id}` : "/asset-models",
        method: model ? "PATCH" : "POST",
        body: {
          category_id: categoryId,
          manufacturer: manufacturer.trim() || null,
          name: name.trim(),
          suggested_name: suggestedName.trim() || null,
          default_attributes: attributes,
          default_field_values: fieldValues,
          notes: notes.trim() || null,
          ...(model ? { version: model.version } : {}),
        },
      },
      onDone,
    );
  }

  const content = (
    <>
      <h3>{model ? "Edit model" : "New catalog model"}</h3>
      <div className="field-grid">
        <label>
          Category
          <select
            required
            value={categoryId}
            onChange={(event) => {
              const nextId = event.target.value;
              const nextProfile =
                categories.find((c) => c.id === nextId)?.attribute_profile ??
                "general";
              setSpecs((prev) =>
                Object.fromEntries(
                  Object.entries(prev).filter(([k]) =>
                    profileFields[nextProfile].includes(k),
                  ),
                ),
              );
              setCategoryId(nextId);
            }}
          >
            <option value="">Choose a category</option>
            {categories.map((item) => (
              <option key={item.id} value={item.id}>
                {item.path || item.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Manufacturer
          <input
            maxLength={100}
            value={manufacturer}
            onChange={(event) => setManufacturer(event.target.value)}
          />
        </label>
        <label>
          Model name
          <input
            required
            maxLength={100}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <label>
          Suggested asset name
          <input
            maxLength={120}
            value={suggestedName}
            onChange={(event) => setSuggestedName(event.target.value)}
          />
        </label>
      </div>
      {profileFields[profile].length > 0 && (
        <fieldset>
          <legend>Default specifications</legend>
          <div className="field-grid">
            {profileFields[profile].map((key) => (
              <label key={key}>
                {specificationNames[key]}
                {key === "storage_type" ? (
                  <select
                    value={specs[key] ?? ""}
                    onChange={(event) =>
                      setSpecs({ ...specs, [key]: event.target.value })
                    }
                  >
                    <option value="">Unspecified</option>
                    {["ssd", "hdd", "hybrid", "emmc", "other"].map((item) => (
                      <option key={item} value={item}>
                        {item.toUpperCase()}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    value={specs[key] ?? ""}
                    onChange={(event) =>
                      setSpecs({ ...specs, [key]: event.target.value })
                    }
                    type={key in profileNumeric ? "number" : "text"}
                    min={key === "screen_size_inches" ? "0.01" : 1}
                    max={profileNumeric[key]}
                    step={key === "screen_size_inches" ? "any" : 1}
                    maxLength={key === "color" ? 40 : 100}
                    placeholder={key === "resolution" ? "1920x1080" : undefined}
                  />
                )}
              </label>
            ))}
          </div>
        </fieldset>
      )}
      {dynamicFields.length > 0 && (
        <fieldset>
          <legend>Default category fields</legend>
          <div className="field-grid">
            {dynamicFields.map((field) => (
              <FieldInput
                key={field.id}
                field={{ ...field, required: false }}
                value={dynamic[field.id] ?? ""}
                change={(value) =>
                  setDynamic((draft) => ({ ...draft, [field.id]: value }))
                }
              />
            ))}
          </div>
        </fieldset>
      )}
      <label className="wide-field">
        Notes
        <textarea
          rows={2}
          maxLength={2000}
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
        />
      </label>
      {save.error && <p role="alert">{save.error.message}</p>}
      <div className="form-actions">
        <button
          type={inline ? "button" : "submit"}
          disabled={save.pending || !categoryId || !name.trim()}
          onClick={inline ? submitModel : undefined}
        >
          {save.pending ? "Saving…" : "Save model"}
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

  if (inline) {
    return <div className="inline-subform">{content}</div>;
  }

  return (
    <form
      className="inventory-form"
      onSubmit={(event) => {
        event.preventDefault();
        submitModel();
      }}
    >
      {content}
    </form>
  );
}
