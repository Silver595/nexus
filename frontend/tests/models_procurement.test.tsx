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
import { Categories } from "../src/assets/Categories";
import { AssetEditor } from "../src/assets/Editor";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const categoriesFixture = [
  {
    id: "cat-parent",
    name: "Electronic Devices",
    description: null,
    parent_id: null,
    parent_name: null,
    path: "Electronic Devices",
    attribute_profile: "general",
    tracking_mode: "individual",
    definition_revision: 1,
    fields: [],
  },
  {
    id: "cat-cpu",
    name: "CPU",
    description: null,
    parent_id: "cat-parent",
    parent_name: "Electronic Devices",
    path: "Electronic Devices / CPU",
    attribute_profile: "computer",
    tracking_mode: "individual",
    definition_revision: 1,
    fields: [],
  },
];

const modelFixture = {
  id: "mod-1",
  category_id: "cat-cpu",
  category_name: "CPU",
  category_path: "Electronic Devices / CPU",
  attribute_profile: "computer",
  tracking_mode: "individual",
  manufacturer: "Dell",
  name: "OptiPlex 3060",
  suggested_name: "CPU - Dell OptiPlex 3060",
  default_attributes: {
    processor: "Intel Core i5-8500",
    ram_gb: 8,
    storage_gb: 256,
    storage_type: "ssd",
  },
  default_field_values: {},
  notes: null,
  version: 1,
  archived_at: null,
};

function stubFetch() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/categories")) {
        return new Response(
          JSON.stringify({
            items: categoriesFixture,
            total: categoriesFixture.length,
            limit: 250,
            offset: 0,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/v1/asset-models")) {
        return new Response(
          JSON.stringify({
            items: [modelFixture],
            total: 1,
            limit: 25,
            offset: 0,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/v1/procurements")) {
        return new Response(
          JSON.stringify({ items: [], total: 0, limit: 25, offset: 0 }),
          { status: 200 },
        );
      }
      return new Response(
        JSON.stringify({ items: [], total: 0, limit: 25, offset: 0 }),
        { status: 200 },
      );
    }),
  );
}

function wrap(path: string, element: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route
            element={
              <Outlet
                context={{
                  session: { csrf_token: "csrf" },
                  onEnd: () => {},
                }}
              />
            }
          >
            <Route path="*" element={element} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

it("renders hierarchical categories and excludes descendants when editing parent", async () => {
  stubFetch();
  wrap("/categories", <Categories />);

  await waitFor(() => {
    expect(screen.getByText("Electronic Devices")).toBeTruthy();
    expect(screen.getByText("CPU")).toBeTruthy();
  });

  fireEvent.click(
    screen.getByRole("button", { name: "Edit Electronic Devices" }),
  );

  const parentSelect = screen.getByLabelText(
    "Parent category",
  ) as HTMLSelectElement;
  const optionLabels = Array.from(parentSelect.options).map((o) => o.text);
  expect(
    optionLabels.some((label) => label.includes("Electronic Devices")),
  ).toBe(false);
});

it("auto-populates reusable model defaults on AssetEditor and preserves unit overrides", async () => {
  stubFetch();
  wrap("/assets/new", <AssetEditor />);

  await waitFor(() => {
    expect(screen.getByLabelText("Catalog model")).toBeTruthy();
  });

  const modelSelect = screen.getByLabelText(
    "Catalog model",
  ) as HTMLSelectElement;
  await waitFor(() => {
    expect(modelSelect.options.length).toBeGreaterThan(1);
  });

  fireEvent.change(modelSelect, { target: { value: "mod-1" } });

  await waitFor(() => {
    expect(
      (screen.getByLabelText("Asset name") as HTMLInputElement).value,
    ).toBe("CPU - Dell OptiPlex 3060");
    expect(
      (screen.getByLabelText("Manufacturer") as HTMLInputElement).value,
    ).toBe("Dell");
    expect(
      (screen.getByLabelText("Model", { exact: true }) as HTMLInputElement)
        .value,
    ).toBe("OptiPlex 3060");
    expect((screen.getByLabelText("RAM (GB)") as HTMLInputElement).value).toBe(
      "8",
    );
  });

  // Override RAM on this specific unit
  fireEvent.change(screen.getByLabelText("RAM (GB)"), {
    target: { value: "16" },
  });
  expect((screen.getByLabelText("RAM (GB)") as HTMLInputElement).value).toBe(
    "16",
  );
});
