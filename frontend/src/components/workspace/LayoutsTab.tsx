import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  ApiError,
  generateLayouts,
  getLayoutDetail,
  getPreferenceMatching,
  updateOwner,
  validateLayout,
} from "../../api/client";
import type {
  AllocationMode,
  LayoutDetail,
  LayoutStatus,
  LayoutSummary,
  Owner,
  Parcel,
  PlotGeometryInput,
  PreferenceMatchingReport,
  ProjectRole,
  SharedAreaPolicy,
  UnitSystem,
} from "../../types/api";
import { useI18n } from "../../i18n/I18nContext";
import {
  ALLOCATION_MODE_LABELS,
  formatAreaFromSqm,
  formatLengthFromMeters,
  getAllocationModeLabel,
  getSharedPolicyLabel,
  isTechnicalEditorRole,
  SHARED_POLICY_LABELS,
} from "../../utils/units";
import {
  insertVertexInDraft,
  moveVertexInDraft,
  toDraftPlots,
} from "../../utils/geometryDraft";
import { LayoutMap2D } from "../LayoutMap2D";
import { LayoutEditorPanel } from "./LayoutEditorPanel";

interface LayoutsTabProps {
  token: string;
  projectId: string;
  currentUserRole: ProjectRole;
  unitSystem: UnitSystem;
  defaultMode: AllocationMode;
  defaultPolicy: SharedAreaPolicy;
  parcels: Parcel[];
  owners?: Owner[];
  layouts: LayoutSummary[];
  onRefresh: () => Promise<void>;
}

const EMPTY_OWNERS: Owner[] = [];

function resolveOwnerTargetSqm(owner: Owner): number | null {
  let explicit = owner.preferred_plot_area_sqm;
  for (const pref of owner.current_preferences ?? []) {
    if (
      pref.preference_type === "target_area_sqm" &&
      typeof pref.value_json.area_sqm === "number"
    ) {
      explicit = pref.value_json.area_sqm;
    }
  }
  return explicit !== null && Number.isFinite(explicit) && explicit > 0 ? explicit : null;
}

const LAYOUT_STATUS_BADGES: Record<LayoutStatus, { label: string; cls: string }> = {
  valid: { label: "Valid", cls: "border-emerald-200 bg-emerald-50 text-emerald-800" },
  review_required: {
    label: "Review required",
    cls: "border-amber-200 bg-amber-50 text-amber-800",
  },
  invalid: { label: "Invalid", cls: "border-rose-200 bg-rose-50 text-rose-800" },
  locked: { label: "Locked", cls: "border-indigo-200 bg-indigo-50 text-indigo-800" },
};

