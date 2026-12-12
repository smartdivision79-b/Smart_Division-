import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client";
import { FarmerLandWizard } from "./gis/FarmerLandWizard";

describe("FarmerLandWizard", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("supports English/Telugu switch, 5-step manual shape navigation, and draft save", async () => {
    vi.spyOn(apiClient, "getGisProviders").mockResolvedValue({
      active_geocoding_provider: "nominatim",
      layers: [],
      street_view: {
        available: false,
        provider_name: "Unconfigured",
        requires_api_key: true,
        reason: "Unset",
        legal_disclaimer: "Not legal proof",
      },
      cadastral_lookup: { connected: false, provider_name: "None", notice: "Offline" },
      general_disclaimer: "Reference only",
    });

    vi.spyOn(apiClient, "previewManualShape").mockResolvedValue({
      shape_type: "rectangle",
      area_sqm: 6000,
      perimeter_m: 320,
      edge_lengths_m: [100, 60, 100, 60],
      unit_conversions: {
        m2: 6000,
        hectare: 0.6,
        sqft: 64583.5,
        sqyd: 7175.94,
        acre: 1.4826,
        cent: 148.26,
      },
      projected_geometry_geojson: {
        type: "Feature",
        geometry: { type: "Polygon", coordinates: [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]] },
      },
      warnings: [],
    });

    const createSpy = vi.spyOn(apiClient, "createParcel").mockResolvedValue({
      id: "new-p1",
      project_id: "proj-1",
      name: "Vemulapally — Sy 42",
      source_status: "manual_unverified",
      area_value: 6000,
      area_unit: "m2",
      area_sqm: 6000,
      perimeter_m: 320,
      crs: "LOCAL:METRIC",
      projected_crs: "LOCAL:METRIC",
      survey_date: null,
      source_authority: null,
      stated_accuracy: "Manual unverified planning entry",
      is_verified_geometry: false,
      active_version: 1,
      created_by: "u1",
      created_at: "2026-12-12T00:00:00Z",
      updated_at: "2026-12-12T00:00:00Z",
    });

    const onCompleted = vi.fn().mockResolvedValue(undefined);
    render(<FarmerLandWizard token="tok" projectId="proj-1" onCompleted={onCompleted} />);

    // Toggle Telugu and verify Step 1 heading renders cleanly in Telugu
    fireEvent.click(screen.getByRole("button", { name: "తెలుగు" }));
    expect(screen.getByText(/దశ 1 — మీ భూమిని కనుగొనండి/i)).toBeInTheDocument();

    // Switch back to English and skip to Method B Manual Dimensions (Step 2)
    fireEvent.click(screen.getByRole("button", { name: "English" }));
    fireEvent.click(screen.getByRole("button", { name: /Skip to Manual Dimensions/i }));

    await waitFor(() => {
      expect(screen.getByText(/STEP 2 — Select your land/i)).toBeInTheDocument();
    });

    // Compute Rectangle manual preview -> Step 3 details -> Step 4 review -> Step 5 Save
    fireEvent.click(screen.getByRole("button", { name: /Calculate & Preview Shape/i }));
    await waitFor(() => {
      expect(screen.getByText(/Verified Manual Calculation \(rectangle\)/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Next Step/i }));
    fireEvent.change(screen.getByLabelText("Detail Village"), { target: { value: "Vemulapally" } });
    fireEvent.change(screen.getByLabelText("Detail Survey Number"), { target: { value: "42" } });

    fireEvent.click(screen.getByRole("button", { name: /Next Step/i }));
    expect(screen.getByText(/STEP 4 — Review/i)).toBeInTheDocument();
    expect(screen.getByText(/Legal Clarity:/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Next Step/i }));
    fireEvent.click(screen.getByRole("button", { name: /Confirm & Save Land/i }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledTimes(1);
      expect(onCompleted).toHaveBeenCalledWith("new-p1", false);
    });
  });
});
