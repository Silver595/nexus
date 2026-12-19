// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import type { AssetListItem } from "../src/assets/api";
import { AssetSelector, assetEligibility } from "../src/people/AssetSelector";

const baseAsset: AssetListItem = {
  id: "11111111-1111-1111-1111-111111111111",
  asset_code: "UT-EL-CPU-001",
  name: "CPU - Dell OptiPlex 3060",
  category_id: "22222222-2222-2222-2222-222222222222",
  category_name: "Desktop",
  category_path: "Desktop",
  manufacturer: "Dell",
  model: "OptiPlex 3060",
  model_id: null,
  model_catalog_name: null,
  procurement_id: null,
  vendor_id: null,
  vendor_name: null,
  invoice_reference: null,
  ownership: null,
  tax_basis: null,
  status: "in_use",
  condition: "good",
  version: 1,
  created_at: "2026-12-01T00:00:00Z",
  updated_at: "2026-12-01T00:00:00Z",
  archived_at: null,
  tracking_mode: "individual",
  stock_quantity: null,
  serial_number: "SN001",
  location_name: "Office / Floor 1",
  holder_id: null,
  holder_code: null,
  holder_name: null,
  holder_assigned_at: null,
  holder_assigned_at_precision: null,
  allocation_id: null,
  allocation_version: null,
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("classifies unassigned in_use, held, and ineligible assets accurately", () => {
  expect(assetEligibility(baseAsset).kind).toBe("assign");
  expect(assetEligibility({ ...baseAsset, status: "disposed" })).toMatchObject({
    kind: "ineligible",
    reason: "Status is Disposed.",
  });
  expect(
    assetEligibility({ ...baseAsset, condition: "damaged" }),
  ).toMatchObject({
    kind: "ineligible",
    reason: "Condition is Damaged.",
  });
  expect(
    assetEligibility({ ...baseAsset, tracking_mode: "quantity" }).kind,
  ).toBe("ineligible");
  expect(
    assetEligibility(
      {
        ...baseAsset,
        holder_id: "33333333-3333-3333-3333-333333333333",
        holder_code: "EMP-1",
        holder_name: "Alice",
      },
      "44444444-4444-4444-4444-444444444444",
      true,
    ).kind,
  ).toBe("transfer");
});

it("searches assets, explains ineligible items, and supports keyboard selection", async () => {
  const disposed: AssetListItem = {
    ...baseAsset,
    id: "99999999-9999-9999-9999-999999999999",
    asset_code: "OLD-009",
    name: "Retired unit",
    status: "disposed",
  };
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          items: [disposed, baseAsset],
          total: 2,
          limit: 25,
          offset: 0,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    ),
  );
  const onSelect = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Routes>
          <Route
            element={
              <Outlet
                context={{
                  session: {
                    username: "admin",
                    csrf_token: "token",
                    expires_at: new Date(Date.now() + 60_000).toISOString(),
                  },
                  onEnd: vi.fn(),
                }}
              />
            }
          >
            <Route
              path="/"
              element={<AssetSelector selected={null} onSelect={onSelect} />}
            />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

  const combobox = screen.getByRole("combobox", { name: "Asset" });
  fireEvent.focus(combobox);
  await waitFor(() => expect(screen.getByRole("listbox")).toBeTruthy());
  expect(screen.getByText(/Status is Disposed\./)).toBeTruthy();
  expect(
    screen.getByText(/In use with no named holder — eligible/),
  ).toBeTruthy();

  fireEvent.click(screen.getByText("OLD-009").closest("li")!);
  expect(onSelect).not.toHaveBeenCalled();
  expect(
    screen.getByText(/OLD-009 cannot be assigned: Status is Disposed\./),
  ).toBeTruthy();

  fireEvent.keyDown(combobox, { key: "ArrowDown" });
  fireEvent.keyDown(combobox, { key: "ArrowDown" });
  fireEvent.keyDown(combobox, { key: "Enter" });
  expect(onSelect).toHaveBeenCalledWith(baseAsset, "assign");
});
