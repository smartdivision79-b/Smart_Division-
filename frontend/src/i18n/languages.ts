export type TextDirection = "ltr" | "rtl";

export interface LanguageMetadata {
  code: string;
  englishName: string;
  nativeName: string;
  dir: TextDirection;
  speechLang: string;
}

export const DEFAULT_LANGUAGE_CODE = "en";

/**
 * Central registry of all 22 supported platform languages.
 * Adding another language only requires adding a `<code >.json` catalog in `./locales/`
 * and appending its entry below.
 */
export const SUPPORTED_LANGUAGES: readonly LanguageMetadata[] = [
  { code: "en", englishName: "English", nativeName: "English", dir: "ltr", speechLang: "en-IN" },
  { code: "te", englishName: "Telugu", nativeName: "తెలుగు", dir: "ltr", speechLang: "te-IN" },
  { code: "hi", englishName: "Hindi", nativeName: "हिन्दी", dir: "ltr", speechLang: "hi-IN" },
  { code: "ta", englishName: "Tamil", nativeName: "தமிழ்", dir: "ltr", speechLang: "ta-IN" },
  { code: "kn", englishName: "Kannada", nativeName: "ಕನ್ನಡ", dir: "ltr", speechLang: "kn-IN" },
  { code: "ml", englishName: "Malayalam", nativeName: "മലയാളം", dir: "ltr", speechLang: "ml-IN" },
  { code: "bn", englishName: "Bengali", nativeName: "বাংলা", dir: "ltr", speechLang: "bn-IN" },
  { code: "mr", englishName: "Marathi", nativeName: "मराठी", dir: "ltr", speechLang: "mr-IN" },
  { code: "gu", englishName: "Gujarati", nativeName: "ગુજરાતી", dir: "ltr", speechLang: "gu-IN" },
  { code: "pa", englishName: "Punjabi", nativeName: "ਪੰਜਾਬੀ", dir: "ltr", speechLang: "pa-IN" },
  { code: "or", englishName: "Odia", nativeName: "ଓଡ଼ିଆ", dir: "ltr", speechLang: "or-IN" },
  { code: "as", englishName: "Assamese", nativeName: "অসমীয়া", dir: "ltr", speechLang: "as-IN" },
  { code: "sa", englishName: "Sanskrit", nativeName: "संस्कृतम्", dir: "ltr", speechLang: "sa-IN" },
  { code: "ur", englishName: "Urdu", nativeName: "اردو", dir: "rtl", speechLang: "ur-PK" },
  { code: "es", englishName: "Spanish", nativeName: "Español", dir: "ltr", speechLang: "es-ES" },
  { code: "fr", englishName: "French", nativeName: "Français", dir: "ltr", speechLang: "fr-FR" },
  { code: "de", englishName: "German", nativeName: "Deutsch", dir: "ltr", speechLang: "de-DE" },
  { code: "zh", englishName: "Chinese", nativeName: "中文", dir: "ltr", speechLang: "zh-CN" },
  { code: "ja", englishName: "Japanese", nativeName: "日本語", dir: "ltr", speechLang: "ja-JP" },
  { code: "ar", englishName: "Arabic", nativeName: "العربية", dir: "rtl", speechLang: "ar-SA" },
  { code: "pt", englishName: "Portuguese", nativeName: "Português", dir: "ltr", speechLang: "pt-PT" },
  { code: "ru", englishName: "Russian", nativeName: "Русский", dir: "ltr", speechLang: "ru-RU" },
] as const;

export type AppLanguage = string;

const LANGUAGE_MAP = new Map<string, LanguageMetadata>(
  SUPPORTED_LANGUAGES.map((item) => [item.code, item]),
);

export function normalizeLanguageCode(code: string | null | undefined): string {
  if (!code) return DEFAULT_LANGUAGE_CODE;
  const cleaned = code.trim().toLowerCase().replace("_", "-");
  const base = cleaned.split("-")[0] ?? "";
  return LANGUAGE_MAP.has(base) ? base : DEFAULT_LANGUAGE_CODE;
}

export function getLanguageMetadata(code: string | null | undefined): LanguageMetadata {
  const norm = normalizeLanguageCode(code);
  return LANGUAGE_MAP.get(norm) ?? SUPPORTED_LANGUAGES[0];
}

export function filterLanguages(query: string): LanguageMetadata[] {
  const needle = query.trim().toLowerCase();
  if (!needle) return [...SUPPORTED_LANGUAGES];
  return SUPPORTED_LANGUAGES.filter(
    (lang) =>
      lang.nativeName.toLowerCase().includes(needle) ||
      lang.englishName.toLowerCase().includes(needle) ||
      lang.code.toLowerCase().includes(needle),
  );
}
