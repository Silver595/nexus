import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useInventory } from "../assets/api";
import type {
  AssetListItem,
  AssetModel,
  Category,
  Page,
  Procurement,
  Vendor,
} from "../assets/api";
import type { Credential } from "../credentials/model";
import { productLabel } from "../licenses/model";
import type { Product } from "../licenses/model";

export const referenceKinds = {
  departments: "Departments",
  designations: "Designations",
  locations: "Locations",
} as const;
export type ReferenceKind = keyof typeof referenceKinds;
export type Reference = {
  id: string;
  name: string;
  description: string | null;
  parent_id: string | null;
  version: number;
  archived_at: string | null;
  path: string;
};

export type PersonSummary = {
  id: string;
  person_code: string;
  full_name: string;
  employment_type: "employee" | "contractor" | "other";
  status: "active" | "inactive";
  department_id: string | null;
  designation_id: string | null;
  location_id: string | null;
  department: string | null;
  designation: string | null;
  location: string | null;
  version: number;
  archived_at: string | null;
};
export type Person = PersonSummary & {
  email: string | null;
  phone: string | null;
  joined_at: string | null;
  left_at: string | null;
  notes: string | null;
};
export type Allocation = {
  id: string;
  asset_id: string;
  asset_code: string;
  asset_name: string;
  asset_version: number;
  asset_condition: string | null;
  person_id: string;
  person_code: string;
  person_name: string;
  department: string | null;
  assigned_at: string | null;
  assigned_at_precision?: "exact" | "unknown";
  observed_at?: string | null;
  source_provenance?: string | null;
  expected_return_at: string | null;
  returned_at: string | null;
  assignment_condition: string;
  return_condition: string | null;
  assigned_by: string;
  returned_by: string | null;
  assignment_notes: string | null;
  return_notes: string | null;
  disposition: "returned" | "transferred" | null;
  version: number;
};
export type AllocationAction = "assign" | "return" | "transfer";
export type AllocationSelection = {
  asset_id: string;
  version: number;
  allocation_version?: number;
};
export type Outcome = {
  asset_id: string;
  status: "ready" | "applied" | "failed" | "skipped";
  code: string | null;
  message: string | null;
};

export function usePeopleQuery<T>(path: string, enabled = true) {
  const request = useInventory();
  return useQuery({
    queryKey: [
      "inventory",
      path.startsWith("/allocations")
        ? "allocations"
        : path.startsWith("/licenses")
          ? "licenses"
          : path.startsWith("/credentials")
            ? "credentials"
            : path.startsWith("/asset-models")
              ? "asset-models"
              : path.startsWith("/vendors")
                ? "vendors"
                : path.startsWith("/procurements")
                  ? "procurements"
                  : path.startsWith("/categories")
                    ? "categories"
                    : "people",
      path,
    ],
    enabled,
    retry: false,
    queryFn: ({ signal }) => request<T>(path, { signal }),
  });
}

export function useDebounced(value: string) {
  const [query, setQuery] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(value.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [value]);
  return query;
}

export type Selectable =
  | AssetListItem
  | PersonSummary
  | Reference
  | Product
  | Credential
  | AssetModel
  | Vendor
  | Procurement
  | Category;
export function itemLabel(
  item: Selectable | Pick<AssetListItem, "asset_code" | "name">,
) {
  if ("asset_code" in item) return `${item.asset_code} ${item.name}`;
  if ("person_code" in item) return `${item.person_code} ${item.full_name}`;
  if ("publisher" in item) return productLabel(item);
  if ("credential_type" in item) return item.name;
  if ("invoice_reference" in item)
    return `${item.vendor_name} · ${item.invoice_reference}${item.purchase_date ? ` (${item.purchase_date})` : ""}`;
  if ("suggested_name" in item)
    return `${item.manufacturer ? `${item.manufacturer} ` : ""}${item.name} (${item.category_path})`;
  if ("contact_name" in item) return item.name;
  if ("attribute_profile" in item) return item.path || item.name;
  return item.path;
}
export function params(values: Record<string, string | number | null>) {
  return new URLSearchParams(
    Object.entries(values)
      .filter(([, value]) => value !== "" && value !== null)
      .map(([key, value]) => [key, String(value)]),
  ).toString();
}
export type SelectionPage = Page<Selectable>;
