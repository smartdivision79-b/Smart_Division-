import { useState, type FormEvent } from "react";
import {
  addOwner,
  addOwners,
  getOwnerPreferences,
  getRequirementAnalysis,
  putOwnerPreferences,
  updateOwner,
} from "../../api/client";
import { useI18n } from "../../i18n/I18nContext";
import type {
  Owner,
  OwnerPreferenceHistory,
  OwnerPreferenceInput,
  PreferencePriority,
  PreferenceType,
  ProjectMember,
  ProjectRole,
  RequirementAnalysis,
  UnitSystem,
} from "../../types/api";
import { formatAreaFromSqm, isTechnicalEditorRole, PREFERENCE_TYPE_LABELS } from "../../utils/units";

interface OwnersTabProps {
  token: string;
  projectId: string;
  currentUserId: string;
  currentUserRole: ProjectRole;
  unitSystem: UnitSystem;
  owners: Owner[];
  members: ProjectMember[];
  requirementAnalysis?: RequirementAnalysis | null;
  onRefresh: () => Promise<void>;
}

interface OwnerDraft {
  displayName: string;
  linkedUserId: string;
  contactReference: string;
  ownershipShare: string;
  preferredArea: string;
}

function createOwnerDraft(): OwnerDraft {
  return {
    displayName: "",
    linkedUserId: "",
    contactReference: "",
    ownershipShare: "",
    preferredArea: "",
  };
}

const PREFERENCE_FIELD_GUIDANCE: Record<
  PreferenceType,
  { defaultValue: string; placeholder: string }
> = {
  target_area_sqm: { defaultValue: "1350", placeholder: "Area in m² (e.g. 1350)" },
  preferred_location: { defaultValue: "north", placeholder: "north, south, east, west, central" },
  road_access: { defaultValue: "direct_road", placeholder: "direct_road or shared_lane" },
  frontage_min_m: { defaultValue: "12", placeholder: "Min frontage metres (e.g. 12)" },
  corner_plot: { defaultValue: "true", placeholder: "true or false" },
  preferred_shape: { defaultValue: "rectangular", placeholder: "rectangular, square, compact" },
  water_access: { defaultValue: "canal", placeholder: "canal, borewell, stream, or false" },
  agricultural_use: { defaultValue: "paddy", placeholder: "paddy, orchard, vegetables, grazing" },
  distance_from_road_m: { defaultValue: "15", placeholder: "Max metres e.g. 15 or range 10-40" },
  privacy: { defaultValue: "preferred", placeholder: "e.g. away_from_main_road" },
  sunlight_orientation: { defaultValue: "east", placeholder: "e.g. east_facing, morning_sun" },
  amenity_proximity: { defaultValue: "preferred", placeholder: "e.g. near_gate, near_well" },
  adjacency: { defaultValue: "preferred", placeholder: "e.g. adjacent_to_sibling" },
  garden_open_space: { defaultValue: "true", placeholder: "true or false" },
  special_notes: { defaultValue: "", placeholder: "Special requirement note (soft only)" },
};

function formatPreferenceSummary(type: PreferenceType, valueJson: Record<string, unknown>): string {
  if (type === "target_area_sqm" && valueJson.area_sqm !== undefined) {
    return `${String(valueJson.area_sqm)} m²`;
  }
  if (type === "preferred_location" && valueJson.zone) {
    return `${String(valueJson.zone)} zone`;
  }
  if (type === "frontage_min_m" && valueJson.min_m !== undefined) {
    return `>= ${String(valueJson.min_m)} m`;
  }
  if (type === "preferred_shape" && valueJson.shape) {
    return String(valueJson.shape);
  }
  if (type === "water_access") {
    return valueJson.preferred === false
      ? "Not required"
      : `Preferred (${String(valueJson.source ?? "any")})`;
  }
  if (type === "agricultural_use" && valueJson.intended_use) {
    return String(valueJson.intended_use);
  }
  if (type === "distance_from_road_m") {
    if (valueJson.min_m !== undefined && valueJson.max_m !== undefined) {
      return `${String(valueJson.min_m)}–${String(valueJson.max_m)} m from road`;
    }
    if (valueJson.max_m !== undefined) {
      return `<= ${String(valueJson.max_m)} m from road`;
    }
    if (valueJson.min_m !== undefined) {
      return `>= ${String(valueJson.min_m)} m setback`;
    }
    if (valueJson.target_m !== undefined) {
      return `~${String(valueJson.target_m)} m from road`;
    }
  }
  return JSON.stringify(valueJson);
}

