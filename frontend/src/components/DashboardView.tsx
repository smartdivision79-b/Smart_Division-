import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { createProject, listProjects, respondToInvitation, updateProject } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type {
  AllocationMode,
  AreaUnit,
  Project,
  ProjectRole,
  ProjectStatus,
  SharedAreaPolicy,
  UnitSystem,
} from "../types/api";
import {
  ALLOCATION_MODE_LABELS,
  formatAreaFromSqm,
  getAllocationModeLabel,
  getProjectStatusLabel,
  getRoleLabel,
  getSharedPolicyLabel,
  PROJECT_STATUS_META,
  ROLE_LABELS,
  SHARED_POLICY_LABELS,
} from "../utils/units";
import { StatusBadge } from "./StatusBadge";

interface DashboardViewProps {
  token: string;
  unitSystem: UnitSystem;
  onOpenProject: (projectId: string) => void;
}

export function DashboardView({ token, unitSystem, onOpenProject }: DashboardViewProps) {
  const { t } = useI18n();
  const tRef = useRef(t);
  tRef.current = t;
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<ProjectStatus | "">("");
  const [roleFilter, setRoleFilter] = useState<ProjectRole | "">("");
  const [includeArchived, setIncludeArchived] = useState(false);

  const [showCreateForm, setShowCreateForm] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [location, setLocation] = useState("");
  const [description, setDescription] = useState("");
  const [currency, setCurrency] = useState("INR");
  const [allocationMode, setAllocationMode] = useState<AllocationMode>("equal_area");
  const [sharedPolicy, setSharedPolicy] = useState<SharedAreaPolicy>("deduct_shared_first");
  const [estAreaValue, setEstAreaValue] = useState("");
  const [estAreaUnit, setEstAreaUnit] = useState<AreaUnit>("m2");

  const loadProjects = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await listProjects(token, {
        q: searchQuery,
        status: statusFilter,
        role: roleFilter,
        include_archived: includeArchived,
      });
      setProjects(items);
    } catch (err) {
      setError(err instanceof Error ? err.message : tRef.current("dashboard.errLoadProjects"));
    } finally {
      setLoading(false);
    }
  }, [token, searchQuery, statusFilter, roleFilter, includeArchived]);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    setCreateError(null);

    let parsedArea: number | undefined;
    if (estAreaValue.trim() !== "") {
      parsedArea = Number(estAreaValue);
      if (!Number.isFinite(parsedArea) || parsedArea <= 0) {
        setCreateError(t("dashboard.errInvalidEstArea"));
        return;
      }
    }

    setCreating(true);
    try {
      const created = await createProject(token, {
        name,
        location,
        description,
        default_units: unitSystem,
        currency,
        allocation_mode: allocationMode,
        shared_area_policy: sharedPolicy,
        estimated_area_value: parsedArea,
        estimated_area_unit: parsedArea !== undefined ? estAreaUnit : undefined,
      });
      setShowCreateForm(false);
      setName("");
      setLocation("");
      setDescription("");
      setEstAreaValue("");
      onOpenProject(created.id);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : t("dashboard.errCreateProject"));
    } finally {
      setCreating(false);
    }
  }

  async function handleToggleArchive(project: Project) {
    try {
      const nextStatus: ProjectStatus =
        project.status === "archived" ? "draft" : "archived";
      await updateProject(token, project.id, { status: nextStatus });
      await loadProjects();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("dashboard.errUpdateStatus"));
    }
  }

  async function handleRespondInvitation(projectId: string, decision: "accept" | "decline") {
    setError(null);
    try {
      await respondToInvitation(token, projectId, decision);
      await loadProjects();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("dashboard.errInvitation"));
    }
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-6 py-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold text-slate-900">{t("dashboard.title")}</h2>
          <p className="mt-1 text-sm text-slate-600">{t("dashboard.subtitle")}</p>
        </div>
        <button
          type="button"
          onClick={() => {
            setShowCreateForm((prev) => !prev);
            setCreateError(null);
          }}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
        >
          {showCreateForm ? t("dashboard.cancelBtn") : t("dashboard.newProjectBtn")}
        </button>
      </div>

      {showCreateForm && (
        <section
          aria-label="Create new project"
          className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs"
        >
          <h3 className="text-base font-semibold text-slate-900">{t("dashboard.createHeading")}</h3>
          <p className="mt-1 text-xs text-slate-500">
            Any area entered here is an unverified planning estimate. Exact surveyed geometry is
            imported via GeoJSON in Phase 2.
          </p>

          {createError && (
            <div
              role="alert"
              className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800"
            >
              {createError}
            </div>
          )}

          <form onSubmit={(e) => void handleCreate(e)} className="mt-4 grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="proj-name" className="block text-sm font-medium text-slate-700">
                {t("dashboard.projectNameLabel")}
              </label>
              <input
                id="proj-name"
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Riverbend Family Partition"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label htmlFor="proj-location" className="block text-sm font-medium text-slate-700">
                {t("dashboard.locationLabel")}
              </label>
              <input
                id="proj-location"
                type="text"
                value={location}
                onChange={(e) => setLocation(e.target.value)}
                placeholder="e.g. Pune District, Maharashtra"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label htmlFor="proj-mode" className="block text-sm font-medium text-slate-700">
                {t("dashboard.allocationModeLabel")}
              </label>
              <select
                id="proj-mode"
                value={allocationMode}
                onChange={(e) => setAllocationMode(e.target.value as AllocationMode)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                {Object.entries(ALLOCATION_MODE_LABELS).map(([val]) => (
                  <option key={val} value={val}>
                    {getAllocationModeLabel(val as AllocationMode, t)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="proj-policy" className="block text-sm font-medium text-slate-700">
                {t("dashboard.sharedPolicyLabel")}
              </label>
              <select
                id="proj-policy"
                value={sharedPolicy}
                onChange={(e) => setSharedPolicy(e.target.value as SharedAreaPolicy)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                {Object.entries(SHARED_POLICY_LABELS).map(([val]) => (
                  <option key={val} value={val}>
                    {getSharedPolicyLabel(val as SharedAreaPolicy, t)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="proj-est-area" className="block text-sm font-medium text-slate-700">
                {t("dashboard.estAreaLabel")}
              </label>
              <div className="mt-1 flex gap-2">
                <input
                  id="proj-est-area"
                  type="number"
                  step="any"
                  value={estAreaValue}
                  onChange={(e) => setEstAreaValue(e.target.value)}
                  placeholder="e.g. 6000"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
                <select
                  aria-label="Estimated area unit"
                  value={estAreaUnit}
                  onChange={(e) => setEstAreaUnit(e.target.value as AreaUnit)}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="m2">m²</option>
                  <option value="hectare">hectares</option>
                  <option value="sqft">sq ft</option>
                  <option value="acre">acres</option>
                </select>
              </div>
            </div>

            <div>
              <label htmlFor="proj-currency" className="block text-sm font-medium text-slate-700">
                {t("dashboard.currencyLabel")}
              </label>
              <input
                id="proj-currency"
                type="text"
                maxLength={10}
                value={currency}
                onChange={(e) => setCurrency(e.target.value.toUpperCase())}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div className="sm:col-span-2">
              <label htmlFor="proj-desc" className="block text-sm font-medium text-slate-700">
                {t("dashboard.summaryNotesLabel")}
              </label>
              <textarea
                id="proj-desc"
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder={t("dashboard.summaryNotesPlaceholder")}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <div className="flex justify-end gap-2 sm:col-span-2">
              <button
                type="submit"
                disabled={creating}
                className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {creating ? t("dashboard.creatingBtn") : t("dashboard.createBtn")}
              </button>
            </div>
          </form>
        </section>
      )}

      <section
        aria-label="Search and filter projects"
        className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4"
      >
        <input
          type="search"
          aria-label="Search projects by name or location"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder={t("dashboard.searchPlaceholder")}
          className="min-w-56 flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
        />

        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as ProjectStatus | "")}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
        >
          <option value="">{t("dashboard.allStatuses")}</option>
          {Object.entries(PROJECT_STATUS_META).map(([val]) => (
            <option key={val} value={val}>
              {getProjectStatusLabel(val as ProjectStatus, t)}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by your role"
          value={roleFilter}
          onChange={(e) => setRoleFilter(e.target.value as ProjectRole | "")}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
        >
          <option value="">{t("dashboard.allRoles")}</option>
          {Object.entries(ROLE_LABELS).map(([val]) => (
            <option key={val} value={val}>
              {getRoleLabel(val as ProjectRole, t)}
            </option>
          ))}
        </select>

        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input
            type="checkbox"
            checked={includeArchived}
            onChange={(e) => setIncludeArchived(e.target.checked)}
          />
          {t("dashboard.includeArchived")}
        </label>
      </section>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
          {t("dashboard.loadingProjects")}
        </div>
      ) : projects.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <p className="text-base font-medium text-slate-800">{t("dashboard.noProjectsFound")}</p>
          <p className="mt-1 text-sm text-slate-500">{t("dashboard.noProjectsHint")}</p>
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {projects.map((project) => (
            <article
              key={project.id}
              className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
            >
              <div>
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-base font-semibold text-slate-900">{project.name}</h3>
                    <p className="text-xs text-slate-500">
                      {project.location || t("dashboard.locationUnset")} •{" "}
                      {getRoleLabel(project.current_user_role, t)}
                    </p>
                  </div>
                  <StatusBadge status={project.status} />
                </div>

                {project.description && (
                  <p className="mt-3 line-clamp-2 text-sm text-slate-600">{project.description}</p>
                )}

                <dl className="mt-4 grid grid-cols-3 gap-2 rounded-lg bg-slate-50 p-3 text-xs">
                  <div>
                    <dt className="text-slate-500">{t("dashboard.ownersLabel")}</dt>
                    <dd className="font-semibold text-slate-900">{project.owner_count}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{t("dashboard.membersLabel")}</dt>
                    <dd className="font-semibold text-slate-900">{project.member_count}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{t("dashboard.estAreaCardLabel")}</dt>
                    <dd className="font-semibold text-slate-900">
                      {formatAreaFromSqm(project.estimated_area_sqm, unitSystem)}
                    </dd>
                  </div>
                </dl>

                <p className="mt-3 text-xs text-slate-600">
                  <span className="font-medium text-slate-700">{t("dashboard.nextStepPrefix")}</span>{" "}
                  {project.next_action}
                </p>
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
                {project.current_user_invitation_status === "invited" ? (
                  <div className="flex w-full flex-wrap items-center justify-between gap-2">
                    <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-[11px] font-medium text-amber-800">
                      {t("dashboard.invitationPending")}
                    </span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => void handleRespondInvitation(project.id, "accept")}
                        className="rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-800"
                      >
                        {t("dashboard.acceptInvitation")}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleRespondInvitation(project.id, "decline")}
                        className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        {t("dashboard.declineInvitation")}
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => onOpenProject(project.id)}
                      className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
                    >
                      {t("dashboard.openWorkspace")}
                    </button>
                    {project.current_user_role === "project_owner" && (
                      <button
                        type="button"
                        onClick={() => void handleToggleArchive(project)}
                        className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        {project.status === "archived"
                          ? t("dashboard.reopenBtn")
                          : t("dashboard.archiveBtn")}
                      </button>
                    )}
                  </>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
