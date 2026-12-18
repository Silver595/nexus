import { expect, test } from "playwright/test";
import { credentials, runBackendPython, submitLogin } from "./auth-fixture";

test("reviews two selected worksheets and reconciles a duplicate register", async ({
  page,
}) => {
  test.setTimeout(90_000);
  const { username, password } = credentials();
  const suffix = Date.now().toString().slice(-8);
  const category = `Synthetic devices ${suffix}`;
  const code = `INV-${suffix}`;
  await page.goto("/");
  await submitLogin(page, username, password);
  await page.getByRole("heading", { name: "Assets", exact: true }).waitFor();
  const csrf = await page.evaluate(
    async () =>
      (await (await fetch("/api/v1/auth/me")).json()).csrf_token as string,
  );
  const headers = { Origin: new URL(page.url()).origin, "X-CSRF-Token": csrf };
  const created = await page.request.post("/api/v1/categories", {
    headers,
    data: { name: category },
  });
  expect(created.status()).toBe(201);
  const definition = await created.json();
  const field = await page.request.post(
    `/api/v1/categories/${definition.id}/fields`,
    {
      headers,
      data: {
        revision: definition.definition_revision,
        label: "Rated power",
        key: "rated_power",
        kind: "decimal",
        required: true,
      },
    },
  );
  expect(field.status()).toBe(201);

  const workbook = runBackendPython(
    `
import io, sys
from openpyxl import Workbook
code, category = sys.argv[1:]
book = Workbook()
register = book.active
register.title = 'Register'
register.append(['Synthetic equipment register'])
register.append(['Asset code','Asset name','Category','Asset Seriel Number','Rated power','Accounting note'])
register.append([code,'Verified device',category,'0047','1.234567','Informational'])
copy = book.create_sheet('Comparison')
copy.append(['Category','Asset code','Asset name','Rated power'])
copy.append([category,code,'Disputed device','1.234567'])
copy.append([category,code+'-B','Second device','2.000000'])
book.create_sheet('Historical').append(['Prior inventory summary'])
result = io.BytesIO()
book.save(result)
sys.stdout.buffer.write(result.getvalue())`,
    [code, category],
  );

  await page.getByRole("link", { name: "Import", exact: true }).click();
  await page.getByLabel("Spreadsheet", { exact: true }).setInputFiles({
    name: `register-${suffix}.xlsx`,
    mimeType:
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    buffer: workbook,
  });
  await page.getByRole("button", { name: "Upload spreadsheet" }).click();
  await page.getByRole("button", { name: "Read columns" }).click();
  await expect(
    page.getByRole("combobox", { name: "Map column 4" }),
  ).toHaveValue("serial");
  await expect(
    page.getByRole("combobox", { name: "Map column 5" }),
  ).toHaveValue("field.rated_power");
  await page
    .getByRole("combobox", { name: "Map column 6" })
    .selectOption("__exclude");
  await page.getByText("Mapping presets", { exact: true }).click();
  await page.getByLabel("Preset name").fill(`Register ${suffix}`);
  await page.getByRole("button", { name: "Save preset", exact: true }).click();
  await expect(page.getByText("Mapping preset saved.")).toBeVisible();
  await page.getByRole("checkbox", { name: "Comparison", exact: true }).check();
  await page
    .getByRole("combobox", { name: "Worksheet", exact: true })
    .selectOption("Comparison");
  await page.getByRole("button", { name: "Read columns" }).click();
  await expect(
    page.getByRole("combobox", { name: "Map column 1" }),
  ).toHaveValue("category_id");
  await page.getByRole("button", { name: "Validate preview" }).click();
  await expect(
    page.getByRole("cell", { name: "Conflict", exact: true }),
  ).toHaveCount(2);
  await page
    .getByRole("combobox", { name: "Source worksheet" })
    .selectOption("Comparison");
  const disputed = page.getByRole("row").filter({ hasText: "Comparison · 2" });
  await disputed.getByText("Before and after").click();
  await expect(disputed.getByText("After: Disputed device")).toBeVisible();
  await disputed.getByRole("checkbox", { name: "Skip row 2" }).check();
  await page.getByRole("button", { name: "Revalidate preview" }).click();
  await expect(
    page.getByRole("cell", { name: "Skipped", exact: true }),
  ).toBeVisible();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Apply import" }).click();
  await expect(
    page.getByText("Import complete", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "Created", exact: true }),
  ).toHaveCount(1);
  const inventory = await page.request.get(`/api/v1/assets?q=${code}`);
  expect((await inventory.json()).total).toBe(2);
});
