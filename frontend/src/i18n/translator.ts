import {
  DEFAULT_LANGUAGE_CODE,
  normalizeLanguageCode,
} from "./languages";

import arCatalog from "./locales/ar.json";
import asCatalog from "./locales/as.json";
import bnCatalog from "./locales/bn.json";
import deCatalog from "./locales/de.json";
import enCatalog from "./locales/en.json";
import esCatalog from "./locales/es.json";
import frCatalog from "./locales/fr.json";
import guCatalog from "./locales/gu.json";
import hiCatalog from "./locales/hi.json";
import jaCatalog from "./locales/ja.json";
import knCatalog from "./locales/kn.json";
import mlCatalog from "./locales/ml.json";
import mrCatalog from "./locales/mr.json";
import orCatalog from "./locales/or.json";
import paCatalog from "./locales/pa.json";
import ptCatalog from "./locales/pt.json";
import ruCatalog from "./locales/ru.json";
import saCatalog from "./locales/sa.json";
import taCatalog from "./locales/ta.json";
import teCatalog from "./locales/te.json";
import urCatalog from "./locales/ur.json";
import zhCatalog from "./locales/zh.json";

export type TranslationCatalog = Record<string, unknown>;
export type TranslationVars = Record<string, string | number>;

export const LOCALE_CATALOGS: Record<string, TranslationCatalog> = {
  en: enCatalog,
  te: teCatalog,
  hi: hiCatalog,
  ta: taCatalog,
  kn: knCatalog,
  ml: mlCatalog,
  bn: bnCatalog,
  mr: mrCatalog,
  gu: guCatalog,
  pa: paCatalog,
  or: orCatalog,
  as: asCatalog,
  sa: saCatalog,
  ur: urCatalog,
  es: esCatalog,
  fr: frCatalog,
  de: deCatalog,
  zh: zhCatalog,
  ja: jaCatalog,
  ar: arCatalog,
  pt: ptCatalog,
  ru: ruCatalog,
};

function resolveNestedValue(catalog: TranslationCatalog | undefined, key: string): unknown {
  if (!catalog || !key) return undefined;
  const parts = key.split(".");
  let current: unknown = catalog;
  for (const part of parts) {
    if (current && typeof current === "object" && part in (current as Record<string, unknown>)) {
      current = (current as Record<string, unknown>)[part];
    } else {
      return undefined;
    }
  }
  return current;
}

function interpolate(template: string, vars?: TranslationVars): string {
  if (!vars) return template;
  return template.replace(/\{\{(\w+)\}\}/g, (_match, name: string) => {
    if (Object.prototype.hasOwnProperty.call(vars, name)) {
      return String(vars[name]);
    }
    return `{{${name}}}`;
  });
}

export function translateKey(
  language: string,
  key: string,
  vars?: TranslationVars,
  fallback?: string,
  customCatalogs?: Record<string, TranslationCatalog>,
): string {
  const normalized = normalizeLanguageCode(language);
  const catalogs = customCatalogs ?? LOCALE_CATALOGS;
  const activeCatalog = catalogs[normalized];
  const raw = resolveNestedValue(activeCatalog, key);
  if (typeof raw === "string" && raw.trim().length > 0) {
    return interpolate(raw, vars);
  }
  const enRaw = resolveNestedValue(catalogs[DEFAULT_LANGUAGE_CODE], key);
  if (typeof enRaw === "string" && enRaw.trim().length > 0) {
    return interpolate(enRaw, vars);
  }
  return fallback ? interpolate(fallback, vars) : key;
}

export function translateListKey(
  language: string,
  key: string,
  customCatalogs?: Record<string, TranslationCatalog>,
): string[] {
  const normalized = normalizeLanguageCode(language);
  const catalogs = customCatalogs ?? LOCALE_CATALOGS;
  const raw = resolveNestedValue(catalogs[normalized], key);
  if (Array.isArray(raw) && raw.every((item) => typeof item === "string") && raw.length > 0) {
    return raw as string[];
  }
  const enRaw = resolveNestedValue(catalogs[DEFAULT_LANGUAGE_CODE], key);
  if (Array.isArray(enRaw) && enRaw.every((item) => typeof item === "string")) {
    return enRaw as string[];
  }
  return [];
}
