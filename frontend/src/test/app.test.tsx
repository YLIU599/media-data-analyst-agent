import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("App", () => {
  it("removes a recent run the server no longer has and says why", async () => {
    localStorage.setItem("mdaa.recentRuns", JSON.stringify([{ run_id: "gone123", label: "Old question", mode: "agent" }]));
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/v2/sources") return json([]);
      if (url === "/api/v2/analyses/gone123") return json({ error: { code: "not_found", message: "No analysis run gone123.", retryable: false, issues: [] } }, 404);
      throw new Error(`unexpected request ${url}`);
    });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
        <App />
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: /Old question/ }));
    await waitFor(() => expect(screen.getByText(/no longer stored/)).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /Old question/ })).not.toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem("mdaa.recentRuns") ?? "[]")).toEqual([]);
  });
});
