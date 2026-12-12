import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CompareVoteTab } from "./workspace/CompareVoteTab";
import type { LayoutSummary, ProjectMember } from "../types/api";

const SAMPLE_LAYOUTS: LayoutSummary[] = [
  {
    id: "lay-1",
    project_id: "proj-1",
    parcel_id: "par-1",
    parcel_version_id: "pgv-1",
    name: "Option A",
    mode: "equal_area",
    shared_area_policy: "deduct_shared_first",
    status: "valid",
    version: 1,
    algorithm_version: "subdivision-engine-v1.0",
    parameters_json: {},
    seed: 42,
    is_locked: false,
    plot_count: 2,
    total_plots_area_sqm: 5400,
    total_roads_area_sqm: 600,
    created_at: "2026-12-11T00:00:00Z",
    updated_at: "2026-12-11T00:00:00Z",
  },
];

const SAMPLE_MEMBERS: ProjectMember[] = [
  {
    id: "m1",
    project_id: "proj-1",
    user_id: "u1",
    display_name: "Approver One",
    email: "a1@example.com",
    role: "project_owner",
    is_required_approver: true,
    invitation_status: "active",
    created_at: "2026-12-11T00:00:00Z",
  },
];

describe("CompareVoteTab", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders unanimous-ready consensus state and finalizes approval with notice", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((url) => {
      const s = String(url);
      if (s.includes("/votes")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              project_id: "proj-1",
              project_status: "under_review",
              consensus_status: "unanimous_ready",
              required_approver_count: 1,
              active_valid_vote_count: 1,
              unanimous_layout_id: "lay-1",
              unanimous_layout_version: 1,
              approvers: [
                {
                  user_id: "u1",
                  display_name: "Approver One",
                  current_layout_id: "lay-1",
                  current_layout_name: "Option A",
                  current_layout_version: 1,
                  has_valid_active_vote: true,
                },
              ],
              distribution: [],
              history: [],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (s.includes("/comments") || s.includes("/revisions")) {
        return Promise.resolve(
          new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } }),
        );
      }
      if (s.includes("/approvals")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: "app-1",
              project_id: "proj-1",
              layout_id: "lay-1",
              approver_id: "u1",
              approver_display_name: "Approver One",
              decision: "owners_agreed_proposal",
              layout_version: 1,
              timestamp: "2026-12-11T12:00:00Z",
              notice_version: "v1.0",
              notice_text: "Owners agreed to this proposal in Smart Division.",
            }),
            { status: 201, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (s.includes("/comparison")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              anchor_layout_id: "lay-1",
              weights: {
                area_deviation: 0.25,
                access: 0.25,
                shape_usability: 0.2,
                preference_match: 0.2,
                shared_area_burden: 0.1,
              },
              comparison_explanations: ["Highest average frontage: Option A"],
              scorecards: [],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      // layout detail
      return Promise.resolve(
        new Response(
          JSON.stringify({
            ...SAMPLE_LAYOUTS[0],
            projected_crs: "LOCAL:METRIC",
            parcel_bounds_projected: [0, 0, 100, 60],
            parcel_geometry_geojson: {
              type: "Feature",
              properties: {},
              geometry: {
                type: "Polygon",
                coordinates: [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]],
              },
            },
            parcel_wgs84_geojson: null,
            plots: [],
            roads: [],
            shared_areas: [],
            validations: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
    });

    const onRefresh = vi.fn().mockResolvedValue(undefined);
    render(
      <CompareVoteTab
        token="tok"
        projectId="proj-1"
        currentUserId="u1"
        currentUserRole="project_owner"
        unitSystem="metric"
        layouts={SAMPLE_LAYOUTS}
        members={SAMPLE_MEMBERS}
        onRefresh={onRefresh}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(/Unanimous — Ready to lock/i)).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: /Lock Unanimous Proposal/i }),
      ).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Lock Unanimous Proposal/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/projects/proj-1/approvals"),
        expect.objectContaining({ method: "POST" }),
      );
    });
  });
});
