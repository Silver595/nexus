import { useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import {
  conditions,
  InventoryError,
  kinds,
  label,
  limits,
  statuses,
  useCategories,
  useInventorySave,
} from "./api";
import type { Asset, Category, Identifier } from "./api";
import { specificationNames, useAsset } from "./Detail";

const device = ["ram_gb", "storage_gb", "operating_system"];
const fields: Record<Category["attribute_profile"], string[]> = {
  general: [],
  computer: ["processor", ...device, "storage_type"],
  mobile: [...device, "color"],
  monitor: ["screen_size_inches", "resolution"],
  network: ["port_count", "management_ip", "firmware_version"],
};
const numeric = {
  ram_gb: 65536,
  storage_gb: 1048576,
  screen_size_inches: 300,
  port_count: 1024,
};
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
  const save = useInventorySave<Asset>("assets");
  const version = useRef(asset?.version);
  const [categoryId, setCategoryId] = useState(asset?.category_id ?? "");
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
  const profile =
    categories.find((category) => category.id === categoryId)
      ?.attribute_profile ?? "general";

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

  function changeCategory(id: string) {
    const nextProfile =
      categories.find((category) => category.id === id)?.attribute_profile ??
      "general";
    const kept = Object.fromEntries(
      Object.entries(specs).filter(([key]) =>
        fields[nextProfile].includes(key),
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
          identifiers.some((item) => !item.identifier_value.trim())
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
        const attributes = Object.fromEntries(
          Object.entries(specs)
            .filter(([, item]) => item.trim())
            .map(([key, item]) => [
              key,
              key in numeric ? Number(item) : item.trim(),
            ]),
        );
        const body = Object.fromEntries(
          [
            "asset_code",
            "name",
            "category_id",
            "manufacturer",
            "model",
            "status",
            "condition",
            "purchase_date",
            "purchase_cost",
            "currency",
            "warranty_expiry",
            "description",
          ].map((name) => [name, value(name)]),
        );
        void save.submit(
          {
            path: asset ? `/assets/${asset.id}` : "/assets",
            method: asset ? "PATCH" : "POST",
            body: {
              ...body,
              identifiers: identifiers.map(
                ({ identifier_type, identifier_value, slot }) => ({
                  identifier_type,
                  identifier_value,
                  slot,
                }),
              ),
              custom_attributes: attributes,
              ...(asset ? { version: version.current } : {}),
            },
          },
          (saved) => {
            void navigate(`/assets/${saved.id}`, {
              replace: true,
              state: { backTo, saved: true },
            });
          },
        );
      }}
    >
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
              defaultValue={asset?.name}
            />
          </label>
          <label>
            Category
            <select
              name="category_id"
              required
              value={categoryId}
              onChange={(event) => changeCategory(event.target.value)}
            >
              <option value="">Choose a category</option>
              {categories.map((category) => (
                <option key={category.id} value={category.id}>
                  {category.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Manufacturer
            <input
              name="manufacturer"
              maxLength={100}
              defaultValue={asset?.manufacturer ?? ""}
            />
          </label>
          <label>
            Model
            <input
              name="model"
              maxLength={100}
              defaultValue={asset?.model ?? ""}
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
          <label>
            Purchase date
            <input
              name="purchase_date"
              type="date"
              defaultValue={asset?.purchase_date ?? ""}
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
              defaultValue={asset?.currency ?? ""}
            />
          </label>
          <label>
            Warranty expiry
            <input
              name="warranty_expiry"
              type="date"
              defaultValue={asset?.warranty_expiry ?? ""}
            />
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
      {fields[profile].length > 0 && (
        <fieldset>
          <legend>Specifications</legend>
          <div className="field-grid">
            {fields[profile].map((key) => {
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
                      type={key in numeric ? "number" : "text"}
                      min={key === "screen_size_inches" ? "0.01" : 1}
                      max={numeric[key as keyof typeof numeric]}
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
