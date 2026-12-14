import { useMemo, useRef, useState, type PointerEvent } from "react";
import type { LayoutDetail, PlotGeometryInput, SiteFeature, UnitSystem } from "../types/api";
import { extractPolygons, type Ring } from "../utils/geometryDraft";
import {
  formatAreaFromSqm,
  formatLengthFromMeters,
  SITE_FEATURE_COLORS,
} from "../utils/units";

interface LayoutMap2DProps {
  layout: LayoutDetail;
  unitSystem: UnitSystem;
  highlightedOwnerId: string | null;
  onHighlightOwner: (ownerId: string | null) => void;
  editMode?: boolean;
  draftPlots?: PlotGeometryInput[];
  selectedPlotIndex?: number | null;
  selectedVertexIndex?: number | null;
  snapGridM?: number;
  onSelectPlot?: (plotIndex: number) => void;
  onSelectVertex?: (plotIndex: number, vertexIndex: number) => void;
  onMoveVertex?: (plotIndex: number, vertexIndex: number, x: number, y: number) => void;
  onInsertVertex?: (plotIndex: number, afterVertexIndex: number) => void;
}

const PLOT_PALETTE = [
  "#38bdf8",
  "#34d399",
  "#fbbf24",
  "#a78bfa",
  "#fb7185",
  "#2dd4bf",
  "#f97316",
  "#60a5fa",
];

function polygonCentroid(ring: Ring): [number, number] {
  if (ring.length === 0) return [0, 0];
  let sx = 0;
  let sy = 0;
  const count = Math.max(1, ring.length - 1);
  for (let i = 0; i < count; i += 1) {
    sx += ring[i][0];
    sy += ring[i][1];
  }
  return [sx / count, sy / count];
}

