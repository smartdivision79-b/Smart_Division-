import { useState, type FormEvent } from "react";
import { createConstraint, updateConstraint } from "../../api/client";
import { useI18n } from "../../i18n/I18nContext";
import type {
  ConstraintSeverity,
  ConstraintSource,
  LayoutConstraint,
  ProjectRole,
} from "../../types/api";
import { isTechnicalEditorRole } from "../../utils/units";

interface ConstraintsTabProps {
  token: string;
  projectId: string;
  currentUserRole: ProjectRole;
  constraints: LayoutConstraint[];
  onRefresh: () => Promise<void>;
}

export function ConstraintsTab({
  token,
  projectId,
  currentUserRole,
  constraints,
  onRefresh,
}: ConstraintsTabProps) {
  const { t } = useI18n();
  const canEdit = isTechnicalEditorRole(currentUserRole);

  const [type, setType] = useState("shared_road_reserve");
  const [paramValue, setParamValue] = useState('{"area_sqm": 600, "width_m": 6}');
  const [source, setSource] = useState<ConstraintSource>("user_defined");
  const [severity, setSeverity] = useState<ConstraintSeverity>("hard");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    setError(null);

    let parsedJson: Record<string, unknown>;
    try {
      parsedJson = JSON.parse(paramValue) as Record<string, unknown>;
      if (typeof parsedJson !== "object" || parsedJson === null || Array.isArray(parsedJson)) {
        throw new Error("Parameters must be a JSON object.");
      }
    } catch {
      setError('Parameters must be valid JSON object (e.g. {"area_sqm": 600}).');
      return;
    }

    setSubmitting(true);
    try {
      await createConstraint(token, projectId, {
        type,
        parameters_json: parsedJson,
        source,
        severity,
        enabled: true,
      });
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save constraint.");
    } finally {
      setSubmitting(false);
    }
  }

  async function toggleEnabled(constraint: LayoutConstraint) {
    setError(null);
    try {
      await updateConstraint(token, projectId, constraint.id, {
        enabled: !constraint.enabled,
      });
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to toggle constraint.");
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

      {canEdit && (
        <form
          onSubmit={(e) => void handleCreate(e)}
          className="rounded-xl border border-slate-200 bg-slate-50 p-4"
        >
          <h3 className="text-sm font-semibold text-slate-900">
            {t("workspaceModules.constraintsTitle")}
          </h3>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="const-type" className="block text-xs font-medium text-slate-700">
                Rule type
              </label>
              <select
                id="const-type"
                value={type}
                onChange={(e) => setType(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              >
                <option value="shared_road_reserve">Shared road / facility reserve</option>
                <option value="min_frontage_m">Minimum plot frontage (m)</option>
                <option value="min_plot_area_sqm">Minimum plot area (m²)</option>
                <option value="min_plot_width_m">Minimum plot width (m)</option>
                <option value="road_access_required">Direct road access required</option>
              </select>
            </div>

            <div>
              <label htmlFor="const-params" className="block text-xs font-medium text-slate-700">
                Parameters (JSON)
              </label>
              <input
                id="const-params"
                type="text"
                value={paramValue}
                onChange={(e) => setParamValue(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
              />
            </div>

            <div>
              <label htmlFor="const-source" className="block text-xs font-medium text-slate-700">
                Source provenance
              </label>
              <select
                id="const-source"
                value={source}
                onChange={(e) => setSource(e.target.value as ConstraintSource)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              >
                <option value="user_defined">User defined</option>
                <option value="rule_document">Sourced from rule document</option>
                <option value="professionally_verified">Professionally verified</option>
              </select>
            </div>

            <div>
              <label htmlFor="const-severity" className="block text-xs font-medium text-slate-700">
                Severity
              </label>
              <select
                id="const-severity"
                value={severity}
                onChange={(e) => setSeverity(e.target.value as ConstraintSeverity)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              >
                <option value="hard">Hard constraint (must pass)</option>
                <option value="review_required">Review required</option>
                <option value="soft">Soft preference</option>
              </select>
            </div>
          </div>
          <div className="mt-3 flex justify-end">
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {submitting ? "Adding..." : "+ Add Constraint"}
            </button>
          </div>
        </form>
      )}

      {constraints.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 p-8 text-center text-sm text-slate-600">
          No project constraints recorded yet.
        </div>
      ) : (
        <ul className="space-y-3">
          {constraints.map((c) => (
            <li
              key={c.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 text-sm"
            >
              <div>
                <p className="font-semibold text-slate-900">
                  {c.type}{" "}
                  <span className="ml-1 rounded bg-slate-100 px-2 py-0.5 text-xs font-normal text-slate-700">
                    {c.severity}
                  </span>
                  <span className="ml-1 rounded bg-slate-100 px-2 py-0.5 text-xs font-normal text-slate-700">
                    {c.source}
                  </span>
                </p>
                <p className="mt-1 font-mono text-xs text-slate-600">
                  {JSON.stringify(c.parameters_json)}
                </p>
              </div>
              {canEdit && (
                <button
                  type="button"
                  onClick={() => void toggleEnabled(c)}
                  className={`rounded-md border px-3 py-1 text-xs font-medium ${
                    c.enabled
                      ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                      : "border-slate-300 bg-slate-100 text-slate-600"
                  }`}
                >
                  {c.enabled ? "Enabled" : "Disabled"}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
