import { useI18n } from "../i18n/I18nContext";
import type { ProjectStatus } from "../types/api";
import { PROJECT_STATUS_META } from "../utils/units";

export function StatusBadge({ status }: { status: ProjectStatus }) {
  const { t } = useI18n();
  const meta = PROJECT_STATUS_META[status];
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${meta.badgeClass}`}
    >
      {t(`enums.projectStatus.${status}`, undefined, meta.label)}
    </span>
  );
}
