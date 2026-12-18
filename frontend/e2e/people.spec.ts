import { execFileSync } from "node:child_process";
import { readFile } from "node:fs/promises";
import { expect, test } from "playwright/test";
import { credentials, submitLogin } from "./auth-fixture";

test("manages custodians, transfers assets, and exports retained allocation history", async ({
  page,
  baseURL,
}) => {
  test.setTimeout(120_000);
  page.setDefaultTimeout(10_000);
  const account = credentials();
  const unique = String(Date.now());
  const code = `ALLOC-${unique}`;
  const name = `Synthetic holder ${unique}`;
  const receiver = `Synthetic recipient ${unique}`;
  const category = `Allocation equipment ${unique}`;
  const errors: string[] = [];
  const external: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (
      message.type() === "error" &&
      !message.location().url.includes("/api/v1/auth/me")
    )
      errors.push(message.text());
  });
  page.on("request", (request) => {
    if (
      new URL(request.url()).origin !== baseURL &&
      !request.url().startsWith("blob:")
    )
      external.push(request.url());
  });

  await page.goto("/");
  await submitLogin(page, account.username, account.password);
  await expect(
    page.getByRole("heading", { name: "Assets", exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("link", { name: "Skip to content" }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  await page.getByRole("link", { name: "People", exact: true }).click();
  await page.getByRole("link", { name: "Reference data" }).click();
  for (const [kind, label, value] of [
    ["departments", "department", `Field services ${unique}`],
    ["designations", "designation", `Field engineer ${unique}`],
    ["locations", "location", `Workshop ${unique}`],
  ]) {
    await page
      .getByRole("combobox", { name: "Reference type", exact: true })
      .selectOption(kind);
    await page.getByRole("button", { name: `Add ${label}` }).click();
    await page.getByLabel("Name", { exact: true }).fill(value);
    await page.getByRole("button", { name: "Save reference" }).click();
    await expect(page.getByText(`Saved ${value}.`)).toBeVisible();
  }
  const personRoutes: string[] = [];
  for (const [personCode, fullName] of [
    [`000-${unique}`, name],
    [`001-${unique}`, receiver],
  ]) {
    await page.getByRole("link", { name: "People", exact: true }).click();
    await page.getByRole("link", { name: "Add person" }).click();
    await page.getByLabel("Person code", { exact: true }).fill(personCode);
    await page.getByLabel("Full name").fill(fullName);
    if (fullName === name) {
      await page
        .getByRole("searchbox", { name: "Search department" })
        .fill(unique);
      await page
        .getByRole("combobox", { name: "Department", exact: true })
        .selectOption({ label: `Field services ${unique}` });
      await page
        .getByRole("searchbox", { name: "Search designation" })
        .fill(unique);
      await page
        .getByRole("combobox", { name: "Designation", exact: true })
        .selectOption({ label: `Field engineer ${unique}` });
      await page
        .getByRole("searchbox", { name: "Search location" })
        .fill(unique);
      await page
        .getByRole("combobox", { name: "Location", exact: true })
        .selectOption({ label: `Workshop ${unique}` });
    }
    await page.getByRole("button", { name: "Save person" }).click();
    await expect(page.getByRole("heading", { name: fullName })).toBeVisible();
    personRoutes.push(page.url());
  }
  await page.getByRole("link", { name: "Categories", exact: true }).click();
  await page.getByRole("button", { name: "Add category" }).click();
  await page.getByLabel("Category name").fill(category);
  await page.getByRole("button", { name: "Save category" }).click();
  await expect(page.getByText(`${category} saved.`)).toBeVisible();
  await page.getByRole("link", { name: "Assets", exact: true }).click();
  await page.getByRole("link", { name: "Add asset" }).click();
  await page.getByLabel("Asset code", { exact: true }).fill(code);
  await page.getByLabel("Asset name").fill("Field laptop");
  await page
    .getByRole("combobox", { name: "Category", exact: true })
    .selectOption({ label: category });
  await page
    .getByRole("combobox", { name: "Condition", exact: true })
    .selectOption("good");
  await page.getByRole("button", { name: "Save asset" }).click();
  await expect(
    page.getByRole("heading", { name: "Field laptop" }),
  ).toBeVisible();
  const assetUrl = page.url();

  await page.getByRole("button", { name: "Assign asset", exact: true }).click();
  await page.getByRole("searchbox", { name: "Search recipient" }).fill(unique);
  await page
    .getByRole("combobox", { name: "Recipient", exact: true })
    .selectOption({ label: `000-${unique} ${name}` });
  await page.getByLabel("Expected return date").fill("2033-02-15");
  await page.getByRole("button", { name: "Assign asset", exact: true }).click();
  await expect(
    page.getByText("Asset assigned.", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name, exact: true }).first(),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Assign asset", exact: true }),
  ).toHaveCount(0);
  // A second client can still submit a duplicate outside the disabled UI.
  expect(
    await page.evaluate(
      async ({ code }) => {
        const session = await (await fetch("/api/v1/auth/me")).json();
        const active = await (
          await fetch(
            `/api/v1/allocations?asset_id=${location.pathname.split("/").at(-1)}`,
          )
        ).json();
        const entry = active.items[0];
        if (entry.asset_code !== code) return "";
        const response = await fetch("/api/v1/allocations", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": session.csrf_token,
          },
          body: JSON.stringify({
            action: "assign",
            asset_id: entry.asset_id,
            person_id: entry.person_id,
            version: entry.asset_version,
            date: entry.assigned_at,
          }),
        });
        return (await response.json()).detail.code;
      },
      { code },
    ),
  ).toBe("already_allocated");
  await page.getByRole("link", { name, exact: true }).first().click();
  await expect(
    page.getByRole("link", { name: new RegExp(code) }),
  ).toBeVisible();
  const screens = process.env.NEXUS_E2E_SCREENSHOTS;
  if (screens)
    await page.screenshot({
      path: `${screens}/people-current-assets.png`,
      fullPage: true,
    });
  await page.getByRole("link", { name: new RegExp(code) }).click();
  await page
    .getByRole("button", { name: "Transfer asset", exact: true })
    .click();
  await page.getByRole("searchbox", { name: "Search recipient" }).fill(unique);
  await page
    .getByRole("combobox", { name: "Recipient", exact: true })
    .selectOption({ label: `001-${unique} ${receiver}` });
  await page
    .getByRole("button", { name: "Transfer asset", exact: true })
    .click();
  await expect(
    page.getByText("Asset transferred.", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: receiver, exact: true }).first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Return asset", exact: true }).click();
  await page
    .getByRole("combobox", { name: "Return condition", exact: true })
    .selectOption("damaged");
  await page
    .getByRole("combobox", { name: "Resulting status", exact: true })
    .selectOption("maintenance");
  await page.getByRole("button", { name: "Return asset", exact: true }).click();
  await expect(
    page.getByText("Asset returned.", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Show allocation history" }).click();
  const history = page.getByRole("region", {
    name: "Allocation history table",
  });
  await expect(
    history.getByRole("cell", { name: "Transferred", exact: true }),
  ).toBeVisible();
  await expect(
    history.getByRole("cell", { name: "Returned", exact: true }),
  ).toBeVisible();
  if (screens)
    await page.screenshot({
      path: `${screens}/asset-allocation-history.png`,
      fullPage: true,
    });

  await page.getByRole("link", { name: "People", exact: true }).click();
  await page.getByRole("link", { name: "Import people" }).click();
  await page.getByLabel("Spreadsheet").setInputFiles({
    name: "synthetic-people.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      `Person code,Full name,Department\n002-${unique},Synthetic import,Field services ${unique}\n`,
    ),
  });
  await page.getByRole("button", { name: "Upload spreadsheet" }).click();
  await page.getByRole("button", { name: "Read columns" }).click();
  await page.getByRole("button", { name: "Validate preview" }).click();
  await expect(
    page.getByRole("cell", { name: "New person", exact: true }),
  ).toBeVisible();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Apply import" }).click();
  await expect(
    page.getByRole("cell", { name: "Created", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "View people directory" }).click();
  await page.getByRole("searchbox", { name: "Search people" }).fill(unique);
  await expect(
    page.getByRole("link", { name: `002-${unique}`, exact: true }),
  ).toBeVisible();
  await expect(page.getByText("3 records", { exact: true })).toBeVisible();
  if (screens)
    await page.screenshot({
      path: `${screens}/people-directory.png`,
      fullPage: true,
    });
  if (process.env.NEXUS_E2E_AXE) {
    await page.evaluate(await readFile(process.env.NEXUS_E2E_AXE, "utf8"));
    const result = await page.evaluate(async () => {
      const axe = (
        window as unknown as {
          axe: { run: () => Promise<{ violations: { id: string }[] }> };
        }
      ).axe;
      return (await axe.run()).violations.map((item) => item.id);
    });
    expect(result).toEqual([]);
  }

  await page.getByRole("link", { name: "Allocation reports" }).click();
  await page
    .getByRole("combobox", { name: "Report", exact: true })
    .selectOption("returned");
  await page
    .getByRole("combobox", { name: "Format", exact: true })
    .selectOption("csv");
  const downloading = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Download allocation report" })
    .click();
  const report = await downloading;
  const contents = await readFile((await report.path())!, "utf8");
  expect(contents).toContain(code);
  expect(contents).toContain(receiver);
  expect(contents).toContain("damaged");
  if (process.env.NEXUS_E2E_RESTART) {
    execFileSync(process.env.NEXUS_E2E_RESTART, {
      timeout: 90_000,
      stdio: "pipe",
    });
    await page.goto(assetUrl);
    await page.getByRole("button", { name: "Show allocation history" }).click();
    await expect(
      page
        .getByRole("region", { name: "Allocation history table" })
        .getByText(receiver),
    ).toBeVisible();
    await page.goto(personRoutes[0]);
    await expect(page.getByRole("heading", { name })).toBeVisible();
  }
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  expect(errors.filter((error) => !error.includes("409"))).toEqual([]);
  expect(external).toEqual([]);
});

test("previews and applies reviewed bulk assignments and returns", async ({
  page,
}) => {
  page.setDefaultTimeout(10_000);
  const account = credentials();
  const suffix = Date.now().toString();
  await page.goto("/");
  await submitLogin(page, account.username, account.password);
  await expect(
    page.getByRole("heading", { name: "Assets", exact: true }),
  ).toBeVisible();
  const session = await (await page.request.get("/api/v1/auth/me")).json();
  async function create(path: string, data: object) {
    const response = await page.request.post(`/api/v1${path}`, {
      data,
      headers: {
        Origin: new URL(page.url()).origin,
        "X-CSRF-Token": session.csrf_token,
      },
    });
    expect(response.status()).toBe(201);
    return response.json();
  }
  const person = await create("/people", {
    person_code: `BULK-${suffix}`,
    full_name: "Bulk holder",
  });
  const group = await create("/categories", { name: `Bulk assets ${suffix}` });
  const codes = [`BULK-A-${suffix}`, `BULK-B-${suffix}`];
  for (const code of codes)
    await create("/assets", {
      asset_code: code,
      name: "Bulk asset",
      category_id: group.id,
    });
  await page.goto(`/people/${person.id}`);
  await page.getByRole("button", { name: "Bulk assign" }).click();
  for (const code of codes) {
    const assetBox = page.getByRole("combobox", { name: "Asset", exact: true });
    await assetBox.fill(code);
    await page.getByRole("option", { name: new RegExp(code) }).click();
    await page.getByRole("button", { name: "Add to selection" }).click();
  }
  await page.getByRole("button", { name: "Preview allocation" }).click();
  await expect(
    page.getByRole("cell", { name: "Ready", exact: true }),
  ).toHaveCount(2);
  await page.getByRole("button", { name: "Confirm allocation" }).click();
  await expect(page.getByText("2 applied, 0 failed, 0 skipped.")).toBeVisible();
  await page.getByRole("button", { name: "Done", exact: true }).click();
  await page.getByRole("button", { name: "Bulk return" }).click();
  for (const code of codes) {
    await page
      .getByRole("searchbox", { name: "Search allocated assets", exact: true })
      .fill(code);
    await page
      .getByRole("combobox", { name: "Allocated asset", exact: true })
      .selectOption({ label: `${code} Bulk asset` });
    await page.getByRole("button", { name: "Add to selection" }).click();
  }
  await page
    .getByRole("combobox", { name: "Return condition" })
    .selectOption("good");
  await page
    .getByRole("combobox", { name: "Resulting status" })
    .selectOption("available");
  await page.getByRole("button", { name: "Preview allocation" }).click();
  await expect(
    page.getByRole("cell", { name: "Ready", exact: true }),
  ).toHaveCount(2);
  await page.getByRole("button", { name: "Confirm allocation" }).click();
  await expect(page.getByText("2 applied, 0 failed, 0 skipped.")).toBeVisible();
  await page.getByRole("button", { name: "Done", exact: true }).click();
  await expect(page.getByText("No allocations to show.")).toBeVisible();
});

test("supports initial allocation on registration, unassigned in-use assets, and bidirectional transfers", async ({
  page,
}) => {
  test.setTimeout(120_000);
  page.setDefaultTimeout(10_000);
  const account = credentials();
  const suffix = Date.now().toString(36);
  const locationName = `Lab-${suffix}`;
  const categoryName = `Workstations-${suffix}`;
  const holderName = `Holder-${suffix}`;
  const nextName = `Next-${suffix}`;
  const regCode = `REG-${suffix}`;
  const sharedCode = `UT-CPU-${suffix}`;

  await page.goto("/");
  await submitLogin(page, account.username, account.password);
  await expect(
    page.getByRole("heading", { name: "Assets", exact: true }),
  ).toBeVisible();

  const session = await (await page.request.get("/api/v1/auth/me")).json();
  async function apiPost(path: string, data: object) {
    const response = await page.request.post(`/api/v1${path}`, {
      data,
      headers: {
        Origin: new URL(page.url()).origin,
        "X-CSRF-Token": session.csrf_token,
      },
    });
    expect(response.status()).toBe(201);
    return response.json();
  }

  await apiPost("/people/references/locations", { name: locationName });
  const category = await apiPost("/categories", { name: categoryName });
  await apiPost("/people", {
    person_code: `H-${suffix}`,
    full_name: holderName,
  });
  const nextHolder = await apiPost("/people", {
    person_code: `N-${suffix}`,
    full_name: nextName,
  });
  // Seed 26 extra available assets so the shared asset sits outside the first 25 results
  for (let i = 0; i < 26; i++) {
    await apiPost("/assets", {
      asset_code: `ZFILL-${suffix}-${i}`,
      name: `Filler ${i}`,
      category_id: category.id,
    });
  }
  await apiPost("/assets", {
    asset_code: sharedCode,
    name: "Shared OptiPlex",
    category_id: category.id,
    status: "in_use",
    condition: "good",
  });
  await apiPost("/assets", {
    asset_code: `DISP-${suffix}`,
    name: "Disposed unit",
    category_id: category.id,
    status: "disposed",
  });
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Assets", exact: true }),
  ).toBeVisible();

  // 1. Register an individual asset with physical location and initial employee assignment
  await page.getByRole("link", { name: "Add asset" }).click();
  await page.getByLabel("Asset code", { exact: true }).fill(regCode);
  await page.getByLabel("Asset name").fill("Registered Laptop");
  await page
    .getByRole("combobox", { name: "Category", exact: true })
    .selectOption({ label: categoryName });
  await page
    .getByRole("combobox", { name: "Condition", exact: true })
    .selectOption("good");
  await page
    .getByRole("searchbox", { name: "Search physical location" })
    .fill(locationName);
  await page
    .getByRole("combobox", { name: "Physical location", exact: true })
    .selectOption({ label: locationName });
  await page
    .getByRole("searchbox", { name: "Search assign to employee" })
    .fill(holderName);
  await page
    .getByRole("combobox", { name: "Assign to employee", exact: true })
    .selectOption({ label: `H-${suffix} ${holderName}` });
  await page.getByRole("button", { name: "Save asset" }).click();
  await expect(
    page.getByRole("heading", { name: "Registered Laptop" }),
  ).toBeVisible();
  await expect(page.getByText(locationName, { exact: true })).toBeVisible();
  await expect(
    page.getByRole("link", { name: holderName, exact: true }).first(),
  ).toBeVisible();

  // 2. Navigate to holder profile, verify asset appears, assign the unassigned in_use asset via searchable selector
  await page
    .getByRole("link", { name: holderName, exact: true })
    .first()
    .click();
  await expect(
    page.getByRole("link", { name: new RegExp(regCode) }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Assign asset", exact: true }).click();
  const assetCombobox = page.getByRole("combobox", {
    name: "Asset",
    exact: true,
  });
  const dateInput = page.getByLabel("Assignment date");
  const boxA = await assetCombobox.boundingBox();
  const boxB = await dateInput.boundingBox();
  expect(boxA && boxB && boxA.y + boxA.height <= boxB.y + 1).toBeTruthy();
  await assetCombobox.fill(sharedCode);
  await page.getByRole("option", { name: new RegExp(sharedCode) }).click();
  await page.getByRole("button", { name: "Assign asset", exact: true }).click();
  await expect(
    page.getByText("Asset assigned.", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: new RegExp(sharedCode) }),
  ).toBeVisible();

  // 3. Transfer directly from employee profile to nextHolder, then verify and return
  const sharedRow = page.locator("tr", { hasText: sharedCode });
  await sharedRow.getByRole("button", { name: "Transfer" }).click();
  await page
    .getByRole("searchbox", { name: "Search recipient" })
    .fill(nextName);
  await page
    .getByRole("combobox", { name: "Recipient", exact: true })
    .selectOption({ label: `N-${suffix} ${nextName}` });
  await page
    .getByRole("button", { name: "Transfer asset", exact: true })
    .click();
  await expect(
    page.getByText("Asset transferred.", { exact: true }),
  ).toBeVisible();
  await expect(page.locator("tr", { hasText: sharedCode })).toHaveCount(0);

  await page.goto(`/people/${nextHolder.id}`);
  const nextRow = page.locator("tr", { hasText: sharedCode });
  await expect(nextRow).toBeVisible();
  await nextRow.getByRole("button", { name: "Return" }).click();
  await page
    .getByRole("combobox", { name: "Return condition", exact: true })
    .selectOption("good");
  await page
    .getByRole("combobox", { name: "Resulting status", exact: true })
    .selectOption("available");
  await page.getByRole("button", { name: "Return asset", exact: true }).click();
  await expect(
    page.getByText("Asset returned.", { exact: true }),
  ).toBeVisible();
  await expect(page.locator("tr", { hasText: sharedCode })).toHaveCount(0);

  // 4. Verify ineligible asset explanation and explicit transfer via AssetSelector on Employee profile
  await page.getByRole("button", { name: "Assign asset", exact: true }).click();
  const nextCombobox = page.getByRole("combobox", {
    name: "Asset",
    exact: true,
  });
  await nextCombobox.fill(`DISP-${suffix}`);
  const disposedOption = page.getByRole("option", {
    name: new RegExp(`DISP-${suffix}`),
  });
  await expect(disposedOption).toHaveAttribute("aria-disabled", "true");
  await expect(disposedOption).toContainText("Status is Disposed.");
  await disposedOption.click({ force: true });
  await expect(
    page.getByText(
      new RegExp(`DISP-${suffix} cannot be assigned: Status is Disposed`),
    ),
  ).toBeVisible();
  await nextCombobox.fill(regCode);
  await page.getByRole("option", { name: new RegExp(regCode) }).click();
  await expect(
    page.getByText(
      new RegExp(`Explicit transfer: currently held by ${holderName}`),
    ),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Transfer asset", exact: true })
    .click();
  await expect(
    page.getByText("Asset transferred.", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: new RegExp(regCode) }),
  ).toBeVisible();
});
