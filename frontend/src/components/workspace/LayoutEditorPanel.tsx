import { useCallback, useEffect, useState } from "react";
import {
  API_BASE_URL,
  ApiError,
  commitLayoutEdits,
  exportLayoutDocument,
  listProjectDocuments,
  listRevisions,
  previewLayoutEdits,
  restoreLayoutRevision,
} from "../../api/client";
import type {
  DocumentExportItem,
  LayoutDetail,
  LayoutEditPreviewResponse,
  PlotGeometryInput,
  RevisionItem,
  UnitSystem,
} from "../../types/api";
import {
  getExteriorVertices,
  makePolygonGeojson,
  toDraftPlots,
} from "../../utils/geometryDraft";
import { formatAreaFromSqm, formatLengthFromMeters } from "../../utils/units";

interface LayoutEditorPanelProps {
  token: string;
  projectId: string;
  layout: LayoutDetail;
  unitSystem: UnitSystem;
  canEdit: boolean;
  editMode: boolean;
  draftPlots: PlotGeometryInput[];
  selectedPlotIndex: number | null;
  selectedVertexIndex: number | null;
  snapGridM: number;
  onToggleEditMode: (active: boolean) => void;
  onDraftChange: (nextPlots: PlotGeometryInput[]) => void;
  onSelectPlot: (idx: number | null) => void;
  onSelectVertex: (plotIdx: number, vertIdx: number | null) => void;
  onChangeSnapGrid: (grid: number) => void;
  onCommittedOrRestored: (updated: LayoutDetail) => Promise<void>;
}

