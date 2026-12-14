import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import {
  API_BASE_URL,
  downloadAuthenticatedBlob,
  geocodeLocation,
  getGisProviders,
  getStreetViewStatus,
  reverseGeocodeLocation,
} from "../../api/client";
import type {
  AreaUnit,
  GeocodedLocation,
  GisLayerSpec,
  GisProvidersResponse,
  SiteFeatureType,
  StreetViewStatusResponse,
} from "../../types/api";
import {
  buildRectanglePoints,
  deduplicateAdjacentPoints,
  measureGeoPolygon,
  measurePolylineMeters,
  type DraftLandFeature,
  type GeoPolygonMeasurement,
  type LatLngPoint,
} from "../../utils/gisGeometry";
import { useI18n } from "../../i18n/I18nContext";
import type { AppLanguage } from "../../utils/i18n";
import {
  convertAreaFromSqmAllUnits,
  formatAreaValueInUnit,
  SITE_FEATURE_COLORS,
  SITE_FEATURE_LABELS,
} from "../../utils/units";

export type MapToolMode =
  | "pan"
  | "draw_polygon"
  | "draw_rect"
  | "edit_vertices"
  | "measure_distance"
  | "measure_area"
  | "place_feature";

interface LandRegistrationMapProps {
  token: string;
  language?: AppLanguage;
  areaUnit?: AreaUnit;
  initialBoundaryPoints?: LatLngPoint[];
  initialFeatures?: DraftLandFeature[];
  focusLocation?: {
    lat: number;
    lon: number;
    label?: string;
    bbox?: number[] | null;
  } | null;
  onBoundaryChange: (points: LatLngPoint[], measurement: GeoPolygonMeasurement) => void;
  onFeaturesChange: (features: DraftLandFeature[]) => void;
  onLocationSuggested?: (loc: GeocodedLocation) => void;
}

const DEFAULT_LAYERS_FALLBACK: GisLayerSpec[] = [
  {
    id: "satellite",
    name: "Satellite Imagery (Esri World Imagery)",
    category: "base",
    status: "available_dev_tier",
    provider_name: "Esri World Imagery",
    tile_url:
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    overlay_url: null,
    wms_layers: null,
    attribution: "Tiles © Esri",
    max_zoom: 19,
    dataset_source: "Esri World Imagery",
    dataset_date: null,
    limitations: "Visual context only; not an official cadastral survey.",
    is_official_legal_layer: false,
  },
  {
    id: "street",
    name: "Street Map",
    category: "base",
    status: "available_dev_tier",
    provider_name: "OpenStreetMap",
    tile_url: "/gis/tiles/street_osm/{z}/{x}/{y}",
    overlay_url: null,
    wms_layers: null,
    attribution: "© OpenStreetMap contributors",
    max_zoom: 19,
    dataset_source: "OpenStreetMap (Cached Server Proxy)",
    dataset_date: null,
    limitations:
      "Proxied via Smart Division tile cache with street fallback; visual context only.",
    is_official_legal_layer: false,
  },
  {
    id: "topographic",
    name: "Topographic",
    category: "base",
    status: "available_dev_tier",
    provider_name: "OpenTopoMap",
    tile_url: "/gis/tiles/topo_osm/{z}/{x}/{y}",
    overlay_url: null,
    wms_layers: null,
    attribution: "© OpenTopoMap (CC-BY-SA)",
    max_zoom: 17,
    dataset_source: "OpenTopoMap (Cached Server Proxy)",
    dataset_date: null,
    limitations: "Proxied via server cache; contours are approximate.",
    is_official_legal_layer: false,
  },
];

function resolveTileUrl(rawUrl: string): string {
  if (rawUrl.startsWith("/")) {
    return `${API_BASE_URL}${rawUrl}`;
  }
  return rawUrl;
}

const EMPTY_BOUNDARY_POINTS: LatLngPoint[] = [];
const EMPTY_DRAFT_FEATURES: DraftLandFeature[] = [];