export function LayoutMap2D({
  layout,
  unitSystem,
  highlightedOwnerId,
  onHighlightOwner,
  editMode = false,
  draftPlots,
  selectedPlotIndex = null,
  selectedVertexIndex = null,
  snapGridM = 0.5,
  onSelectPlot,
  onSelectVertex,
  onMoveVertex,
  onInsertVertex,
}: LayoutMap2DProps) {
  const [showSourceParcel, setShowSourceParcel] = useState(true);
  const [showPlots, setShowPlots] = useState(true);
  const [showRoads, setShowRoads] = useState(true);
  const [showShared, setShowShared] = useState(true);
  const [showSiteFeatures, setShowSiteFeatures] = useState(true);
  const [showLabels, setShowLabels] = useState(true);
  const [showDimensions, setShowDimensions] = useState(editMode);

  const svgRef = useRef<SVGSVGElement | null>(null);
  const [draggingVertex, setDraggingVertex] = useState<{
    plotIdx: number;
    vertexIdx: number;
  } | null>(null);

  const effectivePlots = useMemo(() => {
    if (editMode && draftPlots) {
      return draftPlots.map((dp, idx) => {
        const orig = layout.plots[idx];
        return {
          key: dp.plot_id ?? `draft-${idx}`,
          ownerId: dp.owner_id ?? orig?.owner_id ?? null,
          ownerName: orig?.owner_name ?? "Assigned",
          plotLabel: dp.plot_label,
          actualArea: orig?.actual_area ?? 0,
          frontageM: orig?.frontage_m ?? 0,
          geometryGeojson: dp.geometry_geojson,
        };
      });
    }
    return layout.plots.map((p) => ({
      key: p.id,
      ownerId: p.owner_id,
      ownerName: p.owner_name ?? "Unassigned",
      plotLabel: p.plot_label,
      actualArea: p.actual_area,
      frontageM: p.frontage_m,
      geometryGeojson: p.geometry_geojson,
    }));
  }, [editMode, draftPlots, layout.plots]);

  const svgData = useMemo(() => {
    const bounds = layout.parcel_bounds_projected;
    if (bounds.length !== 4) return null;

    const [minX, minY, maxX, maxY] = bounds;
    const width = Math.max(maxX - minX, 1);
    const height = Math.max(maxY - minY, 1);
    const viewW = 680;
    const viewH = 420;
    const pad = 42;
    const scale = Math.min((viewW - pad * 2) / width, (viewH - pad * 2) / height);
    const offsetX = (viewW - width * scale) / 2;
    const offsetY = (viewH - height * scale) / 2;

    const toSvg = (x: number, y: number): [number, number] => [
      offsetX + (x - minX) * scale,
      viewH - offsetY - (y - minY) * scale,
    ];

    const fromSvg = (sx: number, sy: number): [number, number] => {
      let wx = minX + (sx - offsetX) / scale;
      let wy = minY + (viewH - offsetY - sy) / scale;
      if (snapGridM > 0) {
        wx = Math.round(wx / snapGridM) * snapGridM;
        wy = Math.round(wy / snapGridM) * snapGridM;
      }
      return [Number(wx.toFixed(3)), Number(wy.toFixed(3))];
    };

    const polysToPath = (polys: Ring[][]): string =>
      polys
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

    const parcelPath = polysToPath(extractPolygons(layout.parcel_geometry_geojson));

    const plots = effectivePlots.map((plot, idx) => {
      const polys = extractPolygons(plot.geometryGeojson);
      const path = polysToPath(polys);
      const outerRing = polys[0]?.[0] ?? [];
      const [cx, cy] = polygonCentroid(outerRing);
      const [sx, sy] = toSvg(cx, cy);
      const uniqueVerts =
        outerRing.length > 1 &&
        outerRing[0][0] === outerRing[outerRing.length - 1][0] &&
        outerRing[0][1] === outerRing[outerRing.length - 1][1]
          ? outerRing.slice(0, -1)
          : outerRing;

      const vertexHandles = uniqueVerts.map(([vx, vy], vIdx) => {
        const [hsx, hsy] = toSvg(vx, vy);
        const nextPt = uniqueVerts[(vIdx + 1) % uniqueVerts.length] ?? [vx, vy];
        const edgeLenM = Math.hypot(nextPt[0] - vx, nextPt[1] - vy);
        const [msx, msy] = toSvg((vx + nextPt[0]) / 2, (vy + nextPt[1]) / 2);
        return { vIdx, wx: vx, wy: vy, sx: hsx, sy: hsy, msx, msy, edgeLenM };
      });

      return {
        idx,
        plot,
        path,
        cx: sx,
        cy: sy,
        color: PLOT_PALETTE[idx % PLOT_PALETTE.length],
        vertexHandles,
      };
    });

    const roads = layout.roads.map((road) => ({
      road,
      path: polysToPath(extractPolygons(road.geometry_geojson)),
    }));

    const shared = layout.shared_areas.map((s) => ({
      item: s,
      path: polysToPath(extractPolygons(s.geometry_geojson)),
    }));

    const siteFeatures = (layout.parcel_site_features ?? []).map((feat: SiteFeature) => {
      const geom = feat.projected_geometry;
      const gType = geom?.type as string | undefined;
      const color = SITE_FEATURE_COLORS[feat.feature_type] ?? "#475569";

      if (gType === "Polygon" || gType === "MultiPolygon") {
        return {
          kind: "path" as const,
          id: feat.id,
          label: feat.label,
          featureType: feat.feature_type,
          d: polysToPath(extractPolygons(geom)),
          color,
          fill: true,
        };
      }
      if (gType === "LineString") {
        const coords = (geom.coordinates as number[][] | undefined) ?? [];
        const d = coords
          .map(([x, y], idx) => {
            const [sx, sy] = toSvg(x, y);
            return `${idx === 0 ? "M" : "L"}${sx.toFixed(2)},${sy.toFixed(2)}`;
          })
          .join(" ");
        return {
          kind: "path" as const,
          id: feat.id,
          label: feat.label,
          featureType: feat.feature_type,
          d,
          color,
          fill: false,
        };
      }
      if (gType === "Point") {
        const coords = (geom.coordinates as number[] | undefined) ?? [0, 0];
        const [sx, sy] = toSvg(coords[0] ?? 0, coords[1] ?? 0);
        return {
          kind: "point" as const,
          id: feat.id,
          label: feat.label,
          featureType: feat.feature_type,
          cx: sx,
          cy: sy,
          color,
        };
      }
      return {
        kind: "path" as const,
        id: feat.id,
        label: feat.label,
        featureType: feat.feature_type,
        d: "",
        color,
        fill: false,
      };
    });

    return { viewW, viewH, parcelPath, plots, roads, shared, siteFeatures, fromSvg };
  }, [layout, effectivePlots, snapGridM]);

  function handleSvgPointerMove(event: PointerEvent<SVGSVGElement>) {
    if (!editMode || !draggingVertex || !svgData || !svgRef.current || !onMoveVertex) return;
    const rect = svgRef.current.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const sx = ((event.clientX - rect.left) / rect.width) * svgData.viewW;
    const sy = ((event.clientY - rect.top) / rect.height) * svgData.viewH;
    const [wx, wy] = svgData.fromSvg(sx, sy);
    onMoveVertex(draggingVertex.plotIdx, draggingVertex.vertexIdx, wx, wy);
  }

  return (
    <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-3 text-slate-700">
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={showSourceParcel}
              onChange={(e) => setShowSourceParcel(e.target.checked)}
            />
            Source boundary
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={showPlots}
              onChange={(e) => setShowPlots(e.target.checked)}
            />
            Plots ({effectivePlots.length})
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={showRoads}
              onChange={(e) => setShowRoads(e.target.checked)}
            />
            Roads ({layout.roads.length})
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={showShared}
              onChange={(e) => setShowShared(e.target.checked)}
            />
            Shared / Exclusions ({layout.shared_areas.length})
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={showSiteFeatures}
              onChange={(e) => setShowSiteFeatures(e.target.checked)}
            />
            Water &amp; Site Layers ({layout.parcel_site_features?.length ?? 0})
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={showLabels}
              onChange={(e) => setShowLabels(e.target.checked)}
            />
            Labels
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={showDimensions}
              onChange={(e) => setShowDimensions(e.target.checked)}
            />
            Edge dimensions
          </label>
        </div>
        <span className="text-[11px] text-slate-500">CRS: {layout.projected_crs}</span>
      </div>

      {svgData ? (
        <div dir="ltr" className="overflow-hidden rounded-lg border border-slate-200 bg-slate-50">
          <svg
            ref={svgRef}
            viewBox={`0 0 ${svgData.viewW} ${svgData.viewH}`}
            className="h-88 w-full touch-none select-none"
            role="img"
            aria-label={`Subdivision Plan ${layout.name}`}
            onPointerMove={handleSvgPointerMove}
            onPointerUp={() => setDraggingVertex(null)}
            onPointerLeave={() => setDraggingVertex(null)}
          >
            {/* Outer Parcel Boundary */}
            {showSourceParcel && (
              <path
                d={svgData.parcelPath}
                fill="#f1f5f9"
                fillRule="evenodd"
                stroke="#0f172a"
                strokeDasharray={editMode ? "5 3" : undefined}
                strokeWidth={2}
              />
            )}

            {/* Plots */}
            {showPlots &&
              svgData.plots.map(({ idx, plot, path, cx, cy, color, vertexHandles }) => {
                const isSelectedEdit = editMode && selectedPlotIndex === idx;
                const isHighlighted =
                  highlightedOwnerId === null || highlightedOwnerId === plot.ownerId;
                const isSelected =
                  isSelectedEdit ||
                  (highlightedOwnerId !== null && highlightedOwnerId === plot.ownerId);
                return (
                  <g
                    key={plot.key}
                    className="cursor-pointer"
                    onClick={() => {
                      if (editMode && onSelectPlot) {
                        onSelectPlot(idx);
                      } else {
                        onHighlightOwner(
                          highlightedOwnerId === plot.ownerId ? null : plot.ownerId,
                        );
                      }
                    }}
                  >
                    <path
                      d={path}
                      fill={color}
                      fillOpacity={isHighlighted ? 0.45 : 0.14}
                      fillRule="evenodd"
                      stroke={isSelected ? "#0f172a" : "#334155"}
                      strokeWidth={isSelected ? 2.5 : 1.2}
                    />
                    {showLabels && (
                      <g textAnchor="middle" fill="#0f172a" pointerEvents="none">
                        <text x={cx} y={cy - 6} fontSize={11} fontWeight={700}>
                          {plot.plotLabel}
                        </text>
                        <text x={cx} y={cy + 7} fontSize={10}>
                          {plot.ownerName}
                        </text>
                        {!editMode && (
                          <text x={cx} y={cy + 19} fontSize={9.5} fill="#334155">
                            {formatAreaFromSqm(plot.actualArea, unitSystem)} •{" "}
                            {formatLengthFromMeters(plot.frontageM, unitSystem)} front
                          </text>
                        )}
                      </g>
                    )}

                    {/* Edge Dimensions & Interactive CAD Handles for Selected Plot */}
                    {(isSelectedEdit || (!editMode && showDimensions)) &&
                      vertexHandles.map((vh) => (
                        <g key={`${plot.key}-dim-${vh.vIdx}`}>
                          {vh.edgeLenM >= 2 && (
                            <text
                              x={vh.msx}
                              y={vh.msy - 3}
                              fontSize={8.5}
                              fontWeight={600}
                              textAnchor="middle"
                              fill="#0f172a"
                              pointerEvents="none"
                            >
                              {formatLengthFromMeters(vh.edgeLenM, unitSystem)}
                            </text>
                          )}
                        </g>
                      ))}

                    {isSelectedEdit &&
                      vertexHandles.map((vh) => {
                        const isVertSel = selectedVertexIndex === vh.vIdx;
                        return (
                          <g key={`${plot.key}-vh-${vh.vIdx}`}>
                            {onInsertVertex && (
                              <circle
                                cx={vh.msx}
                                cy={vh.msy}
                                r={4.5}
                                fill="#ffffff"
                                stroke="#0284c7"
                                strokeWidth={1.5}
                                className="cursor-cell"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  onInsertVertex(idx, vh.vIdx);
                                }}
                              >
                                <title>Insert vertex along edge</title>
                              </circle>
                            )}
                            <circle
                              cx={vh.sx}
                              cy={vh.sy}
                              r={isVertSel ? 6.5 : 5}
                              fill={isVertSel ? "#0284c7" : "#0f172a"}
                              stroke="#ffffff"
                              strokeWidth={2}
                              className="cursor-grab"
                              onPointerDown={(e) => {
                                e.stopPropagation();
                                onSelectVertex?.(idx, vh.vIdx);
                                setDraggingVertex({ plotIdx: idx, vertexIdx: vh.vIdx });
                              }}
                            >
                              <title>
                                Vertex {vh.vIdx + 1}: ({vh.wx.toFixed(2)}m, {vh.wy.toFixed(2)}m)
                              </title>
                            </circle>
                          </g>
                        );
                      })}
                  </g>
                );
              })}

            {/* Roads */}
            {showRoads &&
              svgData.roads.map(({ road, path }) => (
                <path
                  key={road.id}
                  d={path}
                  fill="#64748b"
                  fillOpacity={0.55}
                  stroke="#334155"
                  strokeDasharray="4 3"
                  strokeWidth={1.2}
                />
              ))}

            {/* Shared / Excluded Areas */}
            {showShared &&
              svgData.shared.map(({ item, path }) => (
                <path
                  key={item.id}
                  d={path}
                  fill="#ef4444"
                  fillOpacity={0.25}
                  stroke="#dc2626"
                  strokeWidth={1.2}
                />
              ))}

            {/* Reliable Parcel Map Layers (Water bodies, existing roads, buildings, trees) */}
            {showSiteFeatures &&
              svgData.siteFeatures.map((feat) =>
                feat.kind === "point" ? (
                  <g key={feat.id}>
                    <circle
                      cx={feat.cx}
                      cy={feat.cy}
                      r={5}
                      fill={feat.color}
                      stroke="#ffffff"
                      strokeWidth={1.5}
                    >
                      <title>{feat.label}</title>
                    </circle>
                    {showLabels && (
                      <text
                        x={feat.cx}
                        y={feat.cy - 8}
                        fontSize={8.5}
                        fontWeight={600}
                        textAnchor="middle"
                        fill={feat.color}
                      >
                        {feat.label}
                      </text>
                    )}
                  </g>
                ) : (
                  <path
                    key={feat.id}
                    d={feat.d}
                    fill={feat.fill ? feat.color : "none"}
                    fillOpacity={feat.fill ? 0.3 : 0}
                    stroke={feat.color}
                    strokeWidth={feat.fill ? 1.5 : 2.5}
                  >
                    <title>{feat.label}</title>
                  </path>
                ),
              )}
          </svg>
        </div>
      ) : (
        <div className="p-6 text-center text-xs text-slate-500">No layout geometry found.</div>
      )}

      {(layout.parcel_site_features?.length ?? 0) === 0 && (
        <p className="text-[11px] text-slate-500">
          No water features or external site layers recorded for this parcel yet; only parcel,
          plot, road, and shared-reserve geometry layers are shown.
        </p>
      )}

      {/* Owner highlight pills */}
      {!editMode && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="text-slate-500">Highlight owner:</span>
          <button
            type="button"
            onClick={() => onHighlightOwner(null)}
            className={`rounded-full border px-2.5 py-0.5 ${
              highlightedOwnerId === null
                ? "border-slate-900 bg-slate-900 text-white"
                : "border-slate-300 bg-white text-slate-700"
            }`}
          >
            All
          </button>
          {svgData?.plots.map(({ plot, color }) => (
            <button
              key={plot.key}
              type="button"
              onClick={() =>
                onHighlightOwner(highlightedOwnerId === plot.ownerId ? null : plot.ownerId)
              }
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 ${
                highlightedOwnerId === plot.ownerId
                  ? "border-slate-900 bg-slate-900 text-white"
                  : "border-slate-300 bg-white text-slate-700"
              }`}
            >
              <span className="h-2 w-2 rounded-full" style={{ backgroundColor: color }} />
              {plot.ownerName || plot.plotLabel}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
