import { describe, expect, it } from "vitest";
import {
  buildRectanglePoints,
  draftFeatureToSiteFeaturePayload,
  measureGeoPolygon,
  measurePolylineMeters,
} from "./gisGeometry";

describe("gisGeometry Turf.js operations", () => {
  it("computes geodesic area, perimeter, edge lengths and catches self-intersection", () => {
    const valid = measureGeoPolygon([
      { lat: 16.87, lng: 79.55 },
      { lat: 16.87, lng: 79.5509 },
      { lat: 16.8706, lng: 79.5509 },
      { lat: 16.8706, lng: 79.55 },
    ]);
    expect(valid.isValid).toBe(true);
    expect(valid.areaSqm).toBeGreaterThan(5500);
    expect(valid.edgeLengthsM).toHaveLength(4);

    // Fewer than 3 points
    const tooFew = measureGeoPolygon([
      { lat: 16.87, lng: 79.55 },
      { lat: 16.8705, lng: 79.5505 },
    ]);
    expect(tooFew.isValid).toBe(false);
    expect(tooFew.errorCode).toBe("too_few_points");

    // Bowtie self-intersecting polygon
    const bowtie = measureGeoPolygon([
      { lat: 16.87, lng: 79.55 },
      { lat: 16.8706, lng: 79.5509 },
      { lat: 16.8706, lng: 79.55 },
      { lat: 16.87, lng: 79.5509 },
    ]);
    expect(bowtie.isValid).toBe(false);
    expect(bowtie.hasSelfIntersection).toBe(true);
    expect(bowtie.errorMessage?.toLowerCase()).toContain("cross");
  });

  it("builds rectangles, measures distances, and converts map features to WGS84 payloads", () => {
    const rect = buildRectanglePoints({ lat: 16.87, lng: 79.55 }, { lat: 16.871, lng: 79.551 });
    expect(rect).toHaveLength(4);
    expect(measurePolylineMeters(rect.slice(0, 2))).toBeGreaterThan(90);

    const payload = draftFeatureToSiteFeaturePayload({
      id: "f1",
      featureType: "water_body",
      geomKind: "Point",
      label: "Borewell",
      notes: "South side",
      points: [{ lat: 16.8702, lng: 79.5502 }],
    });
    expect(payload?.crs).toBe("EPSG:4326");
    expect(payload?.geometry.type).toBe("Point");
  });
});