export function LandRegistrationMap({
  token,
  language = "en",
  areaUnit = "acre",
  initialBoundaryPoints = EMPTY_BOUNDARY_POINTS,
  initialFeatures = EMPTY_DRAFT_FEATURES,
  focusLocation = null,
  onBoundaryChange,
  onFeaturesChange,
  onLocationSuggested,
}: LandRegistrationMapProps) {
  const { language: contextLanguage, t } = useI18n();
  const activeLanguage = language || contextLanguage;
  const isTe = activeLanguage === "te";
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const mapElRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const baseLayerGroupRef = useRef<L.LayerGroup | null>(null);
  const overlayLayerGroupRef = useRef<L.LayerGroup | null>(null);
  const drawLayerGroupRef = useRef<L.LayerGroup | null>(null);

  const [providers, setProviders] = useState<GisProvidersResponse | null>(null);
  const [activeBaseLayerId, setActiveBaseLayerId] = useState<string>("satellite");
  const [activeOverlayIds, setActiveOverlayIds] = useState<string[]>([]);
  const [showLayerPanel, setShowLayerPanel] = useState(false);
  const [showLegend, setShowLegend] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);

  // Interactive boundary drawing with undo/redo
  const [boundaryPoints, setBoundaryPoints] = useState<LatLngPoint[]>(initialBoundaryPoints);
  const [undoStack, setUndoStack] = useState<LatLngPoint[][]>([]);
  const [redoStack, setRedoStack] = useState<LatLngPoint[][]>([]);
  const [rectFirstCorner, setRectFirstCorner] = useState<LatLngPoint | null>(null);
  const [toolMode, setToolMode] = useState<MapToolMode>("draw_polygon");

  // Measurement rulers (do NOT overwrite land boundary)
  const [measurePoints, setMeasurePoints] = useState<LatLngPoint[]>([]);

  // Location-based Land Input Features on map
  const [features, setFeatures] = useState<DraftLandFeature[]>(initialFeatures);
  const [newFeatureType, setNewFeatureType] = useState<SiteFeatureType>("water_body");
  const [newFeatureGeomKind, setNewFeatureGeomKind] = useState<"Point" | "LineString" | "Polygon">(
    "Point",
  );
  const [newFeatureLabel, setNewFeatureLabel] = useState("Borewell / Water Point");
  const [pendingFeaturePoints, setPendingFeaturePoints] = useState<LatLngPoint[]>([]);

  // Location search, GPS & street-level inspection
  const [searchText, setSearchText] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchResults, setSearchResults] = useState<GeocodedLocation[]>([]);
  const [gpsStatus, setGpsStatus] = useState<string | null>(null);
  const [mapNotice, setMapNotice] = useState<string | null>(null);
  const [tilesLoading, setTilesLoading] = useState(false);
  const [tileLoadError, setTileLoadError] = useState<string | null>(null);
  const [tileRetryNonce, setTileRetryNonce] = useState(0);
  const [cursorCoords, setCursorCoords] = useState<LatLngPoint | null>(null);
  const [streetViewStatus, setStreetViewStatus] = useState<StreetViewStatusResponse | null>(null);
  const [streetViewBlobUrl, setStreetViewBlobUrl] = useState<string | null>(null);

  const commitBoundaryUpdate = useCallback(
    (nextPts: LatLngPoint[]) => {
      setBoundaryPoints((prev) => {
        setUndoStack((st) => [...st.slice(-30), prev]);
        setRedoStack([]);
        return nextPts;
      });
    },
    [],
  );

  // Sync external initial boundary/features only when parent switches parcel cleanly
  useEffect(() => {
    setBoundaryPoints(initialBoundaryPoints);
    setUndoStack([]);
    setRedoStack([]);
  }, [initialBoundaryPoints]);

  useEffect(() => {
    setFeatures(initialFeatures);
  }, [initialFeatures]);

  // Fetch modular GIS provider catalog from server (never exposes secrets)
  useEffect(() => {
    let cancelled = false;
    getGisProviders(token)
      .then((res) => {
        if (!cancelled) setProviders(res);
      })
      .catch(() => {
        // Fallback layers still render safely offline / in unit mocks
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const layers = providers?.layers ?? DEFAULT_LAYERS_FALLBACK;
  const baseLayers = useMemo(() => layers.filter((l) => l.category === "base"), [layers]);
  const overlayLayers = useMemo(() => layers.filter((l) => l.category !== "base"), [layers]);
  const activeBaseSpec = useMemo(
    () => baseLayers.find((l) => l.id === activeBaseLayerId) ?? baseLayers[0],
    [baseLayers, activeBaseLayerId],
  );

  // Live Turf.js measurement
  const measurement = useMemo(() => measureGeoPolygon(boundaryPoints), [boundaryPoints]);
  const rulerDistanceM = useMemo(() => measurePolylineMeters(measurePoints), [measurePoints]);
  const rulerArea = useMemo(() => measureGeoPolygon(measurePoints), [measurePoints]);

  useEffect(() => {
    onBoundaryChange(boundaryPoints, measurement);
  }, [boundaryPoints, measurement, onBoundaryChange]);

  useEffect(() => {
    onFeaturesChange(features);
  }, [features, onFeaturesChange]);

  // Initialize Leaflet Map once
  useEffect(() => {
    const el = mapElRef.current;
    if (!el || mapRef.current) return;
    let resizeObserver: ResizeObserver | null = null;

    try {
      const startCenter: [number, number] =
        initialBoundaryPoints.length > 0
          ? [initialBoundaryPoints[0].lat, initialBoundaryPoints[0].lng]
          : [17.385, 78.4867];
      const map = L.map(el, {
        center: startCenter,
        zoom: initialBoundaryPoints.length > 0 ? 16 : 6,
        zoomControl: false,
      });

      baseLayerGroupRef.current = L.layerGroup().addTo(map);
      overlayLayerGroupRef.current = L.layerGroup().addTo(map);
      drawLayerGroupRef.current = L.layerGroup().addTo(map);
      L.control.scale({ metric: true, imperial: false, position: "bottomleft" }).addTo(map);

      map.on("mousemove", (evt: L.LeafletMouseEvent) => {
        setCursorCoords({ lat: evt.latlng.lat, lng: evt.latlng.lng });
      });
      map.on("mouseout", () => setCursorCoords(null));

      mapRef.current = map;

      if (initialBoundaryPoints.length >= 3) {
        const bounds = L.latLngBounds(initialBoundaryPoints.map((p) => [p.lat, p.lng]));
        map.fitBounds(bounds, { padding: [36, 36], maxZoom: 18 });
      }

      if (typeof ResizeObserver !== "undefined") {
        resizeObserver = new ResizeObserver(() => {
          mapRef.current?.invalidateSize({ animate: false });
        });
        resizeObserver.observe(el);
      }
    } catch {
      setMapNotice(
        isTe
          ? "మ్యాప్ కంట్రోల్ లోడ్ కాలేదు."
          : "Interactive Leaflet canvas could not initialize in this environment.",
      );
    }

    return () => {
      resizeObserver?.disconnect();
      mapRef.current?.remove();
      mapRef.current = null;
      baseLayerGroupRef.current = null;
      overlayLayerGroupRef.current = null;
      drawLayerGroupRef.current = null;
    };
    // Intentionally initialize once
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Fly map when focusLocation updates (from Method C or village selection)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focusLocation) return;
    if (focusLocation.bbox && focusLocation.bbox.length === 4) {
      const [s, n, w, e] = focusLocation.bbox;
      if (s !== n && w !== e) {
        map.fitBounds(
          [
            [s, w],
            [n, e],
          ],
          { maxZoom: 16, padding: [24, 24] },
        );
        return;
      }
    }
    map.setView([focusLocation.lat, focusLocation.lon], 16);
  }, [focusLocation]);

  // Switch tile layers WITHOUT altering user's boundary or features
  useEffect(() => {
    const baseGroup = baseLayerGroupRef.current;
    const overlayGroup = overlayLayerGroupRef.current;
    if (!baseGroup || !overlayGroup) return;

    baseGroup.clearLayers();
    setTileLoadError(null);
    let tileErrors = 0;

    const attachTileListeners = (tileLayer: L.TileLayer, layerName: string) => {
      tileLayer.on("loading", () => {
        setTilesLoading(true);
      });
      tileLayer.on("load", () => {
        setTilesLoading(false);
        if (tileErrors === 0) {
          setTileLoadError(null);
        }
      });
      tileLayer.on("tileerror", () => {
        tileErrors += 1;
        setTilesLoading(false);
        setTileLoadError(
          isTe
            ? `${layerName} టైల్స్ లోడ్ కాలేదు. మళ్ళీ ప్రయత్నించండి లేదా Satellite లేయర్‌కు మారండి.`
            : `${layerName} map tiles failed to load (${tileErrors} tile error${
                tileErrors === 1 ? "" : "s"
              }). Your boundary points are preserved — retry tiles or switch base layer.`,
        );
      });
      return tileLayer;
    };

    const withRetry = (url: string) =>
      tileRetryNonce > 0 ? `${url}${url.includes("?") ? "&" : "?"}retry=${tileRetryNonce}` : url;

    if (activeBaseSpec?.tile_url) {
      attachTileListeners(
        L.tileLayer(withRetry(resolveTileUrl(activeBaseSpec.tile_url)), {
          attribution: activeBaseSpec.attribution,
          maxZoom: activeBaseSpec.max_zoom || 19,
        }),
        activeBaseSpec.name,
      ).addTo(baseGroup);
    }
    if (activeBaseSpec?.overlay_url) {
      attachTileListeners(
        L.tileLayer(withRetry(resolveTileUrl(activeBaseSpec.overlay_url)), {
          attribution: activeBaseSpec.attribution,
          maxZoom: activeBaseSpec.max_zoom || 19,
        }),
        `${activeBaseSpec.name} labels`,
      ).addTo(baseGroup);
    }

    overlayGroup.clearLayers();
    for (const ovId of activeOverlayIds) {
      const spec = overlayLayers.find((o) => o.id === ovId);
      if (spec?.tile_url && spec.status !== "requires_authorized_dataset") {
        attachTileListeners(
          L.tileLayer(withRetry(resolveTileUrl(spec.tile_url)), {
            attribution: spec.attribution,
            maxZoom: spec.max_zoom || 18,
            opacity: 0.72,
          }),
          spec.name,
        ).addTo(overlayGroup);
      }
    }
  }, [activeBaseSpec, activeOverlayIds, overlayLayers, tileRetryNonce, isTe]);

  // Handle map click according to active toolMode
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const handleClick = (evt: L.LeafletMouseEvent) => {
      const pt: LatLngPoint = {
        lat: Number(evt.latlng.lat.toFixed(7)),
        lng: Number(evt.latlng.lng.toFixed(7)),
      };

      if (toolMode === "draw_polygon") {
        commitBoundaryUpdate([...boundaryPoints, pt]);
      } else if (toolMode === "draw_rect") {
        if (!rectFirstCorner) {
          setRectFirstCorner(pt);
          setMapNotice(
            isTe
              ? "ఇప్పుడు వ్యతిరేక మూలను నొక్కండి."
              : "Tap the opposite corner on the map to finish the rectangle.",
          );
        } else {
          const rectPts = buildRectanglePoints(rectFirstCorner, pt);
          setRectFirstCorner(null);
          commitBoundaryUpdate(rectPts);
          setToolMode("edit_vertices");
          setMapNotice(null);
        }
      } else if (toolMode === "measure_distance" || toolMode === "measure_area") {
        setMeasurePoints((prev) => [...prev, pt]);
      } else if (toolMode === "place_feature") {
        if (newFeatureGeomKind === "Point") {
          const created: DraftLandFeature = {
            id: `feat-${Date.now()}`,
            featureType: newFeatureType,
            geomKind: "Point",
            label: newFeatureLabel.trim() || SITE_FEATURE_LABELS[newFeatureType],
            notes: `Dropped on map at ${pt.lat.toFixed(5)}, ${pt.lng.toFixed(5)}`,
            points: [pt],
          };
          setFeatures((prev) => [...prev, created]);
          setPendingFeaturePoints([]);
        } else {
          setPendingFeaturePoints((prev) => [...prev, pt]);
        }
      }
    };

    map.on("click", handleClick);
    return () => {
      map.off("click", handleClick);
    };
  }, [
    toolMode,
    boundaryPoints,
    rectFirstCorner,
    newFeatureGeomKind,
    newFeatureType,
    newFeatureLabel,
    commitBoundaryUpdate,
    isTe,
  ]);

  // Sync rendered vector boundary, draggable vertices, rulers, and placed land features
  useEffect(() => {
    const group = drawLayerGroupRef.current;
    if (!group) return;
    group.clearLayers();

    // Drawn parcel boundary
    if (boundaryPoints.length >= 3) {
      L.polygon(
        boundaryPoints.map((p) => [p.lat, p.lng] as [number, number]),
        {
          color: measurement.hasSelfIntersection ? "#dc2626" : "#0284c7",
          weight: 3,
          fillColor: measurement.hasSelfIntersection ? "#f87171" : "#38bdf8",
          fillOpacity: 0.22,
        },
      ).addTo(group);
    } else if (boundaryPoints.length >= 2) {
      L.polyline(
        boundaryPoints.map((p) => [p.lat, p.lng] as [number, number]),
        { color: "#0284c7", weight: 2.5, dashArray: "6 4" },
      ).addTo(group);
    }

    // Vertex markers (draggable in edit mode, clickable to remove if needed)
    boundaryPoints.forEach((pt, idx) => {
      const marker = L.marker([pt.lat, pt.lng], {
        draggable: toolMode === "edit_vertices",
        icon: L.divIcon({
          className: "sd-vertex-handle",
          html: `<div style="width:16px;height:16px;border-radius:999px;background:#0369a1;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,0.45);display:flex;align-items:center;justify-content:center;color:#fff;font-size:9px;font-weight:700;">${idx + 1}</div>`,
          iconSize: [16, 16],
          iconAnchor: [8, 8],
        }),
      }).addTo(group);

      if (toolMode === "edit_vertices") {
        marker.on("dragend", () => {
          const nextLL = marker.getLatLng();
          const updated = boundaryPoints.map((p, i) =>
            i === idx ? { lat: nextLL.lat, lng: nextLL.lng } : p,
          );
          commitBoundaryUpdate(updated);
        });
        marker.on("contextmenu", () => {
          if (boundaryPoints.length > 3) {
            commitBoundaryUpdate(boundaryPoints.filter((_, i) => i !== idx));
          }
        });
      }
    });

    // Edge midpoint insert handles in edit mode
    if (toolMode === "edit_vertices" && boundaryPoints.length >= 3) {
      boundaryPoints.forEach((pt, idx) => {
        const next = boundaryPoints[(idx + 1) % boundaryPoints.length];
        const midLat = (pt.lat + next.lat) / 2;
        const midLng = (pt.lng + next.lng) / 2;
        const midMarker = L.marker([midLat, midLng], {
          icon: L.divIcon({
            className: "sd-midpoint-handle",
            html: `<div style="width:14px;height:14px;border-radius:999px;background:#fff;border:2px solid #0369a1;color:#0369a1;font-size:10px;line-height:10px;text-align:center;font-weight:700;cursor:pointer;">+</div>`,
            iconSize: [14, 14],
            iconAnchor: [7, 7],
          }),
        }).addTo(group);
        midMarker.on("click", (e) => {
          L.DomEvent.stopPropagation(e);
          const inserted = [
            ...boundaryPoints.slice(0, idx + 1),
            { lat: midLat, lng: midLng },
            ...boundaryPoints.slice(idx + 1),
          ];
          commitBoundaryUpdate(inserted);
        });
      });
    }

    // Placed land input features
    features.forEach((feat) => {
      const color = SITE_FEATURE_COLORS[feat.featureType] ?? "#475569";
      if (feat.geomKind === "Point" && feat.points[0]) {
        L.circleMarker([feat.points[0].lat, feat.points[0].lng], {
          radius: 7,
          color: "#ffffff",
          weight: 2,
          fillColor: color,
          fillOpacity: 0.95,
        })
          .bindTooltip(`${feat.label} (${SITE_FEATURE_LABELS[feat.featureType]})`)
          .addTo(group);
      } else if (feat.geomKind === "LineString" && feat.points.length >= 2) {
        L.polyline(
          feat.points.map((p) => [p.lat, p.lng] as [number, number]),
          { color, weight: 4 },
        )
          .bindTooltip(feat.label)
          .addTo(group);
      } else if (feat.geomKind === "Polygon" && feat.points.length >= 3) {
        L.polygon(
          feat.points.map((p) => [p.lat, p.lng] as [number, number]),
          { color, weight: 2, fillColor: color, fillOpacity: 0.32 },
        )
          .bindTooltip(feat.label)
          .addTo(group);
      }
    });

    // Pending feature sketch
    if (pendingFeaturePoints.length >= 2) {
      L.polyline(
        pendingFeaturePoints.map((p) => [p.lat, p.lng] as [number, number]),
        { color: "#f59e0b", weight: 3, dashArray: "5 4" },
      ).addTo(group);
    }

    // Measurement ruler graphics
    if (measurePoints.length >= 2) {
      L.polyline(
        measurePoints.map((p) => [p.lat, p.lng] as [number, number]),
        { color: "#9333ea", weight: 2.5, dashArray: "4 4" },
      ).addTo(group);
    }
    if (toolMode === "measure_area" && measurePoints.length >= 3) {
      L.polygon(
        measurePoints.map((p) => [p.lat, p.lng] as [number, number]),
        { color: "#9333ea", weight: 1.5, fillColor: "#c084fc", fillOpacity: 0.2 },
      ).addTo(group);
    }
  }, [
    boundaryPoints,
    features,
    pendingFeaturePoints,
    measurePoints,
    toolMode,
    measurement.hasSelfIntersection,
    commitBoundaryUpdate,
  ]);

  function handleUndo() {
    if (undoStack.length === 0) return;
    const prev = undoStack[undoStack.length - 1];
    setUndoStack((st) => st.slice(0, -1));
    setRedoStack((st) => [boundaryPoints, ...st]);
    setBoundaryPoints(prev);
  }

  function handleRedo() {
    if (redoStack.length === 0) return;
    const next = redoStack[0];
    setRedoStack((st) => st.slice(1));
    setUndoStack((st) => [...st, boundaryPoints]);
    setBoundaryPoints(next);
  }

  function handleClearBoundary() {
    if (boundaryPoints.length === 0) return;
    commitBoundaryUpdate([]);
    setRectFirstCorner(null);
  }

  function handleFinishPendingFeature() {
    const pts = deduplicateAdjacentPoints(pendingFeaturePoints);
    if (newFeatureGeomKind === "LineString" && pts.length < 2) {
      setMapNotice("Click at least 2 points on the map to draw a road/canal line.");
      return;
    }
    if (newFeatureGeomKind === "Polygon" && pts.length < 3) {
      setMapNotice("Click at least 3 points on the map to enclose a zone.");
      return;
    }
    const created: DraftLandFeature = {
      id: `feat-${Date.now()}`,
      featureType: newFeatureType,
      geomKind: newFeatureGeomKind,
      label: newFeatureLabel.trim() || SITE_FEATURE_LABELS[newFeatureType],
      notes: "Marked on map by location",
      points: pts,
    };
    setFeatures((prev) => [...prev, created]);
    setPendingFeaturePoints([]);
    setMapNotice(null);
  }

  async function handleSearchPlace() {
    if (searchText.trim().length < 2) return;
    setSearching(true);
    setMapNotice(null);
    try {
      const res = await geocodeLocation(token, searchText.trim(), 6);
      setSearchResults(res.results);
      if (res.results.length === 0) {
        setMapNotice("No matching village or place found. Try district + state or nearby town.");
      }
    } catch (err) {
      setMapNotice(err instanceof Error ? err.message : "Location search unavailable right now.");
    } finally {
      setSearching(false);
    }
  }

  function handleSelectSearchMatch(loc: GeocodedLocation) {
    setSearchResults([]);
    onLocationSuggested?.(loc);
    const map = mapRef.current;
    if (map) {
      if (loc.bbox && loc.bbox.length === 4) {
        const [s, n, w, e] = loc.bbox;
        if (s !== n && w !== e) {
          map.fitBounds(
            [
              [s, w],
              [n, e],
            ],
            { maxZoom: 16, padding: [24, 24] },
          );
          return;
        }
      }
      map.setView([loc.lat, loc.lon], 16);
    }
  }

  function handleUseMyLocation() {
    if (!navigator.geolocation) {
      setGpsStatus("Browser GPS is not supported on this device. Use Search Village instead.");
      return;
    }
    setGpsStatus("Requesting browser GPS permission...");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const { latitude, longitude, accuracy } = pos.coords;
        setGpsStatus(
          `GPS located (${latitude.toFixed(5)}, ${longitude.toFixed(5)}, ±${Math.round(accuracy)} m).`,
        );
        mapRef.current?.setView([latitude, longitude], 17);
        void reverseGeocodeLocation(token, latitude, longitude)
          .then((rev) => {
            if (rev.result) {
              onLocationSuggested?.(rev.result);
              setGpsStatus(
                `GPS located (${latitude.toFixed(5)}, ${longitude.toFixed(5)}) — ${rev.notice}`,
              );
            }
          })
          .catch(() => {
            // Keep GPS coordinates even if reverse lookup is offline
          });
      },
      () => {
        setGpsStatus("GPS permission denied or unavailable. Search by village name instead.");
      },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  }

  async function handleCheckStreetView() {
    const center =
      boundaryPoints.length > 0
        ? boundaryPoints[0]
        : focusLocation
          ? { lat: focusLocation.lat, lng: focusLocation.lon }
          : mapRef.current
            ? { lat: mapRef.current.getCenter().lat, lng: mapRef.current.getCenter().lng }
            : { lat: 17.385, lng: 78.4867 };
    try {
      const sv = await getStreetViewStatus(token, center.lat, center.lng);
      setStreetViewStatus(sv);
      if (sv.available && sv.image_proxy_url) {
        const blob = await downloadAuthenticatedBlob(token, sv.image_proxy_url);
        setStreetViewBlobUrl(URL.createObjectURL(blob));
      } else {
        setStreetViewBlobUrl(null);
      }
    } catch (err) {
      setMapNotice(err instanceof Error ? err.message : "Could not check Street View coverage.");
    }
  }

  function handleToggleOverlay(spec: GisLayerSpec) {
    if (spec.status === "requires_authorized_dataset") {
      setMapNotice(`${spec.name}: ${spec.limitations}`);
      return;
    }
    setActiveOverlayIds((prev) =>
      prev.includes(spec.id) ? prev.filter((id) => id !== spec.id) : [...prev, spec.id],
    );
  }

  function handleToggleFullscreen() {
    const next = !isFullscreen;
    setIsFullscreen(next);
    if (next && wrapperRef.current?.requestFullscreen) {
      void wrapperRef.current.requestFullscreen().catch(() => {
        // CSS fullscreen wrapper stays active cleanly
      });
    } else if (!next && document.fullscreenElement && document.exitFullscreen) {
      void document.exitFullscreen().catch(() => {});
    }
    setTimeout(() => mapRef.current?.invalidateSize(), 150);
  }

  const unitConv = convertAreaFromSqmAllUnits(measurement.areaSqm);

  return (
    <div
      ref={wrapperRef}
      className={`space-y-3 rounded-xl border border-slate-200 bg-white p-3 sm:p-4 ${
        isFullscreen ? "fixed inset-0 z-50 overflow-y-auto bg-white p-4" : ""
      }`}
    >
      {/* Top Bar: Place Search + GPS + Fullscreen + Layers */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex min-w-[220px] flex-1 gap-1.5">
          <input
            type="text"
            aria-label={isTe ? "గ్రామం లేదా ప్రాంతం వెతకండి" : "Search village, mandal, PIN, or place"}
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                void handleSearchPlace();
              }
            }}
            placeholder={
              isTe
                ? "గ్రామం, మండలం, జిల్లా లేదా PIN కోడ్ నమోదు చేయండి..."
                : "Search country, state, district, mandal, village, or PIN..."
            }
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          />
          <button
            type="button"
            onClick={() => void handleSearchPlace()}
            disabled={searching}
            className="shrink-0 rounded-lg bg-slate-900 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
          >
            {searching ? "..." : isTe ? "వెతకండి" : "Search"}
          </button>
        </div>

        <button
          type="button"
          onClick={handleUseMyLocation}
          className="rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-900 hover:bg-emerald-100"
        >
          {isTe ? "నా లొకేషన్ ఉపయోగించండి" : "Use My Location"}
        </button>

        <button
          type="button"
          onClick={() => setShowLayerPanel((p) => !p)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-800 hover:bg-slate-50"
        >
          {isTe ? "మ్యాప్ లేయర్లు" : `Layers (${activeBaseLayerId})`}
        </button>

        <button
          type="button"
          onClick={() => void handleCheckStreetView()}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-800 hover:bg-slate-50"
        >
          {isTe ? "స్ట్రీట్ వ్యూ" : "Street View"}
        </button>

        <button
          type="button"
          onClick={handleToggleFullscreen}
          aria-label="Toggle map fullscreen"
          className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs font-medium text-slate-800 hover:bg-slate-50"
        >
          {isFullscreen ? "Exit Full" : "Full Screen"}
        </button>
      </div>

      {/* Geocode dropdown matches */}
      {searchResults.length > 0 && (
        <ul className="divide-y divide-slate-100 rounded-lg border border-sky-200 bg-sky-50/40 text-xs">
          {searchResults.map((loc, idx) => (
            <li key={`${loc.lat}-${loc.lon}-${idx}`}>
              <button
                type="button"
                onClick={() => handleSelectSearchMatch(loc)}
                className="flex w-full items-start justify-between gap-2 px-3 py-2 text-left hover:bg-sky-100/70"
              >
                <div>
                  <div className="font-medium text-slate-900">{loc.display_name}</div>
                  <div className="text-[11px] text-slate-600">{loc.confidence_note}</div>
                </div>
                <span className="shrink-0 rounded bg-white px-1.5 py-0.5 text-[10px] font-medium text-slate-700">
                  {loc.precision_level}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {gpsStatus && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs text-emerald-900">
          {gpsStatus}
        </div>
      )}

      {mapNotice && (
        <div
          role="status"
          className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs text-amber-900"
        >
          {mapNotice}
        </div>
      )}

      {tileLoadError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900"
        >
          <span>{tileLoadError}</span>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setTileLoadError(null);
                setTileRetryNonce((n) => n + 1);
              }}
              className="rounded border border-amber-400 bg-white px-2.5 py-1 font-semibold text-amber-900 hover:bg-amber-100"
            >
              {t("map.retryTilesBtn")}
            </button>
            {activeBaseLayerId !== "satellite" && (
              <button
                type="button"
                onClick={() => {
                  setTileLoadError(null);
                  setActiveBaseLayerId("satellite");
                }}
                className="rounded border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-800 hover:bg-slate-100"
              >
                {t("map.switchSatelliteBtn")}
              </button>
            )}
          </div>
        </div>
      )}

      {/* Modular Base & Overlay Layer Panel */}
      {showLayerPanel && (
        <div className="space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
          <div>
            <p className="font-semibold text-slate-800">{t("map.baseLayersTitle")}</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {baseLayers.map((ly) => (
                <button
                  key={ly.id}
                  type="button"
                  onClick={() => setActiveBaseLayerId(ly.id)}
                  className={`rounded-md border px-2.5 py-1 font-medium ${
                    activeBaseLayerId === ly.id
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  {ly.name}
                </button>
              ))}
            </div>
            {activeBaseSpec && (
              <p className="mt-1 text-[11px] text-slate-600">
                Provider: <strong>{activeBaseSpec.provider_name}</strong> ({activeBaseSpec.status}) —{" "}
                {activeBaseSpec.limitations}
              </p>
            )}
          </div>

          <div>
            <p className="font-semibold text-slate-800">
              {isTe ? "అదనపు GIS లేయర్లు" : "Overlays & Authoritative Datasets"}
            </p>
            <div className="mt-1.5 grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
              {overlayLayers.map((ov) => {
                const blocked = ov.status === "requires_authorized_dataset";
                const checked = activeOverlayIds.includes(ov.id);
                return (
                  <button
                    key={ov.id}
                    type="button"
                    onClick={() => handleToggleOverlay(ov)}
                    className={`flex items-start justify-between gap-2 rounded border px-2.5 py-1.5 text-left ${
                      checked
                        ? "border-sky-500 bg-sky-50 text-sky-950"
                        : "border-slate-200 bg-white text-slate-700"
                    }`}
                  >
                    <div>
                      <div className="font-medium">{ov.name}</div>
                      <div className="text-[10px] text-slate-500">{ov.provider_name}</div>
                    </div>
                    <span
                      className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-medium ${
                        blocked
                          ? "bg-amber-100 text-amber-800"
                          : checked
                            ? "bg-sky-700 text-white"
                            : "bg-emerald-50 text-emerald-700"
                      }`}
                    >
                      {blocked ? "Key/Data Req." : checked ? "ON" : "OFF"}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {/* Drawing, Editing, Rulers & Location-Feature Toolbar */}
      <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 p-2 text-xs">
        {(
          [
            ["draw_polygon", isTe ? "సరిహద్దు గీయండి" : "Draw Boundary"],
            ["draw_rect", isTe ? "చతురస్రం/దీర్ఘచతురస్రం" : "Draw Rectangle"],
            ["edit_vertices", isTe ? "మూలలు మార్చండి" : "Edit Points"],
            ["place_feature", isTe ? "భూమి ఫీచర్ జోడించండి" : "+ Mark Feature on Map"],
            ["measure_distance", isTe ? "దూరం కొలవండి" : "Measure Distance"],
            ["measure_area", isTe ? "విస్తీర్ణం కొలవండి" : "Measure Area"],
            ["pan", isTe ? "మ్యాప్ కదిలించండి" : "Pan Map"],
          ] as Array<[MapToolMode, string]>
        ).map(([modeKey, label]) => (
          <button
            key={modeKey}
            type="button"
            onClick={() => {
              setToolMode(modeKey);
              setRectFirstCorner(null);
            }}
            className={`rounded-md border px-2.5 py-1.5 font-medium transition ${
              toolMode === modeKey
                ? "border-sky-700 bg-sky-700 text-white"
                : "border-slate-300 bg-white text-slate-800 hover:bg-slate-100"
            }`}
          >
            {label}
          </button>
        ))}

        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={handleUndo}
            disabled={undoStack.length === 0}
            className="rounded border border-slate-300 bg-white px-2.5 py-1.5 font-medium text-slate-700 disabled:opacity-40"
          >
            Undo
          </button>
          <button
            type="button"
            onClick={handleRedo}
            disabled={redoStack.length === 0}
            className="rounded border border-slate-300 bg-white px-2.5 py-1.5 font-medium text-slate-700 disabled:opacity-40"
          >
            Redo
          </button>
          <button
            type="button"
            onClick={handleClearBoundary}
            disabled={boundaryPoints.length === 0}
            className="rounded border border-rose-200 bg-white px-2.5 py-1.5 font-medium text-rose-700 disabled:opacity-40"
          >
            Clear
          </button>
          <button
            type="button"
            onClick={() => setShowLegend((p) => !p)}
            className="rounded border border-slate-300 bg-white px-2.5 py-1.5 font-medium text-slate-700"
          >
            Legend
          </button>
        </div>
      </div>

      {/* Sub-toolbar for Location-Based Land Input Features */}
      {toolMode === "place_feature" && (
        <div className="rounded-lg border border-indigo-200 bg-indigo-50/70 p-3 text-xs">
          <div className="flex flex-wrap items-end gap-2">
            <div>
              <label className="block font-medium text-indigo-950">Land Feature Type</label>
              <select
                aria-label="Map land feature type"
                value={newFeatureType}
                onChange={(e) => {
                  const ft = e.target.value as SiteFeatureType;
                  setNewFeatureType(ft);
                  setNewFeatureLabel(SITE_FEATURE_LABELS[ft]);
                }}
                className="mt-1 rounded border border-indigo-300 bg-white px-2 py-1.5 text-xs"
              >
                {Object.entries(SITE_FEATURE_LABELS).map(([k, lbl]) => (
                  <option key={k} value={k}>
                    {lbl}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-medium text-indigo-950">Shape on Map</label>
              <select
                aria-label="Map land feature shape"
                value={newFeatureGeomKind}
                onChange={(e) => {
                  setNewFeatureGeomKind(e.target.value as "Point" | "LineString" | "Polygon");
                  setPendingFeaturePoints([]);
                }}
                className="mt-1 rounded border border-indigo-300 bg-white px-2 py-1.5 text-xs"
              >
                <option value="Point">Pin / Spot (1 click — e.g. Borewell, Tree)</option>
                <option value="LineString">Path / Line (multi-click — e.g. Road, Canal)</option>
                <option value="Polygon">Area / Zone (3+ clicks — e.g. Pond, Building)</option>
              </select>
            </div>
            <div className="min-w-[160px] flex-1">
              <label className="block font-medium text-indigo-950">Label</label>
              <input
                type="text"
                aria-label="Map land feature label"
                value={newFeatureLabel}
                onChange={(e) => setNewFeatureLabel(e.target.value)}
                className="mt-1 w-full rounded border border-indigo-300 bg-white px-2.5 py-1.5 text-xs"
              />
            </div>
            {newFeatureGeomKind !== "Point" && (
              <button
                type="button"
                onClick={handleFinishPendingFeature}
                className="rounded bg-indigo-700 px-3 py-1.5 font-semibold text-white hover:bg-indigo-800"
              >
                Finish {newFeatureGeomKind} ({pendingFeaturePoints.length} pts)
              </button>
            )}
          </div>
          <p className="mt-1.5 text-[11px] text-indigo-900">
            {newFeatureGeomKind === "Point"
              ? "Click directly on the exact spot on the map to place this land feature."
              : "Click points along the path/zone on the map, then click Finish to attach it."}
          </p>
        </div>
      )}

      {/* Interactive Map Canvas + Overlays (Zoom +/-, North Compass, Live Coords) */}
      <div
        dir="ltr"
        className="relative overflow-hidden rounded-xl border border-slate-200 bg-slate-100"
      >
        <div ref={mapElRef} className="h-[400px] w-full sm:h-[460px]" />

        <div className="pointer-events-auto absolute right-3 top-3 z-[400] flex flex-col gap-1">
          <div
            title="North orientation"
            className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-300 bg-white/95 text-xs font-bold text-slate-800 shadow-xs"
          >
            N▲
          </div>
          <button
            type="button"
            aria-label="Zoom in"
            onClick={() => mapRef.current?.zoomIn()}
            className="h-8 w-8 rounded-md border border-slate-300 bg-white/95 text-sm font-bold text-slate-800 shadow-xs hover:bg-white"
          >
            +
          </button>
          <button
            type="button"
            aria-label="Zoom out"
            onClick={() => mapRef.current?.zoomOut()}
            className="h-8 w-8 rounded-md border border-slate-300 bg-white/95 text-sm font-bold text-slate-800 shadow-xs hover:bg-white"
          >
            −
          </button>
        </div>

        {tilesLoading && (
          <div
            role="status"
            className="pointer-events-none absolute left-3 top-3 z-[400] rounded bg-white/95 px-2.5 py-1 text-[11px] font-medium text-slate-700 shadow-xs"
          >
            {t("map.loadingTiles")}
          </div>
        )}

        {cursorCoords && (
          <div className="pointer-events-none absolute bottom-2 right-3 z-[400] rounded bg-white/90 px-2 py-0.5 font-mono text-[11px] text-slate-800 shadow-xs">
            Lat {cursorCoords.lat.toFixed(5)}, Lon {cursorCoords.lng.toFixed(5)}
          </div>
        )}
      </div>

      {/* Legend */}
      {showLegend && (
        <div className="flex flex-wrap gap-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-700">
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-3 w-3 rounded border border-sky-700 bg-sky-300" />
            Drawn Land Boundary (Unverified)
          </span>
          {Object.entries(SITE_FEATURE_LABELS).map(([k, lbl]) => (
            <span key={k} className="flex items-center gap-1.5">
              <span
                className="inline-block h-2.5 w-2.5 rounded-full"
                style={{ backgroundColor: SITE_FEATURE_COLORS[k as SiteFeatureType] }}
              />
              {lbl}
            </span>
          ))}
        </div>
      )}

      {/* Street View Availability Result Card */}
      {streetViewStatus && (
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
          <div className="flex items-center justify-between gap-2">
            <strong>
              Street View ({streetViewStatus.provider_name}):{" "}
              {streetViewStatus.available ? "Coverage Found" : "Unavailable"}
            </strong>
            <button
              type="button"
              onClick={() => setStreetViewStatus(null)}
              className="text-slate-500 hover:text-slate-800"
            >
              Close
            </button>
          </div>
          <p className="mt-1 text-slate-700">{streetViewStatus.reason}</p>
          {streetViewBlobUrl && (
            <img
              src={streetViewBlobUrl}
              alt="Street level preview"
              className="mt-2 max-h-48 rounded border border-slate-300 object-cover"
            />
          )}
          <p className="mt-1 text-[11px] text-amber-800">{streetViewStatus.legal_disclaimer}</p>
        </div>
      )}

      {/* Measurement & Validation Panel */}
      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-semibold text-slate-900">
            {t("map.mapMeasurementsTitle")}
          </span>
          <span className="text-slate-600">{boundaryPoints.length} corner point(s)</span>
        </div>

        {measurement.errorMessage ? (
          <p
            role={measurement.hasSelfIntersection ? "alert" : undefined}
            className={`mt-1.5 font-medium ${
              measurement.hasSelfIntersection ? "text-rose-700" : "text-slate-600"
            }`}
          >
            {measurement.errorMessage}
          </p>
        ) : (
          <div className="mt-2 space-y-2">
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
              <div className="rounded border border-slate-200 bg-white px-2.5 py-1.5">
                <div className="text-[11px] text-slate-500">Square Metres / Hectares</div>
                <div className="font-semibold text-slate-900">
                  {unitConv.m2.toLocaleString("en-IN", { maximumFractionDigits: 2 })} m² (
                  {unitConv.hectare.toFixed(4)} ha)
                </div>
              </div>
              <div className="rounded border border-slate-200 bg-white px-2.5 py-1.5">
                <div className="text-[11px] text-slate-500">Square Feet / Sq Yards</div>
                <div className="font-semibold text-slate-900">
                  {unitConv.sqft.toLocaleString("en-US", { maximumFractionDigits: 1 })} sq ft /{" "}
                  {unitConv.sqyd.toFixed(0)} sq yd
                </div>
              </div>
              <div className="rounded border border-slate-200 bg-white px-2.5 py-1.5">
                <div className="text-[11px] text-slate-500">Acres / Cents</div>
                <div className="font-semibold text-slate-900">
                  {unitConv.acre.toFixed(4)} ac ({unitConv.cent.toFixed(2)} cents)
                </div>
              </div>
              <div className="rounded border border-slate-200 bg-white px-2.5 py-1.5">
                <div className="text-[11px] text-slate-500">Selected Unit ({areaUnit})</div>
                <div className="font-semibold text-slate-900">
                  {formatAreaValueInUnit(measurement.areaSqm, areaUnit)}
                </div>
              </div>
              <div className="rounded border border-slate-200 bg-white px-2.5 py-1.5">
                <div className="text-[11px] text-slate-500">Perimeter (Map-Derived)</div>
                <div className="font-semibold text-slate-900">
                  {measurement.perimeterM.toFixed(1)} m
                </div>
              </div>
            </div>

            {measurement.edgeLengthsM.length > 0 && (
              <p className="text-[11px] text-slate-600">
                <strong>Side Lengths (map-derived):</strong>{" "}
                {measurement.edgeLengthsM
                  .map((len, i) => `S${i + 1}: ${len.toFixed(1)} m`)
                  .join(" • ")}
              </p>
            )}
          </div>
        )}

        {(toolMode === "measure_distance" || toolMode === "measure_area") &&
          measurePoints.length > 0 && (
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded border border-purple-200 bg-purple-50 px-2.5 py-1.5 text-purple-900">
              <span>
                Ruler ({measurePoints.length} pts): Distance ={" "}
                <strong>{rulerDistanceM.toFixed(2)} m</strong>
                {toolMode === "measure_area" && rulerArea.isValid
                  ? ` | Area = ${rulerArea.areaSqm.toFixed(1)} m² (${convertAreaFromSqmAllUnits(rulerArea.areaSqm).cent.toFixed(1)} cents)`
                  : ""}
              </span>
              <button
                type="button"
                onClick={() => setMeasurePoints([])}
                className="underline hover:text-purple-700"
              >
                Reset Ruler
              </button>
            </div>
          )}

        {features.length > 0 && (
          <div className="mt-2 border-t border-slate-200 pt-2">
            <div className="font-semibold text-slate-800">
              Location-Based Land Features Marked ({features.length})
            </div>
            <ul className="mt-1 flex flex-wrap gap-1.5">
              {features.map((feat) => (
                <li
                  key={feat.id}
                  className="flex items-center gap-1.5 rounded-full border border-slate-300 bg-white px-2.5 py-0.5 text-[11px]"
                >
                  <span
                    className="inline-block h-2 w-2 rounded-full"
                    style={{ backgroundColor: SITE_FEATURE_COLORS[feat.featureType] }}
                  />
                  <span>
                    {feat.label} ({feat.geomKind})
                  </span>
                  <button
                    type="button"
                    aria-label={`Remove ${feat.label}`}
                    onClick={() => setFeatures((prev) => prev.filter((f) => f.id !== feat.id))}
                    className="ml-1 font-bold text-rose-600 hover:text-rose-800"
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
}
