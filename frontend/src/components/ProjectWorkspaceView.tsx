import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  getProject,
  getRequirementAnalysis,
  listAuditEvents,
  listConstraints,
  listLayouts,
  listMembers,
  listOwners,
  listParcels,
  updateProject,
} from "../api/client";
import type {
  AllocationMode,
  AuditEvent,
  LayoutConstraint,
  LayoutSummary,
  Owner,
  Parcel,
  Project,
  ProjectMember,
  ProjectStatus,
  RequirementAnalysis,
  SharedAreaPolicy,
  UnitSystem,
} from "../types/api";
import {
  ALLOCATION_MODE_LABELS,
  formatAreaFromSqm,
  SHARED_POLICY_LABELS,
} from "../utils/units";
import { AssistantPanel } from "./AssistantPanel";
import { StatusBadge } from "./StatusBadge";
import { AuditTab } from "./workspace/AuditTab";
import { CompareVoteTab } from "./workspace/CompareVoteTab";
import { ConstraintsTab } from "./workspace/ConstraintsTab";
import { DevelopmentConceptsTab } from "./workspace/DevelopmentConceptsTab";
import { LayoutsTab } from "./workspace/LayoutsTab";
import { MembersTab } from "./workspace/MembersTab";
import { OwnersTab } from "./workspace/OwnersTab";
import { ParcelsTab } from "./workspace/ParcelsTab";
import { PlanningRulesTab } from "./workspace/PlanningRulesTab";
import { useI18n } from "../i18n/I18nContext";
import type { AppLanguage } from "../i18n/languages";
import {
  getAllocationModeLabel,
  getRoleLabel,
  getSharedPolicyLabel,
} from "../utils/units";

interface ProjectWorkspaceViewProps {
  token: string;
  projectId: string;
  currentUserId: string;
  unitSystem: UnitSystem;
  language?: AppLanguage;
  onBack: () => void;
}

type WorkspaceTab =
  | "parcels"
  | "layouts"
  | "concepts"
  | "rules"
  | "compare"
  | "owners"
  | "members"
  | "constraints"
  | "audit";

