import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LayoutsTab } from "./workspace/LayoutsTab";
import type { LayoutDetail, LayoutSummary, Parcel } from "../types/api";

const SAMPLE_PARCEL: Parcel = {
  id: "par-1",
  project_id: "proj-1",
  name: "Rect 100x60",
  source_status: "surveyed_geojson",
  area_value: 6000,
  area_unit: "m2",
  area_sqm: 6000,
  perimeter_m: 320,
  crs: "LOCAL:METRIC",
  projected_crs: "LOCAL:METRIC",
  survey_date: null,
  source_authority: null,
  stated_accuracy: null,
  is_verified_geometry: true,
  active_version: 1,
  created_by: "u1",
  created_at: "2026-12-11T00:00:00Z",
  updated_at: "2026-12-11T00:00:00Z",
};

const SAMPLE_SUMMARY: LayoutSummary = {
  id: "lay-1",
  project_id: "proj-1",
  parcel_id: "par-1",
  parcel_version_id: "pgv-1",
  name: "Option A — South Access Road",
  mode: "equal_area",
  shared_area_policy: "deduct_shared_first",
  status: "valid",
  version: 1,
  algorithm_version: "subdivision-engine-v1.0",
  parameters_json: { strategy: "edge_road_south_vertical" },
  seed: 42,
  is_locked: false,
  plot_count: 2,
  total_plots_area_sqm: 5400,
  total_roads_area_sqm: 600,
  created_at: "2026-12-11T00:00:00Z",
  updated_at: "2026-12-11T00:00:00Z",
};

const SAMPLE_DETAIL: LayoutDetail = {
  ...SAMPLE_SUMMARY,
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
  parcel_site_features: [
    {
      id: "sf-canal",
      feature_type: "water_body",
      label: "Irrigation Stream",
      notes: "",
      projected_geometry: {
        type: "LineString",
        coordinates: [
          [90, 5],
          [90, 55],
        ],
      },
      display_wgs84_geometry: null,
      area_sqm: 0,
      length_m: 50,
      inside_parcel: true,
    },
  ],
  plots: [
    {
      id: "pl-1",
      layout_id: "lay-1",
      owner_id: "o1",
      owner_name: "Owner A",
      plot_label: "Plot A",
      target_area: 2700,
      actual_area: 2700,
      perimeter_m: 208,
      frontage_m: 50,
      min_width_m: 50,
      compactness: 0.78,
      has_road_access: true,
      active_version: 1,
      score_summary: {},
      geometry_geojson: {
        type: "Feature",
        properties: {},
        geometry: {
          type: "Polygon",
          coordinates: [[[0, 6], [50, 6], [50, 60], [0, 60], [0, 6]]],
        },
      },
      display_wgs84_geojson: null,
    },
  ],
  roads: [
    {
      id: "rd-1",
      layout_id: "lay-1",
      road_type: "shared_access_road",
      width: 6,
      area: 600,
      geometry_geojson: {
        type: "Feature",
        properties: {},
        geometry: {
          type: "Polygon",
          coordinates: [[[0, 0], [100, 0], [100, 6], [0, 6], [0, 0]]],
        },
      },
      display_wgs84_geojson: null,
      source: "generated",
    },
  ],
  shared_areas: [],
  validations: [
    {
      id: "val-1",
      layout_id: "lay-1",
      check_type: "area_reconciliation",
      status: "pass",
      severity: "hard",
      details_json: { message: "Parcel (6000.00 m²) reconciles within tolerance." },
      checked_at: "2026-12-11T00:00:00Z",
    },
  ],
};

