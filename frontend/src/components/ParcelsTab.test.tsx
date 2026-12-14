import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ParcelsTab } from "./workspace/ParcelsTab";
import type { Parcel, ParcelGeometryResponse } from "../types/api";

const SAMPLE_PARCEL: Parcel = {
  id: "par-1",
  project_id: "proj-1",
  name: "Synthetic 6000m2 Parcel",
  source_status: "surveyed_geojson",
  area_value: 6000,
  area_unit: "m2",
  area_sqm: 6000,
  perimeter_m: 320,
  crs: "LOCAL:METRIC",
  projected_crs: "LOCAL:METRIC",
  survey_date: "2026-12-01",
  source_authority: "Synthetic Spec",
  stated_accuracy: "exact",
  is_verified_geometry: true,
  active_version: 1,
  created_by: "u1",
  created_at: "2026-12-11T00:00:00Z",
  updated_at: "2026-12-11T00:00:00Z",
};

const SAMPLE_DETAIL: ParcelGeometryResponse = {
  parcel: SAMPLE_PARCEL,
  active_geometry: {
    id: "pgv-1",
    parcel_id: "par-1",
    version: 1,
    is_immutable_source: true,
    geometry_geojson: {
      type: "Feature",
      properties: {},
      geometry: {
        type: "Polygon",
        coordinates: [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]],
      },
    },
    projected_geometry_geojson: {
      type: "Feature",
      properties: { crs: "LOCAL:METRIC" },
      geometry: {
        type: "Polygon",
        coordinates: [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]],
      },
    },
    display_wgs84_geojson: null,
    site_features_json: [
      {
        id: "sf-1",
        feature_type: "existing_road",
        label: "South Road",
        notes: "",
        projected_geometry: {
          type: "Polygon",
          coordinates: [[[0, 0], [100, 0], [100, 6], [0, 6], [0, 0]]],
        },
        display_wgs84_geometry: null,
        area_sqm: 600,
        length_m: 212,
        inside_parcel: true,
      },
    ],
    area_sqm: 6000,
    perimeter_m: 320,
    edge_lengths_m: [100, 60, 100, 60],
    bounds_projected: [0, 0, 100, 60],
    centroid_projected: [50, 30],
    crs: "LOCAL:METRIC",
    projected_crs: "LOCAL:METRIC",
    validation_status: "valid",
    validation_details_json: [
      { check: "crs_projection", status: "pass", message: "LOCAL:METRIC" },
    ],
    source_file_id: "doc-1",
    checksum: "abc123def456",
    notes: "Immutable source",
    created_by: "u1",
    created_at: "2026-12-11T00:00:00Z",
  },
  source_document: {
    id: "doc-1",
    project_id: "proj-1",
    parcel_id: "par-1",
    original_filename: "synthetic_6000.geojson",
    file_type: "geojson",
    file_size_bytes: 256,
    checksum: "abc123def456",
    source: "Synthetic Spec",
    survey_date: "2026-12-01",
    crs: "LOCAL:METRIC",
    units: "metre",
    stated_accuracy: "exact",
    uploaded_by: "u1",
    created_at: "2026-12-11T00:00:00Z",
  },
  versions: [],
};

describe("ParcelsTab and Metric Plan 2D rendering", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders verified parcel geometry metrics, edge dimensions, and site feature layers", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(SAMPLE_DETAIL), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    render(
      <ParcelsTab
        token="tok"
        projectId="proj-1"
        currentUserRole="project_owner"
        unitSystem="metric"
        parcels={[SAMPLE_PARCEL]}
        onRefresh={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(/Verified GeoJSON Geometry/i)).toBeInTheDocument();
      expect(screen.getByRole("img", { name: /Metric Parcel Plan View/i })).toBeInTheDocument();
    });

    expect(screen.getByText(/320 m/i)).toBeInTheDocument();
    expect(screen.getByText(/synthetic_6000.geojson/i)).toBeInTheDocument();
    expect(screen.getByText(/South Road/i)).toBeInTheDocument();
    expect(screen.getByText(/Synthetic Spec/i)).toBeInTheDocument();
    expect(screen.getByText(/2026-12-01/i)).toBeInTheDocument();
    expect(screen.getByText(/Stated Accuracy:/i)).toBeInTheDocument();

    // Toggling edge dimensions removes edge labels cleanly
    const dimCheckbox = screen.getByLabelText(/Edge lengths/i);
    expect(screen.getAllByText("100 m")).toHaveLength(2);
    fireEvent.click(dimCheckbox);
    expect(screen.queryByText("100 m")).not.toBeInTheDocument();
  });
});
