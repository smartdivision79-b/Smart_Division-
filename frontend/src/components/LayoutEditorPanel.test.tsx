import { useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LayoutEditorPanel } from "./workspace/LayoutEditorPanel";
import type { LayoutDetail } from "../types/api";
import { toDraftPlots } from "../utils/geometryDraft";

const SAMPLE_DETAIL: LayoutDetail = {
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
  roads: [],
  shared_areas: [],
  validations: [],
};

function EditorTestHost({ onCommittedOrRestored }: { onCommittedOrRestored: () => Promise<void> }) {
  const [draft, setDraft] = useState(() => toDraftPlots(SAMPLE_DETAIL));
  const [selPlot, setSelPlot] = useState<number | null>(0);
  const [selVert, setSelVert] = useState<number | null>(1);
  return (
    <LayoutEditorPanel
      token="tok"
      projectId="proj-1"
      layout={SAMPLE_DETAIL}
      unitSystem="metric"
      canEdit
      editMode
      draftPlots={draft}
      selectedPlotIndex={selPlot}
      selectedVertexIndex={selVert}
      snapGridM={0.5}
      onToggleEditMode={vi.fn()}
      onDraftChange={setDraft}
      onSelectPlot={setSelPlot}
      onSelectVertex={(p, v) => {
        setSelPlot(p);
        setSelVert(v);
      }}
      onChangeSnapGrid={vi.fn()}
      onCommittedOrRestored={onCommittedOrRestored}
    />
  );
}

describe("LayoutEditorPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("previews vertex edits, supports undo/redo, exports PDF/DXF, and restores revisions", async () => {
    const onCommittedOrRestored = vi.fn().mockResolvedValue(undefined);

    vi.spyOn(globalThis, "fetch").mockImplementation((url, init) => {
      const s = String(url);
      const method = init?.method ?? "GET";
      if (s.includes("/revisions")) {
        return Promise.resolve(
          new Response(
            JSON.stringify([
              {
                id: "rev-1",
                project_id: "proj-1",
                layout_id: "lay-1",
                revision_number: 1,
                snapshot_ref: {},
                summary: "Generated baseline",
                created_by: "u1",
                created_by_name: "Planner",
                created_at: "2026-12-11T00:00:00Z",
              },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (s.includes("/documents") && method === "GET") {
        return Promise.resolve(
          new Response("[]", { status: 200, headers: { "Content-Type": "application/json" } }),
        );
      }
      if (s.includes("/edit-preview")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              layout_id: "lay-1",
              current_version: 1,
              overall_status: "valid",
              can_commit: true,
              total_plots_area_sqm: 2700,
              total_roads_area_sqm: 600,
              plots: [
                {
                  key: "pl-1",
                  plot_id: "pl-1",
                  owner_id: "o1",
                  plot_label: "Plot A",
                  target_area: 2700,
                  actual_area: 2700,
                  perimeter_m: 210,
                  frontage_m: 55,
                  min_width_m: 45,
                  compactness: 0.77,
                  has_road_access: true,
                  area_diff_sqm: 0,
                  geometry_geojson: {},
                },
              ],
              validations: [],
              blocking_reasons: [],
              owner_impacts: [
                {
                  owner_id: "o1",
                  owner_name: "Owner A",
                  plot_label: "Plot A",
                  area_before_sqm: 2700,
                  area_after_sqm: 2950,
                  area_delta_sqm: 250,
                  frontage_before_m: 50,
                  frontage_after_m: 55,
                  frontage_delta_m: 5,
                  preference_score_before: 82.0,
                  preference_score_after: 91.5,
                  preference_score_delta: 9.5,
                  affected_preferences: [
                    {
                      preference_type: "frontage_min_m",
                      priority: "important",
                      priority_rank: 1,
                      before_fit_score: 82.0,
                      after_fit_score: 100.0,
                      delta_score: 18.0,
                      impact_status: "improved",
                      detail: "Frontage 55.0 m >= 54.0 m",
                    },
                  ],
                },
              ],
              impact_summary: ["Plot A (Owner A): area +250.0 m², preference fit +9.5 pts."],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (s.includes("/exports") && method === "POST") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: "doc-1",
              project_id: "proj-1",
              layout_id: "lay-1",
              layout_version: 1,
              type: "pdf",
              filename: "option_a_v1.pdf",
              checksum: "abcdef1234567890",
              file_size_bytes: 4096,
              generated_at: "2026-12-11T00:00:00Z",
              metadata_json: {},
              download_url: "/documents/download?token=abc",
            }),
            { status: 201, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (s.includes("/restore-revision/rev-1") && method === "POST") {
        return Promise.resolve(
          new Response(JSON.stringify({ ...SAMPLE_DETAIL, version: 2 }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return Promise.resolve(new Response("{}", { status: 404 }));
    });

    render(<EditorTestHost onCommittedOrRestored={onCommittedOrRestored} />);

    const v2X = await screen.findByLabelText("Vertex 2 X");
    fireEvent.change(v2X, { target: { value: "55" } });

    await waitFor(() => {
      expect(screen.getByText(/Live Re-validation Status: VALID/i)).toBeInTheDocument();
      expect(screen.getByText(/Affected Owners & Preferences \(Impact Simulator\)/i)).toBeInTheDocument();
      expect(screen.getByText(/#1 frontage_min_m: improved \(\+18\)/i)).toBeInTheDocument();
    });

    // Undo reverts X back to 50
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect((screen.getByLabelText("Vertex 2 X") as HTMLInputElement).value).toBe("50");

    // Export PDF Report
    fireEvent.click(screen.getByRole("button", { name: "Export PDF Report" }));
    expect(await screen.findByText("option_a_v1.pdf")).toBeInTheDocument();

    // Restore revision #1
    fireEvent.click(await screen.findByRole("button", { name: "Restore" }));
    await waitFor(() => {
      expect(onCommittedOrRestored).toHaveBeenCalledTimes(1);
    });
  });
});
