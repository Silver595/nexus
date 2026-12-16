import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useInventory } from "../assets/api";

export const types = {
  account: ["Windows / Linux account", ["password"]],
  ssh: ["SSH", ["password", "private_key", "passphrase"]],
  network: ["Network device", ["password"]],
  application: ["Application account", ["password", "token"]],
  database: ["Database account", ["password"]],
  api: ["API key or token", ["token"]],
  wifi: ["Wi-Fi", ["password"]],
  vpn: ["VPN", ["password", "private_key", "passphrase"]],
  license: ["Software license", ["license_key"]],
  custom: ["Custom", ["secret_1", "secret_2", "secret_3", "secret_4"]],
} as const;
export type Kind = keyof typeof types;
export const fieldLabel: Record<string, string> = {
  password: "Password",
  private_key: "Private key",
  passphrase: "Passphrase",
  token: "API key or token",
  license_key: "License key",
  secret_1: "Secret 1",
  secret_2: "Secret 2",
  secret_3: "Secret 3",
  secret_4: "Secret 4",
};

export type Credential = {
  id: string;
  name: string;
  credential_type: Kind;
  username: string | null;
  service: string | null;
  description: string | null;
  fields: string[];
  version: number;
  secret_version: number;
  pending_operation: string | null;
  pending_fields: string[] | null;
  expires_at: string | null;
  archived_at: string | null;
  updated_at: string;
};
export type LinkedAsset = { id: string; asset_code: string; name: string };
export type Activity = {
  id: number;
  event_type: string;
  outcome: string;
  field: string | null;
  asset_id: string | null;
  created_at: string;
};
export type VaultState = { status: string; mode: string };

export const key = ["inventory", "credentials"] as const;

export function useVault() {
  const request = useInventory();
  return useQuery({
    queryKey: [...key, "vault"],
    retry: false,
    staleTime: 5_000,
    refetchInterval: 15_000,
    queryFn: ({ signal }) =>
      request<VaultState>("/credentials/vault", { signal }),
  });
}

export function useTask() {
  const busy = useRef(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  async function run(action: () => Promise<void>) {
    if (busy.current) return;
    busy.current = true;
    setPending(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError(
        failure instanceof Error ? failure.message : "The request failed.",
      );
    } finally {
      busy.current = false;
      setPending(false);
    }
  }
  return { pending, error, run, clear: () => setError("") };
}

export function credentialState(record: Credential) {
  if (record.archived_at) return "Archived";
  if (record.pending_operation) return "Pending vault operation";
  if (
    record.expires_at &&
    record.expires_at < new Date().toISOString().slice(0, 10)
  )
    return "Expired";
  return "Active";
}
