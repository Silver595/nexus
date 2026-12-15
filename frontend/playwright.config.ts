import { defineConfig } from "playwright/test";

export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  use: {
    baseURL: process.env.NEXUS_E2E_URL ?? "http://127.0.0.1:8080",
    browserName: "chromium",
    launchOptions: { chromiumSandbox: true },
  },
});
