import { execFileSync } from "node:child_process";
import { expect, test } from "playwright/test";
import { credentials, submitLogin } from "./auth-fixture";

test("manages inventory and retains records across refresh and restart", async ({
  page,
  baseURL,
}) => {
  test.setTimeout(120_000);
  page.setDefaultTimeout(8_000);
  const { username, password } = credentials();
  const unique = Date.now().toString();
  const category = `Field laptops ${unique.slice(-6)}`;
  const code = `NX-${unique}`;
  const name = "Field service laptop";
  const screenshots = process.env.NEXUS_E2E_SCREENSHOTS;
  const browserErrors: string[] = [];
  const external: string[] = [];
  page.on("pageerror", (error) => browserErrors.push(error.message));
  page.on("console", (message) => {
    if (
      message.type() === "error" &&
      !message.location().url.endsWith("/api/v1/auth/me")
    ) {
      browserErrors.push(message.text());
    }
  });
  page.on("request", (request) => {
    if (new URL(request.url()).origin !== baseURL) external.push(request.url());
  });

  await page.goto("/");
  await submitLogin(page, username, password);
  await expect(
    page.getByRole("heading", { name: "Assets", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("link", { name: "Skip to content" }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  await page.getByRole("link", { name: "Categories" }).click();
  await page.getByRole("button", { name: "Add category" }).click();
  await page.getByLabel("Category name").fill(category);
  await page
    .getByRole("combobox", { name: "Specification profile", exact: true })
    .selectOption("computer");
  await page.getByRole("button", { name: "Save category" }).click();
  await expect(page.getByRole("status")).toHaveText(`${category} saved.`);
  await page.getByRole("button", { name: `Edit ${category}` }).click();
  await page
    .getByLabel("Description")
    .fill("Computers maintained by the field team.");
  await page.getByRole("button", { name: "Save category" }).click();
  await expect(
    page
      .getByRole("row")
      .filter({ has: page.getByRole("cell", { name: category, exact: true }) })
      .getByRole("cell", { name: "Computers maintained by the field team." }),
  ).toBeVisible();

  await page.getByRole("link", { name: "Assets" }).click();
  await page.getByRole("link", { name: "Add asset" }).click();
  await expect(page.getByRole("heading", { name: "Add asset" })).toBeVisible();
  await page.getByLabel("Asset code", { exact: true }).fill(code);
  await page.getByLabel("Asset name").fill(name);
  await page
    .getByRole("combobox", { name: "Category", exact: true })
    .selectOption({ label: category });
  await page.getByLabel("Manufacturer").fill("Field Systems");
  await page.getByLabel("Model", { exact: true }).fill("FS-14");
  await page
    .getByRole("combobox", { name: "Condition", exact: true })
    .selectOption("good");
  await page.getByLabel("Processor").fill("Core i5");
  await page.getByLabel("RAM (GB)").fill("16");
  await page.getByLabel("Storage (GB)").fill("512");
  await page
    .getByRole("combobox", { name: "Storage type", exact: true })
    .selectOption("ssd");
  const imeiBody = "9" + unique;
  const checksum = [...imeiBody].reduce((sum, digit, index) => {
    const value = Number(digit) * (index % 2 === 0 ? 1 : 2);
    return sum + (value > 9 ? value - 9 : value);
  }, 0);
  const identifiers = [
    ["serial", "00004129"],
    ["serial", "FS-14-A"],
    ["imei", imeiBody + ((10 - (checksum % 10)) % 10)],
    ["barcode", `BAR-${unique}`],
  ];
  for (const [index, [kind, value]] of identifiers.entries()) {
    await page.getByRole("button", { name: "Add identifier" }).click();
    await page.getByLabel(`Identifier ${index + 1} type`).selectOption(kind);
    await page.getByLabel(`Identifier ${index + 1} value`).fill(value);
  }
  if (screenshots)
    await page.screenshot({
      path: `${screenshots}/nexus-asset-form.png`,
      fullPage: true,
    });
  await page.getByRole("button", { name: "Save asset" }).click();
  await expect(page.getByRole("heading", { name })).toBeVisible();
  await expect(page.getByText("Asset saved.")).toBeVisible();
  await expect(page.getByText("00004129", { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Back to assets" }).click();
  await page.getByLabel("Search assets").fill("00004129");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page
    .getByRole("combobox", { name: "Category", exact: true })
    .selectOption({ label: category });
  await page
    .getByRole("combobox", { name: "Condition", exact: true })
    .selectOption("good");
  await page
    .getByRole("combobox", { name: "Sort by", exact: true })
    .selectOption("asset_code");
  await page
    .getByRole("combobox", { name: "Order", exact: true })
    .selectOption("asc");
  await expect(page.getByRole("link", { name: code })).toBeVisible();
  await expect(page.getByRole("status")).toHaveText("Showing 1–1 of 1 assets");
  if (screenshots)
    await page.screenshot({
      path: `${screenshots}/nexus-assets.png`,
      fullPage: true,
    });
  const filtered = page.url();
  await page.getByRole("link", { name: code }).click();
  await page.getByRole("link", { name: "Edit asset" }).click();
  await page.getByLabel("Model", { exact: true }).fill("FS-14 Rev B");
  const barcode = page.getByRole("textbox", {
    name: "Identifier 1 value",
    exact: true,
  });
  await expect(barcode).toHaveValue(`BAR-${unique}`);
  await barcode.fill(`BAR-${unique}-B`);
  await page.getByLabel("RAM (GB)").fill("32");
  await page.getByRole("button", { name: "Save asset" }).click();
  await expect(page.getByText("FS-14 Rev B")).toBeVisible();
  await page.reload();
  await expect(page.getByText("FS-14 Rev B")).toBeVisible();
  await expect(page.getByText("32", { exact: true })).toBeVisible();
  await expect(page.getByText("FS-14-A", { exact: true })).toBeVisible();
  await expect(
    page.getByText(`BAR-${unique}-B`, { exact: true }),
  ).toBeVisible();

  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Archive asset" }).click();
  await expect(page.getByText("Asset archived.")).toBeVisible();
  await page.goto(filtered);
  await expect(page.getByText("No assets match this view.")).toBeVisible();
  await page
    .getByRole("combobox", { name: "Archive", exact: true })
    .selectOption("archived");
  await page.getByRole("link", { name: code }).click();
  await page.getByRole("button", { name: "Restore asset" }).click();
  await expect(page.getByText("Asset restored.")).toBeVisible();
  const activity = page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: "Activity history" }) });
  for (const event of [
    "Created",
    "Updated",
    "Identifiers changed",
    "Archived",
    "Restored",
  ]) {
    await expect(activity.getByText(event, { exact: true })).toBeVisible();
  }
  if (process.env.NEXUS_E2E_RESTART) {
    const detail = page.url();
    await page.goto("about:blank");
    execFileSync(process.env.NEXUS_E2E_RESTART, {
      timeout: 60_000,
      stdio: "ignore",
    });
    await page.goto(detail);
    await expect(page.getByText("FS-14 Rev B")).toBeVisible();
    await expect(activity.getByText("Restored", { exact: true })).toBeVisible();
  }
  if (screenshots)
    await page.screenshot({
      path: `${screenshots}/nexus-asset-details.png`,
      fullPage: true,
    });
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.goto(filtered);
  await expect(page).toHaveURL(/\/sign-in$/);
  expect(browserErrors).toEqual([]);
  expect(external).toEqual([]);
});
