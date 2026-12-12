import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client";
import { PlaceReferenceSearchPanel } from "./gis/PlaceReferenceSearchPanel";

describe("PlaceReferenceSearchPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows honest cadastral status and centers map when selecting a village match", async () => {
    vi.spyOn(apiClient, "searchLandReference").mockResolvedValue({
      query_summary: "Vemulapally, Nalgonda, Telangana, India (Sy. No. 42)",
      cadastral_connected: false,
      cadastral_notice:
        "No authorized government cadastral dataset is connected. Survey numbers are NEVER invented.",
      official_parcel: null,
      location_matches: [
        {
          display_name: "Vemulapally, Miryalaguda, Nalgonda, Telangana, 508207, India",
          country: "India",
          state: "Telangana",
          district: "Nalgonda",
          mandal_taluk: "Miryalaguda",
          village: "Vemulapally",
          city: "",
          pin_code: "508207",
          lat: 16.87,
          lon: 79.55,
          bbox: [16.86, 16.88, 79.54, 79.56],
          provider_source: "OpenStreetMap Nominatim",
          precision_level: "village_or_locality",
          confidence_note: "Matched village/locality via Nominatim.",
        },
      ],
    });

    const onSelectLocation = vi.fn();
    render(<PlaceReferenceSearchPanel token="tok" onSelectLocation={onSelectLocation} />);

    fireEvent.change(screen.getByLabelText("District"), { target: { value: "Nalgonda" } });
    fireEvent.change(screen.getByLabelText("Village"), { target: { value: "Vemulapally" } });
    fireEvent.change(screen.getByLabelText("Survey Number"), { target: { value: "42" } });
    fireEvent.click(screen.getByRole("button", { name: /Find Location/i }));

    expect(await screen.findByText(/Survey numbers are NEVER invented/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Center Map Here/i }));
    await waitFor(() => expect(onSelectLocation).toHaveBeenCalledTimes(1));
  });
});
