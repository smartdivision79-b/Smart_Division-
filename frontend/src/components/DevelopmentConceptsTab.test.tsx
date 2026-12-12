import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DevelopmentConceptsTab } from "./workspace/DevelopmentConceptsTab";
import type { LayoutSummary, Parcel } from "../types/api";

const SAMPLE_PARCEL: Parcel = {
  id: "par-1",
  project_id: "proj-1",
  name: "Parcel 1",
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

const SAMPLE_LAYOUT: LayoutSummary = {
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
  parameters_json: {},
  seed: 42,
  is_locked: false,
  plot_count: 2,
  total_plots_area_sqm: 5400,
  total_roads_area_sqm: 600,
  created_at: "2026-12-11T00:00:00Z",
  updated_at: "2026-12-11T00:00:00Z",
};

describe("DevelopmentConceptsTab", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders flat conceptual 3D notice, places building concept, and computes costs", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((url, init) => {
      const s = String(url);
      const method = init?.method ?? "GET";
      if (s.includes("/model-3d")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              layout_id: "lay-1",
              layout_name: "Option A — South Access Road",
              layout_version: 1,
              projected_crs: "LOCAL:METRIC",
              bounds_projected: [0, 0, 100, 60],
              has_terrain_elevation: false,
              surface_mode: "flat_conceptual",
              surface_label: "Flat / conceptual ground plane (no elevation dataset provided)",
              terrain_metadata: null,
              parcel_rings: [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]],
              plots: [
                {
                  id: "pl-1",
                  owner_id: "o1",
                  owner_name: "Owner A",
                  plot_label: "Plot A",
                  actual_area: 2700,
                  frontage_m: 50,
                  rings: [[[0, 6], [50, 6], [50, 60], [0, 60], [0, 6]]],
                  centroid: [25, 33],
                  color_index: 0,
                },
              ],
              roads: [],
              shared_areas: [],
              site_features: [],
              buildings: [],
              flow_paths: [],
              disclaimer: "3D view represents synchronized planning geometry.",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (s.includes("/cost-estimates") && method === "GET") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              layout_id: "lay-1",
              currency: "INR",
              total_development_cost: 0,
              preliminary_estimated_gross_value: null,
              items: [],
              disclaimer: "Configurable order-of-magnitude cost scenario only.",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (s.includes("/building-concepts") && method === "POST") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: "bld-1",
              plot_id: "pl-1",
              layout_id: "lay-1",
              concept_type: "residential_home",
              footprint_geometry: {},
              parameters_json: {
                footprint_area_sqm: 120,
                gross_floor_area_sqm: 240,
                open_space_ratio: 0.95,
                setback_source: "Preliminary rule",
                warnings: [],
              },
              status: "conceptual",
              created_at: "2026-12-11T00:00:00Z",
              disclaimer: "Illustrative conceptual massing only.",
            }),
            { status: 201, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (s.includes("/cost-estimates") && method === "POST") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              layout_id: "lay-1",
              currency: "INR",
              total_development_cost: 1500000,
              preliminary_estimated_gross_value: null,
              items: [
                {
                  id: "c1",
                  project_id: "proj-1",
                  layout_id: "lay-1",
                  category: "roads",
                  item_label: "Internal & access road paving",
                  quantity: 600,
                  unit: "m2",
                  unit_rate: 1800,
                  total_amount: 1080000,
                  currency: "INR",
                  assumptions_json: { source: "User rate entry" },
                  estimate_date: "2026-12-11T00:00:00Z",
                },
              ],
              disclaimer: "Not a formal quantity surveyor bill of quantities.",
            }),
            { status: 201, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      return Promise.resolve(new Response("{}", { status: 404 }));
    });

    render(
      <DevelopmentConceptsTab
        token="tok"
        currentUserRole="project_owner"
        projectCurrency="INR"
        unitSystem="metric"
        parcels={[SAMPLE_PARCEL]}
        layouts={[SAMPLE_LAYOUT]}
      />,
    );

    expect(
      await screen.findByText(/Flat \/ conceptual ground plane \(no elevation dataset provided\)/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Place Concept" }));
    expect(
      await screen.findByText(/Placed residential_home \(conceptual\) in 3D view\./i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Calculate Scenario" }));
    await waitFor(() => {
      expect(
        screen.getByText(/Preliminary cost scenario recalculated from layout quantities/i),
      ).toBeInTheDocument();
    });
    expect(screen.getByText(/Total Development Cost: INR/i)).toBeInTheDocument();
    expect(screen.getByText(/Not estimated \(no comparable data supplied\)/i)).toBeInTheDocument();
  });
});
