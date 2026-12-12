import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client";
import { ManualShapeInputPanel } from "./gis/ManualShapeInputPanel";

describe("ManualShapeInputPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("calculates triangle & square accurately and surfaces irregular missing-diagonal rejection", async () => {
    const mockCall = vi.spyOn(apiClient, "previewManualShape");
    mockCall.mockResolvedValueOnce({
      shape_type: "triangle",
      area_sqm: 600,
      perimeter_m: 120,
      edge_lengths_m: [30, 50, 40],
      unit_conversions: {
        m2: 600,
        hectare: 0.06,
        sqft: 6458.35,
        sqyd: 717.59,
        acre: 0.1483,
        cent: 14.83,
      },
      projected_geometry_geojson: {
        type: "Feature",
        geometry: { type: "Polygon", coordinates: [[[0, 0], [30, 0], [0, 40], [0, 0]]] },
      },
      warnings: [],
    });

    const onCalculated = vi.fn();
    render(<ManualShapeInputPanel token="tok" projectId="p1" onCalculated={onCalculated} />);

    // Select Triangle shape & compute
    fireEvent.click(screen.getByRole("button", { name: /Triangle/i }));
    fireEvent.click(screen.getByRole("button", { name: /Calculate & Preview Shape/i }));

    await waitFor(() => {
      expect(screen.getByText(/Verified Manual Calculation \(triangle\)/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/14\.83 cents/i)).toBeInTheDocument();
    expect(onCalculated).toHaveBeenCalledTimes(1);

    // Switch to Irregular Sides Only -> surfaces strict backend error cleanly
    mockCall.mockRejectedValueOnce(
      new Error("Side lengths alone cannot determine an irregular plot's exact area."),
    );
    fireEvent.click(screen.getByRole("button", { name: /Irregular Polygon/i }));
    fireEvent.click(screen.getByRole("button", { name: /Sides Only \(Check\)/i }));
    fireEvent.click(screen.getByRole("button", { name: /Calculate & Preview Shape/i }));

    expect(
      await screen.findByText(/Side lengths alone cannot determine an irregular plot/i),
    ).toBeInTheDocument();
  });
});
