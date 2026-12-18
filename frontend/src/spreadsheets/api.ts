import { useRef, useState } from "react";
import { useInventory } from "../assets/api";

export type Worksheet = { name: string; header_row: number; empty?: boolean };
export type ImportTarget = "people" | "assets" | "licenses";
export type Definition = {
  target?: ImportTarget;
  worksheet: string;
  header_row: number;
  mapping: Record<number, string>;
  default_category: string | null;
  category_aliases: Record<string, string>;
  skip_rows: number[];
  match_codes: Record<number, string>;
  nexus_csv: boolean;
  use_cached_values?: boolean;
  exclude_columns?: number[];
  location_aliases?: Record<string, string>;
  employee_aliases?: Record<string, string>;
  model_aliases?: Record<string, string>;
  vendor_aliases?: Record<string, string>;
  approve_new_procurements?: boolean;
  stock_mode?: "initialize" | "balance" | "addition" | null;
  apply_assignments?: boolean;
  preset_id?: string | null;
  preset_revision?: number | null;
};
export type Preset = {
  id: string;
  name: string;
  revision: number;
  matches: boolean;
  definition: Definition;
};
export type Job = {
  target?: ImportTarget;
  id: string;
  filename: string;
  checksum: string;
  sheets: Worksheet[];
  configuration: (Definition & { worksheets?: Definition[] | null }) | null;
  preview_token: string | null;
  status: "draft" | "ready" | "complete" | "expired";
  counts: Record<string, number>;
  created_at: string;
  completed_at: string | null;
  expires_at: string;
};
export type Sheet = {
  columns: {
    position: number;
    label: string;
    suggestion: string | null;
    duplicate: boolean;
  }[];
  sample: (string | null)[][];
  presets: Preset[];
};
export type Result = {
  source_row: number;
  worksheet: string;
  category: "new" | "update" | "unchanged" | "conflict" | "invalid" | "skipped";
  asset_code: string | null;
  changes: Record<string, unknown> | null;
  before: Record<string, unknown> | null;
  field: string | null;
  reason: string | null;
};

export function useTask() {
  const busy = useRef(false);
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  async function run(status: string, action: () => Promise<void>) {
    if (busy.current) return;
    busy.current = true;
    setPending(status);
    setError("");
    try {
      await action();
    } catch (error) {
      setError(
        error instanceof TypeError
          ? "Connection lost. Check the current status before retrying."
          : error instanceof Error
            ? error.message
            : "The request failed.",
      );
    } finally {
      busy.current = false;
      setPending("");
    }
  }
  return { run, pending, error };
}

export function useDownload() {
  const request = useInventory();
  const task = useTask();
  return {
    ...task,
    download: (path: string, filename: string, body?: object) =>
      task.run("Preparing download…", async () => {
        const file = await request<Blob>(path, {
          download: true,
          method: body && "POST",
          body,
        });
        const url = URL.createObjectURL(file);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = filename;
        anchor.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      }),
  };
}

export const fields: Record<string, string> = {
  asset_code: "Asset code",
  name: "Asset name",
  broad_category: "Broad category",
  category_id: "Category",
  model_id: "Catalog model",
  manufacturer: "Manufacturer",
  model: "Model",
  ownership: "Ownership",
  vendor: "Vendor",
  invoice_reference: "Invoice reference",
  tax_basis: "Tax basis",
  status: "Status",
  condition: "Condition",
  purchase_date: "Purchase date",
  purchase_cost: "Purchase cost",
  currency: "Currency",
  warranty_expiry: "Warranty expiry",
  description: "Description",
  serial: "Serial number",
  imei: "IMEI",
  service_tag: "Service tag",
  barcode: "Barcode",
  "spec.processor": "Spec: Processor",
  "spec.ram_gb": "Spec: RAM (GB)",
  "spec.storage_gb": "Spec: Storage (GB)",
  "spec.storage_type": "Spec: Storage type",
  "spec.operating_system": "Spec: Operating system",
  "spec.color": "Spec: Color",
  "spec.screen_size_inches": "Spec: Screen size (inches)",
  "spec.resolution": "Spec: Resolution",
  "spec.port_count": "Spec: Port count",
  "spec.management_ip": "Spec: Management IP",
  "spec.firmware_version": "Spec: Firmware version",
  clear_fields: "Clear fields",
  tracking_mode: "Tracking mode",
  stock_key: "Stock item key",
  stock_location: "Inventory or stock location",
  stock_quantity: "Quantity",
  stock_reference: "Stock movement reference",
  employee: "Employee reference",
  assigned_at: "Assignment date",
};

export const peopleFields: Record<string, string> = {
  person_code: "Person code",
  full_name: "Full name",
  email: "Email",
  phone: "Phone",
  department: "Department",
  designation: "Designation",
  location: "Location",
  employment_type: "Employment type",
  status: "Status",
  joined_at: "Joined at",
  left_at: "Left at",
  notes: "Notes",
};
