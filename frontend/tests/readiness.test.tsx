// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Readiness } from "../src/Readiness";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it.each([
  new Response(null, { status: 503 }),
  Response.json({ status: "unexpected" }),
])(
  "reports readiness failures until a retry confirms the service is ready",
  async (failure) => {
    const fetchStatus = vi
      .fn()
      .mockResolvedValueOnce(failure)
      .mockResolvedValueOnce(Response.json({ status: "ok" }));
    vi.stubGlobal("fetch", fetchStatus);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <Readiness />
      </QueryClientProvider>,
    );

    expect(screen.getByRole("status").textContent).toBe("Checking connection…");
    const retry = await screen.findByRole("button", { name: "Check again" });
    expect(screen.getByRole("status").textContent).toBe("Service unavailable.");
    fireEvent.click(retry);

    await screen.findByText("Service ready.");
    expect(fetchStatus).toHaveBeenCalledTimes(2);
  },
);
