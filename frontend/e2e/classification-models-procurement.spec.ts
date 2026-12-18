import { expect, test } from "playwright/test";
import { credentials, submitLogin } from "./auth-fixture";

test("hierarchical categories, reusable models with overrides, inline procurement and parent filtering", async ({
  page,
}) => {
  test.setTimeout(90_000);
  page.setDefaultTimeout(8_000);
  const { username, password } = credentials();
  const suffix = Date.now().toString().slice(-6);
  const broadName = `Electronics ${suffix}`;
  const childName = `CPU ${suffix}`;
  const modelName = `OptiPlex 3060-${suffix}`;
  const vendorName = `Vendor ${suffix}`;
  const invoiceRef = `INV-${suffix}`;
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (
      message.type() === "error" &&
      !message.location().url.endsWith("/api/v1/auth/me")
    ) {
      errors.push(message.text());
    }
  });

  await page.goto("/");
  await submitLogin(page, username, password);
  await page.getByRole("heading", { name: "Assets", exact: true }).waitFor();

  // Create hierarchical categories: Electronics -> CPU
  await page.getByRole("link", { name: "Categories" }).click();
  await page.getByRole("button", { name: "Add category" }).click();
  await page.getByLabel("Category name").fill(broadName);
  await page.getByRole("button", { name: "Save category" }).click();
  await expect(page.getByRole("status")).toContainText(`${broadName} saved.`);

  await page
    .getByRole("button", { name: `Add child under ${broadName}` })
    .click();
  await page.getByLabel("Category name").fill(childName);
  await page
    .getByRole("combobox", { name: "Specification profile" })
    .selectOption("computer");
  await page.getByRole("button", { name: "Save category" }).click();
  await expect(page.getByRole("status")).toContainText(`${childName} saved.`);
  await expect(page.getByText(childName, { exact: true })).toBeVisible();

  // Navigate to model catalog and create reusable model
  await page.getByRole("link", { name: "Model catalog" }).click();
  await page.getByRole("button", { name: "Add model" }).click();
  await page
    .locator("form")
    .getByLabel("Category")
    .selectOption({ label: `${broadName} / ${childName}` });
  await page.getByLabel("Manufacturer").fill("Dell");
  await page.getByLabel("Model name").fill(modelName);
  await page.getByLabel("Suggested asset name").fill(`Workstation ${suffix}`);
  await page.getByLabel("Processor").fill("Core i5-8500");
  await page.getByLabel("RAM (GB)").fill("8");
  await page.getByLabel("Storage (GB)").fill("256");
  await page.getByRole("button", { name: "Save model" }).click();
  await expect(page.getByRole("status")).toContainText(
    `Model ${modelName} saved.`,
  );

  // Register Unit 1 from model with inline vendor + procurement creation
  await page.getByRole("link", { name: "Assets", exact: true }).click();
  await page.getByRole("link", { name: "Add asset" }).click();
  const catalogSelect = page.getByRole("combobox", {
    name: "Catalog model",
    exact: true,
  });
  await expect(catalogSelect).toContainText(modelName);
  const firstModVal = await catalogSelect
    .locator("option", { hasText: modelName })
    .first()
    .getAttribute("value");
  if (firstModVal) await catalogSelect.selectOption(firstModVal);

  await expect(page.getByLabel("Asset name")).toHaveValue(
    `Workstation ${suffix}`,
  );
  await expect(page.getByLabel("Manufacturer")).toHaveValue("Dell");
  await expect(page.getByLabel("Model", { exact: true })).toHaveValue(
    modelName,
  );
  await expect(page.getByLabel("RAM (GB)")).toHaveValue("8");

  await page.getByLabel("Asset code").fill(`CPU-${suffix}-01`);

  // Inline create vendor + procurement
  await page.getByRole("button", { name: "New procurement" }).click();
  await page.getByRole("button", { name: "New vendor" }).click();
  await page.getByLabel("Vendor name").fill(vendorName);
  await page.getByRole("button", { name: "Save vendor" }).click();
  await expect(
    page.getByRole("combobox", { name: "Vendor", exact: true }),
  ).toContainText(vendorName);
  await page.getByLabel("Invoice reference").fill(invoiceRef);
  await page.getByLabel("Purchase date").first().fill("2026-04-10");
  await page.getByLabel("Currency code").first().fill("INR");
  await page.getByLabel("Tax basis").first().selectOption("excl_gst");
  await page.getByRole("button", { name: "Save procurement" }).click();

  await expect(
    page.getByRole("combobox", { name: "Procurement record", exact: true }),
  ).toContainText(`${vendorName} · ${invoiceRef}`);
  await page.getByLabel("Ownership").fill("UpThink");
  await page.getByLabel("Purchase amount").fill("42000.00");
  await page.getByRole("button", { name: "Save asset" }).click();

  await expect(
    page.getByRole("heading", { name: `Workstation ${suffix}` }),
  ).toBeVisible();
  await expect(page.getByText(`${broadName} / ${childName}`)).toBeVisible();
  await expect(page.getByText(`Dell ${modelName}`)).toBeVisible();
  await expect(page.getByText(vendorName)).toBeVisible();
  await expect(page.getByText(invoiceRef)).toBeVisible();
  await expect(page.getByText("Excl. GST")).toBeVisible();

  // Register Unit 2 using the same model & procurement with RAM override
  await page.getByRole("link", { name: "Assets", exact: true }).click();
  await page.getByRole("link", { name: "Add asset" }).click();
  const catalogSelect2 = page.getByRole("combobox", {
    name: "Catalog model",
    exact: true,
  });
  await expect(catalogSelect2).toContainText(modelName);
  const modVal = await catalogSelect2
    .locator("option", { hasText: modelName })
    .first()
    .getAttribute("value");
  if (modVal) await catalogSelect2.selectOption(modVal);
  await page.getByLabel("Asset code").fill(`CPU-${suffix}-02`);
  await page.getByLabel("RAM (GB)").fill("16");
  const procSelect = page.getByRole("combobox", {
    name: "Procurement record",
    exact: true,
  });
  await expect(procSelect).toContainText(invoiceRef);
  const procVal = await procSelect
    .locator("option", { hasText: invoiceRef })
    .first()
    .getAttribute("value");
  if (procVal) await procSelect.selectOption(procVal);
  await page.getByLabel("Purchase amount").fill("51000.00");
  await page.getByRole("button", { name: "Save asset" }).click();
  await expect(page.getByText("16", { exact: true })).toBeVisible();

  // Edit catalog model to 32 GB and verify Unit 2 retains 16 GB
  await page.getByRole("link", { name: "Categories" }).click();
  await page.getByRole("link", { name: "Model catalog" }).click();
  const modRow = page.getByRole("row").filter({ hasText: modelName });
  await modRow.getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("RAM (GB)").fill("32");
  await page.getByRole("button", { name: "Save model" }).click();
  await expect(page.getByRole("status")).toContainText(
    `Model ${modelName} saved.`,
  );

  await page.getByRole("link", { name: "Assets", exact: true }).click();
  // Filter by parent category Electronics -> both child CPU units appear
  await page
    .getByRole("combobox", { name: "Category" })
    .selectOption({ label: broadName });
  await expect(
    page.getByRole("link", { name: `CPU-${suffix}-01` }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: `CPU-${suffix}-02` }),
  ).toBeVisible();

  await page.getByRole("link", { name: `CPU-${suffix}-02` }).click();
  await expect(page.getByText("16", { exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});
