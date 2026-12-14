import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import L from "leaflet";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../../src/api/client";
import { LandRegistrationMap } from "./gis/LandRegistrationMap";

describe("LandRegistrationMap", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("preserves boundary across layer switching, supports undo/redo, and flags unconfigured overlays", async () => {
    vi.spyOn(apiClient, "getGisProviders").mockResolvedValue({
      active_geocoding_provider: "nominatim",
      layers: [
        {
          id: "satellite",
          name: "Satellite Imagery",
          category: "base",
          status: "available_dev_tier",
          provider_name: "Esri",
          tile_url: "https://example.com/{z}/{y}/{x}",
          overlay_url: null,
          wms_layers: null,
          attribution: "© Esri",
          max_zoom: 19,
          dataset_source: "Esri",
          dataset_date: null,
          limitations: "Visual context only.",
          is_official_legal_layer: false,
        },
        {
          id: "street",
          name: "Street Map",
          category: "base",
          status: "available_dev_tier",
          provider_name: "OSM",
          tile_url: "https://osm.example/{z}/{x}/{y}.png",
          overlay_url: null,
          wms_layers: null,
          attribution: "© OSM",
          max_zoom: 19,
          dataset_source: "OSM",
          dataset_date: null,
          limitations: "Dev tiles",
          is_official_legal_layer: false,
        },
        {
          id: "cadastral",
          name: "Official Cadastral Boundaries",
          category: "overlay",
          status: "requires_authorized_dataset",
          provider_name: "Not configured",
          tile_url: null,
          overlay_url: null,
          wms_layers: null,
          attribution: "None",
          max_zoom: 18,
          dataset_source: null,
          dataset_date: null,
          limitations: "Requires authorized CADASTRAL_WMS_URL from government agency.",
          is_official_legal_layer: false,
        },
      ],
      street_view: {
        available: false,
        provider_name: "Unconfigured",
        requires_api_key: true,
        reason: "Requires GOOGLE_MAPS_API_KEY",
        legal_disclaimer: "Does not prove ownership.",
      },
      cadastral_lookup: {
        connected: false,
        provider_name: "None",
        notice: "No cadastral API connected.",
      },
      general_disclaimer: "Reference only.",
    });

    const onBoundaryChange = vi.fn();
    const onFeaturesChange = vi.fn();

    const initialPts = [
      { lat: 16.87, lng: 79.55 },
      { lat: 16.87, lng: 79.5509 },
      { lat: 16.8706, lng: 79.5509 },
      { lat: 16.8706, lng: 79.55 },
    ];

    render(
      <LandRegistrationMap
        token="tok"
        initialBoundaryPoints={initialPts}
        initialFeatures={[
          {
            id: "sf-1",
            featureType: "water_body",
            geomKind: "Point",
            label: "Farm Borewell",
            notes: "",
            points: [{ lat: 16.8702, lng: 79.5502 }],
          },
        ]}
        onBoundaryChange={onBoundaryChange}
        onFeaturesChange={onFeaturesChange}
      />,
    );

    expect(await screen.findByText(/Map-Derived Boundary Measurements/i)).toBeInTheDocument();
    expect(screen.getByText(/4 corner point\(s\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Square Metres \/ Hectares/i)).toBeInTheDocument();
    expect(screen.getByText(/Square Feet \/ Sq Yards/i)).toBeInTheDocument();
    expect(screen.getByText(/Farm Borewell \(Point\)/i)).toBeInTheDocument();

    // Open layers panel, switch base layer to Street Map, verify boundary stays intact!
    fireEvent.click(screen.getByRole("button", { name: /Layers/i }));
    await waitFor(() => expect(screen.getByText("Street Map")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Street Map" }));
    expect(screen.getByText(/4 corner point\(s\)/i)).toBeInTheDocument();

    // Click unconfigured cadastral overlay -> honest notice rendered
    fireEvent.click(screen.getByRole("button", { name: /Official Cadastral Boundaries/i }));
    expect(screen.getByText(/Requires authorized CADASTRAL_WMS_URL/i)).toBeInTheDocument();

    // Clear & Undo restore boundary cleanly
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.getByText(/0 corner point\(s\)/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(screen.getByText(/4 corner point\(s\)/i)).toBeInTheDocument();

    // Remove map-placed land feature cleanly
    fireEvent.click(screen.getByRole("button", { name: "Remove Farm Borewell" }));
    expect(screen.queryByText(/Farm Borewell \(Point\)/i)).not.toBeInTheDocument();
  });

  it("surfaces actionable retry and satellite fallback controls when map tiles error", async () => {
    vi.spyOn(apiClient, "getGisProviders").mockRejectedValue(new Error("offline"));
    const createdLayers: L.TileLayer[] = [];
    vi.spyOn(L, "tileLayer").mockImplementation((url, options) => {
      const layer = new L.TileLayer(url, options);
      createdLayers.push(layer);
      return layer;
    });

    const onBoundaryChange = vi.fn();
    const onFeaturesChange = vi.fn();
    render(
      <LandRegistrationMap
        token="tok"
        onBoundaryChange={onBoundaryChange}
        onFeaturesChange={onFeaturesChange}
      />,
    );

    expect(createdLayers.length).toBeGreaterThan(0);
    // Switch to Street Map (proxied /gis/tiles/street_osm/...) and simulate tile error
    fireEvent.click(screen.getByRole("button", { name: /Layers/i }));
    fireEvent.click(screen.getByRole("button", { name: "Street Map" }));

    const streetLayer = createdLayers[createdLayers.length - 1];
    act(() => {
      streetLayer.fire("tileerror");
    });

    expect(await screen.findByRole("alert")).toHaveTextContent(/map tiles failed to load/i);
    expect(screen.getByRole("button", { name: /Retry Map Tiles/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Switch to Satellite Layer/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Switch to Satellite Layer/i }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
