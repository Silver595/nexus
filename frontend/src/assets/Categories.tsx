import { useMemo, useState } from "react";
import { Link } from "react-router";
import { label, profiles, useCategories, useInventorySave } from "./api";
import type { Category } from "./api";
import { CategoryFields } from "./CategoryFields";

type TreeRow = { category: Category; depth: number; hasChildren: boolean };

function buildTreeRows(
  items: Category[],
  search: string,
  collapsed: Set<string>,
): TreeRow[] {
  const byParent = new Map<string | null, Category[]>();
  const byId = new Map(items.map((item) => [item.id, item]));
  for (const item of items) {
    const parent =
      item.parent_id && byId.has(item.parent_id) ? item.parent_id : null;
    const list = byParent.get(parent) ?? [];
    list.push(item);
    byParent.set(parent, list);
  }
  const needle = search.trim().toLowerCase();
  const visible = new Set<string>();
  if (needle) {
    for (const item of items) {
      if (
        item.name.toLowerCase().includes(needle) ||
        item.path.toLowerCase().includes(needle)
      ) {
        let current: Category | undefined = item;
        while (current) {
          visible.add(current.id);
          current = current.parent_id ? byId.get(current.parent_id) : undefined;
        }
      }
    }
  }
  const rows: TreeRow[] = [];
  function visit(parentId: string | null, depth: number) {
    for (const item of byParent.get(parentId) ?? []) {
      if (needle && !visible.has(item.id)) continue;
      const children = byParent.get(item.id) ?? [];
      rows.push({
        category: item,
        depth,
        hasChildren: children.length > 0,
      });
      if (needle || !collapsed.has(item.id)) visit(item.id, depth + 1);
    }
  }
  visit(null, 0);
  return rows;
}

function descendantsOf(items: Category[], rootId: string): Set<string> {
  const excluded = new Set<string>([rootId]);
  let added = true;
  while (added) {
    added = false;
    for (const item of items) {
      if (
        item.parent_id &&
        excluded.has(item.parent_id) &&
        !excluded.has(item.id)
      ) {
        excluded.add(item.id);
        added = true;
      }
    }
  }
  return excluded;
}

export function Categories() {
  const categories = useCategories();
  const [editing, setEditing] = useState<
    Category | { parentId: string } | "new" | null
  >(null);
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [collapsed, setCollapsed] = useState<Set<string>>(() => new Set());
  const selectedCategory =
    editing && editing !== "new" && !("parentId" in editing)
      ? (categories.data?.find((category) => category.id === editing.id) ??
        editing)
      : undefined;
  const rows = useMemo(
    () => buildTreeRows(categories.data ?? [], search, collapsed),
    [categories.data, search, collapsed],
  );
  return (
    <>
      <div className="page-heading">
        <h1>Categories</h1>
        <div className="form-actions">
          <Link className="action secondary" to="/categories/models">
            Model catalog
          </Link>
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
      </div>
      {notice && <p role="status">{notice}</p>}
      {editing && (
        <CategoryForm
          key={
            editing === "new"
              ? "form-new"
              : "parentId" in editing
                ? `form-child-${editing.parentId}`
                : `form-${editing.id}`
          }
          categories={categories.data ?? []}
          category={selectedCategory}
          initialParentId={
            editing !== "new" && "parentId" in editing
              ? editing.parentId
              : undefined
          }
          onDone={(category) => {
            setNotice(`${category.name} saved.`);
            setEditing(null);
          }}
          onCancel={() => setEditing(null)}
        />
      )}
      {selectedCategory && (
        <CategoryFields
          key={`fields-${selectedCategory.id}`}
          category={selectedCategory}
        />
      )}
      <div className="inventory-toolbar">
        <label>
          Search categories
          <input
            type="search"
            maxLength={80}
            placeholder="Filter by category or path"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
      </div>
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
                <th scope="col">Tracking</th>
                <th scope="col">Description</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ category, depth, hasChildren }) => {
                const isCollapsed = collapsed.has(category.id);
                return (
                  <tr key={category.id}>
                    <td>
                      <div
                        className="category-tree-cell"
                        style={{ paddingInlineStart: `${depth * 20}px` }}
                      >
                        {hasChildren && !search.trim() && (
                          <button
                            type="button"
                            className="secondary tree-toggle"
                            aria-expanded={!isCollapsed}
                            aria-label={`${isCollapsed ? "Expand" : "Collapse"} ${category.name}`}
                            onClick={() =>
                              setCollapsed((prev) => {
                                const next = new Set(prev);
                                if (next.has(category.id))
                                  next.delete(category.id);
                                else next.add(category.id);
                                return next;
                              })
                            }
                          >
                            {isCollapsed ? "+" : "−"}
                          </button>
                        )}
                        <span>{category.name}</span>
                      </div>
                    </td>
                    <td>{label(category.attribute_profile)}</td>
                    <td>{label(category.tracking_mode)}</td>
                    <td>{category.description ?? "—"}</td>
                    <td>
                      <div className="form-actions">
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
                        <button
                          type="button"
                          className="secondary"
                          aria-label={`Add child under ${category.name}`}
                          onClick={() => {
                            setNotice("");
                            setEditing({ parentId: category.id });
                          }}
                        >
                          Add child
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={5}>No categories match this filter.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function CategoryForm({
  categories,
  category,
  initialParentId,
  onDone,
  onCancel,
}: {
  categories: Category[];
  category?: Category;
  initialParentId?: string;
  onDone: (category: Category) => void;
  onCancel: () => void;
}) {
  const save = useInventorySave<Category>("categories");
  const [parentId, setParentId] = useState(
    category?.parent_id ?? initialParentId ?? "",
  );
  const [parentSearch, setParentSearch] = useState("");
  const excluded = useMemo(
    () =>
      category ? descendantsOf(categories, category.id) : new Set<string>(),
    [categories, category],
  );
  const needle = parentSearch.trim().toLowerCase();
  const parentOptions = categories.filter(
    (item) =>
      !excluded.has(item.id) &&
      (!needle ||
        item.path.toLowerCase().includes(needle) ||
        item.id === parentId),
  );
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
              ? {
                  name,
                  description,
                  parent_id: parentId || null,
                  revision: category.definition_revision,
                }
              : {
                  name,
                  description,
                  parent_id: parentId || null,
                  attribute_profile: fields.get("profile"),
                  tracking_mode: fields.get("tracking_mode"),
                },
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
      <div className="selector">
        <label>
          Search parent category
          <input
            type="search"
            maxLength={80}
            value={parentSearch}
            onChange={(event) => setParentSearch(event.target.value)}
          />
        </label>
        <label>
          Parent category
          <select
            value={parentId}
            onChange={(event) => setParentId(event.target.value)}
          >
            <option value="">None (top-level category)</option>
            {parentOptions.map((item) => (
              <option key={item.id} value={item.id}>
                {item.path || item.name}
              </option>
            ))}
          </select>
        </label>
      </div>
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
      {!category && (
        <label>
          Tracking mode
          <select name="tracking_mode" defaultValue="individual">
            <option value="individual">Individual</option>
            <option value="quantity">Quantity</option>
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
