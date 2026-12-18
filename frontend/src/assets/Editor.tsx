import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import {
  conditions,
  InventoryError,
  kinds,
  label,
  limits,
  profileFields,
  profileNumeric,
  statuses,
  taxBases,
  taxBasisLabels,
  useCategories,
  useInventorySave,
} from "./api";
import type { Asset, AssetModel, Category, Identifier, TaxBasis } from "./api";
import { specificationNames, useAsset } from "./Detail";
import { FieldInput } from "./FieldInput";
import { ModelForm } from "./Models";
import { ProcurementForm } from "./Procurement";
import { itemLabel, params } from "../people/api";
import { Selector } from "../people/Selector";

function localDate() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000)
    .toISOString()
    .slice(0, 10);
}

type DraftIdentifier = Identifier & { key: number };
type Kind = Identifier["identifier_type"];
const identifierTypes = Object.keys(kinds) as Kind[];

export function AssetEditor() {
  const { id } = useParams();
  const { state } = useLocation();
  const categories = useCategories();
  const asset = useAsset(id);
  const backTo = state?.backTo ?? "/assets";
  const cancelTo = id ? `/assets/${id}` : backTo;
  return (
    <>
      <Link className="back-link" to={cancelTo} state={{ backTo }}>
        {id ? "Back to asset" : "Back to assets"}
      </Link>
      <h1>{id ? "Edit asset" : "Add asset"}</h1>
      {(categories.isPending || (id && asset.isPending)) && (
        <p role="status">Loading form…</p>
      )}
      {categories.isError && (
        <p role="alert">
          {categories.error.message}{" "}
          <button onClick={() => void categories.refetch()}>
            Retry categories
          </button>
        </p>
      )}
      {id && asset.isError && (
        <p role="alert">
          {asset.error.message}{" "}
          <button onClick={() => void asset.refetch()}>Retry asset</button>
        </p>
      )}
      {categories.data?.length === 0 && (
        <p>
          <Link to="/categories">Create a category</Link> before adding an
          asset.
        </p>
      )}
      {asset.data?.archived_at && <p>Restore this asset before editing it.</p>}
      {!!categories.data?.length &&
        (!id || (asset.data && !asset.data.archived_at)) && (
          <AssetForm
            key={id ?? "new"}
            categories={categories.data}
            asset={asset.data}
            backTo={backTo}
            cancelTo={cancelTo}
          />
        )}
    </>
  );
}

