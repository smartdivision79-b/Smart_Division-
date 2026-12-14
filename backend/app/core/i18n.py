"""Centralized multilingual registry and language normalization for Smart Division."""

from dataclasses import dataclass


@dataclass(frozen=True)
class LanguageSpec:
    """Metadata for one supported UI and AI assistant language."""

    code: str
    english_name: str
    native_name: str
    dir: str = "ltr"


DEFAULT_LANGUAGE = "en"

SUPPORTED_LANGUAGES: dict[str, LanguageSpec] = {
    "en": LanguageSpec("en", "English", "English", "ltr"),
    "te": LanguageSpec("te", "Telugu", "తెలుగు", "ltr"),
    "hi": LanguageSpec("hi", "Hindi", "हिन्दी", "ltr"),
    "ta": LanguageSpec("ta", "Tamil", "தமிழ்", "ltr"),
    "kn": LanguageSpec("kn", "Kannada", "ಕನ್ನಡ", "ltr"),
    "ml": LanguageSpec("ml", "Malayalam", "മലയാളം", "ltr"),
    "bn": LanguageSpec("bn", "Bengali", "বাংলা", "ltr"),
    "mr": LanguageSpec("mr", "Marathi", "मराठी", "ltr"),
    "gu": LanguageSpec("gu", "Gujarati", "ગુજરાતી", "ltr"),
    "pa": LanguageSpec("pa", "Punjabi", "ਪੰਜਾਬੀ", "ltr"),
    "or": LanguageSpec("or", "Odia", "ଓଡ଼ିଆ", "ltr"),
    "as": LanguageSpec("as", "Assamese", "অসমীয়া", "ltr"),
    "sa": LanguageSpec("sa", "Sanskrit", "संस्कृतम्", "ltr"),
    "ur": LanguageSpec("ur", "Urdu", "اردو", "rtl"),
    "es": LanguageSpec("es", "Spanish", "Español", "ltr"),
    "fr": LanguageSpec("fr", "French", "Français", "ltr"),
    "de": LanguageSpec("de", "German", "Deutsch", "ltr"),
    "zh": LanguageSpec("zh", "Chinese", "中文", "ltr"),
    "ja": LanguageSpec("ja", "Japanese", "日本語", "ltr"),
    "ar": LanguageSpec("ar", "Arabic", "العربية", "rtl"),
    "pt": LanguageSpec("pt", "Portuguese", "Português", "ltr"),
    "ru": LanguageSpec("ru", "Russian", "Русский", "ltr"),
}


def normalize_language_code(value: str | None, *, strict: bool = True) -> str:
    """Validate and canonicalize an ISO language code, defaulting to English when unset."""
    if value is None:
        return DEFAULT_LANGUAGE
    cleaned = value.strip().lower().replace("_", "-")
    if not cleaned:
        return DEFAULT_LANGUAGE
    # Handle BCP-47 tags such as en-IN, zh-CN, ar-SA cleanly
    base = cleaned.split("-", 1)[0]
    if base in SUPPORTED_LANGUAGES:
        return base
    if strict:
        supported = ", ".join(SUPPORTED_LANGUAGES.keys())
        raise ValueError(f"Unsupported language '{value}'. Supported codes: {supported}.")
    return DEFAULT_LANGUAGE


def get_language_spec(code: str | None) -> LanguageSpec:
    """Return LanguageSpec with automatic English fallback when unknown."""
    norm = normalize_language_code(code, strict=False)
    return SUPPORTED_LANGUAGES[norm]