export function LayoutEditorPanel({
  token,
  projectId,
  layout,
  unitSystem,
  canEdit,
  editMode,
  draftPlots,
  selectedPlotIndex,
  selectedVertexIndex,
  snapGridM,
  onToggleEditMode,
  onDraftChange,
  onSelectPlot,
  onSelectVertex,
  onChangeSnapGrid,
  onCommittedOrRestored,
}: LayoutEditorPanelProps) {
  const [undoStack, setUndoStack] = useState<PlotGeometryInput[][]>([]);
  const [redoStack, setRedoStack] = useState<PlotGeometryInput[][]>([]);
  const [preview, setPreview] = useState<LayoutEditPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [commitSummary, setCommitSummary] = useState("Adjusted plot boundaries");
  const [hasUnsavedDraft, setHasUnsavedDraft] = useState(false);

  const [revisions, setRevisions] = useState<RevisionItem[]>([]);
  const [compareRevId, setCompareRevId] = useState<string>("");
  const [documents, setDocuments] = useState<DocumentExportItem[]>([]);
  const [exportingFormat, setExportingFormat] = useState<"pdf" | "dxf" | null>(null);
  const [restoringRevId, setRestoringRevId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const draftStorageKey = `smart_division_draft_${layout.id}`;

  const loadSideData = useCallback(async () => {
    try {
      const [revList, docList] = await Promise.all([
        listRevisions(token, projectId),
        listProjectDocuments(token, projectId),
      ]);
      setRevisions(revList.filter((r) => r.layout_id === layout.id));
      setDocuments(docList);
    } catch {
      // Non-fatal while workspace mounts
    }
  }, [token, projectId, layout.id]);

  useEffect(() => {
    void loadSideData();
  }, [loadSideData]);

  useEffect(() => {
    setUndoStack([]);
    setRedoStack([]);
    setPreview(null);
    setHasUnsavedDraft(false);
  }, [layout.id, layout.version]);

  const runPreview = useCallback(
    async (plotsToCheck: PlotGeometryInput[]) => {
      if (!canEdit || plotsToCheck.length === 0) return;
      setPreviewLoading(true);
      setError(null);
      try {
        const res = await previewLayoutEdits(token, layout.id, {
          expected_version: layout.version,
          plots: plotsToCheck,
        });
        setPreview(res);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Live validation preview failed.");
      } finally {
        setPreviewLoading(false);
      }
    },
    [token, layout.id, layout.version, canEdit],
  );

  const baselineSignature = JSON.stringify(toDraftPlots(layout));
  const draftSignature = JSON.stringify(draftPlots);

  useEffect(() => {
    if (!editMode || !canEdit || draftSignature === baselineSignature) return;
    setHasUnsavedDraft(true);
    const timer = window.setTimeout(() => {
      void runPreview(draftPlots);
    }, 150);
    return () => window.clearTimeout(timer);
  }, [editMode, canEdit, draftSignature, baselineSignature, draftPlots, runPreview]);

  function pushDraftUpdate(nextPlots: PlotGeometryInput[]) {
    setUndoStack((prev) => [...prev.slice(-24), draftPlots]);
    setRedoStack([]);
    setHasUnsavedDraft(true);
    try {
      localStorage.setItem(draftStorageKey, JSON.stringify(nextPlots));
    } catch {
      // Ignore storage quota errors
    }
    onDraftChange(nextPlots);
  }

  const handleUndo = useCallback(() => {
    if (undoStack.length === 0) return;
    const prevSnapshot = undoStack[undoStack.length - 1];
    setUndoStack((prev) => prev.slice(0, -1));
    setRedoStack((prev) => [...prev, draftPlots]);
    onDraftChange(prevSnapshot);
    void runPreview(prevSnapshot);
  }, [undoStack, draftPlots, onDraftChange, runPreview]);

  const handleRedo = useCallback(() => {
    if (redoStack.length === 0) return;
    const nextSnapshot = redoStack[redoStack.length - 1];
    setRedoStack((prev) => prev.slice(0, -1));
    setUndoStack((prev) => [...prev, draftPlots]);
    onDraftChange(nextSnapshot);
    void runPreview(nextSnapshot);
  }, [redoStack, draftPlots, onDraftChange, runPreview]);

  useEffect(() => {
    if (!editMode) return;
    function onKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !e.shiftKey) {
        e.preventDefault();
        handleUndo();
      } else if (
        (e.ctrlKey || e.metaKey) &&
        (e.key.toLowerCase() === "y" || (e.shiftKey && e.key.toLowerCase() === "z"))
      ) {
        e.preventDefault();
        handleRedo();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [editMode, handleUndo, handleRedo]);

  function handleDiscardDraft() {
    const clean = toDraftPlots(layout);
    try {
      localStorage.removeItem(draftStorageKey);
    } catch {
      // Ignore storage errors
    }
    setUndoStack([]);
    setRedoStack([]);
    setHasUnsavedDraft(false);
    setPreview(null);
    onDraftChange(clean);
  }

  async function handleCommit() {
    setCommitting(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await commitLayoutEdits(token, layout.id, {
        expected_version: layout.version,
        summary: commitSummary.trim() || "Manual 2D geometry edit",
        plots: draftPlots,
      });
      try {
        localStorage.removeItem(draftStorageKey);
      } catch {
        // Ignore
      }
      setHasUnsavedDraft(false);
      setPreview(null);
      setNotice(`Saved layout v${updated.version}. Older votes were marked stale.`);
      await onCommittedOrRestored(updated);
      await loadSideData();
    } catch (err) {
      if (err instanceof ApiError && err.details?.blocking_reasons) {
        setError((err.details.blocking_reasons as string[]).join(" | "));
      } else {
        setError(err instanceof Error ? err.message : "Could not commit manual edit.");
      }
    } finally {
      setCommitting(false);
    }
  }

  async function handleRestoreRevision(rev: RevisionItem) {
    setRestoringRevId(rev.id);
    setError(null);
    setNotice(null);
    try {
      const restored = await restoreLayoutRevision(token, layout.id, rev.id);
      setHasUnsavedDraft(false);
      setPreview(null);
      setNotice(`Restored revision #${rev.revision_number} as layout v${restored.version}.`);
      await onCommittedOrRestored(restored);
      await loadSideData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not restore revision.");
    } finally {
      setRestoringRevId(null);
    }
  }

  async function handleExport(format: "pdf" | "dxf") {
    setExportingFormat(format);
    setError(null);
    setNotice(null);
    try {
      const doc = await exportLayoutDocument(token, layout.id, format);
      setDocuments((prev) => [doc, ...prev]);
      setNotice(`${format.toUpperCase()} export ready: ${doc.filename}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to export ${format.toUpperCase()}.`);
    } finally {
      setExportingFormat(null);
    }
  }

  async function handleDownloadDocument(doc: DocumentExportItem) {
    setError(null);
    try {
      const resp = await fetch(`${API_BASE_URL}${doc.download_url}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!resp.ok) throw new Error(`Download failed (HTTP ${resp.status})`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = doc.filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not download exported document.");
    }
  }

  function updateVertexCoord(plotIdx: number, vertIdx: number, axis: 0 | 1, value: number) {
    if (!Number.isFinite(value)) return;
    const verts = getExteriorVertices(draftPlots[plotIdx].geometry_geojson);
    if (!verts[vertIdx]) return;
    const nextVerts = verts.map((pt, idx) =>
      idx === vertIdx ? (axis === 0 ? [value, pt[1]] : [pt[0], value]) : pt,
    );
    const nextPlots = draftPlots.map((p, idx) =>
      idx === plotIdx ? { ...p, geometry_geojson: makePolygonGeojson(nextVerts) } : p,
    );
    pushDraftUpdate(nextPlots);
  }

  function handleDeleteVertex(plotIdx: number, vertIdx: number) {
    const verts = getExteriorVertices(draftPlots[plotIdx].geometry_geojson);
    if (verts.length <= 3) return;
    const nextVerts = verts.filter((_, idx) => idx !== vertIdx);
    const nextPlots = draftPlots.map((p, idx) =>
      idx === plotIdx ? { ...p, geometry_geojson: makePolygonGeojson(nextVerts) } : p,
    );
    onSelectVertex(plotIdx, Math.max(0, vertIdx - 1));
    pushDraftUpdate(nextPlots);
  }

  function handleSplitSelectedPlot(plotIdx: number) {
    const target = draftPlots[plotIdx];
    const verts = getExteriorVertices(target.geometry_geojson);
    if (verts.length < 3) return;
    const xs = verts.map((v) => v[0]);
    const ys = verts.map((v) => v[1]);
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minY = Math.min(...ys);
    const maxY = Math.max(...ys);
    const midX = Number(((minX + maxX) / 2).toFixed(3));
    const halfArea = target.target_area ? Number((target.target_area / 2).toFixed(3)) : undefined;

    const leftPoly = makePolygonGeojson([
      [minX, minY],
      [midX, minY],
      [midX, maxY],
      [minX, maxY],
    ]);
    const rightPoly = makePolygonGeojson([
      [midX, minY],
      [maxX, minY],
      [maxX, maxY],
      [midX, maxY],
    ]);

    const nextPlots: PlotGeometryInput[] = [];
    draftPlots.forEach((p, idx) => {
      if (idx === plotIdx) {
        nextPlots.push({
          ...p,
          plot_label: `${p.plot_label} (Part 1)`,
          target_area: halfArea,
          geometry_geojson: leftPoly,
        });
        nextPlots.push({
          plot_id: null,
          owner_id: p.owner_id,
          plot_label: `${p.plot_label} (Part 2)`,
          target_area: halfArea,
          geometry_geojson: rightPoly,
        });
      } else {
        nextPlots.push(p);
      }
    });
    pushDraftUpdate(nextPlots);
  }

  const activePlotIdx = selectedPlotIndex !== null && draftPlots[selectedPlotIndex] ? selectedPlotIndex : 0;
  const activePlot = draftPlots[activePlotIdx];
  const activeVertices = activePlot ? getExteriorVertices(activePlot.geometry_geojson) : [];

  return (
    <div className="space-y-4">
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

      {/* Interactive 2D CAD Editor Controls */}
      <div className="rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h4 className="text-sm font-semibold text-slate-900">
              2D Interactive Boundary Editor &amp; Live Validator
            </h4>
            <p className="text-[11px] text-slate-500">
              {layout.is_locked
                ? "This layout is unanimously locked; editing is disabled."
                : hasUnsavedDraft
                  ? preview?.can_commit
                    ? "Unsaved draft (autosaved locally) • Valid geometry ready to commit"
                    : "Unsaved draft • Fix blocking geometry issues before committing"
                  : "Clean saved state • Drag vertices on the map or edit exact coordinates below"}
            </p>
          </div>
          {canEdit && !layout.is_locked && (
            <button
              type="button"
              onClick={() => onToggleEditMode(!editMode)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                editMode
                  ? "bg-sky-600 text-white hover:bg-sky-700"
                  : "border border-slate-300 bg-white text-slate-800 hover:bg-slate-50"
              }`}
            >
              {editMode ? "Exit 2D Editor" : "Open 2D CAD Editor"}
            </button>
          )}
        </div>

        {editMode && canEdit && !layout.is_locked && activePlot && (
          <div className="mt-4 space-y-4 border-t border-slate-100 pt-4">
            {/* Toolbar: Undo / Redo / Snap / Preview / Discard */}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={undoStack.length === 0}
                  onClick={handleUndo}
                  className="rounded border border-slate-300 px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                >
                  Undo
                </button>
                <button
                  type="button"
                  disabled={redoStack.length === 0}
                  onClick={handleRedo}
                  className="rounded border border-slate-300 px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                >
                  Redo
                </button>
                <label className="flex items-center gap-1.5 text-xs text-slate-600">
                  Snap:
                  <select
                    aria-label="Snap grid in meters"
                    value={String(snapGridM)}
                    onChange={(e) => onChangeSnapGrid(Number(e.target.value))}
                    className="rounded border border-slate-300 px-1.5 py-0.5 text-xs"
                  >
                    <option value="0">Off</option>
                    <option value="0.5">0.5 m</option>
                    <option value="1">1.0 m</option>
                  </select>
                </label>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => void runPreview(draftPlots)}
                  disabled={previewLoading}
                  className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  {previewLoading ? "Checking..." : "Preview Validation"}
                </button>
                <button
                  type="button"
                  disabled={!hasUnsavedDraft}
                  onClick={handleDiscardDraft}
                  className="rounded border border-slate-300 px-2.5 py-1 text-xs text-slate-600 hover:bg-slate-50 disabled:opacity-40"
                >
                  Discard Draft
                </button>
              </div>
            </div>

            {/* Plot Selection & Label/Split Controls */}
            <div className="grid gap-3 rounded-lg bg-slate-50 p-3 sm:grid-cols-3">
              <div>
                <label htmlFor="cad-plot-select" className="block text-[11px] font-medium text-slate-600">
                  Selected plot
                </label>
                <select
                  id="cad-plot-select"
                  value={activePlotIdx}
                  onChange={(e) => {
                    const nextIdx = Number(e.target.value);
                    onSelectPlot(nextIdx);
                    onSelectVertex(nextIdx, 0);
                  }}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                >
                  {draftPlots.map((dp, idx) => (
                    <option key={dp.plot_id ?? idx} value={idx}>
                      {dp.plot_label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="cad-plot-label" className="block text-[11px] font-medium text-slate-600">
                  Plot label
                </label>
                <input
                  id="cad-plot-label"
                  type="text"
                  value={activePlot.plot_label}
                  onChange={(e) => {
                    const val = e.target.value;
                    const nextPlots = draftPlots.map((p, idx) =>
                      idx === activePlotIdx ? { ...p, plot_label: val } : p,
                    );
                    pushDraftUpdate(nextPlots);
                  }}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                />
              </div>
              <div className="flex items-end">
                <button
                  type="button"
                  onClick={() => handleSplitSelectedPlot(activePlotIdx)}
                  className="w-full rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  Split Plot Envelope
                </button>
              </div>
            </div>

            {/* Vertex Coordinates Editor (Accessible Keyboard + Touch Controls) */}
            <div className="space-y-2">
              <p className="text-[11px] font-medium text-slate-600">
                Polygon Vertices ({activeVertices.length} points in {layout.projected_crs} metres)
              </p>
              <div className="grid gap-2 sm:grid-cols-2">
                {activeVertices.map((pt, vIdx) => (
                  <div
                    key={`${activePlotIdx}-v-${vIdx}`}
                    className={`flex items-center gap-1.5 rounded border px-2 py-1 text-xs ${
                      selectedVertexIndex === vIdx
                        ? "border-sky-500 bg-sky-50"
                        : "border-slate-200 bg-white"
                    }`}
                  >
                    <span className="w-6 font-semibold text-slate-500">V{vIdx + 1}</span>
                    <input
                      type="number"
                      step="0.5"
                      aria-label={`Vertex ${vIdx + 1} X`}
                      value={pt[0]}
                      onChange={(e) =>
                        updateVertexCoord(activePlotIdx, vIdx, 0, Number(e.target.value))
                      }
                      className="w-20 rounded border border-slate-300 px-1.5 py-0.5 text-xs"
                    />
                    <input
                      type="number"
                      step="0.5"
                      aria-label={`Vertex ${vIdx + 1} Y`}
                      value={pt[1]}
                      onChange={(e) =>
                        updateVertexCoord(activePlotIdx, vIdx, 1, Number(e.target.value))
                      }
                      className="w-20 rounded border border-slate-300 px-1.5 py-0.5 text-xs"
                    />
                    <button
                      type="button"
                      disabled={activeVertices.length <= 3}
                      onClick={() => handleDeleteVertex(activePlotIdx, vIdx)}
                      title="Delete vertex"
                      className="ml-auto rounded px-1.5 py-0.5 text-[11px] text-rose-700 hover:bg-rose-50 disabled:opacity-30"
                    >
                      Remove
                    </button>
                  </div>
                ))}
              </div>
            </div>

            {/* Live Recomputed Area & Validation Status */}
            {preview && (
              <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">
                    Live Re-validation Status: {preview.overall_status.toUpperCase()}
                  </span>
                  <span className="text-slate-600">
                    Total plots:{" "}
                    {formatAreaFromSqm(preview.total_plots_area_sqm, unitSystem)}
                  </span>
                </div>
                <div className="grid gap-1.5 sm:grid-cols-2">
                  {preview.plots.map((pp) => (
                    <div key={pp.key} className="rounded bg-white px-2 py-1 text-[11px] text-slate-700">
                      <strong>{pp.plot_label}</strong>:{" "}
                      {formatAreaFromSqm(pp.actual_area, unitSystem)} • Perim{" "}
                      {formatLengthFromMeters(pp.perimeter_m, unitSystem)} • Front{" "}
                      {formatLengthFromMeters(pp.frontage_m, unitSystem)}
                    </div>
                  ))}
                </div>
                {preview.blocking_reasons.length > 0 && (
                  <ul className="list-disc space-y-0.5 pl-4 text-rose-700">
                    {preview.blocking_reasons.map((reason) => (
                      <li key={reason}>{reason}</li>
                    ))}
                  </ul>
                )}

                {/* Step 11 Division Impact Simulator: affected owners and preferences */}
                {preview.owner_impacts && preview.owner_impacts.length > 0 && (
                  <div className="mt-2 space-y-2 rounded-lg border border-indigo-200 bg-white p-2.5">
                    <p className="font-semibold text-indigo-950">
                      Affected Owners &amp; Preferences (Impact Simulator)
                    </p>
                    {preview.impact_summary && preview.impact_summary.length > 0 && (
                      <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-indigo-900">
                        {preview.impact_summary.map((line) => (
                          <li key={line}>{line}</li>
                        ))}
                      </ul>
                    )}
                    <div className="grid gap-2 sm:grid-cols-2">
                      {preview.owner_impacts.map((imp, impIdx) => (
                        <div
                          key={`${imp.owner_id ?? "unassigned"}-${impIdx}`}
                          className="rounded border border-slate-200 bg-slate-50 p-2 text-[11px]"
                        >
                          <div className="flex items-center justify-between font-semibold text-slate-900">
                            <span>
                              {imp.owner_name} ({imp.plot_label})
                            </span>
                            <span
                              className={
                                imp.preference_score_delta > 0.5
                                  ? "text-emerald-700"
                                  : imp.preference_score_delta < -0.5
                                    ? "text-rose-700"
                                    : "text-slate-600"
                              }
                            >
                              Fit {imp.preference_score_after.toFixed(1)}% (
                              {imp.preference_score_delta >= 0 ? "+" : ""}
                              {imp.preference_score_delta.toFixed(1)})
                            </span>
                          </div>
                          <p className="mt-0.5 text-slate-600">
                            Area {imp.area_delta_sqm >= 0 ? "+" : ""}
                            {imp.area_delta_sqm.toFixed(1)} m² • Frontage{" "}
                            {imp.frontage_delta_m >= 0 ? "+" : ""}
                            {imp.frontage_delta_m.toFixed(1)} m
                            {imp.estimated_value_delta !== null &&
                            imp.estimated_value_delta !== undefined
                              ? ` • Est. Value ${imp.valuation_currency ?? ""} ${
                                  imp.estimated_value_delta >= 0 ? "+" : ""
                                }${imp.estimated_value_delta.toLocaleString()}`
                              : ""}
                          </p>
                          {imp.affected_preferences.length > 0 && (
                            <div className="mt-1 flex flex-wrap gap-1">
                              {imp.affected_preferences.map((ap, apIdx) => (
                                <span
                                  key={`${ap.preference_type}-${apIdx}`}
                                  title={ap.detail}
                                  className={`rounded-full px-1.5 py-0.5 text-[10px] font-medium ${
                                    ap.impact_status === "improved"
                                      ? "bg-emerald-100 text-emerald-900"
                                      : ap.impact_status === "worsened"
                                        ? "bg-rose-100 text-rose-900"
                                        : "bg-slate-200 text-slate-700"
                                  }`}
                                >
                                  #{ap.priority_rank} {ap.preference_type}: {ap.impact_status} (
                                  {ap.delta_score >= 0 ? "+" : ""}
                                  {ap.delta_score})
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* Commit Bar */}
            <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
              <input
                type="text"
                value={commitSummary}
                onChange={(e) => setCommitSummary(e.target.value)}
                aria-label="Edit revision summary"
                placeholder="Describe this boundary change..."
                className="flex-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
              />
              <button
                type="button"
                disabled={committing || preview?.can_commit === false}
                onClick={() => void handleCommit()}
                className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                {committing ? "Saving..." : `Commit Edit (v${layout.version} → v${layout.version + 1})`}
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Layout Revisions & Restore */}
      <div className="rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h4 className="text-sm font-semibold text-slate-900">
            Layout Version Revisions ({revisions.length})
          </h4>
          {revisions.length > 0 && (
            <select
              aria-label="Compare earlier revision"
              value={compareRevId}
              onChange={(e) => setCompareRevId(e.target.value)}
              className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
            >
              <option value="">Compare earlier snapshot vs current v{layout.version}...</option>
              {revisions.map((r) => (
                <option key={r.id} value={r.id}>
                  Rev #{r.revision_number} — {r.summary}
                </option>
              ))}
            </select>
          )}
        </div>
        {compareRevId &&
          (() => {
            const snapRev = revisions.find((r) => r.id === compareRevId);
            const snapPlots = Array.isArray(snapRev?.snapshot_ref?.plots)
              ? (snapRev.snapshot_ref.plots as Array<Record<string, unknown>>)
              : [];
            return snapRev ? (
              <div className="mt-2 rounded-lg border border-sky-200 bg-sky-50 p-2.5 text-xs text-sky-950">
                <p className="font-semibold">
                  Revision #{snapRev.revision_number} vs Current v{layout.version}
                </p>
                <div className="mt-1 grid gap-1.5 sm:grid-cols-2">
                  {layout.plots.map((cur) => {
                    const prevPlot =
                      snapPlots.find((sp) => sp.plot_id === cur.id) ??
                      snapPlots.find((sp) => sp.owner_id === cur.owner_id);
                    const prevArea = prevPlot ? Number(prevPlot.actual_area ?? 0) : null;
                    const diffArea = prevArea !== null ? cur.actual_area - prevArea : null;
                    return (
                      <div key={cur.id} className="rounded bg-white px-2 py-1 text-[11px]">
                        <strong>{cur.plot_label}</strong>: Current{" "}
                        {formatAreaFromSqm(cur.actual_area, unitSystem)}
                        {prevArea !== null && (
                          <>
                            {" "}
                            vs Rev #{snapRev.revision_number}{" "}
                            {formatAreaFromSqm(prevArea, unitSystem)} (
                            {diffArea !== null && diffArea >= 0 ? "+" : ""}
                            {diffArea?.toFixed(1)} m²)
                          </>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : null;
          })()}
        {revisions.length === 0 ? (
          <p className="mt-1 text-xs text-slate-500">No revisions recorded yet.</p>
        ) : (
          <ul className="mt-2 space-y-1.5 text-xs">
            {revisions.map((rev) => (
              <li
                key={rev.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-100 bg-slate-50 px-2.5 py-1.5"
              >
                <div>
                  <span className="font-semibold text-slate-900">
                    Revision #{rev.revision_number}
                  </span>{" "}
                  — {rev.summary} ({rev.created_by_name})
                </div>
                {canEdit && !layout.is_locked && (
                  <button
                    type="button"
                    disabled={restoringRevId === rev.id}
                    onClick={() => void handleRestoreRevision(rev)}
                    className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
                  >
                    {restoringRevId === rev.id ? "Restoring..." : "Restore"}
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* PDF Reports & DXF CAD Exports */}
      <div className="rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h4 className="text-sm font-semibold text-slate-900">
              Reports &amp; CAD Exports (PDF &amp; DXF)
            </h4>
            <p className="text-[11px] text-slate-500">
              Exports include CRS metadata, validation results, unanimous decision records &amp;
              conceptual planning disclaimers. Files require active project authentication.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={exportingFormat !== null}
              onClick={() => void handleExport("pdf")}
              className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {exportingFormat === "pdf" ? "Generating PDF..." : "Export PDF Report"}
            </button>
            <button
              type="button"
              disabled={exportingFormat !== null}
              onClick={() => void handleExport("dxf")}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
            >
              {exportingFormat === "dxf" ? "Generating DXF..." : "Export DXF CAD"}
            </button>
          </div>
        </div>

        {documents.length === 0 ? (
          <p className="mt-2 text-xs text-slate-500">
            No PDF or DXF exports generated for this project yet.
          </p>
        ) : (
          <ul className="mt-3 space-y-1.5 text-xs">
            {documents.map((doc) => (
              <li
                key={doc.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-100 bg-slate-50 px-2.5 py-1.5"
              >
                <div>
                  <span className="mr-2 rounded bg-slate-200 px-1.5 py-0.5 text-[10px] font-bold uppercase text-slate-800">
                    {doc.type}
                  </span>
                  <span className="font-medium text-slate-900">{doc.filename}</span>
                  <span className="ml-2 text-[11px] text-slate-500">
                    v{doc.layout_version} • SHA {doc.checksum.slice(0, 10)} •{" "}
                    {(doc.file_size_bytes / 1024).toFixed(1)} KB
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => void handleDownloadDocument(doc)}
                  className="rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-800 hover:bg-slate-100"
                >
                  Download
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
