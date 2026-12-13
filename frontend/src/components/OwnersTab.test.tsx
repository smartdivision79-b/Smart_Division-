import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OwnersTab } from "./workspace/OwnersTab";
import type { Owner, ProjectMember } from "../types/api";

const SAMPLE_OWNERS: Owner[] = [
  {
    id: "o1",
    project_id: "p1",
    user_id: "u1",
    display_name: "Owner A",
    contact_reference: "+91-9000000001",
    ownership_share: 25,
    preferred_plot_area_sqm: 1350,
    status: "active",
    created_at: "2026-12-11T00:00:00Z",
    updated_at: "2026-12-11T00:00:00Z",
    current_preferences: [],
  },
];

const SAMPLE_MEMBERS: ProjectMember[] = [
  {
    id: "m1",
    project_id: "p1",
    user_id: "u1",
    display_name: "Owner A",
    email: "a@example.com",
    role: "project_owner",
    is_required_approver: true,
    invitation_status: "active",
    created_at: "2026-12-11T00:00:00Z",
  },
];

describe("OwnersTab", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("prevents marking free-text special_notes as hard constraint and saves preference revision", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          owner_id: "o1",
          current_version: 1,
          current_preferences: [],
          history: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(
      <OwnersTab
        token="tok"
        projectId="p1"
        currentUserId="u1"
        currentUserRole="project_owner"
        unitSystem="metric"
        owners={SAMPLE_OWNERS}
        members={SAMPLE_MEMBERS}
        onRefresh={onRefresh}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Edit preferences/i }));

    const typeSelect = screen.getByLabelText(/Preference type/i);
    const hardCheckbox = screen.getByRole("checkbox");

    fireEvent.change(typeSelect, { target: { value: "special_notes" } });
    expect(hardCheckbox).toBeDisabled();

    fireEvent.change(typeSelect, { target: { value: "road_access" } });
    expect(hardCheckbox).not.toBeDisabled();
    fireEvent.click(hardCheckbox);
    fireEvent.click(screen.getByRole("button", { name: /\+ Add item/i }));
    fireEvent.click(screen.getByRole("button", { name: /Save Revision v1/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(onRefresh).toHaveBeenCalledTimes(1);
    });
  });

  it("submits multiple owners together", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify([]), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(
      <OwnersTab
        token="tok"
        projectId="p1"
        currentUserId="u1"
        currentUserRole="project_owner"
        unitSystem="metric"
        owners={SAMPLE_OWNERS}
        members={SAMPLE_MEMBERS}
        onRefresh={onRefresh}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Add multiple owners" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Owner 1 name" }), {
      target: { value: "Owner B" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Owner 2 name" }), {
      target: { value: "Owner C" },
    });
    fireEvent.change(screen.getAllByLabelText("Ownership share", { selector: "input" })[0], {
      target: { value: "60" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add 2 owners" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(onRefresh).toHaveBeenCalledTimes(1);
    });
    const [, options] = fetchMock.mock.calls[0];
    expect(fetchMock.mock.calls[0][0]).toContain("/projects/p1/owners/bulk");
    expect(JSON.parse(String(options?.body))).toMatchObject({
      owners: [
        { display_name: "Owner B", ownership_share: 60 },
        { display_name: "Owner C", ownership_share: null },
      ],
    });
  });
});
