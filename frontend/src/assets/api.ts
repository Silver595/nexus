import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import { useOutletContext } from "react-router";
import type { Session } from "../auth/api";

export const statuses = [
  "available",
  "in_use",
  "maintenance",
  "retired",
  "missing",
  "disposed",
] as const;
export const conditions = [
  "new",
  "good",
  "fair",
  "damaged",
  "non_functional",
  "unknown",
] as const;
export const taxBases = ["excl_gst", "incl_gst", "exempt", "unknown"] as const;
export type TaxBasis = (typeof taxBases)[number];
export const taxBasisLabels: Record<TaxBasis, string> = {
  excl_gst: "Excl. GST",
  incl_gst: "Incl. GST",
  exempt: "Exempt",
  unknown: "Unknown",
};
export const profiles = [
  "general",
  "computer",
  "mobile",
  "monitor",
  "network",
] as const;
const deviceSpecs = ["ram_gb", "storage_gb", "operating_system"] as const;
export const profileFields: Record<(typeof profiles)[number], string[]> = {
  general: [],
  computer: ["processor", ...deviceSpecs, "storage_type"],
  mobile: [...deviceSpecs, "color"],
  monitor: ["screen_size_inches", "resolution"],
  network: ["port_count", "management_ip", "firmware_version"],
};
export const profileNumeric: Record<string, number> = {
  ram_gb: 65536,
  storage_gb: 1048576,
  screen_size_inches: 300,
  port_count: 1024,
};
export const kinds = {
  serial: "Serial number",
  imei: "IMEI",
  barcode: "Barcode",
  service_tag: "Service tag",
};
export const limits = { serial: 8, imei: 2, barcode: 8, service_tag: 1 };

export function label(value: string) {
  return value.charAt(0).toUpperCase() + value.slice(1).replaceAll("_", " ");
}

export type Category = {
  id: string;
  name: string;
  description: string | null;
  parent_id: string | null;
  parent_name: string | null;
  path: string;
  attribute_profile: (typeof profiles)[number];
  tracking_mode: "individual" | "quantity";
  definition_revision: number;
  fields: CategoryField[];
};
export type AssetModel = {
  id: string;
  category_id: string;
  category_name: string;
  category_path: string;
  attribute_profile: Category["attribute_profile"];
  tracking_mode: Category["tracking_mode"];
  manufacturer: string | null;
  name: string;
  suggested_name: string | null;
  default_attributes: Record<string, string | number>;
  default_field_values: Record<string, string | number | boolean>;
  notes: string | null;
  version: number;
  archived_at: string | null;
};
export type Vendor = {
  id: string;
  name: string;
  contact_name: string | null;
  email: string | null;
  phone: string | null;
  notes: string | null;
  version: number;
  archived_at: string | null;
};
export type Procurement = {
  id: string;
  vendor_id: string;
  vendor_name: string;
  invoice_reference: string;
  purchase_date: string | null;
  currency: string | null;
  tax_basis: TaxBasis | null;
  notes: string | null;
  version: number;
  archived_at: string | null;
};
export const fieldKinds = {
  text: "Text",
  integer: "Integer",
  decimal: "Decimal",
  boolean: "Yes or no",
  date: "Date",
  enum: "Single choice",
} as const;
export type FieldKind = keyof typeof fieldKinds;
export type CategoryField = {
  id: string;
  key: string;
  label: string;
  kind: FieldKind;
  display_order: number;
  required: boolean;
  rules: {
    max_length: number | null;
    minimum: string | null;
    maximum: string | null;
    options: string[];
  };
  retired_at: string | null;
};
export type Identifier = {
  identifier_type: keyof typeof kinds;
  identifier_value: string;
  slot: number;
};
export type AssetSummary = {
  id: string;
  asset_code: string;
  name: string;
  category_id: string;
  category_name: string | null;
  category_path: string | null;
  manufacturer: string | null;
  model: string | null;
  model_id: string | null;
  model_catalog_name: string | null;
  procurement_id: string | null;
  vendor_id: string | null;
  vendor_name: string | null;
  invoice_reference: string | null;
  ownership: string | null;
  tax_basis: TaxBasis | null;
  status: string;
  condition: string;
  created_at: string;
  updated_at: string;
  archived_at: string | null;
  version: number;
  tracking_mode: Category["tracking_mode"];
  stock_quantity: number | null;
  location_name: string | null;
  holder_id: string | null;
  holder_code: string | null;
  holder_name: string | null;
  holder_assigned_at: string | null;
  holder_assigned_at_precision?: "exact" | "unknown" | null;
  allocation_id: string | null;
  allocation_version: number | null;
};
export type AssetListItem = AssetSummary & { serial_number: string | null };
export type Asset = AssetSummary & {
  purchase_date: string | null;
  purchase_cost: string | null;
  currency: string | null;
  warranty_expiry: string | null;
  description: string | null;
  custom_attributes: Record<string, string | number>;
  identifiers: Identifier[];
  field_values: Record<string, string | number | boolean>;
  stock_key: string | null;
  stock_location_id: string | null;
  stock_location_name: string | null;
  inventory_location_id: string | null;
  inventory_location_name: string | null;
};
export type Activity = {
  id: number;
  action: string;
  occurred_at: string;
  metadata: {
    version: number;
    fields?: string[] | null;
    import_id?: string | null;
  };
};
export type Page<T> = {
  items: T[];
  total: number;
  limit: number;
  offset: number;
};
export type InventoryContext = {
  session: Session;
  onEnd: (message: string) => void;
};

