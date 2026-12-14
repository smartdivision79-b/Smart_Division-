import { useMemo, useState } from "react";
import { previewManualShape } from "../../api/client";
import type { AreaUnit, LandShapeType, ManualShapePreviewResponse } from "../../types/api";
import type { AppLanguage } from "../../utils/i18n";
import { formatAreaValueInUnit } from "../../utils/units";

export interface ManualShapeCalculatedData {
  shapeType: LandShapeType;
  areaUnit: AreaUnit;
  dimensions: Record<string, unknown>;
  preview: ManualShapePreviewResponse;
}

interface ManualShapeInputPanelProps {
  token: string;
  projectId: string;
  language?: AppLanguage;
  defaultAreaUnit?: AreaUnit;
  onCalculated: (data: ManualShapeCalculatedData) => void;
  onSwitchToMap?: () => void;
}

const SHAPE_OPTIONS: Array<{ key: LandShapeType; en: string; te: string; hint: string }> = [
  { key: "square", en: "Square", te: "చతురస్రం", hint: "Equal 4 sides" },
  { key: "rectangle", en: "Rectangle", te: "దీర్ఘచతురస్రం", hint: "Length × Width" },
  { key: "triangle", en: "Triangle", te: "త్రిభుజం", hint: "3 side lengths" },
  { key: "trapezoid", en: "Trapezoid", te: "సమలంబ చతుర్భుజం", hint: "2 parallel sides + height" },
  {
    key: "irregular",
    en: "Irregular Polygon",
    te: "క్రమరహిత ఆకారం",
    hint: "Corners or diagonals required",
  },
];

const AREA_UNITS: Array<{ key: AreaUnit; label: string }> = [
  { key: "acre", label: "Acres (ఎకరాలు)" },
  { key: "cent", label: "Cents (సెంట్లు)" },
  { key: "sqyd", label: "Sq. Yards (గజాలు)" },
  { key: "sqft", label: "Sq. Feet" },
  { key: "m2", label: "Sq. Metres (m²)" },
  { key: "hectare", label: "Hectares" },
];

function extractSvgPolygon(geojson: Record<string, unknown> | undefined) {
  if (!geojson) return null;
  const geom = (geojson.type === "Feature" ? geojson.geometry : geojson) as
    | { type?: string; coordinates?: number[][][] }
    | undefined;
  const ring = geom?.coordinates?.[0];
  if (!ring || ring.length < 3) return null;

  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const [x, y] of ring) {
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
  }
  const spanX = Math.max(maxX - minX, 1);
  const spanY = Math.max(maxY - minY, 1);
  const w = 320;
  const h = 190;
  const pad = 24;
  const scale = Math.min((w - pad * 2) / spanX, (h - pad * 2) / spanY);
  const ox = (w - spanX * scale) / 2;
  const oy = (h - spanY * scale) / 2;
  const pts = ring
    .map(([x, y]) => {
      const sx = ox + (x - minX) * scale;
      const sy = h - oy - (y - minY) * scale;
      return `${sx.toFixed(1)},${sy.toFixed(1)}`;
    })
    .join(" ");
  return { w, h, pts };
}

