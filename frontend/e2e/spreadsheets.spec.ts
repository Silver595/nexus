import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "playwright/test";
import type { Page } from "playwright/test";
import { credentials, submitLogin } from "./auth-fixture";

const backend = fileURLToPath(new URL("../../backend/", import.meta.url));

async function audit(page: Page) {
  if (!process.env.NEXUS_E2E_AXE) return;
  await page.evaluate(readFileSync(process.env.NEXUS_E2E_AXE, "utf8"));
  const violations = await page.evaluate(async () => {
    const axe = (
      window as unknown as {
        axe: { run: () => Promise<{ violations: { id: string }[] }> };
      }
    ).axe;
    return (await axe.run()).violations.map((item) => item.id);
  });
  expect(violations).toEqual([]);
}

test("imports a worksheet, approves an update, exports, reports errors and survives restart", async ({
  page,
}) => {
  test.setTimeout(120_000);
  page.setDefaultTimeout(8_000);
  const { username, password } = credentials();
  const output = process.env.NEXUS_E2E_SCREENSHOTS;
  const unique = String(Date.now());
  const code = `FILE-${unique}`;
  const category = `Import laptops ${unique.slice(-6)}`;
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (
      message.type() === "error" &&
      !message.location().url.endsWith("/api/v1/auth/me")
    )
      errors.push(message.text());
  });

  await page.goto("/");
  await submitLogin(page, username, password);
  await page.getByRole("link", { name: "Categories" }).click();
  await page.getByRole("button", { name: "Add category" }).click();
  await page.getByRole("textbox", { name: "Category name" }).fill(category);
  await page
    .getByRole("combobox", { name: "Specification profile" })
    .selectOption("computer");
  await page.getByRole("button", { name: "Save category" }).click();
  await expect(page.getByRole("status")).toHaveText(`${category} saved.`);
  await page.getByRole("link", { name: "Assets", exact: true }).click();
  await page.getByRole("link", { name: "Import", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Import assets" }),
  ).toBeVisible();
  await audit(page);
  const template = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download XLSX template" }).click();
  const templatePath = await (await template).path();
  expect(readFileSync(templatePath).subarray(0, 2).toString()).toBe("PK");

  const workbook = execFileSync(
    "uv",
    [
      "run",
      "--locked",
      "python",
      "-c",
      `
import io, sys
from openpyxl import Workbook
book = Workbook()
book.active.title = "Cover"
book.active.append(["Synthetic verification file"])
sheet = book.create_sheet("Equipment")
sheet.append(["Year-end inventory"])
sheet.append([])
sheet.append(["Reference", "Asset name", "Category", "Serial number", "RAM (GB)"])
sheet.append([sys.argv[1], "Field workstation", sys.argv[2], "000047", 16])
sheet.append([sys.argv[1], "Duplicate reference", sys.argv[2], "000048", 8])
out = io.BytesIO()
book.save(out)
sys.stdout.buffer.write(out.getvalue())
`,
      code,
      category,
    ],
    { cwd: backend },
  );
  await page.getByLabel("Spreadsheet", { exact: true }).setInputFiles({
    name: `inventory-${unique}.xlsx`,
    mimeType:
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    buffer: workbook,
  });
  await page.getByRole("button", { name: "Upload spreadsheet" }).click();
  await expect(
    page.getByRole("heading", { name: `inventory-${unique}.xlsx` }),
  ).toBeVisible();
  await page
    .getByRole("combobox", { name: "Worksheet", exact: true })
    .selectOption("Equipment");
  await expect(
    page.getByRole("spinbutton", { name: "Header row" }),
  ).toHaveValue("3");
  await page.getByRole("button", { name: "Read columns" }).click();
  await page
    .getByRole("combobox", { name: "Map column 1", exact: true })
    .selectOption("asset_code");
  await expect(
    page.getByRole("combobox", { name: "Map column 5", exact: true }),
  ).toHaveValue("spec.ram_gb");
  await audit(page);
  if (output)
    await page.screenshot({
      path: `${output}/nexus-column-mapping.png`,
      fullPage: true,
    });
  await page.getByRole("button", { name: "Validate preview" }).click();
  await expect(
    page.getByRole("cell", { name: "Conflict", exact: true }),
  ).toHaveCount(2);
  await page.getByRole("checkbox", { name: "Skip row 5" }).check();
  await expect(
    page.getByRole("button", { name: "Apply import", exact: true }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "Revalidate preview" }).click();
  await expect(
    page.getByRole("cell", { name: "New asset", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "Skipped", exact: true }),
  ).toBeVisible();
  await audit(page);
  if (output)
    await page.screenshot({
      path: `${output}/nexus-import-preview.png`,
      fullPage: true,
    });
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Apply import", exact: true }).click();
  await expect(
    page.getByText("Import complete", { exact: true }),
  ).toBeVisible();
  const report = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download error report" }).click();
  expect(readFileSync(await (await report).path(), "utf8")).toContain(
    "Equipment,5,",
  );
  await page.getByRole("link", { name: "View asset inventory" }).click();
  await page.getByLabel("Search assets").fill(code);
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByRole("link", { name: code })).toBeVisible();
  const imported = page.getByRole("row").filter({
    has: page.getByRole("link", { name: code, exact: true }),
  });
  await expect(
    imported.getByRole("cell", { name: "000047", exact: true }),
  ).toBeVisible();

  await page.getByRole("link", { name: "Import", exact: true }).click();
  await page.getByLabel("Spreadsheet", { exact: true }).setInputFiles({
    name: `updates-${unique}.csv`,
    mimeType: "text/csv",
    buffer: Buffer.from(
      `Asset code,Asset name,RAM (GB)\n${code},Field workstation updated,32\n`,
    ),
  });
  await page.getByRole("button", { name: "Upload spreadsheet" }).click();
  await page.getByRole("button", { name: "Read columns" }).click();
  await page.getByRole("button", { name: "Validate preview" }).click();
  await page.getByText("Before and after", { exact: true }).click();
  await expect(
    page.getByText("Before: Field workstation", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("After: Field workstation updated", { exact: true }),
  ).toBeVisible();
  if (output)
    await page.screenshot({
      path: `${output}/nexus-import-update.png`,
      fullPage: true,
    });
  await page
    .getByRole("checkbox", { name: "Approve 1 existing asset updates" })
    .check();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Apply import", exact: true }).click();
  await expect(
    page.getByText("Import complete", { exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "View asset inventory" }).click();
  await page.getByLabel("Search assets").fill(code);
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(
    imported.getByRole("cell", {
      name: "Field workstation updated",
      exact: true,
    }),
  ).toBeVisible();

  await page.getByRole("link", { name: "Export", exact: true }).click();
  await expect(
    page.getByRole("combobox", { name: "Assets to export" }),
  ).toHaveValue("filtered");
  const exportEvent = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download export" }).click();
  const exportPath = await (await exportEvent).path();
  execFileSync(
    "uv",
    [
      "run",
      "--locked",
      "python",
      "-c",
      `
import sys
from openpyxl import load_workbook
with open(sys.argv[1], "rb") as file:
    sheet = load_workbook(file).active
    rows = list(sheet.values)
    assert len(rows) == 2
    row = dict(zip(rows[0], rows[1]))
    assert row["Asset code"] == sys.argv[2]
    assert row["Asset name"] == "Field workstation updated"
    assert row["Serial number 1"] == "000047"
    assert row["Spec: RAM (GB)"] == 32
`,
      exportPath,
      code,
    ],
    { cwd: backend },
  );
  await page.getByRole("link", { name: "Back to assets" }).click();
  await page.getByRole("link", { name: "Import", exact: true }).click();
  await expect(
    page.getByRole("link", { name: `inventory-${unique}.xlsx` }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: `updates-${unique}.csv` }),
  ).toBeVisible();
  if (process.env.NEXUS_E2E_RESTART) {
    execFileSync(process.env.NEXUS_E2E_RESTART, {
      timeout: 60_000,
      stdio: "ignore",
    });
    await page.reload();
    await expect(
      page.getByRole("link", { name: `updates-${unique}.csv` }),
    ).toBeVisible();
    await page.getByRole("link", { name: "Back to assets" }).click();
    await page.getByLabel("Search assets").fill(code);
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await expect(
      imported.getByRole("cell", {
        name: "Field workstation updated",
        exact: true,
      }),
    ).toBeVisible();
  }
  expect(errors).toEqual([]);
});