export function LayoutsTab({
  token,
  projectId,
  currentUserRole,
  unitSystem,
  defaultMode,
  defaultPolicy,
  parcels,
  owners = EMPTY_OWNERS,
  layouts,
  onRefresh,
}: LayoutsTabProps) {
  const { t } = useI18n();
  const canGenerate = isTechnicalEditorRole(currentUserRole);

  const usableParcels = parcels.filter((p) => p.active_version >= 1);
  const [selectedParcelId, setSelectedParcelId] = useState(usableParcels[0]?.id ?? "");
  const [mode, setMode] = useState<AllocationMode>(defaultMode);
  const [policy, setPolicy] = useState<SharedAreaPolicy>(defaultPolicy);
  const [roadAreaSqm, setRoadAreaSqm] = useState("600");
  const [seed, setSeed] = useState("42");
  const [numAlternatives, setNumAlternatives] = useState("3");

  const [generating, setGenerating] = useState(false);
  const [validating, setValidating] = useState(false);
  const [targetDrafts, setTargetDrafts] = useState<Record<string, string>>({});
  const [savingTargets, setSavingTargets] = useState(false);
  const [targetNotice, setTargetNotice] = useState<string | null>(null);
  const [matchingReport, setMatchingReport] = useState<PreferenceMatchingReport | null>(null);
  const [matchingLoading, setMatchingLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [infeasibility, setInfeasibility] = useState<Record<string, unknown> | null>(null);

  const [selectedLayoutId, setSelectedLayoutId] = useState<string | null>(
    layouts[0]?.id ?? null,
  );
  const [detail, setDetail] = useState<LayoutDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [highlightedOwnerId, setHighlightedOwnerId] = useState<string | null>(null);
  const [editMode, setEditMode] = useState(false);
  const [draftPlots, setDraftPlots] = useState<PlotGeometryInput[]>([]);
  const [selectedPlotIndex, setSelectedPlotIndex] = useState<number | null>(0);
  const [selectedVertexIndex, setSelectedVertexIndex] = useState<number | null>(null);
  const [snapGridM, setSnapGridM] = useState(0.5);

  useEffect(() => {
    if (!selectedParcelId && usableParcels.length > 0) {
      setSelectedParcelId(usableParcels[0].id);
    }
  }, [usableParcels, selectedParcelId]);

  useEffect(() => {
    if (!selectedLayoutId && layouts.length > 0) {
      setSelectedLayoutId(layouts[0].id);
    }
  }, [layouts, selectedLayoutId]);

  const loadLayout = useCallback(async () => {
    if (!selectedLayoutId) {
      setDetail(null);
      setDraftPlots([]);
      setEditMode(false);
      return;
    }
    setLoadingDetail(true);
    try {
      const data = await getLayoutDetail(token, selectedLayoutId);
      setDetail(data);
      setDraftPlots(toDraftPlots(data));
      setEditMode(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load layout details.");
    } finally {
      setLoadingDetail(false);
    }
  }, [token, selectedLayoutId]);

  useEffect(() => {
    void loadLayout();
  }, [loadLayout]);

  const activeOwners = owners.filter((o) => o.status === "active");

  useEffect(() => {
    setTargetDrafts(() => {
      const next: Record<string, string> = {};
      for (const owner of activeOwners) {
        const resolved = resolveOwnerTargetSqm(owner);
        next[owner.id] = resolved !== null ? String(resolved) : "";
      }
      return next;
    });
    // Only re-initialize drafts when owner array/targets change
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [owners]);

  const selectedParcel = usableParcels.find((p) => p.id === selectedParcelId) ?? usableParcels[0];
  const parsedRoadPreview = roadAreaSqm.trim() === "" ? 0 : Number(roadAreaSqm);
  const allocatableEstimateSqm = selectedParcel
    ? Math.max(
        0,
        selectedParcel.area_sqm - (Number.isFinite(parsedRoadPreview) ? parsedRoadPreview : 0),
      )
    : null;

  const targetSummaryRows = activeOwners.map((owner) => {
    const saved = resolveOwnerTargetSqm(owner);
    const rawDraft = (targetDrafts[owner.id] ?? "").trim();
    const draftNum = rawDraft ? Number(rawDraft) : null;
    const effective =
      draftNum !== null && Number.isFinite(draftNum) && draftNum > 0 ? draftNum : null;
    return {
      owner,
      saved,
      rawDraft,
      effective,
      dirty:
        (saved === null && effective !== null) ||
        (saved !== null && effective !== null && Math.abs(saved - effective) > 0.01),
    };
  });
  const missingTargetOwners = targetSummaryRows.filter((r) => r.effective === null);
  const targetRequestedSum = targetSummaryRows.reduce((acc, r) => acc + (r.effective ?? 0), 0);

  async function persistChangedOwnerTargets(): Promise<boolean> {
    const invalidRow = targetSummaryRows.find(
      (r) => r.rawDraft.length > 0 && r.effective === null,
    );
    if (invalidRow) {
      setError(`Target area for ${invalidRow.owner.display_name} must be greater than zero (m²).`);
      return false;
    }
    const dirtyRows = targetSummaryRows.filter((r) => r.dirty && r.effective !== null);
    if (dirtyRows.length === 0) return true;
    setSavingTargets(true);
    try {
      for (const row of dirtyRows) {
        await updateOwner(token, row.owner.id, {
          preferred_plot_area_sqm: row.effective,
        });
      }
      await onRefresh();
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save owner target areas.");
      return false;
    } finally {
      setSavingTargets(false);
    }
  }

  async function handleSaveTargetsOnly() {
    setError(null);
    setTargetNotice(null);
    const ok = await persistChangedOwnerTargets();
    if (ok) {
      setTargetNotice("Owner target areas saved.");
    }
  }

  async function handleGenerate(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setTargetNotice(null);
    setInfeasibility(null);

    const parsedRoad = roadAreaSqm.trim() === "" ? undefined : Number(roadAreaSqm);
    if (parsedRoad !== undefined && (!Number.isFinite(parsedRoad) || parsedRoad < 0)) {
      setError("Shared road area must be 0 or greater.");
      return;
    }

    if (policy === "preserve_owner_targets" && activeOwners.length > 0) {
      if (missingTargetOwners.length > 0) {
        const missingList = missingTargetOwners.map((r) => r.owner.display_name).join(", ");
        setError(
          `Preserve owner targets policy requires a target area (m²) for every owner (missing: ${missingList}). Enter their target areas below or switch policy to 'Deduct shared area first'.`,
        );
        return;
      }
      const savedOk = await persistChangedOwnerTargets();
      if (!savedOk) return;
    }

    setGenerating(true);
    try {
      const created = await generateLayouts(token, projectId, {
        parcel_id: selectedParcelId || undefined,
        mode,
        shared_area_policy: policy,
        shared_road_area_sqm: parsedRoad,
        seed: Number(seed) || 42,
        num_alternatives: Number(numAlternatives) || 3,
      });
      await onRefresh();
      if (created.length > 0) {
        setSelectedLayoutId(created[0].id);
        setDetail(created[0]);
        setDraftPlots(toDraftPlots(created[0]));
        setEditMode(false);
      }
    } catch (err) {
      if (err instanceof ApiError && err.details) {
        setInfeasibility(err.details);
      }
      setError(err instanceof Error ? err.message : "Could not generate candidate layouts.");
    } finally {
      setGenerating(false);
    }
  }

  async function handleRevalidate() {
    if (!detail) return;
    setValidating(true);
    setError(null);
    try {
      await validateLayout(token, detail.id);
      await loadLayout();
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Validation failed.");
    } finally {
      setValidating(false);
    }
  }

  async function handleRunPreferenceMatching(useAi = false) {
    setMatchingLoading(true);
    setError(null);
    try {
      const report = await getPreferenceMatching(token, projectId, {
        layoutId: selectedLayoutId || undefined,
        useAi,
      });
      setMatchingReport(report);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not run preference matching.");
    } finally {
      setMatchingLoading(false);
    }
  }

  return (
    <div className="space-y-5">
      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-900"
        >
          <p className="font-medium">{error}</p>
          {infeasibility && Array.isArray(infeasibility.suggestions) && (
            <ul className="mt-2 list-disc space-y-0.5 pl-5 text-xs text-rose-800">
              {(infeasibility.suggestions as string[]).map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {canGenerate && (
        <form
          onSubmit={(e) => void handleGenerate(e)}
          className="rounded-xl border border-slate-200 bg-slate-50 p-4"
        >
          <h3 className="text-sm font-semibold text-slate-900">
            {t("layouts.generateTitle")}
          </h3>
          <p className="mt-0.5 text-xs text-slate-600">{t("layouts.generateDesc")}</p>

          {usableParcels.length === 0 ? (
            <p className="mt-3 text-xs text-amber-800">{t("layouts.needParcelMsg")}</p>
          ) : (
            <div className="mt-3 grid gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="gen-parcel" className="block text-xs font-medium text-slate-700">
                  {t("layouts.targetParcel")}
                </label>
                <select
                  id="gen-parcel"
                  value={selectedParcelId}
                  onChange={(e) => setSelectedParcelId(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  {usableParcels.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({formatAreaFromSqm(p.area_sqm, unitSystem)})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="gen-mode" className="block text-xs font-medium text-slate-700">
                  {t("layouts.allocMode")}
                </label>
                <select
                  id="gen-mode"
                  value={mode}
                  onChange={(e) => setMode(e.target.value as AllocationMode)}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  {Object.entries(ALLOCATION_MODE_LABELS).map(([val]) => (
                    <option key={val} value={val}>
                      {getAllocationModeLabel(val as AllocationMode, t)}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="gen-policy" className="block text-xs font-medium text-slate-700">
                  {t("layouts.sharedPolicy")}
                </label>
                <select
                  id="gen-policy"
                  value={policy}
                  onChange={(e) => setPolicy(e.target.value as SharedAreaPolicy)}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  {Object.entries(SHARED_POLICY_LABELS).map(([val]) => (
                    <option key={val} value={val}>
                      {getSharedPolicyLabel(val as SharedAreaPolicy, t)}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="gen-road" className="block text-xs font-medium text-slate-700">
                  {t("layouts.roadReserve")}
                </label>
                <input
                  id="gen-road"
                  type="number"
                  step="any"
                  min={0}
                  value={roadAreaSqm}
                  onChange={(e) => setRoadAreaSqm(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                />
              </div>

              <div>
                <label htmlFor="gen-alts" className="block text-xs font-medium text-slate-700">
                  {t("layouts.altsSeed")}
                </label>
                <div className="mt-1 flex gap-2">
                  <input
                    id="gen-alts"
                    type="number"
                    min={2}
                    max={4}
                    aria-label="Number of alternatives"
                    value={numAlternatives}
                    onChange={(e) => setNumAlternatives(e.target.value)}
                    className="w-16 rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                  />
                  <input
                    type="number"
                    min={0}
                    aria-label="Deterministic random seed"
                    value={seed}
                    onChange={(e) => setSeed(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                  />
                </div>
              </div>

              <div className="flex items-end">
                <button
                  type="submit"
                  disabled={generating || savingTargets}
                  className="w-full rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                >
                  {generating ? t("layouts.generatingBtn") : t("layouts.generateBtn")}
                </button>
              </div>
            </div>
          )}

          {policy === "preserve_owner_targets" && activeOwners.length > 0 && (
            <div className="mt-4 rounded-lg border border-sky-200 bg-white p-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h4 className="font-semibold text-slate-900">
                    {t("layouts.targetsChecklistTitle")}
                  </h4>
                  <p className="text-[11px] text-slate-600">
                    Sum of targets:{" "}
                    <strong>
                      {targetRequestedSum.toLocaleString("en-IN", { maximumFractionDigits: 1 })} m²
                    </strong>
                    {allocatableEstimateSqm !== null && (
                      <>
                        {" "}
                        vs allocatable land ~
                        <strong>
                          {allocatableEstimateSqm.toLocaleString("en-IN", {
                            maximumFractionDigits: 1,
                          })}{" "}
                          m²
                        </strong>
                      </>
                    )}
                  </p>
                </div>
                <button
                  type="button"
                  disabled={savingTargets}
                  onClick={() => void handleSaveTargetsOnly()}
                  className="rounded border border-slate-300 bg-slate-50 px-2.5 py-1 font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50"
                >
                  {savingTargets ? "Saving Targets..." : "Save Owner Targets"}
                </button>
              </div>

              {targetNotice && (
                <p className="mt-2 rounded bg-emerald-50 px-2.5 py-1 text-emerald-800">
                  {targetNotice}
                </p>
              )}

              {missingTargetOwners.length > 0 && (
                <p className="mt-2 rounded bg-amber-50 px-2.5 py-1 text-amber-900">
                  Missing target area for:{" "}
                  {missingTargetOwners.map((r) => r.owner.display_name).join(", ")}.
                </p>
              )}

              {allocatableEstimateSqm !== null &&
                targetRequestedSum > allocatableEstimateSqm + 0.5 && (
                  <p className="mt-2 rounded bg-rose-50 px-2.5 py-1 text-rose-800">
                    Requested target sum ({targetRequestedSum.toFixed(1)} m²) exceeds allocatable
                    parcel area ({allocatableEstimateSqm.toFixed(1)} m²). Reduce targets or road
                    reserve.
                  </p>
                )}

              <div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {targetSummaryRows.map(({ owner, effective }) => (
                  <label
                    key={owner.id}
                    className={`flex items-center justify-between gap-2 rounded border px-2.5 py-1.5 ${
                      effective === null
                        ? "border-amber-300 bg-amber-50/40"
                        : "border-slate-200 bg-slate-50"
                    }`}
                  >
                    <span className="truncate font-medium text-slate-800">
                      {owner.display_name}
                    </span>
                    <input
                      type="number"
                      step="any"
                      min={1}
                      aria-label={`Target area (m²) for ${owner.display_name}`}
                      value={targetDrafts[owner.id] ?? ""}
                      onChange={(e) =>
                        setTargetDrafts((prev) => ({
                          ...prev,
                          [owner.id]: e.target.value,
                        }))
                      }
                      placeholder="m² required"
                      className="w-24 rounded border border-slate-300 bg-white px-2 py-1 text-right text-xs"
                    />
                  </label>
                ))}
              </div>
            </div>
          )}
        </form>
      )}

      {layouts.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 p-8 text-center text-sm text-slate-600">
          {t("layouts.noLayoutsYet")}
        </div>
      ) : (
        <div className="space-y-4">
          {/* Candidate Alternative Switcher */}
          <div className="grid gap-2 sm:grid-cols-3">
            {layouts.map((lay) => {
              const badge = LAYOUT_STATUS_BADGES[lay.status];
              const isActive = lay.id === selectedLayoutId;
              return (
                <button
                  key={lay.id}
                  type="button"
                  onClick={() => setSelectedLayoutId(lay.id)}
                  className={`rounded-xl border p-3 text-left transition ${
                    isActive
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-200 bg-white text-slate-900 hover:bg-slate-50"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-semibold">{lay.name}</span>
                    <span
                      className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-medium ${badge.cls}`}
                    >
                      {badge.label}
                    </span>
                  </div>
                  <p
                    className={`mt-1 text-[11px] ${
                      isActive ? "text-slate-300" : "text-slate-500"
                    }`}
                  >
                    {lay.plot_count} plots ({formatAreaFromSqm(lay.total_plots_area_sqm, unitSystem)}) •
                    Roads {formatAreaFromSqm(lay.total_roads_area_sqm, unitSystem)}
                  </p>
                </button>
              );
            })}
          </div>

          {loadingDetail ? (
            <div className="rounded-xl border border-slate-200 bg-white p-6 text-center text-xs text-slate-500">
              Loading layout geometry and validation report...
            </div>
          ) : (
            detail && (
              <div className="space-y-4">
                {(detail.status === "review_required" ||
                  detail.validations.some((v) => v.status === "review_required")) && (
                  <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
                    <p className="font-semibold">{t("layouts.surveyorReviewBanner")}</p>
                    <ul className="mt-1 list-disc space-y-0.5 pl-4 text-amber-900">
                      {detail.validations
                        .filter((v) => v.status === "review_required")
                        .map((v) => (
                          <li key={v.id}>{String(v.details_json.message ?? v.check_type)}</li>
                        ))}
                    </ul>
                  </div>
                )}

                <LayoutMap2D
                  layout={detail}
                  unitSystem={unitSystem}
                  highlightedOwnerId={highlightedOwnerId}
                  onHighlightOwner={setHighlightedOwnerId}
                  editMode={editMode}
                  draftPlots={draftPlots}
                  selectedPlotIndex={selectedPlotIndex}
                  selectedVertexIndex={selectedVertexIndex}
                  snapGridM={snapGridM}
                  onSelectPlot={(idx) => {
                    setSelectedPlotIndex(idx);
                    setSelectedVertexIndex(0);
                  }}
                  onSelectVertex={(pIdx, vIdx) => {
                    setSelectedPlotIndex(pIdx);
                    setSelectedVertexIndex(vIdx);
                  }}
                  onMoveVertex={(pIdx, vIdx, x, y) => {
                    setDraftPlots((prev) => moveVertexInDraft(prev, pIdx, vIdx, x, y));
                  }}
                  onInsertVertex={(pIdx, afterIdx) => {
                    setDraftPlots((prev) => insertVertexInDraft(prev, pIdx, afterIdx));
                  }}
                />

                <LayoutEditorPanel
                  token={token}
                  projectId={projectId}
                  layout={detail}
                  unitSystem={unitSystem}
                  canEdit={canGenerate}
                  editMode={editMode}
                  draftPlots={draftPlots}
                  selectedPlotIndex={selectedPlotIndex}
                  selectedVertexIndex={selectedVertexIndex}
                  snapGridM={snapGridM}
                  onToggleEditMode={(active) => {
                    setEditMode(active);
                    if (active) {
                      setDraftPlots(toDraftPlots(detail));
                      setSelectedPlotIndex(0);
                      setSelectedVertexIndex(0);
                    }
                  }}
                  onDraftChange={setDraftPlots}
                  onSelectPlot={setSelectedPlotIndex}
                  onSelectVertex={(pIdx, vIdx) => {
                    setSelectedPlotIndex(pIdx);
                    setSelectedVertexIndex(vIdx);
                  }}
                  onChangeSnapGrid={setSnapGridM}
                  onCommittedOrRestored={async (updated) => {
                    setDetail(updated);
                    setDraftPlots(toDraftPlots(updated));
                    setEditMode(false);
                    await onRefresh();
                  }}
                />

                {/* Plot allocation table */}
                <div dir="ltr" className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                      <tr>
                        <th className="px-3 py-2 font-medium">{t("layouts.colPlot")}</th>
                        <th className="px-3 py-2 font-medium">{t("layouts.colOwner")}</th>
                        <th className="px-3 py-2 font-medium">{t("layouts.colTargetArea")}</th>
                        <th className="px-3 py-2 font-medium">{t("layouts.colActualArea")}</th>
                        <th className="px-3 py-2 font-medium">{t("layouts.colDiff")}</th>
                        <th className="px-3 py-2 font-medium">{t("layouts.colFrontage")}</th>
                        <th className="px-3 py-2 font-medium">{t("layouts.colAccess")}</th>
                        <th className="px-3 py-2 font-medium">{t("layouts.colCompactness")}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {detail.plots.map((p) => (
                        <tr
                          key={p.id}
                          className={
                            highlightedOwnerId === p.owner_id ? "bg-sky-50/70" : undefined
                          }
                        >
                          <td className="px-3 py-2 font-semibold text-slate-900">
                            {p.plot_label}
                          </td>
                          <td className="px-3 py-2 text-slate-700">
                            {p.owner_name ?? "Unassigned"}
                          </td>
                          <td className="px-3 py-2 text-slate-600">
                            {formatAreaFromSqm(p.target_area, unitSystem)}
                          </td>
                          <td className="px-3 py-2 font-medium text-slate-900">
                            {formatAreaFromSqm(p.actual_area, unitSystem)}
                          </td>
                          <td
                            className={`px-3 py-2 font-medium ${
                              Math.abs(p.actual_area - p.target_area) > Math.max(1, p.target_area * 0.01)
                                ? "text-amber-700"
                                : "text-emerald-700"
                            }`}
                          >
                            {(() => {
                              const diffSqm = p.actual_area - p.target_area;
                              const sign = diffSqm > 0.05 ? "+" : "";
                              const diffPct =
                                p.target_area > 0 ? (diffSqm / p.target_area) * 100 : 0;
                              return `${sign}${diffSqm.toFixed(1)} m² (${sign}${diffPct.toFixed(1)}%)`;
                            })()}
                          </td>
                          <td className="px-3 py-2 text-slate-700">
                            {formatLengthFromMeters(p.frontage_m, unitSystem)}
                          </td>
                          <td className="px-3 py-2">
                            <span
                              className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${
                                p.has_road_access
                                  ? "bg-emerald-50 text-emerald-800"
                                  : "bg-rose-50 text-rose-800"
                              }`}
                            >
                              {p.has_road_access ? t("layouts.accessible") : t("layouts.landlocked")}
                            </span>
                          </td>
                          <td className="px-3 py-2 text-slate-600">
                            {p.compactness.toFixed(2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Mandatory Validation Report */}
                <div className="rounded-xl border border-slate-200 bg-white p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h4 className="text-sm font-semibold text-slate-900">
                        Mandatory Geometry & Rule Validation
                      </h4>
                      <p className="text-[11px] text-slate-500">
                        Algorithm: {detail.algorithm_version} • Seed: {detail.seed} • Version: v
                        {detail.version}
                      </p>
                    </div>
                    {canGenerate && (
                      <button
                        type="button"
                        disabled={validating}
                        onClick={() => void handleRevalidate()}
                        className="rounded-lg border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                      >
                        {validating ? "..." : t("layouts.revalidateBtn")}
                      </button>
                    )}
                  </div>

                  <ul className="mt-3 space-y-1.5 text-xs">
                    {detail.validations.map((chk) => {
                      const issues = Array.isArray(chk.details_json.plot_issues)
                        ? (chk.details_json.plot_issues as Array<{
                            plot_label?: string;
                            reason?: string;
                          }>)
                        : [];
                      return (
                        <li
                          key={chk.id}
                          className={`rounded px-2.5 py-1.5 ${
                            chk.status === "pass"
                              ? "bg-emerald-50 text-emerald-900"
                              : chk.status === "review_required"
                                ? "bg-amber-50 text-amber-900"
                                : "bg-rose-50 text-rose-900"
                          }`}
                        >
                          <div>
                            <strong>{chk.check_type}</strong> ({chk.status} / {chk.severity}):{" "}
                            {String(chk.details_json.message ?? "")}
                          </div>
                          {issues.length > 0 && (
                            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px]">
                              {issues.map((issue, idx) => (
                                <li key={`${chk.id}-issue-${idx}`}>
                                  {issue.reason ?? issue.plot_label}
                                </li>
                              ))}
                            </ul>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              </div>
            )
          )}
        </div>
      )}

      {/* Step 8: AI & Constraint-Optimization Owner Preference Matching Engine */}
      <section className="rounded-xl border border-indigo-200 bg-white p-4 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              {t("layouts.matchingTitle")}
            </h3>
            <p className="mt-0.5 text-xs text-slate-600">
              Matches owner priorities against plot &amp; land characteristics using optimal solver
              assignment, flags conflict trade-offs, and highlights uncertainty.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={matchingLoading}
              onClick={() => void handleRunPreferenceMatching(false)}
              className="rounded-lg bg-indigo-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-800 disabled:opacity-60"
            >
              {matchingLoading ? "..." : t("layouts.matchBtn")}
            </button>
            <button
              type="button"
              disabled={matchingLoading}
              onClick={() => void handleRunPreferenceMatching(true)}
              className="rounded-lg border border-indigo-300 bg-indigo-50 px-3 py-1.5 text-xs font-medium text-indigo-900 hover:bg-indigo-100 disabled:opacity-60"
            >
              {t("layouts.matchAiBtn")}
            </button>
          </div>
        </div>

        {matchingReport && (
          <div className="mt-4 space-y-4">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="rounded-full bg-indigo-100 px-2.5 py-0.5 font-medium text-indigo-900">
                Solver: {matchingReport.solver_name}
              </span>
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-slate-700">
                Mode: {matchingReport.mode}
              </span>
              <span
                className={`rounded-full px-2.5 py-0.5 font-medium ${
                  matchingReport.parcel_is_verified_geometry
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-amber-100 text-amber-800"
                }`}
              >
                {matchingReport.parcel_is_verified_geometry
                  ? "Verified Parcel Geometry"
                  : "Provisional Unverified Geometry"}
              </span>
            </div>

            {matchingReport.layout_rankings.length > 0 && (
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                <h4 className="font-semibold text-slate-900">
                  Candidate Layout Preference Match Rankings
                </h4>
                <div className="mt-2 grid gap-2 sm:grid-cols-3">
                  {matchingReport.layout_rankings.map((rank, idx) => (
                    <div
                      key={rank.layout_id}
                      className="rounded border border-slate-200 bg-white p-2.5"
                    >
                      <p className="font-semibold text-slate-900">
                        #{idx + 1} {rank.layout_name}
                      </p>
                      <p className="mt-0.5 text-slate-600">
                        Current: <strong>{rank.current_mean_fit_score.toFixed(1)}%</strong> •
                        Solver Optimal:{" "}
                        <strong className="text-indigo-700">
                          {rank.optimized_mean_fit_score.toFixed(1)}%
                        </strong>
                      </p>
                      <p className="text-[11px] text-slate-500">
                        Essential misses: {rank.total_hard_violations}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="grid gap-3 md:grid-cols-2">
              {matchingReport.owner_matches.map((om) => (
                <div
                  key={om.owner_id}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">{om.owner_name}</span>
                    <span className="rounded bg-indigo-100 px-2 py-0.5 font-semibold text-indigo-900">
                      Best Match: {om.recommended_plot_label} ({om.recommended_fit_score.toFixed(1)}%)
                    </span>
                  </div>
                  {om.current_assigned_plot_label && om.current_fit_score !== null && (
                    <p className="mt-1 text-[11px] text-slate-600">
                      Current plot: {om.current_assigned_plot_label} ({om.current_fit_score.toFixed(1)}%)
                    </p>
                  )}
                  {om.primary_reasons.length > 0 && (
                    <ul className="mt-2 list-disc space-y-0.5 pl-4 text-slate-700">
                      {om.primary_reasons.map((r, rIdx) => (
                        <li key={rIdx}>{r}</li>
                      ))}
                    </ul>
                  )}
                  {om.uncertainty_notes.length > 0 && (
                    <p className="mt-2 rounded bg-amber-50 px-2 py-1 text-[11px] text-amber-900">
                      Uncertainty: {om.uncertainty_notes.join(" ")}
                    </p>
                  )}
                </div>
              ))}
            </div>

            {matchingReport.trade_offs.length > 0 && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs">
                <h4 className="font-semibold text-amber-950">Conflict Trade-Offs</h4>
                <ul className="mt-1.5 space-y-1 text-amber-900">
                  {matchingReport.trade_offs.map((t, idx) => (
                    <li key={idx}>
                      <strong>{t.title}:</strong> {t.trade_off_summary}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {matchingReport.ai_narrative && (
              <div className="rounded-lg border border-sky-200 bg-sky-50 p-3 text-xs text-slate-800">
                <h4 className="font-semibold text-sky-950">
                  AI Trade-Off Summary ({matchingReport.ai_provider})
                </h4>
                <p className="mt-1 whitespace-pre-line">{matchingReport.ai_narrative}</p>
              </div>
            )}

            {matchingReport.uncertainty_flags.length > 0 && (
              <div className="rounded-lg border border-slate-200 bg-slate-100 p-3 text-[11px] text-slate-700">
                <strong>Provisional Uncertainty Flags:</strong>{" "}
                {matchingReport.uncertainty_flags.join(" • ")}
              </div>
            )}
            <p className="text-[11px] text-slate-500">{matchingReport.disclaimer}</p>
          </div>
        )}
      </section>
    </div>
  );
}
