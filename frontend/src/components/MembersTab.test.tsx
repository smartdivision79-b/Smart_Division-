import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MembersTab } from "./workspace/MembersTab";
import { DashboardView } from "./DashboardView";
import type { ProjectMember } from "../types/api";

const SAMPLE_MEMBERS: ProjectMember[] = [
  {
    id: "m1",
    project_id: "p1",
    user_id: "u1",
    display_name: "Lead Admin",
    email: "admin@example.com",
    role: "project_owner",
    is_required_approver: true,
    invitation_status: "active",
    created_at: "2026-12-13T00:00:00Z",
  },
];

describe("Step 2 MembersTab and Pending Invitations", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("invites a surveyor with pending invitation status and displays permission guide", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          id: "m2",
          project_id: "p1",
          user_id: "u2",
          display_name: "Surveyor Arjun",
          email: "surveyor@example.com",
          role: "surveyor",
          is_required_approver: false,
          invitation_status: "invited",
          created_at: "2026-12-13T00:00:00Z",
        }),
        { status: 201, headers: { "Content-Type": "application/json" } },
      ),
    );
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(
      <MembersTab
        token="tok"
        projectId="p1"
        currentUserId="u1"
        currentUserRole="project_owner"
        members={SAMPLE_MEMBERS}
        onRefresh={onRefresh}
      />,
    );

    expect(screen.getByText(/Role Permissions Summary/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Participant email"), {
      target: { value: "surveyor@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Member role"), {
      target: { value: "surveyor" },
    });
    fireEvent.change(screen.getByLabelText("Invitation mode"), {
      target: { value: "invited" },
    });
    fireEvent.click(screen.getByRole("button", { name: /\+ Invite \/ Add/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(onRefresh).toHaveBeenCalledTimes(1);
    });
    const [, init] = fetchMock.mock.calls[0];
    expect(JSON.parse(String(init?.body))).toMatchObject({
      email: "surveyor@example.com",
      role: "surveyor",
      invitation_status: "invited",
    });
  });

  it("lets an invited user accept a pending project invitation from DashboardView", async () => {
    const invitedProject = {
      id: "p1",
      name: "Oakridge Estate",
      location: "Vijayawada",
      description: "Family partition",
      status: "draft",
      default_units: "metric",
      currency: "INR",
      allocation_mode: "equal_area",
      shared_area_policy: "deduct_shared_first",
      estimated_area_value: null,
      estimated_area_unit: null,
      estimated_area_sqm: null,
      estimated_area_is_unverified: true,
      created_by: "u1",
      created_at: "2026-12-13T00:00:00Z",
      updated_at: "2026-12-13T00:00:00Z",
      current_user_role: "participant",
      current_user_invitation_status: "invited",
      member_count: 2,
      owner_count: 1,
      required_approver_count: 1,
      next_action: "Add co-owners",
    };

    const activeProject = {
      ...invitedProject,
      current_user_invitation_status: "active",
    };

    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify([invitedProject]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(SAMPLE_MEMBERS[0]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify([activeProject]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );

    render(<DashboardView token="tok" unitSystem="metric" onOpenProject={vi.fn()} />);

    expect(await screen.findByText(/Invitation Pending/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Accept Invitation" }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Open Workspace" })).toBeInTheDocument();
    });
    expect(fetchMock.mock.calls[1][0]).toContain("/projects/p1/members/respond");
  });
});
