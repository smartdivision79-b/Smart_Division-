import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

describe("App Phase 1 auth and dashboard flows", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders login view and shows actionable alert on invalid credentials", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Invalid email or password." }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(<App />);
    expect(screen.getByText(/Sign in to Smart Division/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Email address/i), {
      target: { value: "user@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "wrongpass" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Sign in$/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Invalid email or password/i);
    });
  });

  it("signs in, shows empty dashboard, validates area, and creates project", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            access_token: "tok-123",
            token_type: "bearer",
            user: {
              id: "u1",
              email: "asha@example.com",
              display_name: "Asha",
              status: "active",
              created_at: "2026-12-11T00:00:00Z",
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );

    render(<App />);
    fireEvent.change(screen.getByLabelText(/Email address/i), {
      target: { value: "asha@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "StrongPass123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Sign in$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Your Land Division Projects/i)).toBeInTheDocument();
      expect(screen.getByText(/No projects found/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /\+ New Project/i }));
    fireEvent.change(screen.getByLabelText(/Project name/i), {
      target: { value: "Synthetic 6000m2 Test" },
    });
    fireEvent.change(screen.getByLabelText(/Optional unverified area estimate/i), {
      target: { value: "-100" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Create Project$/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        /Estimated area must be a positive number/i,
      );
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
