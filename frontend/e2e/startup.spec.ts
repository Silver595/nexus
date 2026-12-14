import { expect, test } from "playwright/test";
import { credentials, submitLogin } from "./auth-fixture";

test("the production frontend and migrated database report ready", async ({
  page,
  request,
}) => {
  const browserErrors: string[] = [];
  const pageRequests: string[] = [];
  page.on("pageerror", (error) => browserErrors.push(error.message));
  page.on("console", (message) => {
    if (
      message.type() === "error" &&
      !message.location().url.endsWith("/api/v1/auth/me")
    ) {
      browserErrors.push(message.text());
    }
  });
  page.on("request", (request) => pageRequests.push(request.url()));
  page.on("requestfailed", (request) => browserErrors.push(request.url()));
  page.on("response", (response) => {
    const initialUnauthorized =
      response.status() === 401 && response.url().endsWith("/api/v1/auth/me");
    if (response.status() >= 400 && !initialUnauthorized) {
      browserErrors.push(`${response.status()} ${response.url()}`);
    }
  });

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "NEXUS" })).toBeVisible();
  const { username, password } = credentials();
  await submitLogin(page, username, password);
  await expect(page.getByRole("status")).toHaveText("Service ready.");
  await expect(page.locator("html")).toHaveCSS(
    "background-color",
    "rgb(247, 247, 244)",
  );
  await expect(page.getByRole("heading", { name: "NEXUS" })).toHaveCSS(
    "color",
    "rgb(48, 53, 47)",
  );

  const readiness = await request.get("/health/ready");
  expect(readiness.ok()).toBe(true);
  expect(await readiness.json()).toEqual({ status: "ok" });
  const loadedWeights = await page.evaluate(async () => {
    await document.fonts.ready;
    return [...document.fonts]
      .filter(
        (face) =>
          face.family.replaceAll('"', "") === "IBM Plex Mono" &&
          face.status === "loaded",
      )
      .map((face) => face.weight)
      .sort();
  });
  expect(loadedWeights).toEqual(["400", "500"]);
  expect(browserErrors).toEqual([]);

  const origin = new URL(page.url()).origin;
  const paths = pageRequests.map((address) => {
    const url = new URL(address);
    expect(url.origin).toBe(origin);
    return url.pathname;
  });
  expect(paths).toHaveLength(8);
  expect(paths).toEqual(
    expect.arrayContaining([
      "/",
      expect.stringMatching(/^\/assets\/IBMPlexMono-Medium-[\w-]+\.woff2$/),
      expect.stringMatching(/^\/assets\/IBMPlexMono-Regular-[\w-]+\.woff2$/),
      expect.stringMatching(/^\/assets\/index-[\w-]+\.css$/),
      expect.stringMatching(/^\/assets\/index-[\w-]+\.js$/),
      "/api/v1/auth/me",
      "/api/v1/auth/login",
      "/health/ready",
    ]),
  );
});
