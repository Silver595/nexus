import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { env } from "node:process";
import { fileURLToPath } from "node:url";
import type { Page } from "playwright/test";

const backend = fileURLToPath(new URL("../../backend/", import.meta.url));
const venvPython =
  process.platform === "win32"
    ? fileURLToPath(
        new URL("../../backend/.venv/Scripts/python.exe", import.meta.url),
      )
    : fileURLToPath(new URL("../../backend/.venv/bin/python", import.meta.url));

export function runBackendPython(script: string, args: string[]) {
  const explicit = env.NEXUS_PYTHON;
  if (explicit) {
    return execFileSync(explicit, ["-c", script, ...args], { cwd: backend });
  }
  if (existsSync(venvPython)) {
    return execFileSync(venvPython, ["-c", script, ...args], { cwd: backend });
  }
  return execFileSync(
    "uv",
    ["run", "--locked", "python", "-c", script, ...args],
    {
      cwd: backend,
    },
  );
}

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
