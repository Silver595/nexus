import { expect, test } from "playwright/test";
import { credentials, submitLogin } from "./auth-fixture";

test("registers a license, reassigns a device, records a renewal and exports metadata", async ({
  page,
}) => {
  const { username, password } = credentials();
  const suffix = Date.now().toString(36);
  const reference = `LIC-${suffix}`;
  await page.goto("/");
  await submitLogin(page, username, password);
  await expect(
    page.getByRole("heading", { name: "Assets", exact: true }),
  ).toBeVisible();

  const api = await page.evaluate(async (prefix) => {
    const session = await fetch("/api/v1/auth/me").then((response) =>
      response.json(),
    );
    async function create(path: string, body: object) {
      const response = await fetch(`/api/v1/${path}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": session.csrf_token,
        },
        body: JSON.stringify(body),
      });
      if (!response.ok)
        throw new Error(`Fixture ${path} failed with ${response.status}`);
      return response.json();
    }
    const category = await create("categories", {
      name: `Synthetic licenses ${prefix}`,
    });
    await create("assets", {
      category_id: category.id,
      asset_code: `DEV-${prefix}-1`,
      name: "License device one",
    });
    await create("assets", {
      category_id: category.id,
      asset_code: `DEV-${prefix}-2`,
      name: "License device two",
    });
    return `DEV-${prefix}`;
  }, suffix);

  await page.getByRole("link", { name: "Licenses", exact: true }).click();
  await page.getByRole("link", { name: "Software catalog" }).click();
  await page.getByRole("link", { name: "Add product" }).click();
  await page
    .getByLabel("Publisher", { exact: true })
    .fill("Synthetic Publisher");
  await page.getByLabel("Product name").fill(`Drawing ${suffix}`);
  await page.getByRole("button", { name: "Save product" }).click();
  await expect(
    page.getByRole("heading", {
      name: `Synthetic Publisher / Drawing ${suffix}`,
    }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Licenses", exact: true }).click();
  await page.getByRole("link", { name: "Add entitlement" }).click();
  await page.getByLabel("Entitlement reference").fill(reference);
  await page.getByLabel("Search software product").fill(suffix);
  const product = page.getByRole("combobox", {
    name: "Software product",
    exact: true,
  });
  await product.selectOption({
    label: `Synthetic Publisher / Drawing ${suffix}`,
  });
  await page.getByLabel("Allocation model").selectOption("device");
  await page.getByLabel("Purchased quantity").fill("1");
  await page.getByLabel("Amount", { exact: true }).fill("100.123456");
  await page.getByLabel("Currency").fill("USD");
  await page.getByRole("button", { name: "Save entitlement" }).click();
  await expect(
    page.getByRole("heading", { name: reference, exact: true }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Assign device" }).click();
  await page.getByLabel("Search device").fill(api);
  await page
    .getByRole("combobox", { name: "Device", exact: true })
    .selectOption({ label: `${api}-1 License device one` });
  await page.getByRole("button", { name: "Save assignment" }).click();
  await expect(
    page.getByRole("link", { name: /License device one/ }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Reassign", exact: true }).click();
  await page.getByLabel("Search device").fill(api);
  await page
    .getByRole("combobox", { name: "Device", exact: true })
    .selectOption({ label: `${api}-2 License device two` });
  await page.getByRole("button", { name: "Save reassignment" }).click();
  await expect(
    page.getByRole("link", { name: /License device two/ }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Record renewal" }).click();
  await page.getByLabel("Purchased quantity").fill("2");
  await page.getByRole("button", { name: "Save renewal" }).click();
  await expect(page.getByText("Renewal recorded.")).toBeVisible();
  await page.getByText("Previous and saved terms").click();
  await expect(page.getByText("Saved: 2", { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Back to licenses" }).click();
  await page.getByLabel("Search licenses").fill(reference);
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByRole("link", { name: reference })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export CSV" }).click();
  expect((await download).suggestedFilename()).toBe("nexus-licenses.csv");
  await page.getByRole("link", { name: reference }).click();
  await page.getByRole("link", { name: "Back to licenses" }).click();
  await expect(page.getByLabel("Search licenses")).toHaveValue(reference);

  await page.getByRole("link", { name: "Import", exact: true }).click();
  await page.getByLabel("Spreadsheet", { exact: true }).setInputFiles({
    name: "license-fixture.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      `Entitlement reference,Publisher,Product name,License type,Allocation model\nIMP-${suffix},Synthetic Publisher,Drawing ${suffix},perpetual,user\n`,
    ),
  });
  await page.getByRole("button", { name: "Upload spreadsheet" }).click();
  await page.getByRole("button", { name: "Read columns" }).click();
  await page.getByRole("button", { name: "Validate preview" }).click();
  await expect(
    page.getByRole("cell", { name: "New entitlement" }),
  ).toBeVisible();
  page.once("dialog", (dialog) => void dialog.accept());
  await page.getByRole("button", { name: "Apply import" }).click();
  await expect(
    page.getByText("Import complete", { exact: true }),
  ).toBeVisible();
});
