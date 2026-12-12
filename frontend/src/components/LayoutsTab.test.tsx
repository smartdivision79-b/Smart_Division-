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
});