export function ProjectWorkspaceView({
  token,
  projectId,
  currentUserId,
  unitSystem,
  language = "en",
  onBack,
}: ProjectWorkspaceViewProps) {
  const [project, setProject] = useState<Project | null>(null);
  const [parcels, setParcels] = useState<Parcel[]>([]);
  const [layouts, setLayouts] = useState<LayoutSummary[]>([]);
  const [members, setMembers] = useState<ProjectMember[]>([]);
  const [owners, setOwners] = useState<Owner[]>([]);
  const [requirementAnalysis, setRequirementAnalysis] = useState<RequirementAnalysis | null>(null);
  const [constraints, setConstraints] = useState<LayoutConstraint[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const { language: contextLanguage, t } = useI18n();
  const activeLanguage = language ?? contextLanguage;
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("parcels");
  const [assistantOpen, setAssistantOpen] = useState(false);

  // Settings form state
  const [editName, setEditName] = useState("");
  const [editStatus, setEditStatus] = useState<ProjectStatus>("draft");
  const [editMode, setEditMode] = useState<AllocationMode>("equal_area");
  const [editPolicy, setEditPolicy] = useState<SharedAreaPolicy>("deduct_shared_first");
  const [savingProject, setSavingProject] = useState(false);
  const [saveNotice, setSaveNotice] = useState<string | null>(null);

  const loadWorkspace = useCallback(async () => {
    setError(null);
    try {
      const [proj, parcs, lays, mems, own, reqAnalysis, consts, events] = await Promise.all([
        getProject(token, projectId),
        listParcels(token, projectId),
        listLayouts(token, projectId),
        listMembers(token, projectId),
        listOwners(token, projectId),
        getRequirementAnalysis(token, projectId),
        listConstraints(token, projectId),
        listAuditEvents(token, projectId),
      ]);
      setProject(proj);
      setParcels(parcs);
      setLayouts(lays);
      setMembers(mems);
      setOwners(own);
      setRequirementAnalysis(reqAnalysis);
      setConstraints(consts);
      setAuditEvents(events);

      setEditName(proj.name);
      setEditStatus(proj.status);
      setEditMode(proj.allocation_mode);
      setEditPolicy(proj.shared_area_policy);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load project workspace.");
    } finally {
      setLoading(false);
    }
  }, [token, projectId]);

  useEffect(() => {
    setLoading(true);
    void loadWorkspace();
  }, [loadWorkspace]);

  async function handleSaveProjectSettings(event: FormEvent) {
    event.preventDefault();
    if (!project) return;
    setSavingProject(true);
    setSaveNotice(null);
    setError(null);
    try {
      await updateProject(token, project.id, {
        name: editName,
        status: editStatus,
        allocation_mode: editMode,
        shared_area_policy: editPolicy,
      });
      setSaveNotice(t("workspace.savedNotice"));
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update project.");
    } finally {
      setSavingProject(false);
    }
  }

  if (loading) {
    return (
      <div className="mx-auto max-w-7xl px-6 py-10 text-center text-sm text-slate-600">
        {t("workspace.loadingWorkspace")}
      </div>
    );
  }

  if (!project) {
    return (
      <div className="mx-auto max-w-4xl space-y-4 px-6 py-10">
        <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          {error ?? t("workspace.loadErrorTitle")}
        </div>
        <button
          type="button"
          onClick={onBack}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-700"
        >
          {t("workspace.backBtn")}
        </button>
      </div>
    );
  }

  const isOwner = project.current_user_role === "project_owner";
  const shareTotal = owners.reduce((acc, o) => acc + (o.ownership_share ?? 0), 0);
  const missingShareOwners = owners.filter((o) => o.ownership_share === null);
  const hardPrefCount = owners.reduce(
    (acc, o) => acc + o.current_preferences.filter((p) => p.is_hard_constraint).length,
    0,
  );
  const softPrefCount = owners.reduce(
    (acc, o) => acc + o.current_preferences.filter((p) => !p.is_hard_constraint).length,
    0,
  );

  return (
    <div className="mx-auto max-w-7xl space-y-5 px-6 py-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-4">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onBack}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            {t("workspace.backToDashboard")}
          </button>
          <div>
            <div className="flex items-center gap-2.5">
              <h2 className="text-lg font-semibold text-slate-900">{project.name}</h2>
              <StatusBadge status={project.status} />
            </div>
            <p className="text-xs text-slate-500">
              {project.location || t("dashboard.locationUnset")} • {t("workspace.rolePrefix")}{" "}
              {getRoleLabel(project.current_user_role, t)}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs text-emerald-900">
            Smart Division (22 Languages · Phase 1–8)
          </div>
          <button
            type="button"
            onClick={() => setAssistantOpen((prev) => !prev)}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
              assistantOpen
                ? "border-slate-900 bg-slate-900 text-white"
                : "border-slate-300 bg-white text-slate-800 hover:bg-slate-50"
            }`}
          >
            {assistantOpen ? t("workspace.hideAssistant") : t("workspace.openAssistant")}
          </button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left column: Project controls & module rollout */}
        <aside className="space-y-4 lg:col-span-3">
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <h3 className="text-sm font-semibold text-slate-900">{t("workspace.overviewTitle")}</h3>
            {saveNotice && (
              <p className="mt-2 rounded bg-emerald-50 px-2 py-1 text-xs text-emerald-800">
                {saveNotice}
              </p>
            )}
            {isOwner ? (
              <form onSubmit={(e) => void handleSaveProjectSettings(e)} className="mt-3 space-y-3">
                <div>
                  <label htmlFor="ws-name" className="block text-xs font-medium text-slate-700">
                    Project name
                  </label>
                  <input
                    id="ws-name"
                    type="text"
                    required
                    value={editName}
                    onChange={(e) => setEditName(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                  />
                </div>
                <div>
                  <label htmlFor="ws-status" className="block text-xs font-medium text-slate-700">
                    Workflow status
                  </label>
                  <select
                    id="ws-status"
                    value={editStatus}
                    onChange={(e) => setEditStatus(e.target.value as ProjectStatus)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                  >
                    <option value="draft">{t("enums.projectStatus.draft")}</option>
                    <option value="collecting_requirements">{t("enums.projectStatus.collecting_requirements")}</option>
                    <option value="under_review">{t("enums.projectStatus.under_review")}</option>
                    <option value="changes_requested">{t("enums.projectStatus.changes_requested")}</option>
                    <option value="archived">{t("enums.projectStatus.archived")}</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="ws-mode" className="block text-xs font-medium text-slate-700">
                    {t("workspace.allocationField")}
                  </label>
                  <select
                    id="ws-mode"
                    value={editMode}
                    onChange={(e) => setEditMode(e.target.value as AllocationMode)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                  >
                    {Object.entries(ALLOCATION_MODE_LABELS).map(([val]) => (
                      <option key={val} value={val}>
                        {getAllocationModeLabel(val as AllocationMode, t)}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="ws-policy" className="block text-xs font-medium text-slate-700">
                    {t("workspace.sharedPolicyField")}
                  </label>
                  <select
                    id="ws-policy"
                    value={editPolicy}
                    onChange={(e) => setEditPolicy(e.target.value as SharedAreaPolicy)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                  >
                    {Object.entries(SHARED_POLICY_LABELS).map(([val]) => (
                      <option key={val} value={val}>
                        {getSharedPolicyLabel(val as SharedAreaPolicy, t)}
                      </option>
                    ))}
                  </select>
                </div>
                <button
                  type="submit"
                  disabled={savingProject}
                  className="w-full rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                >
                  {savingProject ? t("workspace.savingSettingsBtn") : t("workspace.saveSettingsBtn")}
                </button>
              </form>
            ) : (
              <dl className="mt-3 space-y-2 text-xs">
                <div>
                  <dt className="text-slate-500">{t("workspace.allocationField")}</dt>
                  <dd className="font-medium text-slate-800">
                    {getAllocationModeLabel(project.allocation_mode, t)}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-500">{t("workspace.sharedPolicyField")}</dt>
                  <dd className="font-medium text-slate-800">
                    {getSharedPolicyLabel(project.shared_area_policy, t)}
                  </dd>
                </div>
              </dl>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Upcoming Modules
            </h3>
            <ul className="mt-2 space-y-2 text-xs text-slate-600">
              <li className="flex justify-between">
                <span>GeoJSON Parcel Map</span>
                <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-700">
                  Active
                </span>
              </li>
              <li className="flex justify-between">
                <span>Subdivision Engine</span>
                <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-700">
                  Active
                </span>
              </li>
              <li className="flex justify-between">
                <span>Fairness & Voting</span>
                <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-700">
                  Active
                </span>
              </li>
              <li className="flex justify-between">
                <span>AI Planning Assistant</span>
                <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-700">
                  Active
                </span>
              </li>
              <li className="flex justify-between">
                <span>2D CAD Editor & PDF/DXF</span>
                <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-700">
                  Active
                </span>
              </li>
              <li className="flex justify-between">
                <span>3D Twin &amp; Concepts</span>
                <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-700">
                  Active
                </span>
              </li>
              <li className="flex justify-between">
                <span>Planning Rules (Sourced)</span>
                <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-700">
                  Active
                </span>
              </li>
            </ul>
          </div>
        </aside>

        {/* Center column: Owners, Members, Constraints, Audit */}
        <section className="space-y-4 lg:col-span-6">
          <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2">
            {(
              [
                ["parcels", t("workspace.tabParcels", { count: parcels.length })],
                ["layouts", t("workspace.tabLayouts", { count: layouts.length })],
                ["concepts", t("workspace.tabConcepts")],
                ["rules", t("workspace.tabRules")],
                ["compare", t("workspace.tabCompare")],
                ["owners", t("workspace.tabOwners", { count: owners.length })],
                ["members", t("workspace.tabMembers", { count: members.length })],
                ["constraints", t("workspace.tabConstraints", { count: constraints.length })],
                ["audit", t("workspace.tabAudit", { count: auditEvents.length })],
              ] as const
            ).map(([tabKey, label]) => (
              <button
                key={tabKey}
                type="button"
                onClick={() => setActiveTab(tabKey)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  activeTab === tabKey
                    ? "bg-slate-900 text-white"
                    : "bg-white text-slate-700 hover:bg-slate-100"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {activeTab === "concepts" && (
            <DevelopmentConceptsTab
              token={token}
              currentUserRole={project.current_user_role}
              projectCurrency={project.currency}
              unitSystem={unitSystem}
              parcels={parcels}
              layouts={layouts}
            />
          )}

          {activeTab === "rules" && (
            <PlanningRulesTab
              token={token}
              projectId={project.id}
              currentUserRole={project.current_user_role}
              onRefresh={loadWorkspace}
            />
          )}

          {activeTab === "compare" && (
            <CompareVoteTab
              token={token}
              projectId={project.id}
              currentUserId={currentUserId}
              currentUserRole={project.current_user_role}
              unitSystem={unitSystem}
              layouts={layouts}
              members={members}
              onRefresh={loadWorkspace}
            />
          )}

          {activeTab === "layouts" && (
            <LayoutsTab
              token={token}
              projectId={project.id}
              currentUserRole={project.current_user_role}
              unitSystem={unitSystem}
              defaultMode={project.allocation_mode}
              defaultPolicy={project.shared_area_policy}
              parcels={parcels}
              owners={owners}
              layouts={layouts}
              onRefresh={loadWorkspace}
            />
          )}

          {activeTab === "parcels" && (
            <ParcelsTab
              token={token}
              projectId={project.id}
              currentUserRole={project.current_user_role}
              unitSystem={unitSystem}
              language={activeLanguage}
              parcels={parcels}
              onRefresh={loadWorkspace}
            />
          )}

          {activeTab === "owners" && (
            <OwnersTab
              token={token}
              projectId={project.id}
              currentUserId={currentUserId}
              currentUserRole={project.current_user_role}
              unitSystem={unitSystem}
              owners={owners}
              members={members}
              requirementAnalysis={requirementAnalysis}
              onRefresh={loadWorkspace}
            />
          )}

          {activeTab === "members" && (
            <MembersTab
              token={token}
              projectId={project.id}
              currentUserId={currentUserId}
              currentUserRole={project.current_user_role}
              members={members}
              onRefresh={loadWorkspace}
            />
          )}

          {activeTab === "constraints" && (
            <ConstraintsTab
              token={token}
              projectId={project.id}
              currentUserRole={project.current_user_role}
              constraints={constraints}
              onRefresh={loadWorkspace}
            />
          )}

          {activeTab === "audit" && <AuditTab events={auditEvents} />}
        </section>

        {/* Right contextual summary & collapsible AI Assistant */}
        <aside className="space-y-4 lg:col-span-3">
          {assistantOpen && (
            <AssistantPanel
              token={token}
              projectId={project.id}
              layouts={layouts}
              onActionExecuted={loadWorkspace}
              onClose={() => setAssistantOpen(false)}
            />
          )}

          <div className="rounded-xl border border-slate-200 bg-white p-4 text-xs">
            <h3 className="text-sm font-semibold text-slate-900">Requirements Readiness</h3>
            <dl className="mt-3 space-y-2.5">
              <div>
                <dt className="text-slate-500">Surveyed Parcel Area (Verified)</dt>
                <dd className="font-semibold text-slate-900">
                  {parcels.some((p) => p.is_verified_geometry)
                    ? formatAreaFromSqm(
                        parcels
                          .filter((p) => p.is_verified_geometry)
                          .reduce((acc, p) => acc + p.area_sqm, 0),
                        unitSystem,
                      )
                    : "No verified GeoJSON yet"}
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">Estimated Area (Unverified)</dt>
                <dd className="font-semibold text-slate-900">
                  {formatAreaFromSqm(project.estimated_area_sqm, unitSystem)}
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">Total Recorded Shares</dt>
                <dd className="font-semibold text-slate-900">
                  {owners.length === 0
                    ? "No owners yet"
                    : `${shareTotal.toFixed(1)}% ${
                        Math.abs(shareTotal - 100) <= 0.01 && missingShareOwners.length === 0
                          ? "(complete)"
                          : "(incomplete / unallocated)"
                      }`}
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">Owner Rules Summary</dt>
                <dd className="font-medium text-slate-800">
                  {hardPrefCount} hard constraint(s) • {softPrefCount} soft preference(s)
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">Required Approvers (Phase 4 Voting)</dt>
                <dd className="font-semibold text-slate-900">
                  {project.required_approver_count} designated approver(s)
                </dd>
              </div>
            </dl>

            {project.allocation_mode === "ownership_share" && missingShareOwners.length > 0 && (
              <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-amber-900">
                Ownership-share mode is selected, but {missingShareOwners.length} owner(s) do not
                have an agreed share recorded yet.
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-slate-100 p-4 text-xs text-slate-600">
            {t("footer.disclaimer")}
          </div>
        </aside>
      </div>
    </div>
  );
}