export function OwnersTab({
  token,
  projectId,
  currentUserId,
  currentUserRole,
  unitSystem,
  owners,
  members,
  requirementAnalysis = null,
  onRefresh,
}: OwnersTabProps) {
  const { t } = useI18n();
  const canAddOwners = isTechnicalEditorRole(currentUserRole);
  const isAdmin = currentUserRole === "project_owner";

  const [displayName, setDisplayName] = useState("");
  const [linkedUserId, setLinkedUserId] = useState("");
  const [contactRef, setContactRef] = useState("");
  const [ownershipShare, setOwnershipShare] = useState("");
  const [preferredArea, setPreferredArea] = useState("");
  const [adding, setAdding] = useState(false);
  const [bulkFormOpen, setBulkFormOpen] = useState(false);
  const [bulkOwners, setBulkOwners] = useState<OwnerDraft[]>([
    createOwnerDraft(),
    createOwnerDraft(),
  ]);
  const [addingBulk, setAddingBulk] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Preference editing state per selected owner
  const [editingOwnerId, setEditingOwnerId] = useState<string | null>(null);
  const [draftPrefs, setDraftPrefs] = useState<OwnerPreferenceInput[]>([]);
  const [savingPrefs, setSavingPrefs] = useState(false);

  // New preference item builder
  const [newPrefType, setNewPrefType] = useState<PreferenceType>("road_access");
  const [newPrefValue, setNewPrefValue] = useState("direct_road");
  const [newPrefPriority, setNewPrefPriority] = useState<PreferencePriority>("must_have");
  const [newPrefWeight, setNewPrefWeight] = useState("3");
  const [newPrefHard, setNewPrefHard] = useState(false);
  const [newPrefRationale, setNewPrefRationale] = useState("");

  // History viewer & Step 5 requirement analysis state
  const [historyData, setHistoryData] = useState<OwnerPreferenceHistory | null>(null);
  const [localAnalysis, setLocalAnalysis] = useState<RequirementAnalysis | null>(null);
  const [analyzingReqs, setAnalyzingReqs] = useState(false);

  // Inline preferred target area editor state per owner card
  const [editingTargetOwnerId, setEditingTargetOwnerId] = useState<string | null>(null);
  const [targetAreaDraft, setTargetAreaDraft] = useState("");
  const [savingTargetArea, setSavingTargetArea] = useState(false);

  const activeAnalysis = localAnalysis ?? requirementAnalysis;

  async function handleAnalyzeRequirements() {
    setError(null);
    setAnalyzingReqs(true);
    try {
      const data = await getRequirementAnalysis(token, projectId);
      setLocalAnalysis(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not run requirement analysis.");
    } finally {
      setAnalyzingReqs(false);
    }
  }

  async function handleAddOwner(event: FormEvent) {
    event.preventDefault();
    setError(null);

    const shareVal = ownershipShare.trim() ? Number(ownershipShare) : null;
    const areaVal = preferredArea.trim() ? Number(preferredArea) : null;
    if (shareVal !== null && (!Number.isFinite(shareVal) || shareVal <= 0 || shareVal > 100)) {
      setError("Ownership share must be greater than 0% and at most 100%.");
      return;
    }
    const currentShareSum = owners
      .filter((o) => o.status === "active" && o.ownership_share !== null)
      .reduce((acc, o) => acc + (o.ownership_share ?? 0), 0);
    if (shareVal !== null && currentShareSum + shareVal > 100.01) {
      setError(
        `Combined ownership shares would total ${(currentShareSum + shareVal).toFixed(2)}%, exceeding 100%.`,
      );
      return;
    }
    if (areaVal !== null && (!Number.isFinite(areaVal) || areaVal <= 0)) {
      setError("Preferred plot area must be a positive number.");
      return;
    }

    setAdding(true);
    try {
      await addOwner(token, projectId, {
        display_name: displayName,
        user_id: linkedUserId || null,
        contact_reference: contactRef.trim() || null,
        ownership_share: shareVal,
        preferred_plot_area_sqm: areaVal,
      });
      setDisplayName("");
      setLinkedUserId("");
      setContactRef("");
      setOwnershipShare("");
      setPreferredArea("");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add owner.");
    } finally {
      setAdding(false);
    }
  }

  function updateBulkOwner(index: number, field: keyof OwnerDraft, value: string) {
    setBulkOwners((current) =>
      current.map((owner, ownerIndex) =>
        ownerIndex === index ? { ...owner, [field]: value } : owner,
      ),
    );
  }

  async function handleAddOwnersBulk(event: FormEvent) {
    event.preventDefault();
    setError(null);

    const parsedOwners: Array<{
      display_name: string;
      user_id: string | null;
      contact_reference: string | null;
      ownership_share: number | null;
      preferred_plot_area_sqm: number | null;
    }> = [];

    for (const [index, owner] of bulkOwners.entries()) {
      const ownerNumber = index + 1;
      if (!owner.displayName.trim()) {
        setError(`Enter a name for Owner ${ownerNumber}.`);
        return;
      }

      const share = owner.ownershipShare.trim() ? Number(owner.ownershipShare) : null;
      const area = owner.preferredArea.trim() ? Number(owner.preferredArea) : null;
      if (share !== null && (!Number.isFinite(share) || share <= 0 || share > 100)) {
        setError(`Ownership share for Owner ${ownerNumber} must be > 0% and <= 100%.`);
        return;
      }
      if (area !== null && (!Number.isFinite(area) || area <= 0)) {
        setError(`Preferred plot area for Owner ${ownerNumber} must be positive.`);
        return;
      }

      parsedOwners.push({
        display_name: owner.displayName.trim(),
        user_id: owner.linkedUserId || null,
        contact_reference: owner.contactReference.trim() || null,
        ownership_share: share,
        preferred_plot_area_sqm: area,
      });
    }

    const existingActiveTotal = owners
      .filter((o) => o.status === "active" && o.ownership_share !== null)
      .reduce((acc, o) => acc + (o.ownership_share ?? 0), 0);
    const batchTotal = parsedOwners.reduce((acc, o) => acc + (o.ownership_share ?? 0), 0);
    if (existingActiveTotal + batchTotal > 100.01) {
      setError(
        `Combined ownership shares would total ${(existingActiveTotal + batchTotal).toFixed(2)}%, exceeding 100%.`,
      );
      return;
    }

    setAddingBulk(true);
    try {
      await addOwners(token, projectId, parsedOwners);
      setBulkOwners([createOwnerDraft(), createOwnerDraft()]);
      setBulkFormOpen(false);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add owners.");
    } finally {
      setAddingBulk(false);
    }
  }

  function startEditingPreferences(owner: Owner) {
    setError(null);
    setEditingOwnerId(owner.id);
    setNewPrefRationale("");
    const sorted = [...owner.current_preferences].sort(
      (a, b) => (a.priority_rank ?? 999) - (b.priority_rank ?? 999),
    );
    setDraftPrefs(
      sorted.map((p, idx) => ({
        preference_type: p.preference_type,
        value_json: p.value_json,
        priority: p.priority,
        priority_rank: p.priority_rank ?? idx + 1,
        weight: p.weight,
        is_hard_constraint: p.is_hard_constraint,
        rationale: p.rationale ?? "",
        source: p.source,
      })),
    );
  }

  function moveDraftPreference(index: number, delta: -1 | 1) {
    setDraftPrefs((prev) => {
      const targetIndex = index + delta;
      if (targetIndex < 0 || targetIndex >= prev.length) return prev;
      const next = [...prev];
      const [moved] = next.splice(index, 1);
      next.splice(targetIndex, 0, moved);
      return next.map((item, idx) => ({ ...item, priority_rank: idx + 1 }));
    });
  }

  function removeDraftPreference(index: number) {
    setDraftPrefs((prev) =>
      prev.filter((_, i) => i !== index).map((item, idx) => ({ ...item, priority_rank: idx + 1 })),
    );
  }

  function addDraftPreference() {
    setError(null);
    const trimmed = newPrefValue.trim();
    let valueJson: Record<string, unknown> = { detail: trimmed || "preferred" };

    if (newPrefType === "target_area_sqm") {
      const parsed = Number(trimmed);
      if (!Number.isFinite(parsed) || parsed <= 0) {
        setError("Target area must be a positive number in m².");
        return;
      }
      valueJson = { area_sqm: parsed };
    } else if (newPrefType === "preferred_location") {
      if (!trimmed) {
        setError("Enter a preferred parcel location/zone (e.g. north, south, east, central).");
        return;
      }
      valueJson = { zone: trimmed };
    } else if (newPrefType === "frontage_min_m") {
      const parsed = Number(trimmed);
      if (!Number.isFinite(parsed) || parsed <= 0) {
        setError("Minimum frontage must be a positive number in metres.");
        return;
      }
      valueJson = { min_m: parsed };
    } else if (newPrefType === "corner_plot" || newPrefType === "garden_open_space") {
      valueJson = { preferred: trimmed.toLowerCase() !== "false" };
    } else if (newPrefType === "preferred_shape") {
      valueJson = { shape: trimmed || "rectangular" };
    } else if (newPrefType === "water_access") {
      if (trimmed.toLowerCase() === "false" || trimmed.toLowerCase() === "no") {
        valueJson = { preferred: false };
      } else {
        valueJson = {
          preferred: true,
          source: !trimmed || trimmed.toLowerCase() === "true" ? "any" : trimmed,
        };
      }
    } else if (newPrefType === "agricultural_use") {
      if (!trimmed) {
        setError("Enter an intended agricultural use (e.g. paddy, orchard, vegetables).");
        return;
      }
      valueJson = { intended_use: trimmed };
    } else if (newPrefType === "distance_from_road_m") {
      const rangeMatch = trimmed.match(/^(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)$/);
      if (rangeMatch) {
        const minVal = Number(rangeMatch[1]);
        const maxVal = Number(rangeMatch[2]);
        if (!Number.isFinite(minVal) || !Number.isFinite(maxVal) || minVal < 0 || minVal > maxVal) {
          setError("Distance range must satisfy 0 <= min <= max metres.");
          return;
        }
        valueJson = { min_m: minVal, max_m: maxVal };
      } else {
        const parsed = Number(trimmed);
        if (!Number.isFinite(parsed) || parsed < 0) {
          setError("Distance from road must be a non-negative number in metres (e.g. 15 or 10-40).");
          return;
        }
        valueJson = { max_m: parsed, target_m: parsed };
      }
    } else if (newPrefType === "special_notes") {
      valueJson = { note: trimmed };
    }

    const weight = Number(newPrefWeight);
    const isHard = newPrefType === "special_notes" ? false : newPrefHard;

    setDraftPrefs((prev) => [
      ...prev,
      {
        preference_type: newPrefType,
        value_json: valueJson,
        priority: newPrefPriority,
        priority_rank: prev.length + 1,
        weight: Number.isFinite(weight) ? Math.min(10, Math.max(0, weight)) : 1,
        is_hard_constraint: isHard,
        rationale: newPrefRationale.trim(),
        source: isAdmin ? "admin_entered" : "owner_submitted",
      },
    ]);
    setNewPrefRationale("");
  }

  async function savePreferences(ownerId: string) {
    setError(null);
    setSavingPrefs(true);
    try {
      const rankedPayload = draftPrefs.map((item, idx) => ({
        ...item,
        priority_rank: idx + 1,
        rationale: (item.rationale ?? "").trim(),
      }));
      await putOwnerPreferences(token, ownerId, rankedPayload);
      setEditingOwnerId(null);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save preferences.");
    } finally {
      setSavingPrefs(false);
    }
  }

  async function handleQuickShareUpdate(owner: Owner) {
    const raw = window.prompt(
      `Enter new ownership percentage for ${owner.display_name} (> 0 and <= 100):`,
      owner.ownership_share !== null ? String(owner.ownership_share) : "",
    );
    if (raw === null) return;
    const parsed = Number(raw);
    if (!Number.isFinite(parsed) || parsed <= 0 || parsed > 100) {
      setError("Ownership share must be greater than 0% and at most 100%.");
      return;
    }
    const otherActiveTotal = owners
      .filter((o) => o.id !== owner.id && o.status === "active" && o.ownership_share !== null)
      .reduce((acc, o) => acc + (o.ownership_share ?? 0), 0);
    if (otherActiveTotal + parsed > 100.01) {
      setError(
        `Combined ownership shares would total ${(otherActiveTotal + parsed).toFixed(2)}%, exceeding 100%.`,
      );
      return;
    }
    try {
      await updateOwner(token, owner.id, { ownership_share: parsed });
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update share.");
    }
  }

  async function handleSaveTargetArea(ownerId: string) {
    setError(null);
    const trimmed = targetAreaDraft.trim();
    const parsed = trimmed ? Number(trimmed) : null;
    if (parsed !== null && (!Number.isFinite(parsed) || parsed <= 0)) {
      setError("Preferred plot target area must be greater than zero (m²).");
      return;
    }
    setSavingTargetArea(true);
    try {
      await updateOwner(token, ownerId, { preferred_plot_area_sqm: parsed });
      setEditingTargetOwnerId(null);
      setTargetAreaDraft("");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update preferred target area.");
    } finally {
      setSavingTargetArea(false);
    }
  }

  async function handleVerifyOwnershipRecords(owner: Owner) {
    setError(null);
    if (owner.ownership_verification_status === "records_checked") {
      try {
        await updateOwner(token, owner.id, {
          ownership_verification_status: "unverified",
        });
        await onRefresh();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to reset verification status.");
      }
      return;
    }
    const ref = window.prompt(
      `Enter supporting land/title record reference checked for ${owner.display_name} (e.g. Patta / Sale Deed / Passbook ref):`,
      owner.supporting_record_reference ?? "",
    );
    if (ref === null) return;
    if (!ref.trim()) {
      setError("A supporting record reference is required before marking records checked.");
      return;
    }
    try {
      await updateOwner(token, owner.id, {
        ownership_verification_status: "records_checked",
        supporting_record_reference: ref.trim(),
      });
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update verification status.");
    }
  }

  const activeOwners = owners.filter((o) => o.status === "active");
  const unknownShareOwners = activeOwners.filter((o) => o.ownership_share === null);
  const enteredShareTotal = activeOwners.reduce((acc, o) => acc + (o.ownership_share ?? 0), 0);
  const remainingShare = Math.max(0, 100 - enteredShareTotal);
  const sharesExact100 =
    activeOwners.length > 0 &&
    unknownShareOwners.length === 0 &&
    Math.abs(enteredShareTotal - 100) <= 0.01;
  const unverifiedOwnerCount = activeOwners.filter(
    (o) => o.ownership_verification_status !== "records_checked",
  ).length;
  const checkedOwnerCount = activeOwners.length - unverifiedOwnerCount;
  const ownersWithTargetCount = activeOwners.filter(
    (o) =>
      (o.preferred_plot_area_sqm ?? 0) > 0 ||
      o.current_preferences.some(
        (p) =>
          p.preference_type === "target_area_sqm" &&
          typeof p.value_json.area_sqm === "number" &&
          p.value_json.area_sqm > 0,
      ),
  ).length;
  const totalConfiguredTargetSqm = activeOwners.reduce((acc, o) => {
    const prefTarget = o.current_preferences.find((p) => p.preference_type === "target_area_sqm")
      ?.value_json.area_sqm;
    const val =
      typeof prefTarget === "number" && prefTarget > 0
        ? prefTarget
        : (o.preferred_plot_area_sqm ?? 0);
    return acc + (val > 0 ? val : 0);
  }, 0);
  const bulkBatchShareSum = bulkOwners.reduce((acc, o) => {
    const val = o.ownershipShare.trim() ? Number(o.ownershipShare) : 0;
    return acc + (Number.isFinite(val) && val > 0 ? val : 0);
  }, 0);

  async function loadHistory(ownerId: string) {
    setError(null);
    try {
      const data = await getOwnerPreferences(token, ownerId, true);
      setHistoryData(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load preference history.");
    }
  }

  return (
    <div className="space-y-6">
      <div
        className={`rounded-xl border p-4 text-xs ${
          sharesExact100
            ? "border-emerald-200 bg-emerald-50 text-emerald-950"
            : "border-amber-200 bg-amber-50 text-amber-950"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="font-semibold">
            {t("owners.shareValidationTitle")}{" "}
            {activeOwners.length === 0
              ? t("owners.noOwnersYet")
              : sharesExact100
                ? t("owners.shares100Valid")
                : enteredShareTotal > 100.01
                  ? `${enteredShareTotal.toFixed(1)}% (> 100%)`
                  : unknownShareOwners.length === activeOwners.length
                    ? "Unknown / shares not entered yet"
                    : `${enteredShareTotal.toFixed(1)}% entered (${remainingShare.toFixed(1)}% unallocated)`}
          </div>
          <div className="flex flex-wrap gap-2">
            <span className="rounded-full bg-white/80 px-2 py-0.5 font-medium text-slate-800">
              {t("owners.unverifiedCount")} {unverifiedOwnerCount}
            </span>
            <span className="rounded-full bg-white/80 px-2 py-0.5 font-medium text-slate-800">
              {t("owners.recordsCheckedCount")} {checkedOwnerCount}
            </span>
            {activeOwners.length > 0 && (
              <span className="rounded-full bg-white/80 px-2 py-0.5 font-medium text-slate-800">
                {t("owners.targetsSetLabel")} {ownersWithTargetCount}/{activeOwners.length} (
                {totalConfiguredTargetSqm.toLocaleString("en-IN", { maximumFractionDigits: 1 })} m²)
              </span>
            )}
          </div>
        </div>
        {unknownShareOwners.length > 0 && (
          <p className="mt-1">
            Unknown shares ({unknownShareOwners.length}):{" "}
            {unknownShareOwners.map((o) => o.display_name).join(", ")}.
          </p>
        )}
        <p className="mt-1 opacity-90">{t("owners.safeguardNotice")}</p>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      {canAddOwners && (
        <form
          onSubmit={(e) => void handleAddOwner(e)}
          className="rounded-xl border border-slate-200 bg-slate-50 p-4"
        >
          <h3 className="text-sm font-semibold text-slate-900">{t("owners.addOwnerTitle")}</h3>
          <p className="mt-0.5 text-xs text-slate-500">
            Ownership share is stored separately from preferred plot area.
          </p>
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label htmlFor="owner-name" className="block text-xs font-medium text-slate-700">
                Owner name
              </label>
              <input
                id="owner-name"
                type="text"
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="e.g. Owner A"
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              />
            </div>

            <div>
              <label htmlFor="owner-share" className="block text-xs font-medium text-slate-700">
                Ownership share (%)
              </label>
              <input
                id="owner-share"
                type="number"
                step="any"
                min="0"
                max="100"
                value={ownershipShare}
                onChange={(e) => setOwnershipShare(e.target.value)}
                placeholder="Percentage % (optional, total <= 100%)"
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              />
            </div>

            <div>
              <label htmlFor="owner-pref-area" className="block text-xs font-medium text-slate-700">
                Preferred plot area (m²)
              </label>
              <input
                id="owner-pref-area"
                type="number"
                step="any"
                value={preferredArea}
                onChange={(e) => setPreferredArea(e.target.value)}
                placeholder="Optional m²"
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              />
            </div>

            <div>
              <label htmlFor="owner-contact" className="block text-xs font-medium text-slate-700">
                Contact (private to admins & owner)
              </label>
              <input
                id="owner-contact"
                type="text"
                value={contactRef}
                onChange={(e) => setContactRef(e.target.value)}
                placeholder="Phone or note"
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              />
            </div>

            <div>
              <label htmlFor="owner-user" className="block text-xs font-medium text-slate-700">
                Link login account (optional)
              </label>
              <select
                id="owner-user"
                value={linkedUserId}
                onChange={(e) => setLinkedUserId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              >
                <option value="">No linked login yet</option>
                {members.map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.display_name} ({m.role})
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-end">
              <button
                type="submit"
                disabled={adding}
                className="w-full rounded-lg bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {adding ? "Adding..." : "+ Add Owner"}
              </button>
            </div>
          </div>
        </form>
      )}

      {canAddOwners && (
        <section className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">Add multiple owners</h3>
              <p className="mt-0.5 text-xs text-slate-500">
                Add 2–50 co-owners together. The batch is saved as one operation.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setBulkFormOpen((open) => !open)}
              className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              {bulkFormOpen ? "Close" : "Add multiple owners"}
            </button>
          </div>

          {bulkFormOpen && (
            <form onSubmit={(event) => void handleAddOwnersBulk(event)} className="mt-4 space-y-3">
              {bulkOwners.map((owner, index) => (
                <fieldset
                  key={index}
                  className="rounded-lg border border-slate-200 p-3"
                >
                  <legend className="px-1 text-xs font-semibold text-slate-700">
                    Owner {index + 1}
                  </legend>
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    <div>
                      <label
                        htmlFor={`bulk-owner-name-${index}`}
                        className="block text-xs font-medium text-slate-700"
                      >
                        Owner name
                      </label>
                      <input
                        id={`bulk-owner-name-${index}`}
                        aria-label={`Owner ${index + 1} name`}
                        type="text"
                        required
                        value={owner.displayName}
                        onChange={(event) =>
                          updateBulkOwner(index, "displayName", event.target.value)
                        }
                        className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor={`bulk-owner-share-${index}`}
                        className="block text-xs font-medium text-slate-700"
                      >
                        Ownership share
                      </label>
                      <input
                        id={`bulk-owner-share-${index}`}
                        type="number"
                        min="0"
                        max="100"
                        step="any"
                        value={owner.ownershipShare}
                        onChange={(event) =>
                          updateBulkOwner(index, "ownershipShare", event.target.value)
                        }
                        placeholder="% share (optional)"
                        className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor={`bulk-owner-area-${index}`}
                        className="block text-xs font-medium text-slate-700"
                      >
                        Preferred plot area (m²)
                      </label>
                      <input
                        id={`bulk-owner-area-${index}`}
                        type="number"
                        min="0"
                        step="any"
                        value={owner.preferredArea}
                        onChange={(event) =>
                          updateBulkOwner(index, "preferredArea", event.target.value)
                        }
                        placeholder="Optional"
                        className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor={`bulk-owner-contact-${index}`}
                        className="block text-xs font-medium text-slate-700"
                      >
                        Contact
                      </label>
                      <input
                        id={`bulk-owner-contact-${index}`}
                        type="text"
                        value={owner.contactReference}
                        onChange={(event) =>
                          updateBulkOwner(index, "contactReference", event.target.value)
                        }
                        placeholder="Optional phone or note"
                        className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor={`bulk-owner-user-${index}`}
                        className="block text-xs font-medium text-slate-700"
                      >
                        Link login account
                      </label>
                      <select
                        id={`bulk-owner-user-${index}`}
                        value={owner.linkedUserId}
                        onChange={(event) =>
                          updateBulkOwner(index, "linkedUserId", event.target.value)
                        }
                        className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
                      >
                        <option value="">No linked login yet</option>
                        {members.map((member) => (
                          <option key={member.user_id} value={member.user_id}>
                            {member.display_name} ({member.role})
                          </option>
                        ))}
                      </select>
                    </div>
                    {bulkOwners.length > 2 && (
                      <div className="flex items-end">
                        <button
                          type="button"
                          onClick={() =>
                            setBulkOwners((current) => current.filter((_, i) => i !== index))
                          }
                          className="text-sm font-medium text-rose-700 hover:underline"
                        >
                          Remove owner
                        </button>
                      </div>
                    )}
                  </div>
                </fieldset>
              ))}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  disabled={bulkOwners.length >= 50}
                  onClick={() => setBulkOwners((current) => [...current, createOwnerDraft()])}
                  className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                >
                  + Add another owner
                </button>
                <div className="flex items-center gap-3">
                  <span className="text-xs text-slate-600">
                    Projected share total: {(enteredShareTotal + bulkBatchShareSum).toFixed(1)}% /
                    100%
                  </span>
                  <button
                    type="submit"
                    disabled={addingBulk}
                    className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                  >
                    {addingBulk ? "Adding owners..." : `Add ${bulkOwners.length} owners`}
                  </button>
                </div>
              </div>
            </form>
          )}
        </section>
      )}

      {owners.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 p-8 text-center text-sm text-slate-600">
          No landowners added yet. Add at least two owners to define shares and preferences.
        </div>
      ) : (
        <div className="space-y-4">
          {owners.map((owner) => {
            const canEditPrefs = isAdmin || owner.user_id === currentUserId;
            const isEditingThis = editingOwnerId === owner.id;
            const prefVersion = owner.current_preferences[0]?.version ?? 0;

            return (
              <div
                key={owner.id}
                className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h4 className="text-base font-semibold text-slate-900">
                        {owner.display_name}
                      </h4>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          owner.ownership_verification_status === "records_checked"
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {owner.ownership_verification_status === "records_checked"
                          ? "Supporting records checked"
                          : "Unverified ownership"}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500">
                      Ownership share:{" "}
                      <span className="font-medium text-slate-800">
                        {owner.ownership_share !== null
                          ? `${owner.ownership_share}%`
                          : "Unknown / not entered"}
                      </span>{" "}
                      • Preferred area:{" "}
                      <span className="font-medium text-slate-800">
                        {formatAreaFromSqm(owner.preferred_plot_area_sqm, unitSystem)}
                      </span>
                      {owner.contact_reference ? ` • Contact: ${owner.contact_reference}` : ""}
                      {owner.supporting_record_reference
                        ? ` • Record ref: ${owner.supporting_record_reference}`
                        : ""}
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-2">
                    {canAddOwners && (
                      <button
                        type="button"
                        onClick={() => {
                          setEditingTargetOwnerId(owner.id);
                          setTargetAreaDraft(
                            owner.preferred_plot_area_sqm !== null
                              ? String(owner.preferred_plot_area_sqm)
                              : "",
                          );
                        }}
                        className="rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Edit target area
                      </button>
                    )}
                    {isAdmin && (
                      <button
                        type="button"
                        onClick={() => void handleQuickShareUpdate(owner)}
                        className="rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Edit share
                      </button>
                    )}
                    {canAddOwners && (
                      <button
                        type="button"
                        onClick={() => void handleVerifyOwnershipRecords(owner)}
                        className="rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        {owner.ownership_verification_status === "records_checked"
                          ? "Mark unverified"
                          : "Check records"}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void loadHistory(owner.id)}
                      className="rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      History (v{prefVersion})
                    </button>
                    {canEditPrefs && !isEditingThis && (
                      <button
                        type="button"
                        onClick={() => startEditingPreferences(owner)}
                        className="rounded-md bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-800"
                      >
                        Edit preferences
                      </button>
                    )}
                  </div>
                </div>

                {editingTargetOwnerId === owner.id && (
                  <div className="mt-3 flex flex-wrap items-center gap-2 rounded-lg border border-sky-200 bg-sky-50/70 p-2.5 text-xs">
                    <label
                      htmlFor={`target-area-input-${owner.id}`}
                      className="font-medium text-slate-800"
                    >
                      Preferred target area (m²) for {owner.display_name}:
                    </label>
                    <input
                      id={`target-area-input-${owner.id}`}
                      type="number"
                      step="any"
                      min={1}
                      aria-label={`Target area (m²) for ${owner.display_name}`}
                      value={targetAreaDraft}
                      onChange={(e) => setTargetAreaDraft(e.target.value)}
                      placeholder="e.g. 1350"
                      className="w-32 rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                    />
                    <button
                      type="button"
                      disabled={savingTargetArea}
                      onClick={() => void handleSaveTargetArea(owner.id)}
                      className="rounded bg-slate-900 px-2.5 py-1 font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                    >
                      {savingTargetArea ? "Saving..." : "Save target"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingTargetOwnerId(null);
                        setTargetAreaDraft("");
                      }}
                      className="rounded border border-slate-300 bg-white px-2.5 py-1 text-slate-700 hover:bg-slate-50"
                    >
                      Cancel
                    </button>
                  </div>
                )}

                {!isEditingThis ? (
                  owner.current_preferences.length === 0 ? (
                    <p className="mt-3 text-xs text-slate-500">
                      No preferences submitted yet.
                    </p>
                  ) : (
                    (() => {
                      const ordered = [...owner.current_preferences].sort(
                        (a, b) => (a.priority_rank ?? 999) - (b.priority_rank ?? 999),
                      );
                      const essential = ordered.filter((p) => p.is_hard_constraint);
                      const flexible = ordered.filter((p) => !p.is_hard_constraint);
                      const renderCard = (pref: (typeof ordered)[number]) => (
                        <li
                          key={pref.id}
                          className={`rounded-lg border px-2.5 py-1.5 text-xs ${
                            pref.is_hard_constraint
                              ? "border-rose-200 bg-rose-50 text-rose-900"
                              : "border-slate-200 bg-slate-50 text-slate-800"
                          }`}
                        >
                          <div>
                            <span className="mr-1 rounded bg-white/80 px-1 py-0.5 text-[10px] font-semibold">
                              #{pref.priority_rank ?? 1}
                            </span>
                            <span className="font-medium">
                              {PREFERENCE_TYPE_LABELS[pref.preference_type]}:
                            </span>{" "}
                            {formatPreferenceSummary(pref.preference_type, pref.value_json)} (
                            {pref.priority},{" "}
                            {pref.is_hard_constraint
                              ? "Hard constraint"
                              : `Soft w=${pref.weight}`}
                            )
                          </div>
                          {pref.rationale && (
                            <p className="mt-1 text-[11px] italic opacity-90">
                              Reason: {pref.rationale}
                            </p>
                          )}
                        </li>
                      );
                      return (
                        <div className="mt-3 space-y-2.5">
                          {essential.length > 0 && (
                            <div>
                              <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-rose-800">
                                Essential Requirements ({essential.length})
                              </p>
                              <ul className="flex flex-wrap gap-2">{essential.map(renderCard)}</ul>
                            </div>
                          )}
                          {flexible.length > 0 && (
                            <div>
                              <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-600">
                                Flexible Preferences ({flexible.length})
                              </p>
                              <ul className="flex flex-wrap gap-2">{flexible.map(renderCard)}</ul>
                            </div>
                          )}
                        </div>
                      );
                    })()
                  )
                ) : (
                  <div className="mt-4 space-y-3 border-t border-slate-100 pt-3">
                    <p className="text-xs font-medium text-slate-700">
                      Editing creates preference revision v{prefVersion + 1} (previous versions are
                      preserved). Use ↑/↓ arrows to rank requirements from #1 (highest priority).
                    </p>

                    {draftPrefs.length > 0 && (
                      <ul className="space-y-1.5">
                        {draftPrefs.map((item, idx) => (
                          <li
                            key={`${item.preference_type}-${idx}`}
                            className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-1.5 text-xs ${
                              item.is_hard_constraint
                                ? "border-rose-200 bg-rose-50 text-rose-950"
                                : "border-slate-200 bg-slate-50 text-slate-800"
                            }`}
                          >
                            <div>
                              <span className="mr-1.5 rounded bg-white px-1.5 py-0.5 text-[10px] font-semibold">
                                #{idx + 1}
                              </span>
                              <strong>{PREFERENCE_TYPE_LABELS[item.preference_type]}</strong>:{" "}
                              {formatPreferenceSummary(item.preference_type, item.value_json)} •{" "}
                              {item.priority} •{" "}
                              {item.is_hard_constraint
                                ? "Essential (Hard constraint)"
                                : `Flexible (w=${item.weight})`}
                              {item.rationale ? ` • Reason: "${item.rationale}"` : ""}
                            </div>
                            <div className="flex items-center gap-2">
                              <button
                                type="button"
                                aria-label={`Move rank #${idx + 1} up`}
                                disabled={idx === 0}
                                onClick={() => moveDraftPreference(idx, -1)}
                                className="rounded border border-slate-300 bg-white px-1.5 py-0.5 text-[11px] disabled:opacity-40"
                              >
                                ↑
                              </button>
                              <button
                                type="button"
                                aria-label={`Move rank #${idx + 1} down`}
                                disabled={idx === draftPrefs.length - 1}
                                onClick={() => moveDraftPreference(idx, 1)}
                                className="rounded border border-slate-300 bg-white px-1.5 py-0.5 text-[11px] disabled:opacity-40"
                              >
                                ↓
                              </button>
                              <button
                                type="button"
                                onClick={() => removeDraftPreference(idx)}
                                className="text-rose-700 hover:underline"
                              >
                                Remove
                              </button>
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}

                    <div className="space-y-2 rounded-lg bg-slate-50 p-3">
                      <div className="grid gap-2 sm:grid-cols-5">
                        <select
                          aria-label="Preference type"
                          value={newPrefType}
                          onChange={(e) => {
                            const next = e.target.value as PreferenceType;
                            setNewPrefType(next);
                            if (next === "special_notes") setNewPrefHard(false);
                            setNewPrefValue(PREFERENCE_FIELD_GUIDANCE[next].defaultValue);
                          }}
                          className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                        >
                          {Object.entries(PREFERENCE_TYPE_LABELS).map(([val, label]) => (
                            <option key={val} value={val}>
                              {label}
                            </option>
                          ))}
                        </select>

                        <input
                          aria-label="Preference value"
                          type="text"
                          placeholder={PREFERENCE_FIELD_GUIDANCE[newPrefType].placeholder}
                          value={newPrefValue}
                          onChange={(e) => setNewPrefValue(e.target.value)}
                          className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                        />

                        <select
                          aria-label="Preference priority"
                          value={newPrefPriority}
                          onChange={(e) =>
                            setNewPrefPriority(e.target.value as PreferencePriority)
                          }
                          className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                        >
                          <option value="must_have">Must-have</option>
                          <option value="important">Important</option>
                          <option value="nice_to_have">Nice-to-have</option>
                        </select>

                        <div className="flex items-center gap-2">
                          <input
                            aria-label="Weight"
                            type="number"
                            min={0}
                            max={10}
                            step={0.5}
                            value={newPrefWeight}
                            onChange={(e) => setNewPrefWeight(e.target.value)}
                            className="w-14 rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                          />
                          <label className="flex items-center gap-1 text-xs text-slate-700">
                            <input
                              type="checkbox"
                              disabled={newPrefType === "special_notes"}
                              checked={newPrefType !== "special_notes" && newPrefHard}
                              onChange={(e) => setNewPrefHard(e.target.checked)}
                            />
                            Essential
                          </label>
                        </div>

                        <button
                          type="button"
                          onClick={addDraftPreference}
                          className="rounded border border-slate-300 bg-white px-2 py-1 text-xs font-medium text-slate-800 hover:bg-slate-100"
                        >
                          + Add item
                        </button>
                      </div>

                      <input
                        aria-label="Constraint explanation"
                        type="text"
                        maxLength={500}
                        value={newPrefRationale}
                        onChange={(e) => setNewPrefRationale(e.target.value)}
                        placeholder="Optional comment explaining why this requirement matters or when it can bend..."
                        className="w-full rounded border border-slate-300 bg-white px-2.5 py-1 text-xs"
                      />
                    </div>

                    <div className="flex justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => setEditingOwnerId(null)}
                        className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={savingPrefs}
                        onClick={() => void savePreferences(owner.id)}
                        className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                      >
                        {savingPrefs ? "Saving..." : `Save Revision v${prefVersion + 1}`}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-slate-900">
                Requirement Analysis &amp; Cross-Owner Comparison
              </h3>
              {activeAnalysis && (
                <span
                  className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                    activeAnalysis.readiness_status === "ready_for_matching"
                      ? "bg-emerald-100 text-emerald-800"
                      : activeAnalysis.readiness_status === "conflicts_detected"
                        ? "bg-rose-100 text-rose-800"
                        : "bg-amber-100 text-amber-800"
                  }`}
                >
                  {activeAnalysis.readiness_status === "ready_for_matching"
                    ? "Ready for Matching"
                    : activeAnalysis.readiness_status === "conflicts_detected"
                      ? "Conflicts Detected"
                      : "Needs Clarification"}
                </span>
              )}
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              {activeAnalysis
                ? activeAnalysis.readiness_message
                : "Compare priorities across co-owners to spot aligned goals, conflicts, and missing info before layout optimization."}
            </p>
          </div>
          <button
            type="button"
            disabled={analyzingReqs}
            onClick={() => void handleAnalyzeRequirements()}
            className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-60"
          >
            {analyzingReqs
              ? "Analyzing..."
              : activeAnalysis
                ? "Re-analyze Requirements"
                : "Analyze Requirements"}
          </button>
        </div>

        {activeAnalysis && (
          <div className="mt-4 space-y-4">
            <div className="grid gap-3 md:grid-cols-3">
              <div className="rounded-lg border border-rose-200 bg-rose-50/70 p-3 text-xs">
                <h4 className="font-semibold text-rose-900">
                  Conflicting Requirements ({activeAnalysis.conflicts.length})
                </h4>
                {activeAnalysis.conflicts.length === 0 ? (
                  <p className="mt-1 text-rose-800/80">No conflicts detected across owners.</p>
                ) : (
                  <ul className="mt-2 space-y-2">
                    {activeAnalysis.conflicts.map((c, idx) => (
                      <li key={idx} className="rounded bg-white/80 p-2 text-slate-800">
                        <p className="font-medium text-rose-900">{c.description}</p>
                        <p className="mt-1 text-[11px] text-slate-600">
                          Suggestion: {c.suggested_resolution}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="rounded-lg border border-emerald-200 bg-emerald-50/70 p-3 text-xs">
                <h4 className="font-semibold text-emerald-900">
                  Compatible Preferences ({activeAnalysis.compatible_items.length})
                </h4>
                {activeAnalysis.compatible_items.length === 0 ? (
                  <p className="mt-1 text-emerald-800/80">
                    Add multi-owner preferences to inspect compatibility.
                  </p>
                ) : (
                  <ul className="mt-2 space-y-2">
                    {activeAnalysis.compatible_items.map((item, idx) => (
                      <li key={idx} className="rounded bg-white/80 p-2 text-slate-800">
                        <p className="font-medium text-emerald-900">{item.title}</p>
                        <p className="mt-0.5 text-[11px] text-slate-600">{item.explanation}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-xs">
                <h4 className="font-semibold text-amber-900">
                  Missing or Unclear ({activeAnalysis.missing_or_unclear.length})
                </h4>
                {activeAnalysis.missing_or_unclear.length === 0 ? (
                  <p className="mt-1 text-amber-800/80">No missing or unclear items flagged.</p>
                ) : (
                  <ul className="mt-2 space-y-2">
                    {activeAnalysis.missing_or_unclear.map((gap, idx) => (
                      <li key={idx} className="rounded bg-white/80 p-2 text-slate-800">
                        <p className="font-medium text-amber-950">
                          {gap.owner_name ? `${gap.owner_name}: ` : ""}
                          {gap.issue}
                        </p>
                        <p className="mt-0.5 text-[11px] text-slate-600">
                          Action: {gap.recommended_action}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>

            {activeAnalysis.owner_summaries.length > 0 && (
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                <h4 className="font-semibold text-slate-900">Transparent Owner Priority Summary</h4>
                <div className="mt-2 grid gap-2 sm:grid-cols-2">
                  {activeAnalysis.owner_summaries.map((os) => (
                    <div
                      key={os.owner_id}
                      className="rounded-lg border border-slate-200 bg-white p-2.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-slate-900">{os.display_name}</span>
                        <span className="text-[11px] text-slate-500">
                          {os.essential_count} essential • {os.flexible_count} flexible
                        </span>
                      </div>
                      {os.priorities.length === 0 ? (
                        <p className="mt-1 text-[11px] text-slate-500">No priorities recorded.</p>
                      ) : (
                        <ol className="mt-1.5 space-y-1 text-[11px] text-slate-700">
                          {os.priorities.map((pr) => (
                            <li key={`${os.owner_id}-${pr.rank}-${pr.preference_type}`}>
                              <strong>#{pr.rank}</strong> {pr.summary} (
                              {pr.is_hard_constraint ? "Essential" : "Flexible"})
                              {pr.rationale ? ` — ${pr.rationale}` : ""}
                            </li>
                          ))}
                        </ol>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            <p className="text-[11px] text-slate-500">{activeAnalysis.disclaimer}</p>
          </div>
        )}
      </section>

      {historyData && (
        <div className="rounded-xl border border-slate-300 bg-slate-50 p-4">
          <div className="flex items-center justify-between">
            <h4 className="text-sm font-semibold text-slate-900">
              Preference Revision History (Current: v{historyData.current_version})
            </h4>
            <button
              type="button"
              onClick={() => setHistoryData(null)}
              className="text-xs font-medium text-slate-600 hover:text-slate-900"
            >
              Close
            </button>
          </div>
          {historyData.history.length === 0 ? (
            <p className="mt-2 text-xs text-slate-500">No preference revisions saved yet.</p>
          ) : (
            <ul className="mt-2 space-y-1 text-xs text-slate-700">
              {historyData.history.map((item) => (
                <li key={item.id}>
                  <strong>v{item.version}</strong> {item.is_current ? "(current)" : "(past)"} —{" "}
                  {PREFERENCE_TYPE_LABELS[item.preference_type]}: {JSON.stringify(item.value_json)}{" "}
                  [{item.priority}, {item.is_hard_constraint ? "hard" : "soft"}, {item.source}]
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
