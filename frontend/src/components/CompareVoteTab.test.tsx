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

  it("displays Step 10 methodology, preference badges, and applies optional sourced valuation rate", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((url) => {
      const s = String(url);
      if (s.includes("/votes")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              project_id: "proj-1",
              project_status: "under_review",
              consensus_status: "waiting_for_votes",
              required_approver_count: 1,
              active_valid_vote_count: 0,
              unanimous_layout_id: null,
              unanimous_layout_version: null,
              approvers: [],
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
      if (s.includes("/comparison")) {
        const hasRate = s.includes("rate_per_sqm=2500");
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
              scorecards: [
                {
                  layout_id: "lay-1",
                  layout_name: "Option A",
                  layout_version: 1,
                  layout_status: "valid",
                  weights: { area_deviation: 0.25, access: 0.25, shape_usability: 0.2, preference_match: 0.2, shared_area_burden: 0.1 },
                  hard_constraint_status: "pass",
                  hard_failures: [],
                  review_flags: [],
                  project_summary: {
                    weighted_soft_score_mean: 88.5,
                    overall_preference_match_mean: 92.0,
                    mean_frontage_m: 15.0,
                    mean_compactness: 0.78,
                    valuation_status: hasRate ? "provisional_rate_applied" : "unavailable_no_reliable_rate",
                    valuation_currency: hasRate ? "INR" : null,
                    min_estimated_value: hasRate ? 6750000 : null,
                    max_estimated_value: hasRate ? 6750000 : null,
                    estimated_value_status: hasRate
                      ? "Provisional (INR 2,500.00/m² via Circle Rate 2026) — not a certified appraisal"
                      : "Not estimated — no reliable market/circle rate dataset supplied (never fabricated)",
                  },
                  scoring_methodology: ["Area deviation penalizes difference vs target."],
                  legal_fairness_disclaimer:
                    "A mathematical fairness score is a quantitative comparison aid—not proof of legal fairness, equitable partition under property law, or a certified land appraisal.",
                  trade_off_explanations: [],
                  owners: [
                    {
                      owner_id: "o1",
                      owner_name: "Sita",
                      plot_id: "p1",
                      plot_label: "Plot A",
                      actual_area_sqm: 2700,
                      target_area_sqm: 2700,
                      frontage_m: 15,
                      min_width_m: 15,
                      compactness: 0.78,
                      has_road_access: true,
                      is_corner: true,
                      weighted_soft_score: 88.5,
                      overall_preference_match_pct: 92.0,
                      constraint_status: "pass",
                      estimated_value: hasRate ? 6750000 : null,
                      value_share_pct: hasRate ? 50.0 : null,
                      valuation_currency: hasRate ? "INR" : null,
                      preference_details: [
                        {
                          preference_type: "water_access",
                          priority: "must_have",
                          priority_rank: 1,
                          is_hard_constraint: true,
                          fit_score: 95.0,
                          status: "satisfied",
                          detail: "4.0 m from mapped water feature",
                          rationale: "Irrigation access",
                        },
                      ],
                      criteria: [],
                    },
                  ],
                },
              ],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            ...SAMPLE_LAYOUTS[0],
            projected_crs: "LOCAL:METRIC",
            parcel_bounds_projected: [0, 0, 100, 60],
            parcel_geometry_geojson: {
              type: "Feature",
              properties: {},
              geometry: { type: "Polygon", coordinates: [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]] },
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

    render(
      <CompareVoteTab
        token="tok"
        projectId="proj-1"
        currentUserId="u1"
        currentUserRole="project_owner"
        unitSystem="metric"
        layouts={SAMPLE_LAYOUTS}
        members={SAMPLE_MEMBERS}
        onRefresh={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(await screen.findByText(/#1 water_access: 95% \(satisfied\)/i)).toBeInTheDocument();
    expect(screen.getByText(/not proof of legal fairness/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Reference rate per m2"), {
      target: { value: "2500" },
    });
    fireEvent.change(screen.getByLabelText("Valuation rate source"), {
      target: { value: "Circle Rate 2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Apply Rate" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("rate_per_sqm=2500"),
        expect.anything(),
      );
      expect(screen.getByText(/Provisional \(INR 2,500\.00\/m² via Circle Rate 2026\)/i)).toBeInTheDocument();
    });
  });

  it("submits Step 12 change requests and records timestamped engineering responses", async () => {
    const crList: Array<Record<string, unknown>> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((url, init) => {
      const s = String(url);
      const method = init?.method ?? "GET";
      if (s.includes("/votes")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              project_id: "proj-1",
              project_status: "under_review",
              consensus_status: "waiting_for_votes",
              required_approver_count: 1,
              active_valid_vote_count: 0,
              unanimous_layout_id: null,
              unanimous_layout_version: null,
              approvers: [],
              distribution: [],
              history: [
                {
                  id: "v1",
                  project_id: "proj-1",
                  layout_id: "lay-1",
                  layout_name: "Option A",
                  layout_version: 1,
                  owner_id: "o1",
                  voter_user_id: "u1",
                  voter_display_name: "Approver One",
                  vote_status: "active",
                  rationale: "Good frontage",
                  created_at: "2026-12-13T10:00:00Z",
                  updated_at: "2026-12-13T10:00:00Z",
                },
              ],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (s.includes("/change-requests") && method === "GET") {
        return Promise.resolve(
          new Response(JSON.stringify(crList), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (s.includes("/change-requests") && method === "POST" && !s.includes("/respond")) {
        const created = {
          id: "cr-1",
          project_id: "proj-1",
          layout_id: "lay-1",
          layout_name: "Option A",
          plot_id: null,
          layout_version: 1,
          requester_id: "u1",
          requester_display_name: "Approver One",
          category: "boundary_adjustment",
          title: "Widen south lane",
          description: "Need 1 m more space for tractor access.",
          status: "open",
          response_note: "",
          responded_by: null,
          responded_by_display_name: null,
          responded_at: null,
          created_at: "2026-12-13T11:00:00Z",
          updated_at: "2026-12-13T11:00:00Z",
        };
        crList.splice(0, crList.length, created);
        return Promise.resolve(
          new Response(JSON.stringify(created), {
            status: 201,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (s.includes("/change-requests/cr-1/respond")) {
        const updated = {
          ...crList[0],
          status: "accepted",
          response_note: "Approved for v2 layout edit.",
          responded_by: "u1",
          responded_by_display_name: "Approver One",
          responded_at: "2026-12-13T11:15:00Z",
        };
        crList.splice(0, crList.length, updated);
        return Promise.resolve(
          new Response(JSON.stringify(updated), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (s.includes("/comments") || s.includes("/revisions")) {
        return Promise.resolve(
          new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } }),
        );
      }
      if (s.includes("/approvals")) {
        return Promise.resolve(
          new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } }),
        );
      }
      if (s.includes("/comparison")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              anchor_layout_id: "lay-1",
              weights: { area_deviation: 0.25, access: 0.25, shape_usability: 0.2, preference_match: 0.2, shared_area_burden: 0.1 },
              comparison_explanations: [],
              scorecards: [],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            ...SAMPLE_LAYOUTS[0],
            projected_crs: "LOCAL:METRIC",
            parcel_bounds_projected: [0, 0, 100, 60],
            parcel_geometry_geojson: {
              type: "Feature",
              properties: {},
              geometry: { type: "Polygon", coordinates: [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]] },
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

    render(
      <CompareVoteTab
        token="tok"
        projectId="proj-1"
        currentUserId="u1"
        currentUserRole="project_owner"
        unitSystem="metric"
        layouts={SAMPLE_LAYOUTS}
        members={SAMPLE_MEMBERS}
        onRefresh={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(await screen.findByText(/Recorded Review Decisions \(User & Timestamp\)/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Change request title"), {
      target: { value: "Widen south lane" },
    });
    fireEvent.change(screen.getByLabelText("Change request details"), {
      target: { value: "Need 1 m more space for tractor access." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit Change Request" }));

    expect(await screen.findByText("Widen south lane")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Response for Widen south lane"), {
      target: { value: "Approved for v2 layout edit." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));

    expect(await screen.findByText(/Response \(accepted\):/i)).toBeInTheDocument();
  });
});
