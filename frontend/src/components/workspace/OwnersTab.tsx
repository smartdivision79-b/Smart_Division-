import { useState, type FormEvent } from "react";
import {
  addOwner,
  addOwners,
  getOwnerPreferences,
  putOwnerPreferences,
  updateOwner,
} from "../../api/client";
import type {
  Owner,
  OwnerPreferenceHistory,
  OwnerPreferenceInput,
  PreferencePriority,
  PreferenceType,
  ProjectMember,
  ProjectRole,
  UnitSystem,
} from "../../types/api";
import { formatAreaFromSqm, PREFERENCE_TYPE_LABELS } from "../../utils/units";

interface OwnersTabProps {
  token: string;
  projectId: string;
  currentUserId: string;
  currentUserRole: ProjectRole;
  unitSystem: UnitSystem;
  owners: Owner[];
  members: ProjectMember[];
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

export function OwnersTab({
  token,
  projectId,
  currentUserId,
  currentUserRole,
  unitSystem,
  owners,
  members,
  onRefresh,
}: OwnersTabProps) {
  const canAddOwners =
    currentUserRole === "project_owner" || currentUserRole === "professional_editor";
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

  // History viewer
  const [historyData, setHistoryData] = useState<OwnerPreferenceHistory | null>(null);

  async function handleAddOwner(event: FormEvent) {
    event.preventDefault();
    setError(null);

    const shareVal = ownershipShare.trim() ? Number(ownershipShare) : null;
    const areaVal = preferredArea.trim() ? Number(preferredArea) : null;
    if (shareVal !== null && (!Number.isFinite(shareVal) || shareVal <= 0)) {
      setError("Ownership share must be a positive number.");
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
      if (share !== null && (!Number.isFinite(share) || share <= 0)) {
        setError(`Ownership share for Owner ${ownerNumber} must be positive.`);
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
    setDraftPrefs(
      owner.current_preferences.map((p) => ({
        preference_type: p.preference_type,
        value_json: p.value_json,
        priority: p.priority,
        weight: p.weight,
        is_hard_constraint: p.is_hard_constraint,
        source: p.source,
      })),
    );
  }

  function addDraftPreference() {
    setError(null);
    let valueJson: Record<string, unknown> = { detail: newPrefValue.trim() || "preferred" };

    if (newPrefType === "target_area_sqm") {
      const parsed = Number(newPrefValue);
      if (!Number.isFinite(parsed) || parsed <= 0) {
        setError("Target area must be a positive number in m².");
        return;
      }
      valueJson = { area_sqm: parsed };
    } else if (newPrefType === "frontage_min_m") {
      const parsed = Number(newPrefValue);
      if (!Number.isFinite(parsed) || parsed <= 0) {
        setError("Minimum frontage must be a positive number in metres.");
        return;
      }
      valueJson = { min_m: parsed };
    } else if (newPrefType === "corner_plot" || newPrefType === "garden_open_space") {
      valueJson = { preferred: newPrefValue.toLowerCase() !== "false" };
    } else if (newPrefType === "special_notes") {
      valueJson = { note: newPrefValue.trim() };
    }

    const weight = Number(newPrefWeight);
    const isHard = newPrefType === "special_notes" ? false : newPrefHard;

    setDraftPrefs((prev) => [
      ...prev,
      {
        preference_type: newPrefType,
        value_json: valueJson,
        priority: newPrefPriority,
        weight: Number.isFinite(weight) ? Math.min(10, Math.max(0, weight)) : 1,
        is_hard_constraint: isHard,
        source: isAdmin ? "admin_entered" : "owner_submitted",
      },
    ]);
  }

  async function savePreferences(ownerId: string) {
    setError(null);
    setSavingPrefs(true);
    try {
      await putOwnerPreferences(token, ownerId, draftPrefs);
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
      `Enter new ownership share for ${owner.display_name} (positive number, e.g. 25):`,
      owner.ownership_share !== null ? String(owner.ownership_share) : "",
    );
    if (raw === null) return;
    const parsed = Number(raw);
    if (!Number.isFinite(parsed) || parsed <= 0) {
      setError("Ownership share must be a positive number.");
      return;
    }
    try {
      await updateOwner(token, owner.id, { ownership_share: parsed });
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update share.");
    }
  }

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
          <h3 className="text-sm font-semibold text-slate-900">Add Landowner / Participant</h3>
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
                Ownership share (e.g. 25 or 0.25)
              </label>
              <input
                id="owner-share"
                type="number"
                step="any"
                value={ownershipShare}
                onChange={(e) => setOwnershipShare(e.target.value)}
                placeholder="Optional share"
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
                        step="any"
                        value={owner.ownershipShare}
                        onChange={(event) =>
                          updateBulkOwner(index, "ownershipShare", event.target.value)
                        }
                        placeholder="Optional"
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
              <div className="flex flex-wrap justify-between gap-2">
                <button
                  type="button"
                  disabled={bulkOwners.length >= 50}
                  onClick={() => setBulkOwners((current) => [...current, createOwnerDraft()])}
                  className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                >
                  + Add another owner
                </button>
                <button
                  type="submit"
                  disabled={addingBulk}
                  className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                >
                  {addingBulk ? "Adding owners..." : `Add ${bulkOwners.length} owners`}
                </button>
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
                    <h4 className="text-base font-semibold text-slate-900">{owner.display_name}</h4>
                    <p className="text-xs text-slate-500">
                      Ownership share:{" "}
                      <span className="font-medium text-slate-800">
                        {owner.ownership_share !== null ? owner.ownership_share : "Not recorded"}
                      </span>{" "}
                      • Preferred area:{" "}
                      <span className="font-medium text-slate-800">
                        {formatAreaFromSqm(owner.preferred_plot_area_sqm, unitSystem)}
                      </span>
                      {owner.contact_reference ? ` • Contact: ${owner.contact_reference}` : ""}
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-2">
                    {isAdmin && (
                      <button
                        type="button"
                        onClick={() => void handleQuickShareUpdate(owner)}
                        className="rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Edit share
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

                {!isEditingThis ? (
                  owner.current_preferences.length === 0 ? (
                    <p className="mt-3 text-xs text-slate-500">
                      No preferences submitted yet.
                    </p>
                  ) : (
                    <ul className="mt-3 flex flex-wrap gap-2">
                      {owner.current_preferences.map((pref) => (
                        <li
                          key={pref.id}
                          className={`rounded-lg border px-2.5 py-1 text-xs ${
                            pref.is_hard_constraint
                              ? "border-rose-200 bg-rose-50 text-rose-900"
                              : "border-slate-200 bg-slate-50 text-slate-800"
                          }`}
                        >
                          <span className="font-medium">
                            {PREFERENCE_TYPE_LABELS[pref.preference_type]}:
                          </span>{" "}
                          {JSON.stringify(pref.value_json)} ({pref.priority},{" "}
                          {pref.is_hard_constraint ? "Hard constraint" : `Soft w=${pref.weight}`})
                        </li>
                      ))}
                    </ul>
                  )
                ) : (
                  <div className="mt-4 space-y-3 border-t border-slate-100 pt-3">
                    <p className="text-xs font-medium text-slate-700">
                      Editing creates preference revision v{prefVersion + 1} (previous versions are
                      preserved).
                    </p>

                    {draftPrefs.length > 0 && (
                      <ul className="space-y-1.5">
                        {draftPrefs.map((item, idx) => (
                          <li
                            key={`${item.preference_type}-${idx}`}
                            className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs"
                          >
                            <span>
                              <strong>{PREFERENCE_TYPE_LABELS[item.preference_type]}</strong>:{" "}
                              {JSON.stringify(item.value_json)} • {item.priority} •{" "}
                              {item.is_hard_constraint
                                ? "Hard constraint"
                                : `Soft preference (w=${item.weight})`}
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                setDraftPrefs((prev) => prev.filter((_, i) => i !== idx))
                              }
                              className="text-rose-700 hover:underline"
                            >
                              Remove
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}

                    <div className="grid gap-2 rounded-lg bg-slate-50 p-3 sm:grid-cols-5">
                      <select
                        aria-label="Preference type"
                        value={newPrefType}
                        onChange={(e) => {
                          const next = e.target.value as PreferenceType;
                          setNewPrefType(next);
                          if (next === "special_notes") setNewPrefHard(false);
                          if (next === "target_area_sqm") setNewPrefValue("1350");
                          else if (next === "frontage_min_m") setNewPrefValue("12");
                          else if (next === "corner_plot" || next === "garden_open_space")
                            setNewPrefValue("true");
                          else setNewPrefValue("preferred");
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
                        value={newPrefValue}
                        onChange={(e) => setNewPrefValue(e.target.value)}
                        className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                      />

                      <select
                        aria-label="Preference priority"
                        value={newPrefPriority}
                        onChange={(e) => setNewPrefPriority(e.target.value as PreferencePriority)}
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
                          Hard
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
