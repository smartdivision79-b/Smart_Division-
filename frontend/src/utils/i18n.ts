import { translateKey } from "../i18n/translator";
import { getLanguageMetadata, SUPPORTED_LANGUAGES, type AppLanguage } from "../i18n/languages";

export type { AppLanguage };

export interface UiCopy {
  step1Title: string;
  step1Desc: string;
  step2Title: string;
  step2Desc: string;
  step3Title: string;
  step3Desc: string;
  step4Title: string;
  step4Desc: string;
  step5Title: string;
  step5Desc: string;
  btnUseLocation: string;
  btnSearchVillage: string;
  btnSaveDraft: string;
  btnConfirmSave: string;
  btnSpeak: string;
  btnNext: string;
  btnBack: string;
  termSurveyTip: string;
  termCentsTip: string;
  termVerificationTip: string;
}

const WIZARD_KEYS: (keyof UiCopy)[] = [
  "step1Title",
  "step1Desc",
  "step2Title",
  "step2Desc",
  "step3Title",
  "step3Desc",
  "step4Title",
  "step4Desc",
  "step5Title",
  "step5Desc",
  "btnUseLocation",
  "btnSearchVillage",
  "btnSaveDraft",
  "btnConfirmSave",
  "btnSpeak",
  "btnNext",
  "btnBack",
  "termSurveyTip",
  "termCentsTip",
  "termVerificationTip",
];

export function getFarmerCopy(lang: AppLanguage): UiCopy {
  const copy = {} as UiCopy;
  for (const field of WIZARD_KEYS) {
    copy[field] = translateKey(lang, `wizard.${field}`);
  }
  return copy;
}

export const FARMER_COPY: Record<AppLanguage, UiCopy> = Object.fromEntries(
  SUPPORTED_LANGUAGES.map((meta) => [meta.code, getFarmerCopy(meta.code)]),
);

const REGISTRATION_STATUS_CLASS: Record<string, string> = {
  draft: "bg-slate-100 text-slate-700 border-slate-300",
  location_detected: "bg-sky-50 text-sky-800 border-sky-200",
  boundary_selected: "bg-indigo-50 text-indigo-800 border-indigo-200",
  documents_uploaded: "bg-teal-50 text-teal-800 border-teal-200",
  user_submitted: "bg-amber-50 text-amber-900 border-amber-200",
  pending_verification: "bg-orange-50 text-orange-800 border-orange-200",
  officially_verified: "bg-emerald-50 text-emerald-800 border-emerald-200",
};

export function getRegistrationStatusBadge(
  status: string | null | undefined,
  lang: AppLanguage,
): { label: string; cls: string } {
  const key = status && REGISTRATION_STATUS_CLASS[status] ? status : "draft";
  return {
    label: translateKey(lang, `enums.registrationStatus.${key}`),
    cls: REGISTRATION_STATUS_CLASS[key],
  };
}

export const REGISTRATION_STATUS_LABELS: Record<
  string,
  { en: string; te: string; cls: string }
> = Object.fromEntries(
  Object.entries(REGISTRATION_STATUS_CLASS).map(([key, cls]) => [
    key,
    {
      en: translateKey("en", `enums.registrationStatus.${key}`),
      te: translateKey("te", `enums.registrationStatus.${key}`),
      cls,
    },
  ]),
);

export function speakStepGuidance(text: string, lang: AppLanguage): boolean {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    return false;
  }
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    const meta = getLanguageMetadata(lang);
    utterance.lang = meta.speechLang;
    utterance.rate = 0.95;
    window.speechSynthesis.speak(utterance);
    return true;
  } catch {
    return false;
  }
}
