import { useI18n } from "../../i18n/I18nContext";
import type { AuditEvent } from "../../types/api";

export function AuditTab({ events }: { events: AuditEvent[] }) {
  const { t } = useI18n();
  if (events.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 p-8 text-center text-sm text-slate-600">
        No audit events recorded yet.
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <h3 className="text-sm font-semibold text-slate-900">{t("workspaceModules.auditTitle")}</h3>
      <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
      {events.map((ev) => (
        <li key={ev.id} className="p-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-slate-900">
              {ev.event_type} ({ev.object_type})
            </span>
            <span className="text-slate-500">
              {ev.actor_display_name} • {new Date(ev.timestamp).toLocaleString()}
            </span>
          </div>
          {ev.after_json && (
            <pre dir="ltr" className="mt-2 overflow-x-auto rounded bg-slate-50 p-2 text-[11px] text-slate-700">
              {JSON.stringify(ev.after_json, null, 2)}
            </pre>
          )}
        </li>
      ))}
      </ul>
    </div>
  );
}
