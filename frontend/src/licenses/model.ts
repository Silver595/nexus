export type Product = {
  id: string;
  publisher: string;
  name: string;
  edition: string;
  product_version: string;
  description: string | null;
  version: number;
  archived_at: string | null;
};

export type Terms = {
  license_type: "subscription" | "perpetual";
  quantity: number | null;
  vendor: string | null;
  invoice_reference: string | null;
  purchased_on: string | null;
  effective_on: string | null;
  expires_on: string | null;
  renewal_on: string | null;
  billing_frequency: string | null;
  amount: string | null;
  currency: string | null;
};

export type Entitlement = Terms & {
  id: string;
  product_id: string;
  product: string;
  reference: string;
  allocation_model: "user" | "device";
  credential_id: string | null;
  allocated: number;
  available: number | null;
  status: "active" | "upcoming" | "due_soon" | "expired" | "archived";
  version: number;
  archived_at: string | null;
};

export type Allocation = {
  id: string;
  assignee: string;
  person_id: string | null;
  asset_id: string | null;
  assigned_at: string;
  revoked_at: string | null;
};

export type RelatedLicenseAllocation = {
  id: string;
  entitlement_id: string;
  reference: string;
  product_id: string;
  product: string;
  license_type: "subscription" | "perpetual";
  allocation_model: "user" | "device";
  status: Entitlement["status"];
  assigned_at: string;
  revoked_at: string | null;
  has_credential: boolean;
};

export type LicenseEvent = {
  id: number;
  actor: string;
  action: string;
  details: { previous?: Terms; current?: Terms };
  occurred_at: string;
};

export const licenseFields: Record<string, string> = {
  reference: "Entitlement reference",
  publisher: "Publisher",
  name: "Product name",
  edition: "Edition or plan",
  product_version: "Product version",
  license_type: "License type",
  allocation_model: "Allocation model",
  quantity: "Purchased quantity",
  vendor: "Vendor",
  invoice_reference: "Invoice reference",
  purchased_on: "Purchase date",
  effective_on: "Effective date",
  expires_on: "Expiry date",
  renewal_on: "Renewal date",
  billing_frequency: "Billing frequency",
  amount: "Amount",
  currency: "Currency",
};

export function productLabel(product: Product) {
  return [
    product.publisher,
    product.name,
    product.edition,
    product.product_version,
  ]
    .filter(Boolean)
    .join(" / ");
}
