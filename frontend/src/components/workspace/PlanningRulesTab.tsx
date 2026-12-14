import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  getProjectRules,
  promoteRuleToConstraint,
  uploadRuleSource,
} from "../../api/client";
import { useI18n } from "../../i18n/I18nContext";
import type { ProjectRole, RulesOverviewResponse } from "../../types/api";
import { isTechnicalEditorRole } from "../../utils/units";

interface PlanningRulesTabProps {
  token: string;
  projectId: string;
  currentUserRole: ProjectRole;
  onRefresh: () => Promise<void>;
}

const PROVENANCE_BADGES: Record<string, { label: string; cls: string }> = {
  verified_rule_text: {
    label: "Verbatim Rule Text",
    cls: "bg-emerald-50 text-emerald-800 border-emerald-200",
  },
  ai_interpretation: {
    label: "Parser / AI Interpretation",
    cls: "bg-sky-50 text-sky-800 border-sky-200",
  },
  conflicting_source: {
    label: "Conflicting Sources",
    cls: "bg-rose-50 text-rose-800 border-rose-200",
  },
  missing_source: {
    label: "Missing / Unparsed Source",
    cls: "bg-amber-50 text-amber-800 border-amber-200",
  },
};

export function PlanningRulesTab({
  token,
  projectId,
  currentUserRole,
  onRefresh,
}: PlanningRulesTabProps) {
  const { t } = useI18n();
  const canEdit = isTechnicalEditorRole(currentUserRole);

  const [overview, setOverview] = useState<RulesOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [promotingId, setPromotingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [jurisdiction, setJurisdiction] = useState("Municipal Planning District");
  const [title, setTitle] = useState("Residential Subdivision Bylaw");
  const [authority, setAuthority] = useState("City Planning Office");
  const [effectiveDate, setEffectiveDate] = useState("2025-04-01");
  const [rawText, setRawText] = useState(
    "Section 4.1: Minimum access road width 6.0 m.\nSection 4.2: Minimum plot area 450 m2.\nSection 4.3: Zoning permits low-density residential plots subject to formal municipal approval.",
  );

  const loadRules = useCallback(async () => {
    setError(null);
    try {
      const data = await getProjectRules(token, projectId);
      setOverview(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load planning rules.");
    } finally {
      setLoading(false);
    }
  }, [token, projectId]);

  useEffect(() => {
    void loadRules();
  }, [loadRules]);

  async function handleUploadSource(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const next = await uploadRuleSource(token, projectId, {
        jurisdiction: jurisdiction.trim(),
        title: title.trim(),
        authority: authority.trim(),
        effective_date: effectiveDate.trim() || null,
        raw_text: rawText,
      });
      setOverview(next);
      setNotice("Regulation text stored and extracted with exact section citations.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to register regulation source.");
    } finally {
      setSaving(false);
    }
  }

  async function handlePromote(ruleId: string) {
    setPromotingId(ruleId);
    setError(null);
    setNotice(null);
    try {
      const constraint = await promoteRuleToConstraint(token, projectId, ruleId);
      setNotice(`Promoted cited provision into hard constraint (${constraint.type}).`);
      await Promise.all([loadRules(), onRefresh()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not promote rule to constraint.");
    } finally {
      setPromotingId(null);
    }
  }

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
        {overview?.statutory_disclaimer ??
          "Extracted rules reflect only sourced documents added here. Smart Division never claims official municipal compliance or statutory subdivision approval."}
      </div>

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

      {canEdit && (
        <form
          onSubmit={(e) => void handleUploadSource(e)}
          className="space-y-3 rounded-xl border border-slate-200 bg-white p-4"
        >
          <h3 className="text-sm font-semibold text-slate-900">
            {t("workspaceModules.rulesTitle")}
          </h3>
          <div className="grid gap-2.5 sm:grid-cols-2">
            <div>
              <label htmlFor="rule-jur" className="block text-[11px] font-medium text-slate-700">
                Jurisdiction
              </label>
              <input
                id="rule-jur"
                type="text"
                required
                value={jurisdiction}
                onChange={(e) => setJurisdiction(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1 text-xs"
              />
            </div>
            <div>
              <label htmlFor="rule-title" className="block text-[11px] font-medium text-slate-700">
                Document title
              </label>
              <input
                id="rule-title"
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1 text-xs"
              />
            </div>
            <div>
              <label htmlFor="rule-auth" className="block text-[11px] font-medium text-slate-700">
                Issuing authority
              </label>
              <input
                id="rule-auth"
                type="text"
                value={authority}
                onChange={(e) => setAuthority(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1 text-xs"
              />
            </div>
            <div>
              <label htmlFor="rule-eff" className="block text-[11px] font-medium text-slate-700">
                Effective date
              </label>
              <input
                id="rule-eff"
                type="text"
                value={effectiveDate}
                onChange={(e) => setEffectiveDate(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1 text-xs"
              />
            </div>
          </div>

          <div>
            <label htmlFor="rule-text" className="block text-[11px] font-medium text-slate-700">
              Regulation text with section / clause citations
            </label>
            <textarea
              id="rule-text"
              rows={4}
              required
              value={rawText}
              onChange={(e) => setRawText(e.target.value)}
              className="mt-1 w-full rounded border border-slate-300 p-2 font-mono text-xs"
            />
          </div>
          <button
            type="submit"
            disabled={saving}
            className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
          >
            {saving ? "Extracting Citations..." : "Save Source & Extract Provisions"}
          </button>
        </form>
      )}

      {loading ? (
        <div className="p-4 text-center text-xs text-slate-500">Loading sourced rules...</div>
      ) : (
        overview && (
          <div className="space-y-4">
            {overview.missing_categories.length > 0 && (
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                <strong>Missing rule categories not present in uploaded sources:</strong>{" "}
                {overview.missing_categories.join(", ")}
              </div>
            )}

            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <h4 className="text-sm font-semibold text-slate-900">
                Cited Provisions ({overview.rules.length}) — Conflicts Detected:{" "}
                {overview.conflicts_detected}
              </h4>
              {overview.rules.length === 0 ? (
                <p className="mt-2 text-xs text-slate-500">
                  No regulation sources uploaded yet. Add a bylaw document above.
                </p>
              ) : (
                <ul className="mt-3 space-y-2.5 text-xs">
                  {overview.rules.map((r) => {
                    const badge =
                      PROVENANCE_BADGES[r.provenance_status] ?? PROVENANCE_BADGES.verified_rule_text;
                    const promotable =
                      canEdit &&
                      !r.applied_constraint_id &&
                      r.provenance_status === "verified_rule_text" &&
                      ["min_plot_area_sqm", "min_plot_frontage_m", "min_road_width_m"].includes(
                        r.rule_category,
                      );
                    return (
                      <li key={r.id} className="space-y-1.5 rounded-lg border border-slate-200 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-slate-900">
                            {r.source_title} • {r.section_citation} ({r.rule_category})
                          </span>
                          <span
                            className={`rounded border px-2 py-0.5 text-[10px] font-medium ${badge.cls}`}
                          >
                            {badge.label}
                          </span>
                        </div>
                        <p className="text-[11px] text-slate-500">
                          Jurisdiction: {r.jurisdiction} • Effective:{" "}
                          {r.effective_date ?? "Unspecified"}
                        </p>
                        <blockquote className="border-l-2 border-slate-300 pl-2 text-slate-800">
                          &ldquo;{r.extracted_text}&rdquo;
                        </blockquote>
                        <p className="text-[11px] italic text-slate-600">
                          {r.interpretation_note}
                        </p>
                        {r.conflict_details && (
                          <p className="font-medium text-rose-700">{r.conflict_details}</p>
                        )}
                        {r.applied_constraint_id && (
                          <span className="inline-block rounded bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
                            Applied as LayoutConstraint
                          </span>
                        )}
                        {promotable && (
                          <button
                            type="button"
                            disabled={promotingId === r.id}
                            onClick={() => void handlePromote(r.id)}
                            className="rounded border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-800 hover:bg-slate-50"
                          >
                            {promotingId === r.id ? "Applying..." : "Apply to Hard Constraints"}
                          </button>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>
        )
      )}
    </div>
  );
}
