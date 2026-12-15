import { expect, test } from "playwright/test";
import { credentials, submitLogin } from "./auth-fixture";

test("signs in, survives refresh, changes password, revokes sessions and signs out", async ({
  page,
  context,
}) => {
  const { username, password } = credentials();
  const replacement = password + " changed";
  const errors: string[] = [];
  const requests: URL[] = [];
  let logins = 0;
  page.on("request", (request) => {
    const url = new URL(request.url());
    requests.push(url);
    if (url.pathname === "/api/v1/auth/login") logins++;
  });
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    const allowed = ["/api/v1/auth/login", "/api/v1/auth/me"];
    if (!allowed.some((path) => message.location().url.endsWith(path))) {
      errors.push(message.text());
    }
  });

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await submitLogin(page, username, "intentionally incorrect");
  await expect(page.getByRole("alert")).toHaveText(
    "Invalid username or password.",
  );
  await submitLogin(page, username, password);
  await expect(
    page.getByRole("heading", { name: "Assets", exact: true }),
  ).toBeVisible();

  const cookie = (await context.cookies()).find(
    ({ name }) => name === "nexus_session",
  );
  expect(cookie).toMatchObject({
    domain: "127.0.0.1",
    httpOnly: true,
    secure: false,
    sameSite: "Strict",
    path: "/api/v1",
  });
  expect(await page.evaluate(() => document.cookie)).not.toContain(
    "nexus_session",
  );
  const inits = () =>
    requests.filter(({ pathname }) => pathname === "/api/v1/auth/me").length;
  const beforeReload = inits();
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Assets", exact: true }),
  ).toBeVisible();
  expect(inits()).toBe(beforeReload + 1);

  await page.getByRole("link", { name: "Change password" }).click();
  await page.getByLabel("Current password").fill(password);
  await page.getByLabel("New password", { exact: true }).fill(replacement);
  await page.getByLabel("Confirm new password").fill(replacement);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByRole("status")).toHaveText(
    "Password changed. Sign in again.",
  );
  expect(
    (await context.cookies()).find(({ name }) => name === "nexus_session"),
  ).toBeUndefined();
  expect(
    (
      await page.request.get("/api/v1/auth/me", {
        headers: { Cookie: `nexus_session=${cookie?.value}` },
      })
    ).status(),
  ).toBe(401);

  await submitLogin(page, username, replacement);
  await expect(
    page.getByRole("heading", { name: "Assets", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.goto("/account/password");
  await expect(page).toHaveURL(/\/sign-in$/);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  expect((await page.request.get("/api/v1/auth/me")).status()).toBe(401);

  // Restore the fixture for the foundation browser regression.
  await submitLogin(page, username, replacement);
  await page.getByRole("link", { name: "Change password" }).click();
  await page.getByLabel("Current password").fill(replacement);
  await page.getByLabel("New password", { exact: true }).fill(password);
  await page.getByLabel("Confirm new password").fill(password);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByRole("status")).toHaveText(
    "Password changed. Sign in again.",
  );
  expect(logins).toBe(4);
  expect(
    requests.every(({ origin }) => origin === new URL(page.url()).origin),
  ).toBe(true);
  expect(errors).toEqual([]);
});
