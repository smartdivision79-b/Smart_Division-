import { useEffect, useMemo, useRef, useState } from "react";
import { useI18n } from "../i18n/I18nContext";
import { filterLanguages } from "../i18n/languages";

export interface LanguageSelectorProps {
  className?: string;
  compact?: boolean;
  onSelectLanguage?: (code: string) => void;
}

export function LanguageSelector({
  className = "",
  compact = false,
  onSelectLanguage,
}: LanguageSelectorProps) {
  const { language, languageMeta, setLanguage, t } = useI18n();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  const matches = useMemo(() => filterLanguages(query), [query]);

  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => {
      searchInputRef.current?.focus();
    }, 10);

    function handleOutsideClick(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }

    function handleEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }

    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleEscape);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleEscape);
    };
  }, [open]);

  function handleSelect(code: string) {
    setLanguage(code);
    onSelectLanguage?.(code);
    setOpen(false);
    setQuery("");
  }

  return (
    <div ref={containerRef} className={`relative ${className}`}>
      <button
        type="button"
        aria-label={t("nav.languageSelectorLabel")}
        aria-expanded={open}
        aria-haspopup="listbox"
        data-testid="language-selector-trigger"
        onClick={() => setOpen((prev) => !prev)}
        className={`inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white font-medium text-slate-800 shadow-xs transition hover:border-slate-400 hover:bg-slate-50 ${
          compact ? "px-2.5 py-1.5 text-xs" : "px-3 py-1.5 text-xs"
        }`}
      >
        <span aria-hidden="true">🌐</span>
        <span>{languageMeta.nativeName}</span>
        {languageMeta.dir === "rtl" && (
          <span className="rounded bg-amber-100 px-1 py-0.5 text-[10px] font-semibold text-amber-800">
            {t("nav.rtlBadge")}
          </span>
        )}
        <span aria-hidden="true" className="text-[10px] text-slate-500">
          {open ? "▲" : "▼"}
        </span>
      </button>

      {open && (
        <div
          dir="ltr"
          className="absolute start-0 sm:start-auto sm:end-0 z-50 mt-1.5 w-72 max-w-[calc(100vw-2rem)] rounded-xl border border-slate-200 bg-white p-2 shadow-xl"
        >
          <div className="mb-2">
            <input
              ref={searchInputRef}
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("nav.searchLanguages")}
              aria-label={t("nav.searchLanguages")}
              data-testid="language-search-input"
              className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs text-slate-900 placeholder-slate-400 focus:border-emerald-500 focus:outline-none"
            />
          </div>

          <ul
            role="listbox"
            aria-label={t("nav.languageSelectorLabel")}
            className="max-h-64 space-y-0.5 overflow-y-auto pr-0.5"
          >
            {matches.length === 0 ? (
              <li className="px-2.5 py-2 text-xs text-slate-500">
                {t("nav.noLanguagesFound")}
              </li>
            ) : (
              matches.map((item) => {
                const isSelected = item.code === language;
                return (
                  <li key={item.code} role="option" aria-selected={isSelected}>
                    <button
                      type="button"
                      data-testid={`language-option-${item.code}`}
                      onClick={() => handleSelect(item.code)}
                      className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition ${
                        isSelected
                          ? "bg-emerald-50 font-semibold text-emerald-900 ring-1 ring-emerald-200"
                          : "text-slate-800 hover:bg-slate-100"
                      }`}
                    >
                      <span className="flex flex-col">
                        <span className="text-sm leading-tight">{item.nativeName}</span>
                        <span className="text-[11px] text-slate-500">{item.englishName}</span>
                      </span>
                      <span className="flex items-center gap-1.5">
                        {item.dir === "rtl" && (
                          <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                            {t("nav.rtlBadge")}
                          </span>
                        )}
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] uppercase text-slate-600">
                          {item.code}
                        </span>
                      </span>
                    </button>
                  </li>
                );
              })
            )}
          </ul>
        </div>
      )}
    </div>
  );
}