export class InventoryError extends Error {
  constructor(
    message: string,
    readonly code: string,
  ) {
    super(message);
  }
}

export function useInventory() {
  const { session, onEnd } = useOutletContext<InventoryContext>();
  return async function request<T>(
    path: string,
    options: {
      method?: "POST" | "PATCH";
      body?: object;
      signal?: AbortSignal;
      download?: boolean;
      upload?: File;
    } = {},
  ): Promise<T> {
    const { method, body, signal, download, upload } = options;
    const response = await fetch("/api/v1" + path, {
      method,
      signal,
      cache: "no-store",
      headers: method
        ? {
            "Content-Type": upload
              ? "application/octet-stream"
              : "application/json",
            "X-CSRF-Token": session.csrf_token,
          }
        : undefined,
      body: upload ?? (body && JSON.stringify(body)),
    });
    if (response.status === 401) onEnd("Your session ended. Sign in again.");
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      const detail = error?.detail;
      throw new InventoryError(
        typeof detail === "string"
          ? detail
          : (detail?.message ?? "The request could not be completed."),
        detail?.code ?? "",
      );
    }
    if (response.status === 204) return undefined as T;
    return (download ? response.blob() : response.json()) as Promise<T>;
  };
}

export function useCategories(enabled = true) {
  const request = useInventory();
  return useQuery({
    queryKey: ["inventory", "categories"],
    enabled,
    staleTime: 30_000,
    retry: false,
    queryFn: async ({ signal }) => {
      const items: Category[] = [];
      let offset = 0;
      do {
        const page = await request<Page<Category>>(
          `/categories?limit=200&offset=${offset}`,
          { signal },
        );
        items.push(...page.items);
        offset += page.items.length;
        if (!page.items.length || offset >= page.total) return items;
      } while (offset <= 100_000);
      return items;
    },
  });
}

export function useInventorySave<T>(
  key: "assets" | "categories" | "asset-models" | "vendors" | "procurements",
) {
  const request = useInventory();
  const client = useQueryClient();
  const busy = useRef(false);
  const mutation = useMutation({
    retry: false,
    mutationFn: (input: {
      path: string;
      method: "POST" | "PATCH";
      body: object;
    }) => request<T>(input.path, input),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["inventory", key] });
    },
  });

  async function submit(
    input: { path: string; method: "POST" | "PATCH"; body: object },
    done: (value: T) => void,
  ) {
    if (busy.current) return;
    busy.current = true;
    try {
      done(await mutation.mutateAsync(input));
    } catch {
      /* The failed mutation is shown beside the form. */
    } finally {
      busy.current = false;
    }
  }

  return {
    submit,
    pending: mutation.isPending,
    error: mutation.error,
    reset: mutation.reset,
  };
}
