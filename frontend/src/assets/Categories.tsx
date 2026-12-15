import { useState } from "react";
import { label, profiles, useCategories, useInventorySave } from "./api";
import type { Category } from "./api";

export function Categories() {
  const categories = useCategories();
  const [editing, setEditing] = useState<Category | "new" | null>(null);
  const [notice, setNotice] = useState("");
  return (
    <>
      <div className="page-heading">
        <h1>Categories</h1>
        {editing !== "new" && (
          <button
            type="button"
            onClick={() => {
              setNotice("");
              setEditing("new");
            }}
          >
            Add category
          </button>
        )}
      </div>
      {notice && <p role="status">{notice}</p>}
      {editing && (
        <CategoryForm
          key={editing === "new" ? "new" : editing.id}
          category={editing === "new" ? undefined : editing}
          onDone={(category) => {
            setNotice(`${category.name} saved.`);
            setEditing(null);
          }}
          onCancel={() => setEditing(null)}
        />
      )}
      {categories.isPending && <p role="status">Loading categories…</p>}
      {categories.isError && (
        <p role="alert">
          {categories.error.message}{" "}
          <button onClick={() => void categories.refetch()}>Retry</button>
        </p>
      )}
      {categories.data?.length === 0 && (
        <p>No categories yet. Add a category to register your first asset.</p>
      )}
      {!!categories.data?.length && (
        <div
          className="table-scroll"
          role="region"
          aria-label="Categories"
          tabIndex={0}
        >
          <table>
            <caption className="visually-hidden">Asset categories</caption>
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Specification profile</th>
                <th scope="col">Description</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {categories.data.map((category) => (
                <tr key={category.id}>
                  <td>{category.name}</td>
                  <td>{label(category.attribute_profile)}</td>
                  <td>{category.description ?? "—"}</td>
                  <td>
                    <button
                      type="button"
                      className="secondary"
                      aria-label={`Edit ${category.name}`}
                      onClick={() => {
                        setNotice("");
                        setEditing(category);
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
    </>
  );
}

function CategoryForm({
  category,
  onDone,
  onCancel,
}: {
  category?: Category;
  onDone: (category: Category) => void;
  onCancel: () => void;
}) {
  const save = useInventorySave<Category>("categories");
  return (
    <form
      className="inventory-form category-form"
      onSubmit={(event) => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        const name = String(fields.get("name")).trim();
        const description = String(fields.get("description")).trim() || null;
        void save.submit(
          {
            path: category ? `/categories/${category.id}` : "/categories",
            method: category ? "PATCH" : "POST",
            body: category
              ? { name, description }
              : { name, description, attribute_profile: fields.get("profile") },
          },
          onDone,
        );
      }}
    >
      <h2>{category ? "Edit category" : "New category"}</h2>
      <label>
        Category name
        <input
          name="name"
          required
          maxLength={80}
          defaultValue={category?.name}
        />
      </label>
      {!category && (
        <label>
          Specification profile
          <select name="profile" defaultValue="general">
            {profiles.map((profile) => (
              <option key={profile} value={profile}>
                {label(profile)}
              </option>
            ))}
          </select>
        </label>
      )}
      <label>
        Description
        <textarea
          name="description"
          maxLength={1000}
          rows={2}
          defaultValue={category?.description ?? ""}
        />
      </label>
      {save.error && <p role="alert">{save.error.message}</p>}
      <div className="form-actions">
        <button disabled={save.pending}>
          {save.pending ? "Saving…" : "Save category"}
        </button>
        <button
          type="button"
          className="secondary"
          onClick={onCancel}
          disabled={save.pending}
        >
          Cancel
        </button>
      </div>
    </form>
  );
}
