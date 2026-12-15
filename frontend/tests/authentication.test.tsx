// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../src/auth/App";

const session = {
  username: "synthetic",
  csrf_token: "synthetic-csrf",
  expires_at: new Date(Date.now() + 3_600_000).toISOString(),
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function mount(path: string) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function loginForm() {
  const username = await screen.findByLabelText("Username");
  const password = screen.getByLabelText("Password");
  const button = screen.getByRole("button", { name: "Sign in" });
  return { username, password, button };
}

function completeForm(form: Awaited<ReturnType<typeof loginForm>>) {
  fireEvent.change(form.username, { target: { value: "synthetic" } });
  fireEvent.change(form.password, {
    target: { value: "synthetic test password" },
  });
  fireEvent.click(form.button);
}

it("validates the native login form and offers a password visibility toggle", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValue(new Response(null, { status: 401 }));
  vi.stubGlobal("fetch", fetcher);
  mount("/");
  const form = await loginForm();
  expect((form.username as HTMLInputElement).validity.valueMissing).toBe(true);
  expect((form.password as HTMLInputElement).validity.valueMissing).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Show password" }));
  expect(form.password.getAttribute("type")).toBe("text");
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("keeps protected navigation at sign-in and shows a generic login error", async () => {
  const fetcher = vi
    .fn()
    .mockImplementation(async () => new Response(null, { status: 401 }));
  vi.stubGlobal("fetch", fetcher);
  mount("/account/password");
  completeForm(await loginForm());
  await screen.findByText("Invalid username or password.");
  expect(screen.queryByRole("heading", { name: "Assets" })).toBeNull();
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
    "/api/v1/auth/me",
    "/api/v1/auth/login",
  ]);
});

it("waits for backend confirmation, avoids a second session check, and signs out", async () => {
  const fetcher = vi.fn(async (url: string) => {
    if (url.endsWith("/me")) return new Response(null, { status: 401 });
    if (url.endsWith("/login")) return Response.json(session);
    if (url.endsWith("/logout")) return new Response(null, { status: 204 });
    return Response.json({ items: [], total: 0, limit: 50, offset: 0 });
  });
  vi.stubGlobal("fetch", fetcher);
  mount("/");
  completeForm(await loginForm());
  await screen.findByText("No assets match this view.");
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  await loginForm();
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
    "/api/v1/auth/me",
    "/api/v1/auth/login",
    "/api/v1/categories?limit=200&offset=0",
    "/api/v1/assets?",
    "/api/v1/auth/logout",
  ]);
});

it("returns an expired session to sign-in", async () => {
  const expired = {
    ...session,
    expires_at: new Date(Date.now() - 1000).toISOString(),
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      Response.json(url.endsWith("/me") ? expired : { status: "ok" }),
    ),
  );
  mount("/account/password");
  await loginForm();
  await waitFor(() =>
    expect(screen.getByRole("status").textContent).toBe(
      "Your session ended. Sign in again.",
    ),
  );
});
