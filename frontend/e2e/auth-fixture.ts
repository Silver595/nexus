import { env } from "node:process";
import type { Page } from "playwright/test";

export function credentials() {
  const username = env.NEXUS_E2E_USERNAME;
  const password = env.NEXUS_E2E_PASSWORD;
  if (!username || !password) {
    throw new Error(
      "Set NEXUS_E2E_USERNAME and NEXUS_E2E_PASSWORD for an isolated database.",
    );
  }
  return { username, password };
}

export async function submitLogin(
  page: Page,
  username: string,
  password: string,
) {
  await page.getByLabel("Username", { exact: true }).fill(username);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}
