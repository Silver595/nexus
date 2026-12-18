import { expect, test } from "playwright/test";
import { credentials, submitLogin } from "./auth-fixture";

test("configures category fields and records location stock", async ({
  page,
}) => {
  test.setTimeout(60_000);
  const account = credentials();
  const suffix = Date.now().toString().slice(-8);
  const categoryName = `Stock ${suffix}`;
  const location = `Receiving ${suffix}`;
  const code = `STOCK-${suffix}`;
  await page.goto("/");
  await submitLogin(page, account.username, account.password);
  await page.getByRole("heading", { name: "Assets", exact: true }).waitFor();
  const csrfToken = await page.evaluate(async () => {
    const response = await fetch("/api/v1/auth/me");
    return (await response.json()).csrf_token as string;
  });
  const headers = {
    Origin: new URL(page.url()).origin,
    "X-CSRF-Token": csrfToken,
  };
  const createdLocation = await page.request.post(
    "/api/v1/people/references/locations",
    {
      headers,
      data: { name: location },
    },
  );
  expect(createdLocation.status()).toBe(201);

  await page.getByRole("link", { name: "Categories", exact: true }).click();
  await page.getByRole("button", { name: "Add category" }).click();
  await page.getByLabel("Category name").fill(categoryName);
  await page.getByLabel("Tracking mode").selectOption("quantity");
  await page.getByRole("button", { name: "Save category" }).click();
  await page
    .getByRole("button", { name: `Edit ${categoryName}`, exact: true })
    .click();
  await page.getByRole("button", { name: "Add field" }).click();
  await page.getByLabel("Field label").fill("Reorder point");
  await page.getByLabel("Field key").fill("reorder_point");
  await page.getByLabel("Field type").selectOption("integer");
  await page.getByLabel("Minimum", { exact: true }).fill("0");
  await page.getByLabel("Required field").check();
  await page.getByRole("button", { name: "Save field" }).click();
  await expect(page.getByText("Category field saved.")).toBeVisible();

  await page.getByRole("link", { name: "Assets", exact: true }).click();
  await page.getByRole("link", { name: "Add asset" }).click();
  await page.getByLabel("Asset code", { exact: true }).fill(code);
  await page.getByLabel("Asset name").fill("Synthetic workshop stock");
  await page.getByRole("button", { name: "Add identifier" }).click();
  await page
    .getByRole("combobox", { name: "Category", exact: true })
    .selectOption({ label: categoryName });
  await page.getByLabel("Stock item key").fill("Workshop-012");
  await page.getByLabel("Search stock location").fill(location);
  await page
    .getByRole("combobox", { name: "Stock location", exact: true })
    .selectOption({ label: location });
  await page.getByLabel("Reorder point").fill("0");
  await expect(
    page.getByRole("button", { name: "Add identifier" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Save asset" }).click();
  await expect(
    page.getByRole("heading", { name: "Stock movements" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Record movement" }).click();
  await page.getByLabel("Quantity", { exact: true }).fill("12");
  await page.getByLabel("Reason", { exact: true }).fill("Synthetic delivery");
  await page.getByRole("button", { name: "Save movement" }).click();
  await expect(page.getByText("Stock movement saved.")).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "+12", exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByRole("cell", { name: "Synthetic delivery" }),
  ).toBeVisible();

  const destinationLocation = `Workshop ${suffix}`;
  const destinationCode = `DEST-${suffix}`;
  const source = await (
    await page.request.get(`/api/v1${new URL(page.url()).pathname}`)
  ).json();
  const receiving = await page.request.post(
    "/api/v1/people/references/locations",
    {
      headers,
      data: { name: destinationLocation },
    },
  );
  expect(receiving.status()).toBe(201);
  const targetResponse = await page.request.post("/api/v1/assets", {
    headers,
    data: {
      name: "Receiving stock",
      asset_code: destinationCode,
      category_id: source.category_id,
      stock_key: source.stock_key,
      stock_location_id: (await receiving.json()).id,
      field_values: { reorder_point: 0 },
    },
  });
  expect(targetResponse.status()).toBe(201);
  const target = await targetResponse.json();
  await page.getByRole("button", { name: "Record movement" }).click();
  await page
    .getByRole("combobox", { name: "Movement type" })
    .selectOption("transfer");
  await page.getByLabel("Search destination stock").fill(destinationCode);
  await page
    .getByRole("combobox", { name: "Destination stock record" })
    .selectOption({
      label: `${destinationLocation} · ${destinationCode}`,
    });
  await page.getByLabel("Quantity", { exact: true }).fill("3");
  await page
    .getByLabel("Reason", { exact: true })
    .fill("Synthetic replenishment");
  const receipt = await page.request.post(
    `/api/v1/assets/${target.id}/movements`,
    {
      headers,
      data: {
        kind: "addition",
        operation_id: crypto.randomUUID(),
        version: target.version,
        amount: 1,
        reason: "Concurrent receipt",
      },
    },
  );
  expect(receipt.status()).toBe(201);
  await page.getByRole("button", { name: "Save movement" }).click();
  await expect(page.getByRole("alert")).toContainText(
    "This asset has changed.",
  );
  await page.getByRole("button", { name: "Refresh balances" }).click();
  await expect(page.getByLabel("Reason", { exact: true })).toHaveValue(
    "Synthetic replenishment",
  );
  await page.getByRole("button", { name: "Save movement" }).click();
  await expect(
    page.getByRole("cell", { name: "Synthetic replenishment" }),
  ).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "-3", exact: true }),
  ).toBeVisible();
  const updated = await (
    await page.request.get(`/api/v1/assets/${target.id}`)
  ).json();
  expect(updated.stock_quantity).toBe(4);
});
