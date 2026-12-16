import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { useInventory } from "../assets/api";
import { fieldLabel, key, types, useTask, useVault } from "./model";
import type { Credential, Kind } from "./model";

export function SecretInputs({ fields }: { fields: readonly string[] }) {
  return (
    <fieldset>
      <legend>Secret fields</legend>
      <div className="field-grid">
        {fields.map((field) => (
          <label key={field}>
            {fieldLabel[field]}
            {field === "private_key" ? (
              <input type="file" name={`secret-${field}`} />
            ) : (
              <input
                type="password"
                name={`secret-${field}`}
                autoComplete="new-password"
                maxLength={16_384}
              />
            )}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export async function readSecrets(data: FormData, fields: readonly string[]) {
  const result: Record<string, string> = {};
  for (const field of fields) {
    const raw = data.get(`secret-${field}`);
    if (raw instanceof File && raw.size > 16_384)
      throw new Error("A private key file may be at most 16 KiB.");
    const value =
      raw instanceof File
        ? raw.size
          ? await raw.text()
          : ""
        : String(raw ?? "");
    if (value) result[field] = value;
  }
  if (!Object.keys(result).length)
    throw new Error("Enter at least one secret value.");
  return result;
}

export function CredentialForm({
  existing,
  close,
}: {
  existing?: Credential;
  close?: () => void;
}) {
  const request = useInventory();
  const query = useQueryClient();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const asset = params.get("asset");
  const task = useTask();
  const vault = useVault();
  const [kind, setKind] = useState<Kind>(
    existing?.credential_type ?? "account",
  );
  const operation = useRef<string | null>(null);
  return (
    <form
      className="inventory-form"
      onSubmit={(event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const data = new FormData(form);
        void task.run(async () => {
          const read = (field: string) =>
            String(data.get(field) ?? "").trim() || null;
          const metadata = {
            name: read("name"),
            username: read("username"),
            service: read("service"),
            description: read("description"),
            expires_at: read("expires_at"),
          };
          let saved: Credential;
          if (existing) {
            saved = await request<Credential>(`/credentials/${existing.id}`, {
              method: "PATCH",
              body: { ...metadata, version: existing.version },
            });
          } else {
            const values = await readSecrets(data, types[kind][1]);
            operation.current ??= crypto.randomUUID();
            saved = await request<Credential>("/credentials", {
              method: "POST",
              body: {
                ...metadata,
                credential_type: kind,
                values,
                operation_id: operation.current,
                asset_id: asset,
              },
            });
          }
          form.reset();
          query.setQueryData([...key, "detail", saved.id], saved);
          void query.invalidateQueries({ queryKey: key });
          if (existing) close?.();
          else void navigate(`/credentials/${saved.id}`, { replace: true });
        });
      }}
    >
      <p>Keep passwords, keys and tokens in the secret fields.</p>
      {!existing && vault.data?.mode === "synthetic" && (
        <p>Use synthetic credentials on this loopback instance.</p>
      )}
      <fieldset>
        <legend>Credential metadata</legend>
        <div className="field-grid">
          <label>
            Credential name
            <input
              name="name"
              maxLength={100}
              required
              defaultValue={existing?.name}
            />
          </label>
          {!existing && (
            <label>
              Credential type
              <select
                value={kind}
                onChange={(event) => setKind(event.target.value as Kind)}
              >
                {Object.entries(types).map(([value, [name]]) => (
                  <option key={value} value={value}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            Username
            <input
              name="username"
              maxLength={100}
              autoComplete="off"
              defaultValue={existing?.username ?? ""}
            />
          </label>
          <label>
            Host or service
            <input
              name="service"
              maxLength={180}
              defaultValue={existing?.service ?? ""}
            />
          </label>
          <label>
            Expiry date
            <input
              name="expires_at"
              type="date"
              defaultValue={existing?.expires_at ?? ""}
            />
          </label>
          <label>
            Description
            <input
              name="description"
              maxLength={400}
              defaultValue={existing?.description ?? ""}
            />
          </label>
        </div>
      </fieldset>
      {!existing && <SecretInputs key={kind} fields={types[kind][1]} />}
      {task.error && (
        <p role="alert">
          {task.error}{" "}
          {operation.current && (
            <Link to={`/credentials/${operation.current}`}>
              Check pending credential
            </Link>
          )}
        </p>
      )}
      <div className="form-actions">
        <button
          disabled={
            task.pending || (!existing && vault.data?.status !== "available")
          }
        >
          {task.pending
            ? "Saving…"
            : existing
              ? "Save metadata"
              : "Save credential"}
        </button>
        {existing ? (
          <button type="button" className="secondary" onClick={close}>
            Cancel
          </button>
        ) : (
          <Link to={asset ? `/assets/${asset}` : "/credentials"}>Cancel</Link>
        )}
      </div>
    </form>
  );
}