describe("LayoutsTab and LayoutMap2D", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders candidate layout SVG map, allocation table, and validation scorecard", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(SAMPLE_DETAIL), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(
      <LayoutsTab
        token="tok"
        projectId="proj-1"
        currentUserRole="project_owner"
        unitSystem="metric"
        defaultMode="equal_area"
        defaultPolicy="deduct_shared_first"
        parcels={[SAMPLE_PARCEL]}
        layouts={[SAMPLE_SUMMARY]}
        onRefresh={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    await waitFor(() => {
      expect(
        screen.getByRole("img", { name: /Subdivision Plan Option A/i }),
      ).toBeInTheDocument();
      expect(screen.getByText(/area_reconciliation/i)).toBeInTheDocument();
    });

    // Parcel water & site layers render on layout map and toggle cleanly
    const layerToggle = screen.getByLabelText(/Water & Site Layers \(1\)/i);
    expect(layerToggle).toBeChecked();
    expect(screen.getByText("Irrigation Stream")).toBeInTheDocument();
    fireEvent.click(layerToggle);
    expect(screen.queryByText("Irrigation Stream")).not.toBeInTheDocument();

    // Highlight owner pill works cleanly
    const highlightBtn = screen.getByRole("button", { name: /^Owner A$/i });
    fireEvent.click(highlightBtn);
    expect(highlightBtn).toHaveClass("bg-slate-900");
  });

  it("displays transparent infeasibility error and suggestions when generation fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          detail: {
            message: "Configured owner targets exceed parcel area by 400.00 m².",
            shortfall_sqm: 400,
            suggestions: ["Switch shared-area policy to 'deduct_shared_first'."],
          },
        }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(
      <LayoutsTab
        token="tok"
        projectId="proj-1"
        currentUserRole="project_owner"
        unitSystem="metric"
        defaultMode="equal_area"
        defaultPolicy="preserve_owner_targets"
        parcels={[SAMPLE_PARCEL]}
        layouts={[]}
        onRefresh={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Generate Candidate Layouts/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/exceed parcel area by 400.00 m²/i);
      expect(screen.getByRole("alert")).toHaveTextContent(/deduct_shared_first/i);
    });
  });

  it("runs Step 8 preference matching solver and displays trade-offs and uncertainty", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify(SAMPLE_DETAIL), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            project_id: "proj-1",
            mode: "layout_optimization",
            solver_name: "hungarian_optimal_assignment",
            selected_layout_id: "lay-1",
            selected_layout_name: "Option A — South Access Road",
            parcel_is_verified_geometry: false,
            layout_rankings: [
              {
                layout_id: "lay-1",
                layout_name: "Option A — South Access Road",
                layout_version: 1,
                layout_status: "valid",
                current_mean_fit_score: 72.5,
                optimized_mean_fit_score: 86.0,
                total_hard_violations: 0,
              },
            ],
            owner_matches: [
              {
                owner_id: "o1",
                owner_name: "Owner A",
                current_assigned_plot_label: "Plot B",
                current_fit_score: 68.0,
                recommended_plot_label: "Plot A",
                recommended_fit_score: 91.5,
                suitable_options: [],
                primary_reasons: ["Zone match (east) vs preferred 'east'", "4.0 m from mapped water feature"],
                uncertainty_notes: ["Based on provisional/unverified parcel boundary geometry."],
              },
            ],
            trade_offs: [
              {
                title: "Competing top choice on Plot A",
                affected_owners: ["Owner A", "Owner B"],
                trade_off_summary: "Hungarian optimal assignment resolves east/water overlap fairly.",
                score_delta: 0,
              },
            ],
            uncertainty_flags: ["Active parcel geometry is unverified/provisional."],
            ai_provider: "deterministic_solver",
            ai_narrative: null,
            disclaimer: "Matching scores are provisional planning guidance only.",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    render(
      <LayoutsTab
        token="tok"
        projectId="proj-1"
        currentUserRole="project_owner"
        unitSystem="metric"
        defaultMode="equal_area"
        defaultPolicy="deduct_shared_first"
        parcels={[SAMPLE_PARCEL]}
        layouts={[SAMPLE_SUMMARY]}
        onRefresh={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Match Owner Preferences" }));

    expect(
      await screen.findByText(/Solver: hungarian_optimal_assignment/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Best Match: Plot A \(91\.5%\)/i)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Conflict Trade-Offs" })).toBeInTheDocument();
    expect(screen.getByText(/Provisional Unverified Geometry/i)).toBeInTheDocument();
  });

  it("displays Step 9 surveyor and regulatory review banner when review_required is flagged", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          ...SAMPLE_DETAIL,
          status: "review_required",
          validations: [
            {
              id: "val-review",
              layout_id: "lay-1",
              check_type: "surveyor_regulatory_review",
              status: "review_required",
              severity: "review_required",
              details_json: {
                message:
                  "Source parcel boundary is unverified/provisional; a qualified surveyor must verify dimensions.",
              },
              checked_at: "2026-12-13T00:00:00Z",
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(
      <LayoutsTab
        token="tok"
        projectId="proj-1"
        currentUserRole="project_owner"
        unitSystem="metric"
        defaultMode="equal_area"
        defaultPolicy="deduct_shared_first"
        parcels={[SAMPLE_PARCEL]}
        layouts={[{ ...SAMPLE_SUMMARY, status: "review_required" }]}
        onRefresh={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(
      await screen.findByText(/Surveyor \/ Regulatory Review Required \(Step 9 Safeguard\)/i),
    ).toBeInTheDocument();
    expect(
      screen.getAllByText(/qualified surveyor must verify dimensions/i).length,
    ).toBeGreaterThanOrEqual(2);
  });

  it("validates missing owner targets inline under preserve_owner_targets and saves edits", async () => {
    const ownersList = [
      {
        id: "o1",
        project_id: "proj-1",
        user_id: "u1",
        display_name: "Owner A",
        contact_reference: null,
        ownership_share: 50,
        preferred_plot_area_sqm: 2500,
        ownership_verification_status: "unverified" as const,
        supporting_record_reference: null,
        status: "active",
        created_at: "2026-12-11T00:00:00Z",
        updated_at: "2026-12-11T00:00:00Z",
        current_preferences: [],
      },
      {
        id: "o2",
        project_id: "proj-1",
        user_id: "u2",
        display_name: "Owner B",
        contact_reference: null,
        ownership_share: 50,
        preferred_plot_area_sqm: null,
        ownership_verification_status: "unverified" as const,
        supporting_record_reference: null,
        status: "active",
        created_at: "2026-12-11T00:00:00Z",
        updated_at: "2026-12-11T00:00:00Z",
        current_preferences: [],
      },
    ];

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/revisions") || url.includes("/documents")) {
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/owners/o2") && init?.method === "PATCH") {
        return new Response(
          JSON.stringify({ ...ownersList[1], preferred_plot_area_sqm: 2400 }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/layouts/generate") && init?.method === "POST") {
        return new Response(JSON.stringify([SAMPLE_DETAIL]), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify(SAMPLE_DETAIL), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(
      <LayoutsTab
        token="tok"
        projectId="proj-1"
        currentUserRole="project_owner"
        unitSystem="metric"
        defaultMode="equal_area"
        defaultPolicy="preserve_owner_targets"
        parcels={[SAMPLE_PARCEL]}
        owners={ownersList}
        layouts={[SAMPLE_SUMMARY]}
        onRefresh={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    await waitFor(() =>
      expect(screen.getByText(/Missing target area for: Owner B/i)).toBeInTheDocument(),
    );
    // Diff column renders on plot table
    expect(screen.getByText(/0\.0 m² \(0\.0%\)/i)).toBeInTheDocument();

    // Submitting without filling Owner B's target prevents surprised backend failure
    fireEvent.click(screen.getByRole("button", { name: /Generate Candidate Layouts/i }));
    expect(
      await screen.findByText(/requires a target area \(m²\) for every owner \(missing: Owner B\)/i),
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(([u]) => String(u).includes("/layouts/generate")),
    ).toBe(false);

    // Fill Owner B's target inline and submit -> saves Owner B via PATCH, then generates layout!
    fireEvent.change(screen.getByLabelText(/Target area \(m²\) for Owner B/i), {
      target: { value: "2400" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Generate Candidate Layouts/i }));

    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([u]) => String(u).includes("/layouts/generate")),
      ).toBe(true),
    );
    expect(
      fetchMock.mock.calls.some(
        ([u, init]) => String(u).includes("/owners/o2") && init?.method === "PATCH",
      ),
    ).toBe(true);
  });
});