export function ManualShapeInputPanel({
  token,
  projectId,
  language = "en",
  defaultAreaUnit = "acre",
  onCalculated,
  onSwitchToMap,
}: ManualShapeInputPanelProps) {
  const isTe = language === "te";
  const [shapeType, setShapeType] = useState<LandShapeType>("rectangle");
  const [areaUnit, setAreaUnit] = useState<AreaUnit>(defaultAreaUnit);

  // Common directional boundary notes / lengths (North/South/East/West)
  const [northBound, setNorthBound] = useState("");
  const [southBound, setSouthBound] = useState("");
  const [eastBound, setEastBound] = useState("");
  const [westBound, setWestBound] = useState("");

  // Shape-specific numeric fields
  const [squareSide, setSquareSide] = useState("40");
  const [squareAreaOnly, setSquareAreaOnly] = useState("");
  const [rectLen, setRectLen] = useState("100");
  const [rectWid, setRectWid] = useState("60");
  const [triA, setTriA] = useState("30");
  const [triB, setTriB] = useState("40");
  const [triC, setTriC] = useState("50");
  const [trapA, setTrapA] = useState("80");
  const [trapB, setTrapB] = useState("60");
  const [trapHeight, setTrapHeight] = useState("45");

  // Irregular sub-modes: corners OR triangulated sides+diagonals
  const [irregMode, setIrregMode] = useState<"sides_diags" | "coords" | "sides_only">(
    "sides_diags",
  );
  const [irregSidesText, setIrregSidesText] = useState("50, 40, 50, 40");
  const [irregDiagsText, setIrregDiagsText] = useState("64.03");
  const [irregCoordsText, setIrregCoordsText] = useState(
    "[[0, 0], [80, 0], [92, 52], [10, 60]]",
  );

  const [computing, setComputing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<ManualShapePreviewResponse | null>(null);

  const svgShape = useMemo(
    () => extractSvgPolygon(preview?.projected_geometry_geojson),
    [preview],
  );

  function buildPayloadDimensions(): Record<string, unknown> {
    const boundaryNotes = {
      north_description: northBound.trim() || undefined,
      south_description: southBound.trim() || undefined,
      east_description: eastBound.trim() || undefined,
      west_description: westBound.trim() || undefined,
    };

    const parseNum = (v: string): number | undefined => {
      const t = v.trim();
      if (!t) return undefined;
      const n = Number(t);
      return Number.isFinite(n) ? n : undefined;
    };

    if (shapeType === "square") {
      return {
        side_m: parseNum(squareSide),
        total_area: !squareSide.trim() ? parseNum(squareAreaOnly) : undefined,
        ...boundaryNotes,
      };
    }

    if (shapeType === "rectangle") {
      return {
        length_m: parseNum(rectLen),
        width_m: parseNum(rectWid),
        north_m: parseNum(northBound),
        south_m: parseNum(southBound),
        east_m: parseNum(eastBound),
        west_m: parseNum(westBound),
        ...boundaryNotes,
      };
    }

    if (shapeType === "triangle") {
      return {
        side_a_m: parseNum(triA),
        side_b_m: parseNum(triB),
        side_c_m: parseNum(triC),
        ...boundaryNotes,
      };
    }

    if (shapeType === "trapezoid") {
      return {
        parallel_a_m: parseNum(trapA),
        parallel_b_m: parseNum(trapB),
        height_m: parseNum(trapHeight),
        ...boundaryNotes,
      };
    }

    // Irregular polygon
    if (irregMode === "coords") {
      let parsed: unknown;
      try {
        parsed = JSON.parse(irregCoordsText);
      } catch {
        throw new Error(
          "Corner coordinates must be valid JSON pairs, e.g. [[0,0],[80,0],[90,50],[5,60]].",
        );
      }
      return { coordinates_local_m: parsed, ...boundaryNotes };
    }

    const sides = irregSidesText
      .split(",")
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isFinite(n) && n > 0);

    if (irregMode === "sides_only") {
      return { boundary_sides_m: sides, ...boundaryNotes };
    }

    const diags = irregDiagsText
      .split(",")
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isFinite(n) && n > 0);
    return { boundary_sides_m: sides, diagonals_m: diags, ...boundaryNotes };
  }

  async function handleCalculateShape() {
    setError(null);
    setComputing(true);
    try {
      const dims = buildPayloadDimensions();
      const res = await previewManualShape(token, projectId, {
        shape_type: shapeType,
        dimensions: dims,
        area_unit: areaUnit,
      });
      setPreview(res);
      onCalculated({ shapeType, areaUnit, dimensions: dims, preview: res });
    } catch (err) {
      setPreview(null);
      setError(err instanceof Error ? err.message : "Measurements could not be verified.");
    } finally {
      setComputing(false);
    }
  }

  return (
    <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h4 className="text-sm font-semibold text-slate-900">
            {isTe
              ? "విధానం B — కొలతలను స్వయంగా నమోదు చేయండి"
              : "Method B — Enter Land Measurements Manually"}
          </h4>
          <p className="text-xs text-slate-600">
            {isTe
              ? "ఖచ్చితమైన కొలతలు సరిపోతేనే విస్తీర్ణం లెక్కించబడుతుంది. అసంపూర్ణ ఆకారాలను ఊహించము."
              : "Exact area is calculated only when provided measurements mathematically close a shape."}
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <label htmlFor="manual-display-unit" className="font-medium text-slate-700">
            {isTe ? "ప్రధాన యూనిట్:" : "Display Unit:"}
          </label>
          <select
            id="manual-display-unit"
            value={areaUnit}
            onChange={(e) => setAreaUnit(e.target.value as AreaUnit)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
          >
            {AREA_UNITS.map((u) => (
              <option key={u.key} value={u.key}>
                {u.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Shape selector pills */}
      <div className="grid gap-2 sm:grid-cols-5">
        {SHAPE_OPTIONS.map((opt) => (
          <button
            key={opt.key}
            type="button"
            onClick={() => {
              setShapeType(opt.key);
              setError(null);
              setPreview(null);
            }}
            className={`rounded-lg border p-2.5 text-left transition ${
              shapeType === opt.key
                ? "border-slate-900 bg-slate-900 text-white"
                : "border-slate-200 bg-slate-50 text-slate-800 hover:bg-slate-100"
            }`}
          >
            <div className="text-xs font-semibold">{isTe ? opt.te : opt.en}</div>
            <div
              className={`text-[11px] ${
                shapeType === opt.key ? "text-slate-300" : "text-slate-500"
              }`}
            >
              {opt.hint}
            </div>
          </button>
        ))}
      </div>

      {/* Shape-specific fields */}
      {shapeType === "square" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="sq-side" className="block text-xs font-medium text-slate-700">
              Side length (metres)
            </label>
            <input
              id="sq-side"
              type="number"
              step="any"
              value={squareSide}
              onChange={(e) => setSquareSide(e.target.value)}
              placeholder="e.g. 40"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="sq-area" className="block text-xs font-medium text-slate-700">
              OR Total Area ({areaUnit})
            </label>
            <input
              id="sq-area"
              type="number"
              step="any"
              value={squareAreaOnly}
              onChange={(e) => setSquareAreaOnly(e.target.value)}
              placeholder="Optional if side length entered"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        </div>
      )}

      {shapeType === "rectangle" && (
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="rect-len" className="block text-xs font-medium text-slate-700">
                Length (metres)
              </label>
              <input
                id="rect-len"
                type="number"
                step="any"
                value={rectLen}
                onChange={(e) => setRectLen(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label htmlFor="rect-wid" className="block text-xs font-medium text-slate-700">
                Width (metres)
              </label>
              <input
                id="rect-wid"
                type="number"
                step="any"
                value={rectWid}
                onChange={(e) => setRectWid(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>
          <p className="text-[11px] text-slate-500">
            Optional N/S/E/W numeric check below: if North ≠ South or East ≠ West, we prevent
            wrongly assuming a rectangle.
          </p>
        </div>
      )}

      {shapeType === "triangle" && (
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label htmlFor="tri-a" className="block text-xs font-medium text-slate-700">
              Side A (base, m)
            </label>
            <input
              id="tri-a"
              type="number"
              step="any"
              value={triA}
              onChange={(e) => setTriA(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="tri-b" className="block text-xs font-medium text-slate-700">
              Side B (m)
            </label>
            <input
              id="tri-b"
              type="number"
              step="any"
              value={triB}
              onChange={(e) => setTriB(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="tri-c" className="block text-xs font-medium text-slate-700">
              Side C (m)
            </label>
            <input
              id="tri-c"
              type="number"
              step="any"
              value={triC}
              onChange={(e) => setTriC(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        </div>
      )}

      {shapeType === "trapezoid" && (
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label htmlFor="trap-a" className="block text-xs font-medium text-slate-700">
              Parallel Side A (m)
            </label>
            <input
              id="trap-a"
              type="number"
              step="any"
              value={trapA}
              onChange={(e) => setTrapA(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="trap-b" className="block text-xs font-medium text-slate-700">
              Parallel Side B (m)
            </label>
            <input
              id="trap-b"
              type="number"
              step="any"
              value={trapB}
              onChange={(e) => setTrapB(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="trap-h" className="block text-xs font-medium text-slate-700">
              Perpendicular Height (m) *
            </label>
            <input
              id="trap-h"
              type="number"
              step="any"
              value={trapHeight}
              onChange={(e) => setTrapHeight(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        </div>
      )}

      {shapeType === "irregular" && (
        <div className="space-y-3 rounded-lg border border-amber-200 bg-amber-50/50 p-3 text-xs">
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setIrregMode("sides_diags")}
              className={`rounded border px-2.5 py-1 font-medium ${
                irregMode === "sides_diags"
                  ? "border-slate-900 bg-slate-900 text-white"
                  : "border-slate-300 bg-white text-slate-700"
              }`}
            >
              Sides + Diagonals (Triangulation)
            </button>
            <button
              type="button"
              onClick={() => setIrregMode("coords")}
              className={`rounded border px-2.5 py-1 font-medium ${
                irregMode === "coords"
                  ? "border-slate-900 bg-slate-900 text-white"
                  : "border-slate-300 bg-white text-slate-700"
              }`}
            >
              Corner Coordinates (x, y)
            </button>
            <button
              type="button"
              onClick={() => setIrregMode("sides_only")}
              className={`rounded border px-2.5 py-1 font-medium ${
                irregMode === "sides_only"
                  ? "border-slate-900 bg-slate-900 text-white"
                  : "border-slate-300 bg-white text-slate-700"
              }`}
            >
              Sides Only (Check)
            </button>
          </div>

          {irregMode === "coords" ? (
            <div>
              <label htmlFor="irreg-coords" className="block font-medium text-slate-800">
                Ordered corner [x, y] metres JSON
              </label>
              <input
                id="irreg-coords"
                type="text"
                value={irregCoordsText}
                onChange={(e) => setIrregCoordsText(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
              />
            </div>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="irreg-sides" className="block font-medium text-slate-800">
                  Boundary side lengths (m, comma-separated)
                </label>
                <input
                  id="irreg-sides"
                  type="text"
                  value={irregSidesText}
                  onChange={(e) => setIrregSidesText(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                />
              </div>
              {irregMode === "sides_diags" && (
                <div>
                  <label htmlFor="irreg-diags" className="block font-medium text-slate-800">
                    N−3 diagonals from Corner 1 (m, comma-separated)
                  </label>
                  <input
                    id="irreg-diags"
                    type="text"
                    value={irregDiagsText}
                    onChange={(e) => setIrregDiagsText(e.target.value)}
                    className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                  />
                </div>
              )}
            </div>
          )}

          {onSwitchToMap && (
            <p className="text-[11px] text-amber-900">
              Unsure about diagonals or angles?{" "}
              <button
                type="button"
                onClick={onSwitchToMap}
                className="font-semibold underline hover:text-amber-700"
              >
                Draw this irregular plot directly on satellite imagery instead
              </button>
              .
            </p>
          )}
        </div>
      )}

      {/* Optional N / S / E / W Boundaries */}
      <div className="grid gap-2 sm:grid-cols-4">
        <input
          type="text"
          aria-label="North boundary"
          value={northBound}
          onChange={(e) => setNorthBound(e.target.value)}
          placeholder="North boundary (m or note)"
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        />
        <input
          type="text"
          aria-label="South boundary"
          value={southBound}
          onChange={(e) => setSouthBound(e.target.value)}
          placeholder="South boundary (m or note)"
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        />
        <input
          type="text"
          aria-label="East boundary"
          value={eastBound}
          onChange={(e) => setEastBound(e.target.value)}
          placeholder="East boundary (m or note)"
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        />
        <input
          type="text"
          aria-label="West boundary"
          value={westBound}
          onChange={(e) => setWestBound(e.target.value)}
          placeholder="West boundary (m or note)"
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        />
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => void handleCalculateShape()}
          disabled={computing}
          className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
        >
          {computing
            ? "Calculating..."
            : isTe
              ? "విస్తీర్ణం & ఆకారం లెక్కించండి"
              : "Calculate & Preview Shape"}
        </button>
        <span className="text-[11px] text-slate-500">
          Indian Reference: 1 Acre = 100 Cents = 4,840 Sq. Yards = 4,046.86 m²
        </span>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800"
        >
          {error}
        </div>
      )}

      {preview && (
        <div className="grid gap-3 rounded-lg border border-emerald-200 bg-emerald-50/40 p-3 sm:grid-cols-2">
          <div className="space-y-1.5 text-xs">
            <div className="font-semibold text-emerald-950">
              Verified Manual Calculation ({preview.shape_type}) — Unverified Local Draft
            </div>
            <div>
              <strong>Selected Unit:</strong> {formatAreaValueInUnit(preview.area_sqm, areaUnit)}
            </div>
            <div>
              <strong>Indian Units:</strong> {preview.unit_conversions.acre?.toFixed(4)} acres (
              {preview.unit_conversions.cent?.toFixed(2)} cents) |{" "}
              {preview.unit_conversions.sqyd?.toFixed(1)} sq yd
            </div>
            <div>
              <strong>Metric / Imperial:</strong> {preview.area_sqm.toFixed(2)} m² (
              {preview.unit_conversions.hectare?.toFixed(4)} ha) | Perimeter:{" "}
              {preview.perimeter_m.toFixed(2)} m
            </div>
            {preview.warnings.map((w, idx) => (
              <p key={idx} className="text-[11px] text-amber-800">
                Note: {w}
              </p>
            ))}
          </div>

          {svgShape && (
            <svg
              viewBox={`0 0 ${svgShape.w} ${svgShape.h}`}
              aria-label="Manual shape geometric preview"
              className="h-36 w-full rounded border border-slate-200 bg-white"
            >
              <polygon
                points={svgShape.pts}
                fill="#bae6fd"
                fillOpacity={0.55}
                stroke="#0369a1"
                strokeWidth={2}
              />
            </svg>
          )}
        </div>
      )}
    </div>
  );
}
