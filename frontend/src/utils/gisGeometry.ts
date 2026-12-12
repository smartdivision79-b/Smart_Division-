import * as turf from "@turf/turf";
import type { SiteFeatureType } from "../types/api";

export interface LatLngPoint {
  lat: number;
  lng: number;
}

export interface GeoPolygonMeasurement {
  isValid: boolean;
  vertexCount: number;
  areaSqm: number;
  perimeterM: number;
  edgeLengthsM: number[];
  hasSelfIntersection: boolean;
  errorCode: string | null;
  errorMessage: string | null;
  feature: GeoJSON.Feature<GeoJSON.Polygon> | null;
}

export interface DraftLandFeature {
  id: string;
  featureType: SiteFeatureType;
  geomKind: "Point" | "LineString" | "Polygon";
  label: string;
  notes: string;
  points: LatLngPoint[];
}

function areCoordsClose(a: LatLngPoint, b: LatLngPoint, eps = 1e-8): boolean {
  return Math.abs(a.lat - b.lat) < eps && Math.abs(a.lng - b.lng) < eps;
}

export function deduplicateAdjacentPoints(points: LatLngPoint[]): LatLngPoint[] {
  const cleaned: LatLngPoint[] = [];
  for (const pt of points) {
    if (!Number.isFinite(pt.lat) || !Number.isFinite(pt.lng)) continue;
    if (cleaned.length === 0 || !areCoordsClose(cleaned[cleaned.length - 1], pt)) {
      cleaned.push(pt);
    }
  }
  return cleaned;
}

export function measureGeoPolygon(rawPoints: LatLngPoint[]): GeoPolygonMeasurement {
  const pts = deduplicateAdjacentPoints(rawPoints);
  if (pts.length < 3) {
    return {
      isValid: false,
      vertexCount: pts.length,
      areaSqm: 0,
      perimeterM: 0,
      edgeLengthsM: [],
      hasSelfIntersection: false,
      errorCode: "too_few_points",
      errorMessage: "Click at least 3 distinct points on the map to form a closed land boundary.",
      feature: null,
    };
  }

  const ringLngLat: number[][] = pts.map((p) => [p.lng, p.lat]);
  ringLngLat.push([pts[0].lng, pts[0].lat]);

  const poly = turf.polygon([ringLngLat]);
  const line = turf.lineString(ringLngLat);
  const kinks = turf.kinks(poly);
  const hasKinks = kinks.features.length > 0;

  const edgeLengthsM: number[] = [];
  for (let i = 0; i < ringLngLat.length - 1; i += 1) {
    const dKm = turf.distance(turf.point(ringLngLat[i]), turf.point(ringLngLat[i + 1]), {
      units: "kilometers",
    });
    edgeLengthsM.push(dKm * 1000.0);
  }

  const areaSqm = turf.area(poly);
  const perimeterM = turf.length(line, { units: "kilometers" }) * 1000.0;

  if (hasKinks) {
    return {
      isValid: false,
      vertexCount: pts.length,
      areaSqm: 0,
      perimeterM,
      edgeLengthsM,
      hasSelfIntersection: true,
      errorCode: "self_intersection",
      errorMessage:
        "Boundary lines cross each other. Drag corner points or undo so the boundary edges do not intersect.",
      feature: null,
    };
  }

  if (!Number.isFinite(areaSqm) || areaSqm < 1.0) {
    return {
      isValid: false,
      vertexCount: pts.length,
      areaSqm: 0,
      perimeterM,
      edgeLengthsM,
      hasSelfIntersection: false,
      errorCode: "degenerate_area",
      errorMessage: "Selected boundary area is too small or points lie in a straight line.",
      feature: null,
    };
  }

  return {
    isValid: true,
    vertexCount: pts.length,
    areaSqm,
    perimeterM,
    edgeLengthsM,
    hasSelfIntersection: false,
    errorCode: null,
    errorMessage: null,
    feature: poly,
  };
}

export function measurePolylineMeters(points: LatLngPoint[]): number {
  const pts = deduplicateAdjacentPoints(points);
  if (pts.length < 2) return 0;
  const line = turf.lineString(pts.map((p) => [p.lng, p.lat]));
  return turf.length(line, { units: "kilometers" }) * 1000.0;
}

export function buildRectanglePoints(a: LatLngPoint, b: LatLngPoint): LatLngPoint[] {
  const minLat = Math.min(a.lat, b.lat);
  const maxLat = Math.max(a.lat, b.lat);
  const minLng = Math.min(a.lng, b.lng);
  const maxLng = Math.max(a.lng, b.lng);
  return [
    { lat: minLat, lng: minLng },
    { lat: minLat, lng: maxLng },
    { lat: maxLat, lng: maxLng },
    { lat: maxLat, lng: minLng },
  ];
}

export function draftFeatureToSiteFeaturePayload(feat: DraftLandFeature): {
  id: string;
  feature_type: SiteFeatureType;
  label: string;
  notes: string;
  crs: string;
  geometry: Record<string, unknown>;
} | null {
  const pts = deduplicateAdjacentPoints(feat.points);
  if (feat.geomKind === "Point" && pts.length >= 1) {
    return {
      id: feat.id,
      feature_type: feat.featureType,
      label: feat.label || "Marked spot",
      notes: feat.notes,
      crs: "EPSG:4326",
      geometry: { type: "Point", coordinates: [pts[0].lng, pts[0].lat] },
    };
  }
  if (feat.geomKind === "LineString" && pts.length >= 2) {
    return {
      id: feat.id,
      feature_type: feat.featureType,
      label: feat.label || "Marked line",
      notes: feat.notes,
      crs: "EPSG:4326",
      geometry: { type: "LineString", coordinates: pts.map((p) => [p.lng, p.lat]) },
    };
  }
  if (feat.geomKind === "Polygon" && pts.length >= 3) {
    const ring = pts.map((p) => [p.lng, p.lat]);
    ring.push([pts[0].lng, pts[0].lat]);
    return {
      id: feat.id,
      feature_type: feat.featureType,
      label: feat.label || "Marked zone",
      notes: feat.notes,
      crs: "EPSG:4326",
      geometry: { type: "Polygon", coordinates: [ring] },
    };
  }
  return null;
}