function AssetForm({
  categories,
  asset,
  backTo,
  cancelTo,
}: {
  categories: Category[];
  asset?: Asset;
  backTo: string;
  cancelTo: string;
}) {
  const navigate = useNavigate();
  const queries = useQueryClient();
  const save = useInventorySave<Asset>("assets");
  const version = useRef(asset?.version);
  const [categoryId, setCategoryId] = useState(asset?.category_id ?? "");
  const [assetName, setAssetName] = useState(asset?.name ?? "");
  const [manufacturer, setManufacturer] = useState(asset?.manufacturer ?? "");
  const [modelName, setModelName] = useState(asset?.model ?? "");
  const [ownership, setOwnership] = useState(asset?.ownership ?? "");
  const [purchaseDate, setPurchaseDate] = useState(asset?.purchase_date ?? "");
  const [currency, setCurrency] = useState(asset?.currency ?? "");
  const [taxBasis, setTaxBasis] = useState<TaxBasis | "">(
    asset?.tax_basis ?? "",
  );
  const [modelSelection, setModelSelection] = useState<{
    id: string;
    name: string;
    record?: AssetModel;
  }>({
    id: asset?.model_id ?? "",
    name: asset?.model_catalog_name ?? asset?.model ?? "",
  });
  const [creatingModel, setCreatingModel] = useState(false);
  const [procurementSelection, setProcurementSelection] = useState<{
    id: string;
    name: string;
  }>({
    id: asset?.procurement_id ?? "",
    name:
      asset?.vendor_name && asset?.invoice_reference
        ? `${asset.vendor_name} · ${asset.invoice_reference}`
        : (asset?.invoice_reference ?? ""),
  });
  const [creatingProcurement, setCreatingProcurement] = useState(false);
  const autoNameRef = useRef("");
  const [locationId, setLocationId] = useState("");
  const [inventoryLocation, setInventoryLocation] = useState({
    id: asset?.inventory_location_id ?? "",
    name: asset?.inventory_location_name ?? "",
  });
  const [assignee, setAssignee] = useState({ id: "", name: "" });
  const [assignedAt, setAssignedAt] = useState(localDate);
  const [expectedReturnAt, setExpectedReturnAt] = useState("");
  const [assignmentNotes, setAssignmentNotes] = useState("");
  const [dynamic, setDynamic] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      (categories.find((item) => item.id === asset?.category_id)?.fields ?? [])
        .filter((field) => asset?.field_values?.[field.key] !== undefined)
        .map((field) => [field.id, String(asset?.field_values[field.key])]),
    ),
  );
  const [specs, setSpecs] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      Object.entries(asset?.custom_attributes ?? {}).map(([key, value]) => [
        key,
        String(value),
      ]),
    ),
  );
  const [identifiers, setIdentifiers] = useState<DraftIdentifier[]>(() =>
    (asset?.identifiers ?? []).map((value, key) => ({ ...value, key })),
  );
  const nextKey = useRef(identifiers.length);
  const [error, setError] = useState("");
  const category = categories.find((item) => item.id === categoryId);
  const profile = category?.attribute_profile ?? "general";
  const quantity = category?.tracking_mode === "quantity";
  const dynamicFields =
    category?.fields.filter((field) => !field.retired_at) ?? [];
  const lockCategory =
    !!asset &&
    (asset.tracking_mode === "quantity" ||
      Object.keys(asset.field_values).length > 0);
  const modelSearchPath = `/asset-models?${params({
    tracking_mode: asset?.tracking_mode ?? "",
    category_id: lockCategory ? (asset?.category_id ?? "") : "",
  })}`;

  function availableSlot(kind: Kind, except?: number) {
    for (let slot = 1; slot <= limits[kind]; slot++) {
      if (
        !identifiers.some(
          (value) =>
            value.key !== except &&
            value.identifier_type === kind &&
            value.slot === slot,
        )
      )
        return slot;
    }
    return 0;
  }

  function applyCatalogModel(chosen: AssetModel, overwriteExisting = false) {
    const targetCategory = categories.find(
      (item) => item.id === chosen.category_id,
    );
    const targetProfile =
      targetCategory?.attribute_profile ?? chosen.attribute_profile;
    const allowedKeys = profileFields[targetProfile];
    const nextSpecs: Record<string, string> = {};
    for (const [key, val] of Object.entries(specs)) {
      if (allowedKeys.includes(key) && val.trim()) nextSpecs[key] = val;
    }
    for (const [key, val] of Object.entries(chosen.default_attributes)) {
      if (allowedKeys.includes(key) && (overwriteExisting || !nextSpecs[key])) {
        nextSpecs[key] = String(val);
      }
    }
    const nextDynamic: Record<string, string> =
      chosen.category_id === categoryId ? { ...dynamic } : {};
    for (const field of targetCategory?.fields ?? []) {
      const def = chosen.default_field_values[field.key];
      if (
        def !== undefined &&
        (overwriteExisting || !nextDynamic[field.id]?.trim())
      ) {
        nextDynamic[field.id] = String(def);
      }
    }
    setCategoryId(chosen.category_id);
    setSpecs(nextSpecs);
    setDynamic(nextDynamic);
    if (chosen.manufacturer && (overwriteExisting || !manufacturer.trim())) {
      setManufacturer(chosen.manufacturer);
    }
    if (overwriteExisting || !modelName.trim() || !asset) {
      setModelName(chosen.name);
    }
    const suggested = chosen.suggested_name || chosen.name;
    if (
      overwriteExisting ||
      (!asset && (!assetName.trim() || assetName === autoNameRef.current))
    ) {
      setAssetName(suggested);
      autoNameRef.current = suggested;
    }
  }

  function changeCategory(id: string) {
    const nextProfile =
      categories.find((category) => category.id === id)?.attribute_profile ??
      "general";
    const kept = Object.fromEntries(
      Object.entries(specs).filter(([key]) =>
        profileFields[nextProfile].includes(key),
      ),
    );
    if (
      Object.keys(specs).some((key) => specs[key] && !(key in kept)) &&
      !window.confirm(
        "Changing category clears specifications that the new category does not support. Continue?",
      )
    )
      return;
    setSpecs(kept);
    if (modelSelection.record && modelSelection.record.category_id !== id) {
      setModelSelection({ id: "", name: "" });
    }
    if (id !== categoryId) {
      setDynamic({});
    }
    setCategoryId(id);
  }

  return (
    <form
      className="inventory-form"
      onSubmit={(event) => {
        event.preventDefault();
        setError("");
        const data = new FormData(event.currentTarget);
        const value = (name: string) =>
          String(data.get(name) ?? "").trim() || null;
        if (
          !value("name") ||
          !value("asset_code") ||
          (!quantity &&
            identifiers.some((item) => !item.identifier_value.trim()))
        ) {
          setError(
            "Enter an asset code, asset name and a value for every identifier.",
          );
          return;
        }
        if (Boolean(value("purchase_cost")) !== Boolean(value("currency"))) {
          setError("Enter both the purchase amount and its currency.");
          return;
        }
        if (!asset && !quantity && assignee.id) {
          if (!assignedAt) {
            setError("Enter an assignment date for the initial employee.");
            return;
          }
          if (expectedReturnAt && expectedReturnAt < assignedAt) {
            setError(
              "Expected return date cannot precede the assignment date.",
            );
            return;
          }
          const selectedStatus = String(data.get("status") ?? "available");
          const selectedCondition = String(data.get("condition") ?? "unknown");
          if (selectedStatus !== "available" && selectedStatus !== "in_use") {
            setError(
              "Initial assignment requires an Available or In use status.",
            );
            return;
          }
          if (
            selectedCondition === "damaged" ||
            selectedCondition === "non_functional"
          ) {
            setError(
              "Cannot assign an asset with damaged or non-functional condition.",
            );
            return;
          }
        }
        const attributes = Object.fromEntries(
          Object.entries(specs)
            .filter(([, item]) => item.trim())
            .map(([key, item]) => [
              key,
              key in profileNumeric ? Number(item) : item.trim(),
            ]),
        );
        const body = Object.fromEntries(
          [
            "asset_code",
            "name",
            "category_id",
            "manufacturer",
            "model",
            "ownership",
            "status",
            "condition",
            "purchase_date",
            "purchase_cost",
            "currency",
            "tax_basis",
            "warranty_expiry",
            "description",
          ].map((name) => [name, value(name)]),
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
            path: asset ? `/assets/${asset.id}` : "/assets",
            method: asset ? "PATCH" : "POST",
            body: {
              ...body,
              category_id: categoryId,
              model_id: modelSelection.id || null,
              procurement_id: procurementSelection.id || null,
              identifiers: (quantity ? [] : identifiers).map(
                ({ identifier_type, identifier_value, slot }) => ({
                  identifier_type,
                  identifier_value,
                  slot,
                }),
              ),
              custom_attributes: attributes,
              field_values: fieldValues,
              ...(!quantity
                ? { inventory_location_id: inventoryLocation.id || null }
                : {}),
              ...(!asset && !quantity && assignee.id
                ? {
                    initial_allocation: {
                      person_id: assignee.id,
                      assigned_at: assignedAt,
                      expected_return_at: expectedReturnAt || null,
                      notes: assignmentNotes.trim() || null,
                    },
                  }
                : {}),
              ...(!asset && quantity
                ? {
                    stock_key: value("stock_key"),
                    stock_location_id: locationId,
                  }
                : {}),
              ...(asset ? { version: version.current } : {}),
            },
          },
          (saved) => {
            void Promise.all(
              ["people", "allocations", "activity"].map((key) =>
                queries.invalidateQueries({ queryKey: ["inventory", key] }),
              ),
            );
            void navigate(`/assets/${saved.id}`, {
              replace: true,
              state: { backTo, saved: true },
            });
          },
        );
      }}
    >
      <fieldset>
        <legend>Model and classification</legend>
        <div className="field-grid">
          <div className="wide-field">
            <Selector
              label="Catalog model"
              path={modelSearchPath}
              value={modelSelection.id}
              selected={modelSelection.name}
              choose={(chosenId, item) => {
                if (!chosenId) {
                  setModelSelection({ id: "", name: "" });
                  return;
                }
                if (
                  item &&
                  "attribute_profile" in item &&
                  "suggested_name" in item
                ) {
                  setModelSelection({
                    id: item.id,
                    name: itemLabel(item),
                    record: item,
                  });
                  if (
                    !asset ||
                    !lockCategory ||
                    item.category_id === asset.category_id
                  ) {
                    applyCatalogModel(item, !asset);
                  } else {
                    setError(
                      "Selected model belongs to a different category than this locked asset.",
                    );
                  }
                }
              }}
            />
            <div className="form-actions">
              <button
                type="button"
                className="secondary"
                onClick={() => setCreatingModel((open) => !open)}
              >
                {creatingModel ? "Hide new model" : "New model"}
              </button>
              {asset && modelSelection.record && (
                <button
                  type="button"
                  className="secondary"
                  onClick={() =>
                    modelSelection.record &&
                    applyCatalogModel(modelSelection.record, true)
                  }
                >
                  Apply model defaults
                </button>
              )}
            </div>
            {creatingModel && (
              <ModelForm
                categories={categories}
                initialCategoryId={categoryId}
                inline
                onDone={(created) => {
                  setCreatingModel(false);
                  setModelSelection({
                    id: created.id,
                    name: itemLabel(created),
                    record: created,
                  });
                  applyCatalogModel(created, !asset);
                  void queries.invalidateQueries({
                    queryKey: ["inventory", "asset-models"],
                  });
                }}
                onCancel={() => setCreatingModel(false)}
              />
            )}
          </div>
          <label>
            Category
            <select
              name="category_id"
              required
              disabled={lockCategory}
              value={categoryId}
              onChange={(event) => changeCategory(event.target.value)}
            >
              <option value="">Choose a category</option>
              {categories
                .filter(
                  (item) =>
                    !asset || asset.tracking_mode === item.tracking_mode,
                )
                .map((category) => (
                  <option key={category.id} value={category.id}>
                    {category.path || category.name}
                  </option>
                ))}
            </select>
          </label>
        </div>
      </fieldset>
      <fieldset>
        <legend>Asset information</legend>
        <div className="field-grid">
          <label>
            Asset code
            <input
              name="asset_code"
              required
              maxLength={64}
              pattern={String.raw`[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}`}
              defaultValue={asset?.asset_code}
            />
          </label>
          <label>
            Asset name
            <input
              name="name"
              required
              maxLength={120}
              value={assetName}
              onChange={(event) => setAssetName(event.target.value)}
            />
          </label>
          <label>
            Manufacturer
            <input
              name="manufacturer"
              maxLength={100}
              value={manufacturer}
              onChange={(event) => setManufacturer(event.target.value)}
            />
          </label>
          <label>
            Model
            <input
              name="model"
              maxLength={100}
              value={modelName}
              onChange={(event) => setModelName(event.target.value)}
            />
          </label>
          <label>
            Status
            <select name="status" defaultValue={asset?.status ?? "available"}>
              {statuses.map((item) => (
                <option key={item} value={item}>
                  {label(item)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Condition
            <select
              name="condition"
              defaultValue={asset?.condition ?? "unknown"}
            >
              {conditions.map((item) => (
                <option key={item} value={item}>
                  {label(item)}
                </option>
              ))}
            </select>
          </label>
          <label className="wide-field">
            Description
            <textarea
              name="description"
              rows={3}
              maxLength={2000}
              defaultValue={asset?.description ?? ""}
            />
          </label>
        </div>
      </fieldset>
      <fieldset>
        <legend>Ownership and procurement</legend>
        <div className="field-grid">
          <div className="wide-field">
            <Selector
              label="Procurement record"
              path="/procurements"
              value={procurementSelection.id}
              selected={procurementSelection.name}
              choose={(chosenId, item) => {
                if (!chosenId) {
                  setProcurementSelection({ id: "", name: "" });
                  return;
                }
                if (
                  item &&
                  "invoice_reference" in item &&
                  "purchase_date" in item
                ) {
                  setProcurementSelection({
                    id: item.id,
                    name: itemLabel(item),
                  });
                  if (!purchaseDate && item.purchase_date) {
                    setPurchaseDate(item.purchase_date);
                  }
                  if (!currency && item.currency) {
                    setCurrency(item.currency);
                  }
                  if (!taxBasis && item.tax_basis) {
                    setTaxBasis(item.tax_basis);
                  }
                }
              }}
            />
            <div className="form-actions">
              <button
                type="button"
                className="secondary"
                onClick={() => setCreatingProcurement((open) => !open)}
              >
                {creatingProcurement
                  ? "Hide new procurement"
                  : "New procurement"}
              </button>
            </div>
            {creatingProcurement && (
              <ProcurementForm
                inline
                onDone={(created) => {
                  setCreatingProcurement(false);
                  setProcurementSelection({
                    id: created.id,
                    name: itemLabel(created),
                  });
                  if (!purchaseDate && created.purchase_date) {
                    setPurchaseDate(created.purchase_date);
                  }
                  if (!currency && created.currency) {
                    setCurrency(created.currency);
                  }
                  if (!taxBasis && created.tax_basis) {
                    setTaxBasis(created.tax_basis);
                  }
                  void queries.invalidateQueries({
                    queryKey: ["inventory", "procurements"],
                  });
                }}
                onCancel={() => setCreatingProcurement(false)}
              />
            )}
          </div>
          <label>
            Ownership
            <input
              name="ownership"
              maxLength={120}
              placeholder="e.g. UpThink"
              value={ownership}
              onChange={(event) => setOwnership(event.target.value)}
            />
          </label>
          <label>
            Purchase date
            <input
              name="purchase_date"
              type="date"
              value={purchaseDate}
              onChange={(event) => setPurchaseDate(event.target.value)}
            />
          </label>
          <label>
            Purchase amount
            <input
              name="purchase_cost"
              type="number"
              min="0"
              max="999999999999.99"
              step="0.01"
              defaultValue={asset?.purchase_cost ?? ""}
            />
          </label>
          <label>
            Currency code
            <input
              name="currency"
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
              name="tax_basis"
              value={taxBasis}
              onChange={(event) =>
                setTaxBasis(event.target.value as TaxBasis | "")
              }
            >
              <option value="">Unspecified</option>
              {taxBases.map((item) => (
                <option key={item} value={item}>
                  {taxBasisLabels[item]}
                </option>
              ))}
            </select>
          </label>
          <label>
            Warranty expiry
            <input
              name="warranty_expiry"
              type="date"
              defaultValue={asset?.warranty_expiry ?? ""}
            />
          </label>
        </div>
      </fieldset>
      {quantity && (
        <fieldset>
          <legend>Stock record</legend>
          {asset ? (
            <p>
              {asset.stock_key} ·{" "}
              {asset.stock_location_name ?? "Stock location"} ·{" "}
              {asset.stock_quantity} on hand
            </p>
          ) : (
            <>
              <label>
                Stock item key
                <input
                  name="stock_key"
                  required
                  maxLength={64}
                  pattern={String.raw`[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}`}
                />
              </label>
              <Selector
                label="Stock location"
                path="/people/references/locations"
                value={locationId}
                choose={setLocationId}
                required
              />
            </>
          )}
        </fieldset>
      )}
      {!quantity && (
        <fieldset>
          <legend>Location</legend>
          <div className="field-grid">
            <Selector
              label="Physical location"
              path="/people/references/locations"
              value={inventoryLocation.id}
              selected={inventoryLocation.name}
              choose={(id, item) =>
                setInventoryLocation({
                  id,
                  name: item ? itemLabel(item) : "",
                })
              }
            />
          </div>
        </fieldset>
      )}
      {!asset && !quantity && (
        <fieldset>
          <legend>Initial employee assignment (optional)</legend>
          <div className="field-grid">
            <div className="wide-field">
              <Selector
                label="Assign to employee"
                path="/people?status=active"
                value={assignee.id}
                selected={assignee.name}
                choose={(id, item) =>
                  setAssignee({ id, name: item ? itemLabel(item) : "" })
                }
              />
            </div>
            {assignee.id && (
              <>
                <label>
                  Assignment date
                  <input
                    type="date"
                    required
                    value={assignedAt}
                    onChange={(event) => setAssignedAt(event.target.value)}
                  />
                </label>
                <label>
                  Expected return date
                  <input
                    type="date"
                    value={expectedReturnAt}
                    min={assignedAt}
                    onChange={(event) =>
                      setExpectedReturnAt(event.target.value)
                    }
                  />
                </label>
                <label className="wide-field">
                  Assignment notes
                  <textarea
                    rows={2}
                    maxLength={1000}
                    value={assignmentNotes}
                    onChange={(event) => setAssignmentNotes(event.target.value)}
                  />
                </label>
              </>
            )}
          </div>
        </fieldset>
      )}
      {!quantity && (
        <fieldset>
          <legend>Identifiers</legend>
          {identifiers.map((item, index) => (
            <div className="identifier-row" key={item.key}>
              <label>
                Type
                <select
                  aria-label={`Identifier ${index + 1} type`}
                  value={item.identifier_type}
                  onChange={(event) => {
                    const kind = event.target.value as Kind;
                    setIdentifiers(
                      identifiers.map((other) =>
                        other.key === item.key
                          ? {
                              ...other,
                              identifier_type: kind,
                              slot: availableSlot(kind, item.key),
                            }
                          : other,
                      ),
                    );
                  }}
                >
                  {identifierTypes.map((kind) => (
                    <option
                      key={kind}
                      value={kind}
                      disabled={
                        kind !== item.identifier_type &&
                        !availableSlot(kind, item.key)
                      }
                    >
                      {kinds[kind]}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Value
                <input
                  required
                  aria-label={`Identifier ${index + 1} value`}
                  maxLength={item.identifier_type === "imei" ? 15 : 128}
                  pattern={
                    item.identifier_type === "imei" ? "[0-9]{15}" : undefined
                  }
                  inputMode={
                    item.identifier_type === "imei" ? "numeric" : undefined
                  }
                  value={item.identifier_value}
                  onChange={(event) =>
                    setIdentifiers(
                      identifiers.map((other) =>
                        other.key === item.key
                          ? { ...other, identifier_value: event.target.value }
                          : other,
                      ),
                    )
                  }
                />
              </label>
              <button
                className="secondary"
                type="button"
                aria-label={`Remove identifier ${index + 1}`}
                onClick={() =>
                  setIdentifiers(
                    identifiers.filter((other) => other.key !== item.key),
                  )
                }
              >
                Remove
              </button>
            </div>
          ))}
          <button
            type="button"
            className="secondary"
            disabled={identifiers.length >= 12}
            onClick={() => {
              const kind = identifierTypes.find((type) => availableSlot(type));
              if (kind)
                setIdentifiers([
                  ...identifiers,
                  {
                    identifier_type: kind,
                    identifier_value: "",
                    slot: availableSlot(kind),
                    key: nextKey.current++,
                  },
                ]);
            }}
          >
            Add identifier
          </button>
        </fieldset>
      )}
      {dynamicFields.length > 0 && (
        <fieldset>
          <legend>Category specifications</legend>
          <div className="field-grid">
            {dynamicFields.map((field) => (
              <FieldInput
                key={field.id}
                field={field}
                value={dynamic[field.id] ?? ""}
                change={(value) =>
                  setDynamic((draft) => ({ ...draft, [field.id]: value }))
                }
              />
            ))}
          </div>
        </fieldset>
      )}
      {profileFields[profile].length > 0 && (
        <fieldset>
          <legend>Specifications</legend>
          <div className="field-grid">
            {profileFields[profile].map((key) => {
              const change = (value: string) =>
                setSpecs({ ...specs, [key]: value });
              return (
                <label key={key}>
                  {specificationNames[key]}
                  {key === "storage_type" ? (
                    <select
                      value={specs[key] ?? ""}
                      onChange={(event) => change(event.target.value)}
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
                      onChange={(event) => change(event.target.value)}
                      type={key in profileNumeric ? "number" : "text"}
                      min={key === "screen_size_inches" ? "0.01" : 1}
                      max={profileNumeric[key]}
                      step={key === "screen_size_inches" ? "any" : 1}
                      maxLength={key === "color" ? 40 : 100}
                      placeholder={
                        key === "resolution" ? "1920x1080" : undefined
                      }
                    />
                  )}
                </label>
              );
            })}
          </div>
        </fieldset>
      )}
      {(error || save.error) && (
        <p role="alert">
          {error || save.error?.message}
          {save.error instanceof InventoryError &&
            save.error.code === "stale_version" && (
              <>
                {" "}
                <Link to={cancelTo} state={{ backTo }}>
                  View latest asset
                </Link>
              </>
            )}
        </p>
      )}
      <div className="form-actions">
        <button disabled={save.pending}>
          {save.pending ? "Saving…" : "Save asset"}
        </button>
        <Link to={cancelTo} state={{ backTo }}>
          Cancel
        </Link>
      </div>
    </form>
  );
}
