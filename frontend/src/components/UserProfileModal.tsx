import { useEffect, useState, type FormEvent } from "react";
import { ApiError, updateUserProfile } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import { filterLanguages, normalizeLanguageCode } from "../i18n/languages";
import type { User } from "../types/api";

interface UserProfileModalProps {
  open: boolean;
  token: string;
  user: User;
  onClose: () => void;
  onUserUpdated: (updated: User) => void;
}

export function UserProfileModal({
  open,
  token,
  user,
  onClose,
  onUserUpdated,
}: UserProfileModalProps) {
  const { language, setLanguage, t } = useI18n();
  const [displayName, setDisplayName] = useState(user.display_name);
  const [selectedLang, setSelectedLang] = useState(() =>
    normalizeLanguageCode(user.preferred_language ?? language),
  );
  const [langSearch, setLangSearch] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (open) {
      setDisplayName(user.display_name);
      setSelectedLang(normalizeLanguageCode(user.preferred_language ?? language));
      setLangSearch("");
      setError(null);
      setSaved(false);
    }
  }, [open, user, language]);

  if (!open) return null;

  const filteredLanguages = filterLanguages(langSearch);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSaved(false);
    try {
      const updated = await updateUserProfile(token, {
        display_name: displayName.trim() || user.display_name,
        preferred_language: selectedLang,
      });
      const nextCode = normalizeLanguageCode(updated.preferred_language ?? selectedLang);
      setLanguage(nextCode);
      onUserUpdated(updated);
      setSaved(true);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError(t("auth.authFailedFallback"));
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="user-profile-modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs"
    >
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            <h2
              id="user-profile-modal-title"
              className="text-lg font-semibold text-slate-900"
            >
              {t("profile.title")}
            </h2>
            <p className="mt-1 text-xs text-slate-600">{t("profile.subtitle")}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            {t("profile.closeBtn")}
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                {t("profile.displayName")}
              </label>
              <input
                type="text"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                required
                minLength={2}
                maxLength={120}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                {t("profile.email")}
              </label>
              <input
                type="email"
                value={user.email}
                disabled
                className="w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-500"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              {t("profile.preferredLanguage")}
            </label>
            <input
              type="search"
              value={langSearch}
              onChange={(e) => setLangSearch(e.target.value)}
              placeholder={t("nav.searchLanguages")}
              aria-label={t("nav.searchLanguages")}
              className="mb-2 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-900 placeholder-slate-400 focus:border-emerald-500 focus:outline-none"
            />
            <div className="grid max-h-48 grid-cols-2 gap-1.5 overflow-y-auto rounded-xl border border-slate-200 bg-slate-50 p-2 sm:grid-cols-3">
              {filteredLanguages.length === 0 ? (
                <p className="col-span-full px-2 py-2 text-xs text-slate-500">
                  {t("nav.noLanguagesFound")}
                </p>
              ) : (
                filteredLanguages.map((item) => {
                  const active = selectedLang === item.code;
                  return (
                    <button
                      key={item.code}
                      type="button"
                      data-testid={`profile-lang-${item.code}`}
                      onClick={() => setSelectedLang(item.code)}
                      className={`flex flex-col items-start rounded-lg border px-2.5 py-1.5 text-left text-xs transition ${
                        active
                          ? "border-emerald-500 bg-emerald-50 font-semibold text-emerald-900"
                          : "border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
                      }`}
                    >
                      <span className="flex w-full items-center justify-between gap-1">
                        <span className="truncate text-sm">{item.nativeName}</span>
                        {item.dir === "rtl" && (
                          <span className="rounded bg-amber-100 px-1 text-[9px] font-semibold text-amber-800">
                            {t("nav.rtlBadge")}
                          </span>
                        )}
                      </span>
                      <span className="text-[10px] text-slate-500">{item.englishName}</span>
                    </button>
                  );
                })
              )}
            </div>
          </div>

          <p className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
            {t("profile.multiUserNote")}
          </p>

          {error && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
              {error}
            </div>
          )}

          {saved && (
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-800">
              {t("profile.savedNotice")}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              {t("profile.closeBtn")}
            </button>
            <button
              type="submit"
              disabled={saving}
              data-testid="save-profile-language-btn"
              className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              {saving ? t("profile.savingBtn") : t("profile.saveBtn")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
