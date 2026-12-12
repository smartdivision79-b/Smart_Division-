export type AppLanguage = "en" | "te";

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

export const FARMER_COPY: Record<AppLanguage, UiCopy> = {
  en: {
    step1Title: "STEP 1 — Find your land",
    step1Desc:
      "Start with your current GPS location or search your village/place name. Manual entry is always available.",
    step2Title: "STEP 2 — Select your land & features",
    step2Desc:
      "Draw your boundary on satellite map (recommended), mark wells/roads on the map, enter manual dimensions, or search by place/survey reference.",
    step3Title: "STEP 3 — Add details (Optional)",
    step3Desc:
      "Confirm village, district, survey number if known, land category, water/soil info, and optional land photos/documents.",
    step4Title: "STEP 4 — Review",
    step4Desc:
      "Check your boundary, area in acres/cents/metres, location hierarchy, and placed land features before saving.",
    step5Title: "STEP 5 — Save & Export",
    step5Desc:
      "Save as an unfinished draft to continue later, or submit your planning record and download PDF/GeoJSON summaries.",
    btnUseLocation: "Use My Location (GPS)",
    btnSearchVillage: "Search My Village",
    btnSaveDraft: "Save as Draft",
    btnConfirmSave: "Confirm & Save Land",
    btnSpeak: "Read Step Aloud",
    btnNext: "Next Step →",
    btnBack: "← Back",
    termSurveyTip: "Survey No.: Village land parcel ID from your patta/passbook (optional if unknown).",
    termCentsTip: "1 Acre = 100 Cents = 4,840 Sq. Yards = 4,046.86 Sq. Metres.",
    termVerificationTip:
      "Note: User-drawn boundaries help with planning only and are NOT official government surveys or title deeds.",
  },
  te: {
    step1Title: "దశ 1 — మీ భూమిని కనుగొనండి",
    step1Desc:
      "మీ ప్రస్తుత GPS లొకేషన్‌ను ఉపయోగించండి లేదా మీ గ్రామం పేరు ద్వారా వెతకండి.",
    step2Title: "దశ 2 — భూమి సరిహద్దు & ఫీచర్లను ఎంచుకోండి",
    step2Desc:
      "శాటిలైట్ మ్యాప్‌లో సరిహద్దు గీయండి, బోర్‌వెల్/రోడ్డు వంటివి గుర్తించండి లేదా కొలతలు నమోదు చేయండి.",
    step3Title: "దశ 3 — భూమి వివరాలు (ఐచ్ఛికం)",
    step3Desc:
      "గ్రామం, మండలం, జిల్లా, తెలిస్తే సర్వే నంబర్, భూమి రకం, నీటి వనరులు మరియు ఫోటోలు జోడించండి.",
    step4Title: "దశ 4 — వివరాలను సరిచూడండి",
    step4Desc:
      "సేవ్ చేసే ముందు భూమి ఆకారం, ఎకరాలు/సెంట్లు/చదరపు మీటర్ల విస్తీర్ణం మరియు గ్రామం వివరాలు పరిశీలించండి.",
    step5Title: "దశ 5 — సేవ్ & డౌన్‌లోడ్",
    step5Desc:
      "తర్వాత పూర్తి చేయడానికి డ్రాఫ్ట్‌గా సేవ్ చేయండి లేదా నిర్ధారించి PDF / GeoJSON నివేదిక పొందండి.",
    btnUseLocation: "నా లొకేషన్ ఉపయోగించండి",
    btnSearchVillage: "నా గ్రామం వెతకండి",
    btnSaveDraft: "డ్రాఫ్ట్‌గా సేవ్ చేయండి",
    btnConfirmSave: "నిర్ధారించి సేవ్ చేయండి",
    btnSpeak: "సూచన వినండి",
    btnNext: "తర్వాతి దశ →",
    btnBack: "← వెనుకకు",
    termSurveyTip: "సర్వే నంబర్: మీ పట్టాదార్ పాస్‌బుక్‌లో ఉండే భూమి నంబర్ (తెలియకపోతే వదిలేయవచ్చు).",
    termCentsTip: "1 ఎకరం = 100 సెంట్లు = 4,840 గజాలు = 4,046.86 చ.మీ.",
    termVerificationTip:
      "గమనిక: మీరు గీసిన సరిహద్దులు ప్రాథమిక ప్రణాళిక కోసం మాత్రమే; ఇవి అధికారిక ప్రభుత్వ సర్వే కాదు.",
  },
};

export const REGISTRATION_STATUS_LABELS: Record<
  string,
  { en: string; te: string; cls: string }
> = {
  draft: { en: "Draft", te: "డ్రాఫ్ట్", cls: "bg-slate-100 text-slate-700 border-slate-300" },
  location_detected: {
    en: "Location Detected",
    te: "లొకేషన్ గుర్తించబడింది",
    cls: "bg-sky-50 text-sky-800 border-sky-200",
  },
  boundary_selected: {
    en: "Boundary Selected",
    te: "సరిహద్దు గీయబడింది",
    cls: "bg-indigo-50 text-indigo-800 border-indigo-200",
  },
  documents_uploaded: {
    en: "Documents Uploaded",
    te: "పత్రాలు అప్‌లోడ్ అయ్యాయి",
    cls: "bg-teal-50 text-teal-800 border-teal-200",
  },
  user_submitted: {
    en: "User Submitted (Unverified)",
    te: "వినియోగదారు సమర్పించారు",
    cls: "bg-amber-50 text-amber-900 border-amber-200",
  },
  pending_verification: {
    en: "Pending Verification",
    te: "పరిశీలనలో ఉంది",
    cls: "bg-orange-50 text-orange-800 border-orange-200",
  },
  officially_verified: {
    en: "Officially Verified",
    te: "అధికారికంగా ధృవీకరించబడింది",
    cls: "bg-emerald-50 text-emerald-800 border-emerald-200",
  },
};

export function speakStepGuidance(text: string, lang: AppLanguage): boolean {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    return false;
  }
  try {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = lang === "te" ? "te-IN" : "en-IN";
    utter.rate = 0.95;
    window.speechSynthesis.speak(utter);
    return true;
  } catch {
    return false;
  }
}
