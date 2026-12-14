import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import {
  DEFAULT_LANGUAGE_CODE,
  getLanguageMetadata,
  normalizeLanguageCode,
  SUPPORTED_LANGUAGES,
  type LanguageMetadata,
  type TextDirection,
} from "./languages";
import { translateKey, translateListKey, type TranslationVars } from "./translator";

export interface I18nContextValue {
  language: string;
  languageMeta: LanguageMetadata;
  dir: TextDirection;
  isRtl: boolean;
  supportedLanguages: readonly LanguageMetadata[];
  setLanguage: (code: string) => void;
  t: (key: string, vars?: TranslationVars, fallback?: string) => string;
  tList: (key: string) => string[];
}

const DEFAULT_META = getLanguageMetadata(DEFAULT_LANGUAGE_CODE);

const FALLBACK_CONTEXT: I18nContextValue = {
  language: DEFAULT_LANGUAGE_CODE,
  languageMeta: DEFAULT_META,
  dir: "ltr",
  isRtl: false,
  supportedLanguages: SUPPORTED_LANGUAGES,
  setLanguage: () => {},
  t: (key, vars, fallback) => translateKey(DEFAULT_LANGUAGE_CODE, key, vars, fallback),
  tList: (key) => translateListKey(DEFAULT_LANGUAGE_CODE, key),
};

const I18nContext = createContext<I18nContextValue>(FALLBACK_CONTEXT);

export interface I18nProviderProps {
  language: string;
  onChangeLanguage?: (code: string) => void;
  children: React.ReactNode;
}

export function I18nProvider({ language, onChangeLanguage, children }: I18nProviderProps) {
  const [internalLanguage, setInternalLanguage] = useState<string>(() =>
    normalizeLanguageCode(language),
  );

  useEffect(() => {
    setInternalLanguage(normalizeLanguageCode(language));
  }, [language]);

  const activeLanguage = normalizeLanguageCode(internalLanguage);
  const languageMeta = useMemo(() => getLanguageMetadata(activeLanguage), [activeLanguage]);

  useEffect(() => {
    if (typeof document !== "undefined") {
      document.documentElement.lang = activeLanguage;
      document.documentElement.dir = languageMeta.dir;
    }
  }, [activeLanguage, languageMeta.dir]);

  const handleSetLanguage = useCallback(
    (nextCode: string) => {
      const normalized = normalizeLanguageCode(nextCode);
      setInternalLanguage(normalized);
      onChangeLanguage?.(normalized);
    },
    [onChangeLanguage],
  );

  const t = useCallback(
    (key: string, vars?: TranslationVars, fallback?: string) =>
      translateKey(activeLanguage, key, vars, fallback),
    [activeLanguage],
  );

  const tList = useCallback(
    (key: string) => translateListKey(activeLanguage, key),
    [activeLanguage],
  );

  const value = useMemo<I18nContextValue>(
    () => ({
      language: activeLanguage,
      languageMeta,
      dir: languageMeta.dir,
      isRtl: languageMeta.dir === "rtl",
      supportedLanguages: SUPPORTED_LANGUAGES,
      setLanguage: handleSetLanguage,
      t,
      tList,
    }),
    [activeLanguage, languageMeta, handleSetLanguage, t, tList],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useI18n(): I18nContextValue {
  return useContext(I18nContext);
}
