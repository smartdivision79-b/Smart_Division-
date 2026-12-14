import { useState, type FormEvent } from "react";
import { searchLandReference } from "../../api/client";
import type { GeocodedLocation, LandReferenceSearchResponse } from "../../types/api";
import type { AppLanguage } from "../../utils/i18n";

export interface PlaceReferenceValues {
  country: string;
  state: string;
  district: string;
  mandal_taluk: string;
  village: string;
  city: string;
  pin_code: string;
  survey_number: string;
  subdivision_number: string;
}

interface PlaceReferenceSearchPanelProps {
  token: string;
  language?: AppLanguage;
  initialValues?: Partial<PlaceReferenceValues>;
  onSelectLocation: (loc: GeocodedLocation, formValues: PlaceReferenceValues) => void;
  onValuesChange?: (formValues: PlaceReferenceValues) => void;
  onOpenOnMap?: () => void;
}

export function PlaceReferenceSearchPanel({
  token,
  language = "en",
  initialValues,
  onSelectLocation,
  onValuesChange,
  onOpenOnMap,
}: PlaceReferenceSearchPanelProps) {
  const isTe = language === "te";
  const [values, setValues] = useState<PlaceReferenceValues>({
    country: initialValues?.country ?? "India",
    state: initialValues?.state ?? "",
    district: initialValues?.district ?? "",
    mandal_taluk: initialValues?.mandal_taluk ?? "",
    village: initialValues?.village ?? "",
    city: initialValues?.city ?? "",
    pin_code: initialValues?.pin_code ?? "",
    survey_number: initialValues?.survey_number ?? "",
    subdivision_number: initialValues?.subdivision_number ?? "",
  });

  const [searching, setSearching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<LandReferenceSearchResponse | null>(null);

  function updateField(key: keyof PlaceReferenceValues, val: string) {
    setValues((prev) => {
      const next = { ...prev, [key]: val };
      onValuesChange?.(next);
      return next;
    });
  }

  async function handleSearch(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSearching(true);
    try {
      const res = await searchLandReference(token, values);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Place and reference lookup failed.");
    } finally {
      setSearching(false);
    }
  }

  function handleApplyMatch(loc: GeocodedLocation) {
    const merged: PlaceReferenceValues = {
      ...values,
      country: loc.country || values.country,
      state: loc.state || values.state,
      district: loc.district || values.district,
      mandal_taluk: loc.mandal_taluk || values.mandal_taluk,
      village: loc.village || values.village,
      city: loc.city || values.city,
      pin_code: loc.pin_code || values.pin_code,
    };
    setValues(merged);
    onSelectLocation(loc, merged);
  }

  return (
    <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-4">
      <div>
        <h4 className="text-sm font-semibold text-slate-900">
          {isTe
            ? "విధానం C — గ్రామం / సర్వే నంబర్ ద్వారా వెతకండి"
            : "Method C — Search by Place or Land Reference"}
        </h4>
        <p className="text-xs text-slate-600">
          {isTe
            ? "రాష్ట్రం, జిల్లా, మండలం, గ్రామం లేదా PIN కోడ్‌తో మ్యాప్‌కు వెళ్ళండి. సర్వే నంబర్ తెలిస్తే నమోదు చేయండి."
            : "Move the map directly to a village, mandal, or PIN code. Official cadastral polygons are shown only if an authorized dataset is connected."}
        </p>
      </div>

      <form onSubmit={(e) => void handleSearch(e)} className="space-y-3">
        <div className="grid gap-2.5 sm:grid-cols-3">
          <input
            type="text"
            aria-label="Country"
            value={values.country}
            onChange={(e) => updateField("country", e.target.value)}
            placeholder={isTe ? "దేశం (India)" : "Country (e.g. India)"}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            aria-label="State"
            value={values.state}
            onChange={(e) => updateField("state", e.target.value)}
            placeholder={isTe ? "రాష్ట్రం (ఉదా. తెలంగాణ)" : "State (e.g. Telangana)"}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            aria-label="District"
            value={values.district}
            onChange={(e) => updateField("district", e.target.value)}
            placeholder={isTe ? "జిల్లా" : "District"}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            aria-label="Mandal or Taluk"
            value={values.mandal_taluk}
            onChange={(e) => updateField("mandal_taluk", e.target.value)}
            placeholder={isTe ? "మండలం / తాలూకా" : "Mandal / Taluk"}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            aria-label="Village"
            value={values.village}
            onChange={(e) => updateField("village", e.target.value)}
            placeholder={isTe ? "గ్రామం పేరు" : "Village name"}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            aria-label="City or Town"
            value={values.city}
            onChange={(e) => updateField("city", e.target.value)}
            placeholder={isTe ? "పట్టణం / నగరం" : "City / Town (optional)"}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            aria-label="PIN code"
            value={values.pin_code}
            onChange={(e) => updateField("pin_code", e.target.value)}
            placeholder={isTe ? "పిన్ కోడ్ (PIN)" : "PIN code"}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            aria-label="Survey Number"
            value={values.survey_number}
            onChange={(e) => updateField("survey_number", e.target.value)}
            placeholder={isTe ? "సర్వే నంబర్ (ఐచ్ఛికం)" : "Survey Number (optional)"}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            aria-label="Subdivision Number"
            value={values.subdivision_number}
            onChange={(e) => updateField("subdivision_number", e.target.value)}
            placeholder={isTe ? "సబ్-డివిజన్ నంబర్" : "Subdivision No. (optional)"}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="submit"
            disabled={searching}
            className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
          >
            {searching
              ? "Searching..."
              : isTe
                ? "ప్రాంతాన్ని వెతకండి & మ్యాప్ తెరవండి"
                : "Find Location & Check Cadastral Availability"}
          </button>

          {onOpenOnMap && (
            <button
              type="button"
              onClick={onOpenOnMap}
              className="rounded-lg border border-sky-300 bg-sky-50 px-3 py-2 text-xs font-medium text-sky-900 hover:bg-sky-100"
            >
              {isTe ? "మ్యాప్‌లో సరిహద్దు గీయండి" : "Go to Map & Draw Boundary"}
            </button>
          )}
        </div>
      </form>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800"
        >
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-2.5 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
          <div
            className={`rounded border px-2.5 py-1.5 ${
              result.cadastral_connected
                ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                : "border-amber-200 bg-amber-50 text-amber-900"
            }`}
          >
            <strong>Cadastral Dataset Status:</strong> {result.cadastral_notice}
          </div>

          {result.location_matches.length === 0 ? (
            <p className="text-slate-600">
              No geocoded place match found for &ldquo;{result.query_summary}&rdquo;. Verify village
              spelling or enter a nearby town.
            </p>
          ) : (
            <ul className="space-y-1.5">
              {result.location_matches.map((m, idx) => (
                <li
                  key={`${m.lat}-${m.lon}-${idx}`}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 bg-white px-3 py-2"
                >
                  <div>
                    <div className="font-medium text-slate-900">{m.display_name}</div>
                    <div className="text-[11px] text-slate-600">
                      Lat {m.lat.toFixed(5)}, Lon {m.lon.toFixed(5)} • {m.precision_level} —{" "}
                      {m.confidence_note}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleApplyMatch(m)}
                    className="rounded bg-sky-700 px-3 py-1.5 font-semibold text-white hover:bg-sky-800"
                  >
                    Center Map Here
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
