import { useEffect, useMemo, useRef, useState } from "react";
import {
  Map as MapLibreMap,
  NavigationControl,
  ScaleControl,
  setWorkerUrl,
} from "maplibre-gl";
import mapLibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import "maplibre-gl/dist/maplibre-gl.css";
import { API_BASE_URL } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { ParcelGeometryVersion, SiteFeature, UnitSystem } from "../types/api";
import {
  formatLengthFromMeters,
  SITE_FEATURE_COLORS,
  SITE_FEATURE_LABELS,
} from "../utils/units";

setWorkerUrl(mapLibreWorkerUrl);

interface ParcelMap2DProps {
  geometryVersion: ParcelGeometryVersion;
  unitSystem: UnitSystem;
}

type Ring = number[][];

function extractPolygons(geojson: Record<string, unknown> | null): Ring[][] {
  if (!geojson) return [];
  const geom =
    geojson.type === "Feature"
      ? (geojson.geometry as Record<string, unknown> | undefined)
      : geojson;
  if (!geom || !geom.coordinates) return [];
  if (geom.type === "Polygon") {
    return [geom.coordinates as Ring[]];
  }
  if (geom.type === "MultiPolygon") {
    return geom.coordinates as Ring[][];
  }
  return [];
}

function collectAllPoints(rings: Ring[]): number[][] {
  return rings.flat();
}

