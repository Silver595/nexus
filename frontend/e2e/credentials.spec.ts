import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "playwright/test";
import { credentials, submitLogin } from "./auth-fixture";

function runVaultControl(control: string, action: string) {
  if (control.endsWith(".py")) {
    const venv =
      process.platform === "win32"
        ? fileURLToPath(
            new URL("../../backend/.venv/Scripts/python.exe", import.meta.url),
          )
        : fileURLToPath(
            new URL("../../backend/.venv/bin/python", import.meta.url),
          );
    const py = process.env.NEXUS_PYTHON || (existsSync(venv) ? venv : "python");
    execFileSync(py, [control, action], { stdio: "ignore", timeout: 60_000 });
    return;
  }
  execFileSync(control, [action], { stdio: "ignore", timeout: 60_000 });
}

test("links, authorizes, replaces, archives and recovers synthetic credentials", async ({
  page,
  context,
}) => {
  test.skip(
    !process.env.NEXUS_E2E_VAULT_CONTROL,
    "Requires an isolated configured OpenBao instance",
  );
  test.setTimeout(120_000);
  const control = process.env.NEXUS_E2E_VAULT_CONTROL!;
  const account = credentials();
  const unique = Date.now().toString();
  const code = `VAULT-${unique}`;
  const category = `Vault equipment ${unique}`;
  const credential = `Workshop account ${unique.slice(-6)}`;
  const first = `SYNTHETIC-CREDENTIAL-${unique}`;
  const replacement = `${first}-replaced`;
  const screens = process.env.NEXUS_E2E_SCREENSHOTS;
  const errors: string[] = [];
  let requests = 0;
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("request", (request) => {
    if (new URL(request.url()).pathname.endsWith("/access")) requests++;
  });
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/");
  await submitLogin(page, account.username, account.password);

  await page.getByRole("link", { name: "Categories", exact: true }).click();
  await page.getByRole("button", { name: "Add category" }).click();
  await page.getByLabel("Category name").fill(category);
  await page.getByRole("button", { name: "Save category" }).click();
  await expect(page.getByRole("status")).toHaveText(`${category} saved.`);
  await page.getByRole("link", { name: "Assets", exact: true }).click();
  await page.getByRole("link", { name: "Add asset", exact: true }).click();
  await page.getByLabel("Asset code", { exact: true }).fill(code);
  await page.getByLabel("Asset name").fill("Vault verification workstation");
  await page
    .getByRole("combobox", { name: "Category", exact: true })
    .selectOption({ label: category });
  await page.getByRole("button", { name: "Save asset" }).click();
  await page.getByRole("link", { name: "Create linked credential" }).click();

  await expect(
    page.getByText("Vault Available", { exact: false }),
  ).toBeVisible();
  await page.getByLabel("Credential name").fill(credential);
  await page.getByLabel("Host or service").fill("workshop.example.test");
  await page.getByLabel("Expiry date").fill("2030-04-09");
  await page.getByLabel("Password", { exact: true }).fill(first);
  await page
    .getByRole("button", { name: "Save credential", exact: true })
    .click();
  await expect(page.getByRole("heading", { name: credential })).toBeVisible();
  const detail = page.url();
  await expect(
    page.getByRole("link", { name: new RegExp(code) }),
  ).toBeVisible();
  await expect(page.getByLabel("Masked secret")).toBeVisible();
  expect(requests).toBe(0);
  if (screens)
    await page.screenshot({
      path: `${screens}/credential-details.png`,
      fullPage: true,
    });

  await page.getByRole("button", { name: "Reveal Password" }).click();
  await page.getByLabel("Current password").fill(account.password);
  await page.getByRole("button", { name: "Confirm password" }).click();
  await expect(
    page.getByText("Password confirmed. Choose a field to access."),
  ).toBeVisible();
  expect(requests).toBe(1);
  await page.clock.install();
  const revealEvent = page.waitForResponse(
    (response) =>
      response.url().endsWith("/access") && response.status() === 200,
  );
  await page.getByRole("button", { name: "Reveal Password" }).click();
  expect((await revealEvent).headers()["cache-control"]).toBe("no-store");
  await expect(page.getByText(first, { exact: true })).toBeVisible();
  await page.clock.runFor(100);
  await page.clock.fastForward(20_001);
  await expect(page.getByLabel("Masked secret")).toBeVisible();
  await expect(page.getByText(first, { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Reveal Password" }).click();
  await page.getByRole("button", { name: "Hide Password" }).click();
  await expect(page.getByText(first, { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Copy Password" }).click();
  await expect(page.getByText("Copied to clipboard.")).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(first);
  await page.evaluate(() => navigator.clipboard.writeText(""));

  await page.getByRole("button", { name: "Replace stored values" }).click();
  await page.getByLabel("Password", { exact: true }).fill(replacement);
  await page
    .getByRole("button", { name: "Save stored values", exact: true })
    .click();
  await expect(page.getByText("Stored values updated.")).toBeVisible();
  await expect(
    page.getByText("Clipboard retrieval", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Replaced", { exact: true })).toBeVisible();
  await expect(page.getByText(replacement, { exact: true })).toHaveCount(0);
  if (screens)
    await page.screenshot({
      path: `${screens}/credential-activity.png`,
      fullPage: true,
    });

  page.once("dialog", (dialog) => dialog.accept());
  await page
    .getByRole("button", { name: "Archive credential", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Reveal Password" }),
  ).toBeDisabled();
  await page
    .getByRole("button", { name: "Restore credential", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Reveal Password" }),
  ).toBeEnabled();

  await page.getByRole("link", { name: "Back to credentials" }).click();
  await page
    .getByRole("searchbox", { name: "Search metadata" })
    .fill(credential);
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByRole("link", { name: credential })).toBeVisible();
  if (screens)
    await page.screenshot({
      path: `${screens}/credential-list.png`,
      fullPage: true,
    });
  runVaultControl(control, "seal");
  await page.getByRole("button", { name: "Refresh vault status" }).click();
  await expect(page.getByText("Vault Sealed", { exact: false })).toBeVisible();
  await page.getByRole("link", { name: credential }).click();
  await expect(
    page.getByRole("button", { name: "Reveal Password" }),
  ).toBeDisabled();

  await page.getByRole("link", { name: new RegExp(code) }).click();
  await expect(
    page.getByRole("heading", { name: "Vault verification workstation" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Edit asset" }).click();
  await page
    .getByLabel("Model", { exact: true })
    .fill("Available during unseal");
  await page.getByRole("button", { name: "Save asset" }).click();
  await expect(
    page.getByText("Available during unseal", { exact: true }),
  ).toBeVisible();
  runVaultControl(control, "restart");
  await page.goto(detail);
  await expect(
    page.getByText("Vault Available", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: new RegExp(code) }),
  ).toBeVisible();
  await expect(page.getByLabel("Masked secret")).toBeVisible();
  await page.getByRole("button", { name: "Reveal Password" }).click();
  if (await page.getByLabel("Current password").isVisible()) {
    await page.getByLabel("Current password").fill(account.password);
    await page.getByRole("button", { name: "Confirm password" }).click();
    await expect(
      page.getByText("Password confirmed. Choose a field to access."),
    ).toBeVisible();
    await page.getByRole("button", { name: "Reveal Password" }).click();
  }
  await expect(page.getByText(replacement, { exact: true })).toBeVisible();
  expect(
    await page.evaluate(
      ({ first, replacement }) => {
        const inventory =
          JSON.stringify(localStorage) +
          JSON.stringify(sessionStorage) +
          location.href;
        return inventory.includes(first) || inventory.includes(replacement);
      },
      { first, replacement },
    ),
  ).toBe(false);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByText(replacement, { exact: true })).toHaveCount(0);
  expect(errors).toEqual([]);
});
