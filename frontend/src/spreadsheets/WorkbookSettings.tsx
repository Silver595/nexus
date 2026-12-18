import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { fieldKinds, useInventory } from "../assets/api";
import type { Category, FieldKind } from "../assets/api";
import { Selector } from "../people/Selector";
import { useTask } from "./api";
import type { Definition, Preset, Sheet } from "./api";

export function WorkbookSettings({
  jobId,
  sheet,
  definition,
  change,
  categories,
}: {
  jobId: string;
  sheet: Sheet;
  definition: Definition;
  change: (patch: Partial<Definition>) => void;
  categories: Category[];
}) {
  const request = useInventory();
  const queries = useQueryClient();
  const task = useTask();
  const [presetName, setPresetName] = useState("");
  const [editing, setEditing] = useState<Preset | null>(null);
  const [saved, setSaved] = useState<Preset[]>([]);
  const [status, setStatus] = useState("");
  const [categoryName, setCategoryName] = useState("");
  const [parentCategory, setParentCategory] = useState("");
  const [mode, setMode] = useState("individual");
  const [fieldCategory, setFieldCategory] = useState("");
  const [fieldLabel, setFieldLabel] = useState("");
  const [fieldKey, setFieldKey] = useState("");
  const [kind, setKind] = useState<FieldKind>("text");
  const [choices, setChoices] = useState("");
  const presets = [
    ...saved,
    ...sheet.presets.filter(
      (item) => !saved.some((value) => value.id === item.id),
    ),
  ];

  return (
    <>
      {task.pending && <p role="status">{task.pending}</p>}
      {task.error && <p role="alert">{task.error}</p>}
      {status && <p role="status">{status}</p>}
      <details>
        <summary>Mapping presets</summary>
        <label>
          Load mapping preset
          <select
            value={editing?.id ?? ""}
            onChange={(event) => {
              const preset = presets.find(
                (item) => item.id === event.target.value,
              );
              setEditing(preset ?? null);
              setPresetName(preset?.name ?? "");
              if (preset?.matches)
                change({
                  ...preset.definition,
                  worksheet: definition.worksheet,
                  header_row: definition.header_row,
                  skip_rows: definition.skip_rows,
                  match_codes: definition.match_codes,
                  preset_id: preset.id,
                  preset_revision: preset.revision,
                });
            }}
          >
            <option value="">Choose a preset</option>
            {presets.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
                {item.matches ? "" : " (structure differs)"}
              </option>
            ))}
          </select>
        </label>
        {editing && !editing.matches && (
          <p>Review the current columns before saving a revised preset.</p>
        )}
        <label>
          Preset name
          <input
            value={presetName}
            maxLength={80}
            onChange={(event) => setPresetName(event.target.value)}
          />
        </label>
        <button
          type="button"
          disabled={!presetName.trim() || !!task.pending}
          onClick={() =>
            void task.run("Saving mapping preset…", async () => {
              const result = await request<Preset>(
                `/imports/${jobId}/presets${editing ? `/${editing.id}` : ""}`,
                {
                  method: editing ? "PATCH" : "POST",
                  body: {
                    name: presetName,
                    revision: editing?.revision,
                    definition,
                  },
                },
              );
              setSaved((items) => [
                result,
                ...items.filter((item) => item.id !== result.id),
              ]);
              setEditing(result);
              change({
                preset_id: result.id,
                preset_revision: result.revision,
              });
              setStatus("Mapping preset saved.");
            })
          }
        >
          {editing ? "Update preset" : "Save preset"}
        </button>
      </details>
      <details>
        <summary>Stock and employee mapping</summary>
        <label>
          Stock quantity operation
          <select
            value={definition.stock_mode ?? ""}
            onChange={(event) =>
              change({
                stock_mode: (event.target.value ||
                  null) as Definition["stock_mode"],
              })
            }
          >
            <option value="">No stock movement</option>
            <option value="initialize">Initial balance for new stock</option>
            <option value="balance">Set absolute balance</option>
            <option value="addition">
              Add quantity with movement reference
            </option>
          </select>
        </label>
        <label className="check-control">
          <input
            type="checkbox"
            checked={definition.apply_assignments ?? false}
            onChange={(event) =>
              change({ apply_assignments: event.target.checked })
            }
          />{" "}
          Allow assignment changes with an explicit source date
        </label>
        <AliasEditor
          label="Stock location"
          path="/people/references/locations"
          values={definition.location_aliases ?? {}}
          changed={(location_aliases) => change({ location_aliases })}
        />
        <AliasEditor
          label="Employee"
          path="/people?status=active"
          values={definition.employee_aliases ?? {}}
          changed={(employee_aliases) => change({ employee_aliases })}
        />
      </details>
      <details>
        <summary>Model, vendor and procurement mapping</summary>
        <label className="check-control">
          <input
            type="checkbox"
            checked={definition.approve_new_procurements ?? false}
            onChange={(event) =>
              change({ approve_new_procurements: event.target.checked })
            }
          />
          Approve creating missing vendor and procurement records during import
        </label>
        <AliasEditor
          label="Catalog model"
          path="/asset-models"
          values={definition.model_aliases ?? {}}
          changed={(model_aliases) => change({ model_aliases })}
        />
        <AliasEditor
          label="Vendor"
          path="/vendors"
          values={definition.vendor_aliases ?? {}}
          changed={(vendor_aliases) => change({ vendor_aliases })}
        />
      </details>
      <details>
        <summary>Propose a category or field</summary>
        <label>
          New category name
          <input
            value={categoryName}
            maxLength={80}
            onChange={(event) => setCategoryName(event.target.value)}
          />
        </label>
        <label>
          Parent category
          <select
            value={parentCategory}
            onChange={(event) => setParentCategory(event.target.value)}
          >
            <option value="">None (top-level category)</option>
            {categories.map((item) => (
              <option key={item.id} value={item.id}>
                {item.path || item.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Tracking mode
          <select
            value={mode}
            onChange={(event) => setMode(event.target.value)}
          >
            <option value="individual">Individual</option>
            <option value="quantity">Quantity</option>
          </select>
        </label>
        <button
          type="button"
          disabled={!categoryName.trim() || !!task.pending}
          onClick={() => {
            if (
              !window.confirm(
                `Create category ${categoryName.trim()} with ${mode} tracking?`,
              )
            )
              return;
            void task.run("Creating approved category…", async () => {
              const created = await request<Category>("/categories", {
                method: "POST",
                body: {
                  name: categoryName,
                  parent_id: parentCategory || null,
                  tracking_mode: mode,
                  attribute_profile: "general",
                },
              });
              await queries.invalidateQueries({
                queryKey: ["inventory", "categories"],
              });
              setFieldCategory(created.id);
              setCategoryName("");
              setParentCategory("");
              setStatus(
                `Category ${created.name} created. Map the source category to it.`,
              );
            });
          }}
        >
          Review and create category
        </button>
        <label>
          Category for new field
          <select
            value={fieldCategory}
            onChange={(event) => setFieldCategory(event.target.value)}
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
          New field label
          <input
            value={fieldLabel}
            maxLength={80}
            onChange={(event) => setFieldLabel(event.target.value)}
          />
        </label>
        <label>
          New field key
          <input
            value={fieldKey}
            maxLength={40}
            onChange={(event) => setFieldKey(event.target.value)}
          />
        </label>
        <label>
          New field type
          <select
            value={kind}
            onChange={(event) => setKind(event.target.value as FieldKind)}
          >
            {Object.entries(fieldKinds).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </label>
        {kind === "enum" && (
          <label>
            Choices, one per line
            <textarea
              value={choices}
              onChange={(event) => setChoices(event.target.value)}
            />
          </label>
        )}
        <button
          type="button"
          disabled={
            !fieldCategory ||
            !fieldLabel.trim() ||
            !/^[a-z][a-z0-9_]{0,39}$/.test(fieldKey) ||
            !!task.pending
          }
          onClick={() => {
            const category = categories.find(
              (item) => item.id === fieldCategory,
            );
            if (
              !category ||
              !window.confirm(
                `Create optional ${fieldKinds[kind]} field ${fieldLabel.trim()} in ${category.name}?`,
              )
            )
              return;
            void task.run("Creating approved field…", async () => {
              await request(`/categories/${category.id}/fields`, {
                method: "POST",
                body: {
                  revision: category.definition_revision,
                  label: fieldLabel,
                  key: fieldKey,
                  kind,
                  rules: {
                    options:
                      kind === "enum"
                        ? choices
                            .split(/\r?\n/)
                            .map((value) => value.trim())
                            .filter(Boolean)
                        : [],
                  },
                },
              });
              await queries.invalidateQueries({
                queryKey: ["inventory", "categories"],
              });
              setFieldKey("");
              setFieldLabel("");
              setStatus("Field created. Select it in the column mapping.");
            });
          }}
        >
          Review and create field
        </button>
      </details>
    </>
  );
}

function AliasEditor({
  label,
  path,
  values,
  changed,
}: {
  label: string;
  path: string;
  values: Record<string, string>;
  changed: (values: Record<string, string>) => void;
}) {
  const [source, setSource] = useState("");
  const [target, setTarget] = useState("");
  return (
    <div>
      <label>
        Source {label.toLowerCase()}
        <input
          value={source}
          maxLength={80}
          onChange={(event) => setSource(event.target.value)}
        />
      </label>
      <Selector label={label} path={path} value={target} choose={setTarget} />
      <button
        type="button"
        className="secondary"
        disabled={!source.trim() || !target}
        onClick={() => {
          changed({ ...values, [source.trim()]: target });
          setSource("");
        }}
      >
        Add {label.toLowerCase()} mapping
      </button>
      {Object.entries(values).map(([name]) => (
        <p key={name}>
          {name}{" "}
          <button
            type="button"
            className="secondary"
            onClick={() => {
              const next = { ...values };
              delete next[name];
              changed(next);
            }}
          >
            Remove mapping
          </button>
        </p>
      ))}
    </div>
  );
}