export function ParcelMap2D({ geometryVersion, unitSystem }: ParcelMap2DProps) {
  const { t } = useI18n();
  const hasGeoCoords = Boolean(geometryVersion.display_wgs84_geojson);
  const [viewMode, setViewMode] = useState<"maplibre" | "metric_plan">(
    hasGeoCoords ? "maplibre" : "metric_plan",
  );
  const [showBoundary, setShowBoundary] = useState(true);
  const [showDimensions, setShowDimensions] = useState(true);
  const [showFeatures, setShowFeatures] = useState(true);
  const [webglError, setWebglError] = useState<string | null>(null);
  const [tileError, setTileError] = useState<string | null>(null);
  const [tilesLoading, setTilesLoading] = useState(false);
  const [tileRetryNonce, setTileRetryNonce] = useState(0);
  const [cursorCoordinates, setCursorCoordinates] = useState<string | null>(null);

  const mapContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setViewMode(hasGeoCoords ? "maplibre" : "metric_plan");
  }, [geometryVersion.id, hasGeoCoords]);

  // Mount MapLibre GL JS when georeferenced WGS84 coordinates exist
  useEffect(() => {
    if (viewMode !== "maplibre" || !geometryVersion.display_wgs84_geojson) {
      return;
    }
    const container = mapContainerRef.current;
    if (!container) return;

    setWebglError(null);
    setTileError(null);
    setTilesLoading(true);
    let map: MapLibreMap | null = null;
    let resizeObserver: ResizeObserver | null = null;

    try {
      const wgsPolys = extractPolygons(geometryVersion.display_wgs84_geojson);
      const pts = collectAllPoints(wgsPolys.flat());
      let minLon = 180;
      let maxLon = -180;
      let minLat = 90;
      let maxLat = -90;
      for (const [lon, lat] of pts) {
        if (lon < minLon) minLon = lon;
        if (lon > maxLon) maxLon = lon;
        if (lat < minLat) minLat = lat;
        if (lat > maxLat) maxLat = lat;
      }

      const siteFeatureCollection = {
        type: "FeatureCollection" as const,
        features: geometryVersion.site_features_json
          .filter((f) => f.display_wgs84_geometry)
          .map((f) => ({
            type: "Feature" as const,
            properties: {
              label: f.label,
              feature_type: f.feature_type,
              color: SITE_FEATURE_COLORS[f.feature_type] ?? "#475569",
            },
            geometry: f.display_wgs84_geometry as unknown as GeoJSON.Geometry,
          })),
      };

      map = new MapLibreMap({
        container,
        style: {
          version: 8,
          sources: {
            openstreetmap: {
              type: "raster",
              tiles: [
                `${API_BASE_URL}/gis/tiles/street_osm/{z}/{x}/{y}${
                  tileRetryNonce > 0 ? `?retry=${tileRetryNonce}` : ""
                }`,
              ],
              tileSize: 256,
              attribution: "© OpenStreetMap contributors",
            },
            parcel: {
              type: "geojson",
              data: geometryVersion.display_wgs84_geojson as unknown as GeoJSON.Feature,
            },
            "site-features": {
              type: "geojson",
              data: siteFeatureCollection as unknown as GeoJSON.FeatureCollection,
            },
          },
          layers: [
            {
              id: "canvas-bg",
              type: "background",
              paint: { "background-color": "#f8fafc" },
            },
            {
              id: "openstreetmap",
              type: "raster",
              source: "openstreetmap",
              paint: { "raster-opacity": 1 },
            },
            {
              id: "parcel-fill",
              type: "fill",
              source: "parcel",
              paint: {
                "fill-color": "#0ea5e9",
                "fill-opacity": showBoundary ? 0.16 : 0,
              },
            },
            {
              id: "parcel-outline",
              type: "line",
              source: "parcel",
              paint: {
                "line-color": "#0369a1",
                "line-width": showBoundary ? 2.5 : 0,
              },
            },
            {
              id: "site-features-fill",
              type: "fill",
              source: "site-features",
              filter: ["==", ["geometry-type"], "Polygon"],
              paint: {
                "fill-color": ["get", "color"],
                "fill-opacity": showFeatures ? 0.35 : 0,
              },
            },
            {
              id: "site-features-line",
              type: "line",
              source: "site-features",
              paint: {
                "line-color": ["get", "color"],
                "line-width": showFeatures ? 2 : 0,
              },
            },
          ],
        },
        center: [(minLon + maxLon) / 2, (minLat + maxLat) / 2],
        zoom: 16,
      });

      map.addControl(new NavigationControl({ showCompass: true }), "top-right");
      map.addControl(new ScaleControl({ unit: "metric" }), "bottom-left");
      map.on("mousemove", (event) => {
        setCursorCoordinates(
          `${event.lngLat.lat.toFixed(5)}, ${event.lngLat.lng.toFixed(5)}`,
        );
      });
      map.on("mouseout", () => setCursorCoordinates(null));
      map.on("error", (event) => {
        const msg = event?.error?.message ?? "Map tile source temporarily unavailable";
        setTilesLoading(false);
        if (msg.toLowerCase().includes("webgl")) {
          setWebglError(`MapLibre WebGL unavailable (${msg}); showing Metric Plan view.`);
          setViewMode("metric_plan");
        } else {
          setTileError(
            `OpenStreetMap basemap tiles failed to load (${msg}). Your parcel boundary remains intact — retry tiles or switch to Metric Plan view.`,
          );
        }
      });

      map.on("load", () => {
        setTilesLoading(false);
        if (minLon < maxLon && minLat < maxLat) {
          map?.fitBounds(
            [
              [minLon, minLat],
              [maxLon, maxLat],
            ],
            { padding: 48, duration: 0 },
          );
        }
      });
      map.on("idle", () => setTilesLoading(false));

      if (typeof ResizeObserver !== "undefined") {
        resizeObserver = new ResizeObserver(() => {
          map?.resize();
        });
        resizeObserver.observe(container);
      }
    } catch (err) {
      setTilesLoading(false);
      setWebglError(
        err instanceof Error
          ? `MapLibre WebGL unavailable (${err.message}); showing Metric Plan view.`
          : "MapLibre WebGL unavailable; showing Metric Plan view.",
      );
      setViewMode("metric_plan");
    }

    return () => {
      resizeObserver?.disconnect();
      map?.remove();
    };
  }, [viewMode, geometryVersion, showBoundary, showFeatures, tileRetryNonce]);

  // SVG Metric Engineering Plan projection
  const svgPlan = useMemo(() => {
    const polys = extractPolygons(geometryVersion.projected_geometry_geojson);
    const bounds = geometryVersion.bounds_projected;
    if (polys.length === 0 || bounds.length !== 4) return null;

    const [minX, minY, maxX, maxY] = bounds;
    const width = Math.max(maxX - minX, 1);
    const height = Math.max(maxY - minY, 1);
    const viewW = 640;
    const viewH = 400;
    const pad = 44;
    const scale = Math.min((viewW - pad * 2) / width, (viewH - pad * 2) / height);

    const offsetX = (viewW - width * scale) / 2;
    const offsetY = (viewH - height * scale) / 2;

    const toSvg = (x: number, y: number): [number, number] => [
      offsetX + (x - minX) * scale,
      viewH - offsetY - (y - minY) * scale,
    ];

    const parcelPath = polys
      .map((poly) =>
        poly
          .map((ring) => {
            const cmds = ring.map(([x, y], idx) => {
              const [sx, sy] = toSvg(x, y);
              return `${idx === 0 ? "M" : "L"}${sx.toFixed(2)},${sy.toFixed(2)}`;
            });
            return `${cmds.join(" ")} Z`;
          })
          .join(" "),
      )
      .join(" ");

    const edgeLabels: Array<{ x: number; y: number; text: string }> = [];
    const outerRing = polys[0]?.[0] ?? [];
    if (outerRing.length >= 2 && outerRing.length <= 25) {
      for (let i = 0; i < outerRing.length - 1; i += 1) {
        const [x1, y1] = outerRing[i];
        const [x2, y2] = outerRing[i + 1];
        const len = Math.hypot(x2 - x1, y2 - y1);
        const [sx1, sy1] = toSvg(x1, y1);
        const [sx2, sy2] = toSvg(x2, y2);
        edgeLabels.push({
          x: (sx1 + sx2) / 2,
          y: (sy1 + sy2) / 2 - 4,
          text: formatLengthFromMeters(len, unitSystem),
        });
      }
    }

    const renderedFeatures = geometryVersion.site_features_json.map((feat: SiteFeature) => {
      const geom = feat.projected_geometry;
      const gType = geom.type as string;
      const color = SITE_FEATURE_COLORS[feat.feature_type] ?? "#475569";

      if (gType === "Polygon" || gType === "MultiPolygon") {
        const fPolys = extractPolygons(geom);
        const d = fPolys
          .map((poly) =>
            poly
              .map((ring) =>
                ring
                  .map(([x, y], idx) => {
                    const [sx, sy] = toSvg(x, y);
                    return `${idx === 0 ? "M" : "L"}${sx.toFixed(2)},${sy.toFixed(2)}`;
                  })
                  .join(" "),
              )
              .join(" Z ") + " Z",
          )
          .join(" ");
        return { kind: "path" as const, id: feat.id, label: feat.label, d, color, fill: true };
      }

      if (gType === "LineString") {
        const coords = geom.coordinates as number[][];
        const d = coords
          .map(([x, y], idx) => {
            const [sx, sy] = toSvg(x, y);
            return `${idx === 0 ? "M" : "L"}${sx.toFixed(2)},${sy.toFixed(2)}`;
          })
          .join(" ");
        return { kind: "path" as const, id: feat.id, label: feat.label, d, color, fill: false };
      }

      if (gType === "Point") {
        const [x, y] = geom.coordinates as number[];
        const [sx, sy] = toSvg(x, y);
        return { kind: "point" as const, id: feat.id, label: feat.label, cx: sx, cy: sy, color };
      }

      return null;
    });

    return { viewW, viewH, parcelPath, edgeLabels, renderedFeatures };
  }, [geometryVersion, unitSystem]);

  return (
    <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <label className="flex items-center gap-1.5 text-slate-700">
            <input
              type="checkbox"
              checked={showBoundary}
              onChange={(e) => setShowBoundary(e.target.checked)}
            />
            Parcel boundary
          </label>
          <label className="flex items-center gap-1.5 text-slate-700">
            <input
              type="checkbox"
              checked={showDimensions}
              onChange={(e) => setShowDimensions(e.target.checked)}
            />
            Edge lengths
          </label>
          <label className="flex items-center gap-1.5 text-slate-700">
            <input
              type="checkbox"
              checked={showFeatures}
              onChange={(e) => setShowFeatures(e.target.checked)}
            />
            Site features ({geometryVersion.site_features_json.length})
          </label>
        </div>

        <div className="flex items-center rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-xs">
          {hasGeoCoords && (
            <button
              type="button"
              onClick={() => setViewMode("maplibre")}
              className={`rounded-md px-2.5 py-1 font-medium ${
                viewMode === "maplibre"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-600"
              }`}
            >
              MapLibre 2D
            </button>
          )}
          <button
            type="button"
            onClick={() => setViewMode("metric_plan")}
            className={`rounded-md px-2.5 py-1 font-medium ${
              viewMode === "metric_plan"
                ? "bg-white text-slate-900 shadow-xs"
                : "text-slate-600"
            }`}
          >
            Metric Plan
          </button>
        </div>
      </div>

      {webglError && (
        <p className="rounded bg-amber-50 px-2.5 py-1 text-xs text-amber-800">{webglError}</p>
      )}

      {tileError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900"
        >
          <span>{tileError}</span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setTileError(null);
                setTileRetryNonce((n) => n + 1);
              }}
              className="rounded border border-amber-400 bg-white px-2.5 py-1 font-semibold text-amber-900 hover:bg-amber-100"
            >
              {t("map.retryTilesBtn")}
            </button>
            <button
              type="button"
              onClick={() => setViewMode("metric_plan")}
              className="rounded border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-800 hover:bg-slate-100"
            >
              {t("map.metricPlanFallbackBtn")}
            </button>
          </div>
        </div>
      )}

      {viewMode === "maplibre" && hasGeoCoords ? (
        <div>
          <p className="mb-2 text-xs text-slate-600">{t("map.basemapNotice")}</p>
          <div dir="ltr" className="relative">
            <div
              ref={mapContainerRef}
              aria-label="MapLibre 2D Parcel Canvas"
              className="h-80 w-full overflow-hidden rounded-lg border border-slate-200 bg-slate-50"
            />
            {tilesLoading && (
              <div
                role="status"
                className="pointer-events-none absolute right-12 top-2 rounded bg-white/95 px-2.5 py-1 text-[11px] font-medium text-slate-700 shadow"
              >
                {t("map.loadingTiles")}
              </div>
            )}
            {cursorCoordinates && (
              <output className="absolute left-2 top-2 rounded bg-white/95 px-2 py-1 text-xs text-slate-700 shadow">
                Lat, lon: {cursorCoordinates}
              </output>
            )}
          </div>
        </div>
      ) : svgPlan ? (
        <div dir="ltr" className="overflow-hidden rounded-lg border border-slate-200 bg-slate-50">
          <svg
            viewBox={`0 0 ${svgPlan.viewW} ${svgPlan.viewH}`}
            className="h-80 w-full"
            role="img"
            aria-label="Metric Parcel Plan View"
          >
            {showBoundary && (
              <path
                d={svgPlan.parcelPath}
                fill="#bae6fd"
                fillOpacity={0.45}
                fillRule="evenodd"
                stroke="#0369a1"
                strokeWidth={2.5}
              />
            )}

            {showFeatures &&
              svgPlan.renderedFeatures.map((item) => {
                if (!item) return null;
                if (item.kind === "point") {
                  return (
                    <g key={item.id}>
                      <circle cx={item.cx} cy={item.cy} r={6} fill={item.color} />
                      <text
                        x={item.cx + 8}
                        y={item.cy + 4}
                        fontSize={11}
                        fill="#0f172a"
                      >
                        {item.label}
                      </text>
                    </g>
                  );
                }
                return (
                  <path
                    key={item.id}
                    d={item.d}
                    fill={item.fill ? item.color : "none"}
                    fillOpacity={item.fill ? 0.35 : 0}
                    stroke={item.color}
                    strokeWidth={2}
                  />
                );
              })}

            {showDimensions &&
              svgPlan.edgeLabels.map((lbl, idx) => (
                <text
                  key={`${lbl.text}-${idx}`}
                  x={lbl.x}
                  y={lbl.y}
                  textAnchor="middle"
                  fontSize={11}
                  fontWeight={600}
                  fill="#0f172a"
                >
                  {lbl.text}
                </text>
              ))}
          </svg>
        </div>
      ) : (
        <div className="rounded-lg border border-dashed border-slate-300 p-6 text-center text-xs text-slate-500">
          No planar geometry coordinates to render yet.
        </div>
      )}

      {geometryVersion.site_features_json.length > 0 && (
        <div className="flex flex-wrap gap-2 text-[11px] text-slate-700">
          {geometryVersion.site_features_json.map((feat) => (
            <span
              key={feat.id}
              className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5"
            >
              <span
                className="h-2 w-2 rounded-full"
                style={{ backgroundColor: SITE_FEATURE_COLORS[feat.feature_type] }}
              />
              {feat.label} ({SITE_FEATURE_LABELS[feat.feature_type]})
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
