import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  analyzeParcelTerrain,
  createBuildingConcept,
  getCostEstimates,
  getLayoutModel3D,
  runDrainageScreening,
  saveCostScenario,
} from "../../api/client";
import type {
  CostSummaryResponse,
  DrainageScreeningResult,
  LayoutSummary,
  Model3DScene,
  Parcel,
  ProjectRole,
  UnitSystem,
} from "../../types/api";
import { DigitalTwin3D } from "../DigitalTwin3D";
import { useI18n } from "../../i18n/I18nContext";
import { isTechnicalEditorRole } from "../../utils/units";

interface DevelopmentConceptsTabProps {
  token: string;
  currentUserRole: ProjectRole;
  projectCurrency: string;
  unitSystem: UnitSystem;
  parcels: Parcel[];
  layouts: LayoutSummary[];
}

export function DevelopmentConceptsTab({
  token,
  currentUserRole,
  projectCurrency,
  unitSystem,
  parcels,
  layouts,
}: DevelopmentConceptsTabProps) {
  const { t } = useI18n();
  const canPlaceOrCost =
    isTechnicalEditorRole(currentUserRole) || currentUserRole === "participant";
  const canUploadTerrain = isTechnicalEditorRole(currentUserRole);

  const [selectedLayoutId, setSelectedLayoutId] = useState(layouts[0]?.id ?? "");
  const [scene, setScene] = useState<Model3DScene | null>(null);
  const [highlightedOwnerId, setHighlightedOwnerId] = useState<string | null>(null);
  const [drainage, setDrainage] = useState<DrainageScreeningResult | null>(null);
  const [costSummary, setCostSummary] = useState<CostSummaryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Building concept inputs
  const [targetPlotId, setTargetPlotId] = useState("");
  const [conceptType, setConceptType] = useState("residential_home");
  const [stories, setStories] = useState("2");
  const [fpWidth, setFpWidth] = useState("10");
  const [fpDepth, setFpDepth] = useState("12");
  const [setbackFront, setSetbackFront] = useState("3");
  const [setbackSide, setSetbackSide] = useState("2");
  const [setbackRear, setSetbackRear] = useState("3");
  const [setbackSource, setSetbackSource] = useState(
    "Preliminary conceptual setbacks (not jurisdiction verified)",
  );
  const [placingBuilding, setPlacingBuilding] = useState(false);

  // Terrain JSON grid upload
  const [terrainJson, setTerrainJson] = useState(
    JSON.stringify(
      {
        x_min: 0,
        y_min: 0,
        resolution_m: 25,
        vertical_datum: "EGM96",
        source: "Uploaded Topo Grid",
        grid: [
          [106, 104, 102, 100.5, 100],
          [107, 105, 103, 101, 100.2],
          [108.5, 106.5, 104.5, 102, 101],
          [110, 108, 106, 103.5, 102],
        ],
      },
      null,
      2,
    ),
  );
  const [uploadingTerrain, setUploadingTerrain] = useState(false);

  // Cost scenario inputs
  const [scenarioName, setScenarioName] = useState("Baseline Conceptual Scenario");
  const [roadRate, setRoadRate] = useState("1800");
  const [compValueRate, setCompValueRate] = useState("");
  const [compSource, setCompSource] = useState("");
  const [savingCost, setSavingCost] = useState(false);

  useEffect(() => {
    if (!selectedLayoutId && layouts.length > 0) {
      setSelectedLayoutId(layouts[0].id);
    }
  }, [layouts, selectedLayoutId]);

  const loadConceptScene = useCallback(async () => {
    if (!selectedLayoutId) {
      setScene(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [m3d, csum] = await Promise.all([
        getLayoutModel3D(token, selectedLayoutId),
        getCostEstimates(token, selectedLayoutId),
      ]);
      setScene(m3d);
      setCostSummary(csum);
      if (m3d.plots.length > 0 && !m3d.plots.some((p) => p.id === targetPlotId)) {
        setTargetPlotId(m3d.plots[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load 3D concept workspace.");
    } finally {
      setLoading(false);
    }
  }, [token, selectedLayoutId, targetPlotId]);

  useEffect(() => {
    void loadConceptScene();
  }, [loadConceptScene]);

  async function handlePlaceBuilding(e: FormEvent) {
    e.preventDefault();
    if (!targetPlotId) return;
    setPlacingBuilding(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createBuildingConcept(token, targetPlotId, {
        concept_type: conceptType,
        stories: Number(stories) || 2,
        floor_height_m: 3.2,
        footprint_width_m: Number(fpWidth) || 10,
        footprint_depth_m: Number(fpDepth) || 12,
        setback_front_m: Number(setbackFront) || 0,
        setback_side_m: Number(setbackSide) || 0,
        setback_rear_m: Number(setbackRear) || 0,
        setback_source: setbackSource.trim() || "Preliminary assumption",
        orientation_deg: 0,
        parking_spaces: 2,
      });
      setNotice(`Placed ${created.concept_type} (${created.status}) in 3D view.`);
      await loadConceptScene();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not place conceptual building.");
    } finally {
      setPlacingBuilding(false);
    }
  }

  async function handleAnalyzeTerrain(e: FormEvent) {
    e.preventDefault();
    const targetParcelId =
      layouts.find((l) => l.id === selectedLayoutId)?.parcel_id ?? parcels[0]?.id;
    if (!targetParcelId) return;
    setUploadingTerrain(true);
    setError(null);
    setNotice(null);
    try {
      const parsed = JSON.parse(terrainJson) as {
        x_min: number;
        y_min: number;
        resolution_m: number;
        vertical_datum: string;
        source: string;
        grid: number[][];
      };
      const td = await analyzeParcelTerrain(token, targetParcelId, parsed);
      setNotice(
        `Analyzed terrain (${td.source}): mean slope ${String(td.metadata_json.mean_slope_pct)}%.`,
      );
      await loadConceptScene();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid terrain grid JSON.");
    } finally {
      setUploadingTerrain(false);
    }
  }

  async function handleRunDrainage() {
    if (!selectedLayoutId) return;
    setError(null);
    try {
      const res = await runDrainageScreening(token, selectedLayoutId);
      setDrainage(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Drainage screening failed.");
    }
  }

  async function handleSaveCostScenario(e: FormEvent) {
    e.preventDefault();
    if (!selectedLayoutId) return;
    setSavingCost(true);
    setError(null);
    setNotice(null);
    try {
      const parsedComp = compValueRate.trim() === "" ? null : Number(compValueRate);
      const summary = await saveCostScenario(token, selectedLayoutId, {
        scenario_name: scenarioName.trim() || "Conceptual Scenario",
        currency: projectCurrency,
        comparable_value_per_sqm: parsedComp,
        comparable_source: compSource.trim() || null,
        overrides: [
          {
            category: "roads",
            unit_rate: Number(roadRate) || 0,
            source: "User rate entry",
            assumptions: "Conceptual road paving estimate",
          },
        ],
      });
      setCostSummary(summary);
      setNotice("Preliminary cost scenario recalculated from layout quantities.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not compute cost scenario.");
    } finally {
      setSavingCost(false);
    }
  }

  if (layouts.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 p-8 text-center text-sm text-slate-600">
        Generate or import a subdivision layout first to view the synchronized 3D Digital Twin and
        preliminary concepts.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-900"
        >
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
          {notice}
        </div>
      )}

      {/* Layout selector */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3 text-xs">
        <div className="flex items-center gap-2">
          <label htmlFor="twin-layout-select" className="font-semibold text-slate-800">
            {t("workspaceModules.conceptsTitle")}:
          </label>
          <select
            id="twin-layout-select"
            value={selectedLayoutId}
            onChange={(e) => setSelectedLayoutId(e.target.value)}
            className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs"
          >
            {layouts.map((l) => (
              <option key={l.id} value={l.id}>
                {l.name} (v{l.version} • {l.status})
              </option>
            ))}
          </select>
        </div>
        <span className="rounded bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800">
          Conceptual Stage — Not Certified Construction or Hydrological Design
        </span>
      </div>

      {loading && !scene ? (
        <div className="p-6 text-center text-xs text-slate-500">
          Synchronizing 3D model from authoritative 2D layout...
        </div>
      ) : (
        scene && (
          <>
            <div dir="ltr">
              <DigitalTwin3D
                scene={scene}
                unitSystem={unitSystem}
                highlightedOwnerId={highlightedOwnerId}
                onHighlightOwner={setHighlightedOwnerId}
              />
            </div>

            {/* Plot-to-Home Building Concept Advisor */}
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <h4 className="text-sm font-semibold text-slate-900">
                Plot-to-Home Conceptual Building Advisor
              </h4>
              <p className="text-[11px] text-slate-500">
                Uses actual plot geometry and configurable setback rules. Outputs illustrative massing
                only—not construction drawings.
              </p>

              {canPlaceOrCost && (
                <form
                  onSubmit={(e) => void handlePlaceBuilding(e)}
                  className="mt-3 grid gap-2.5 sm:grid-cols-4"
                >
                  <div>
                    <label htmlFor="bld-plot" className="block text-[11px] text-slate-600">
                      Target plot
                    </label>
                    <select
                      id="bld-plot"
                      value={targetPlotId}
                      onChange={(e) => setTargetPlotId(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                    >
                      {scene.plots.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.plot_label} ({p.owner_name})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label htmlFor="bld-type" className="block text-[11px] text-slate-600">
                      Concept type
                    </label>
                    <select
                      id="bld-type"
                      value={conceptType}
                      onChange={(e) => setConceptType(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                    >
                      <option value="residential_home">Residential Home</option>
                      <option value="courtyard_villa">Courtyard Villa</option>
                      <option value="duplex">Duplex</option>
                      <option value="mixed_use">Mixed Use</option>
                      <option value="open_pavilion">Open Pavilion</option>
                    </select>
                  </div>
                  <div>
                    <label htmlFor="bld-w" className="block text-[11px] text-slate-600">
                      Width x Depth (m)
                    </label>
                    <div className="mt-1 flex gap-1">
                      <input
                        id="bld-w"
                        type="number"
                        step="0.5"
                        value={fpWidth}
                        onChange={(e) => setFpWidth(e.target.value)}
                        aria-label="Footprint width"
                        className="w-1/2 rounded border border-slate-300 px-1.5 py-1 text-xs"
                      />
                      <input
                        type="number"
                        step="0.5"
                        value={fpDepth}
                        onChange={(e) => setFpDepth(e.target.value)}
                        aria-label="Footprint depth"
                        className="w-1/2 rounded border border-slate-300 px-1.5 py-1 text-xs"
                      />
                    </div>
                  </div>
                  <div>
                    <label htmlFor="bld-stories" className="block text-[11px] text-slate-600">
                      Stories
                    </label>
                    <input
                      id="bld-stories"
                      type="number"
                      min={1}
                      max={5}
                      value={stories}
                      onChange={(e) => setStories(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                    />
                  </div>
                  <div>
                    <label htmlFor="bld-sf" className="block text-[11px] text-slate-600">
                      Front / Side / Rear setback (m)
                    </label>
                    <div className="mt-1 flex gap-1">
                      <input
                        id="bld-sf"
                        type="number"
                        step="0.5"
                        value={setbackFront}
                        onChange={(e) => setSetbackFront(e.target.value)}
                        className="w-1/3 rounded border border-slate-300 px-1.5 py-1 text-xs"
                      />
                      <input
                        type="number"
                        step="0.5"
                        value={setbackSide}
                        onChange={(e) => setSetbackSide(e.target.value)}
                        className="w-1/3 rounded border border-slate-300 px-1.5 py-1 text-xs"
                      />
                      <input
                        type="number"
                        step="0.5"
                        value={setbackRear}
                        onChange={(e) => setSetbackRear(e.target.value)}
                        className="w-1/3 rounded border border-slate-300 px-1.5 py-1 text-xs"
                      />
                    </div>
                  </div>
                  <div className="sm:col-span-2">
                    <label htmlFor="bld-src" className="block text-[11px] text-slate-600">
                      Setback source / basis
                    </label>
                    <input
                      id="bld-src"
                      type="text"
                      value={setbackSource}
                      onChange={(e) => setSetbackSource(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                    />
                  </div>
                  <div className="flex items-end">
                    <button
                      type="submit"
                      disabled={placingBuilding}
                      className="w-full rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                    >
                      {placingBuilding ? "Placing..." : "Place Concept"}
                    </button>
                  </div>
                </form>
              )}

              {scene.buildings.length > 0 && (
                <div className="mt-3 space-y-2 text-xs">
                  {scene.buildings.map((b) => {
                    const p = b.parameters_json as Record<string, unknown>;
                    const warnings = Array.isArray(p.warnings) ? (p.warnings as string[]) : [];
                    return (
                      <div key={b.id} className="rounded border border-slate-200 bg-slate-50 p-2.5">
                        <div className="flex flex-wrap justify-between gap-2">
                          <span className="font-semibold text-slate-900">
                            {b.concept_type} ({b.status}) — Footprint{" "}
                            {String(p.footprint_area_sqm)} m² • GFA{" "}
                            {String(p.gross_floor_area_sqm)} m² • Open space{" "}
                            {Math.round(Number(p.open_space_ratio ?? 0) * 100)}%
                          </span>
                          <span className="text-[11px] text-slate-500">
                            Basis: {String(p.setback_source ?? "")}
                          </span>
                        </div>
                        {warnings.length > 0 && (
                          <ul className="mt-1 list-disc pl-4 text-amber-800">
                            {warnings.map((w) => (
                              <li key={w}>{w}</li>
                            ))}
                          </ul>
                        )}
                        <p className="mt-1 text-[11px] text-slate-500">{b.disclaimer}</p>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Terrain Analysis & Preliminary Drainage Screening */}
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h4 className="text-sm font-semibold text-slate-900">
                    Terrain &amp; Preliminary Drainage Screening
                  </h4>
                  <p className="text-[11px] text-slate-500">
                    Computes slope and downhill flow-path screening only when elevation data is
                    supplied.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void handleRunDrainage()}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50"
                >
                  Run Drainage Screening
                </button>
              </div>

              {canUploadTerrain && (
                <form onSubmit={(e) => void handleAnalyzeTerrain(e)} className="mt-3 space-y-2">
                  <label htmlFor="terrain-grid-json" className="block text-[11px] text-slate-600">
                    Elevation grid JSON (`x_min`, `y_min`, `resolution_m`, `vertical_datum`, `source`, `grid`)
                  </label>
                  <textarea
                    id="terrain-grid-json"
                    rows={4}
                    value={terrainJson}
                    onChange={(e) => setTerrainJson(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 font-mono text-[11px] p-2"
                  />
                  <button
                    type="submit"
                    disabled={uploadingTerrain}
                    className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                  >
                    {uploadingTerrain ? "Analyzing DEM..." : "Upload & Analyze Elevation Grid"}
                  </button>
                </form>
              )}

              {drainage && (
                <div className="mt-3 space-y-1.5 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                  <p className="font-semibold text-slate-900">
                    Basis: {drainage.screening_basis}
                  </p>
                  <p className="text-slate-700">{drainage.summary}</p>
                  {drainage.plot_warnings.map((pw) => (
                    <p key={pw.plot_id} className="text-amber-800">
                      Warning ({pw.plot_label}): {pw.reason}
                    </p>
                  ))}
                  <p className="text-[11px] text-slate-500">{drainage.disclaimer}</p>
                </div>
              )}
            </div>

            {/* Development Cost & Plot Value Scenarios */}
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <h4 className="text-sm font-semibold text-slate-900">
                Preliminary Development Cost &amp; Value Scenarios
              </h4>
              <p className="text-[11px] text-slate-500">
                Quantities derive strictly from layout geometry. Unit rates, currency &amp; optional
                comparable rates are transparent and editable without subscriptions.
              </p>

              {canPlaceOrCost && (
                <form
                  onSubmit={(e) => void handleSaveCostScenario(e)}
                  className="mt-3 grid gap-2.5 sm:grid-cols-4"
                >
                  <div>
                    <label htmlFor="cost-scen" className="block text-[11px] text-slate-600">
                      Scenario name
                    </label>
                    <input
                      id="cost-scen"
                      type="text"
                      value={scenarioName}
                      onChange={(e) => setScenarioName(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                    />
                  </div>
                  <div>
                    <label htmlFor="cost-road-rate" className="block text-[11px] text-slate-600">
                      Road rate ({projectCurrency}/m²)
                    </label>
                    <input
                      id="cost-road-rate"
                      type="number"
                      step="any"
                      value={roadRate}
                      onChange={(e) => setRoadRate(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                    />
                  </div>
                  <div>
                    <label htmlFor="cost-comp-rate" className="block text-[11px] text-slate-600">
                      Optional comparable ({projectCurrency}/m²)
                    </label>
                    <input
                      id="cost-comp-rate"
                      type="number"
                      step="any"
                      placeholder="Leave blank if unknown"
                      value={compValueRate}
                      onChange={(e) => setCompValueRate(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                    />
                  </div>
                  <div className="flex items-end">
                    <button
                      type="submit"
                      disabled={savingCost}
                      className="w-full rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                    >
                      {savingCost ? "Calculating..." : "Calculate Scenario"}
                    </button>
                  </div>
                  {compValueRate.trim() !== "" && (
                    <div className="sm:col-span-4">
                      <label htmlFor="cost-comp-src" className="block text-[11px] text-slate-600">
                        Comparable rate source
                      </label>
                      <input
                        id="cost-comp-src"
                        type="text"
                        placeholder="e.g. Recent nearby transaction or broker quote"
                        value={compSource}
                        onChange={(e) => setCompSource(e.target.value)}
                        className="mt-1 w-full rounded border border-slate-300 px-2 py-1 text-xs"
                      />
                    </div>
                  )}
                </form>
              )}

              {costSummary && costSummary.items.length > 0 && (
                <div className="mt-3 space-y-2">
                  <div className="overflow-x-auto rounded border border-slate-200">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-slate-50 text-slate-600">
                        <tr>
                          <th className="px-2.5 py-1.5">Category</th>
                          <th className="px-2.5 py-1.5">Qty</th>
                          <th className="px-2.5 py-1.5">Unit Rate</th>
                          <th className="px-2.5 py-1.5">Total ({costSummary.currency})</th>
                          <th className="px-2.5 py-1.5">Source</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {costSummary.items.map((it) => (
                          <tr key={it.id}>
                            <td className="px-2.5 py-1.5 font-medium text-slate-900">
                              {it.item_label}
                            </td>
                            <td className="px-2.5 py-1.5">
                              {it.quantity} {it.unit}
                            </td>
                            <td className="px-2.5 py-1.5">{it.unit_rate.toLocaleString()}</td>
                            <td className="px-2.5 py-1.5 font-semibold">
                              {it.total_amount.toLocaleString()}
                            </td>
                            <td className="px-2.5 py-1.5 text-[11px] text-slate-500">
                              {String(it.assumptions_json.source ?? "")}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="flex flex-wrap justify-between gap-2 text-xs font-semibold text-slate-900">
                    <span>
                      Total Development Cost: {costSummary.currency}{" "}
                      {costSummary.total_development_cost.toLocaleString()}
                    </span>
                    <span>
                      Comparable Value Scenario:{" "}
                      {costSummary.preliminary_estimated_gross_value !== null
                        ? `${costSummary.currency} ${costSummary.preliminary_estimated_gross_value.toLocaleString()}`
                        : "Not estimated (no comparable data supplied)"}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-500">{costSummary.disclaimer}</p>
                </div>
              )}
            </div>
          </>
        )
      )}
    </div>
  );
}
