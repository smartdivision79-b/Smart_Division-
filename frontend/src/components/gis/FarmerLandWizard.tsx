import { useCallback, useEffect, useMemo, useState } from "react";
import {
  createParcel,
  geocodeLocation,
  reverseGeocodeLocation,
  saveMapBoundaryDraft,
  updateParcelRegistration,
  uploadParcelAttachment,
} from "../../api/client";
import type {
  AreaUnit,
  GeocodedLocation,
  LandCategory,
  LandIdentificationMethod,
  ParcelGeometryResponse,
  SiteFeatureType,
} from "../../types/api";
import {
  draftFeatureToSiteFeaturePayload,
  type DraftLandFeature,
  type GeoPolygonMeasurement,
  type LatLngPoint,
} from "../../utils/gisGeometry";
import { useI18n } from "../../i18n/I18nContext";
import { LanguageSelector } from "../LanguageSelector";
import { getFarmerCopy, speakStepGuidance, type AppLanguage } from "../../utils/i18n";
import { convertAreaFromSqmAllUnits, formatAreaValueInUnit } from "../../utils/units";
import { LandRegistrationMap } from "./LandRegistrationMap";
import {
  ManualShapeInputPanel,
  type ManualShapeCalculatedData,
} from "./ManualShapeInputPanel";
import {
  PlaceReferenceSearchPanel,
  type PlaceReferenceValues,
} from "./PlaceReferenceSearchPanel";

interface FarmerLandWizardProps {
  token: string;
  projectId: string;
  language?: AppLanguage;
  editingParcel?: ParcelGeometryResponse | null;
  onCompleted: (parcelId: string, savedAsDraft: boolean) => Promise<void>;
  onCancel?: () => void;
}

const LAND_CATEGORIES: Array<{ key: LandCategory; en: string; te: string }> = [
  { key: "agricultural", en: "Agricultural / Farm", te: "వ్యవసాయ భూమి" },
  { key: "residential", en: "Residential / House Plot", te: "నివాస స్థలం" },
  { key: "plantation", en: "Plantation / Orchard", te: "తోట భూమి" },
  { key: "commercial", en: "Commercial", te: "వాణిజ్య" },
  { key: "industrial", en: "Industrial", te: "పారిశ్రామిక" },
  { key: "grazing", en: "Grazing / Pasture", te: "మేత భూమి" },
  { key: "forest", en: "Forest Cover (User Tag)", te: "అటవీ" },
  { key: "vacant", en: "Vacant / Open Land", te: "ఖాళీ భూమి" },
  { key: "other", en: "Other", te: "ఇతర" },
];

function extractInitialBoundary(detail?: ParcelGeometryResponse | null): LatLngPoint[] {
  const wgs = detail?.active_geometry?.display_wgs84_geojson;
  if (!wgs) return [];
  const geom = (wgs.type === "Feature" ? wgs.geometry : wgs) as
    | { type?: string; coordinates?: number[][][] }
    | undefined;
  const ring = geom?.type === "Polygon" ? geom.coordinates?.[0] : undefined;
  if (!ring || ring.length < 4) return [];
  return ring.slice(0, -1).map(([lng, lat]) => ({ lat, lng }));
}

function extractInitialFeatures(detail?: ParcelGeometryResponse | null): DraftLandFeature[] {
  const raw = detail?.active_geometry?.site_features_json ?? [];
  const out: DraftLandFeature[] = [];
  for (const sf of raw) {
    const geom = sf.display_wgs84_geometry as
      | { type?: string; coordinates?: unknown }
      | null
      | undefined;
    if (!geom || !geom.type) continue;
    if (geom.type === "Point" && Array.isArray(geom.coordinates)) {
      const [lng, lat] = geom.coordinates as number[];
      out.push({
        id: sf.id,
        featureType: sf.feature_type as SiteFeatureType,
        geomKind: "Point",
        label: sf.label,
        notes: sf.notes,
        points: [{ lat, lng }],
      });
    } else if (geom.type === "LineString" && Array.isArray(geom.coordinates)) {
      out.push({
        id: sf.id,
        featureType: sf.feature_type as SiteFeatureType,
        geomKind: "LineString",
        label: sf.label,
        notes: sf.notes,
        points: (geom.coordinates as number[][]).map(([lng, lat]) => ({ lat, lng })),
      });
    } else if (geom.type === "Polygon" && Array.isArray(geom.coordinates)) {
      const ring = (geom.coordinates as number[][][])[0] ?? [];
      out.push({
        id: sf.id,
        featureType: sf.feature_type as SiteFeatureType,
        geomKind: "Polygon",
        label: sf.label,
        notes: sf.notes,
        points: ring.slice(0, -1).map(([lng, lat]) => ({ lat, lng })),
      });
    }
  }
  return out;
}

export function FarmerLandWizard({
  token,
  projectId,
  language = "en",
  editingParcel = null,
  onCompleted,
  onCancel,
}: FarmerLandWizardProps) {
  const { language: contextLanguage } = useI18n();
  const [localLang, setLocalLang] = useState<AppLanguage>(language || contextLanguage);
  useEffect(() => {
    setLocalLang(language || contextLanguage);
  }, [language, contextLanguage]);

  const isTe = localLang === "te";
  const copy = getFarmerCopy(localLang);

  const [step, setStepState] = useState<1 | 2 | 3 | 4 | 5>(editingParcel ? 2 : 1);
  const [visitedStep2, setVisitedStep2] = useState<boolean>(Boolean(editingParcel));
  const setStep = useCallback((next: 1 | 2 | 3 | 4 | 5) => {
    if (next === 2) {
      setVisitedStep2(true);
      setTimeout(() => window.dispatchEvent(new Event("resize")), 80);
    }
    setStepState(next);
  }, []);
  const [inputMode, setInputMode] = useState<"map" | "manual" | "search">(
    editingParcel?.registration?.identification_method === "manual_measurements"
      ? "manual"
      : editingParcel?.registration?.identification_method === "place_survey_search"
        ? "search"
        : "map",
  );

  // Step 1 & 3 location / metadata state
  const reg = editingParcel?.registration;
  const [landName, setLandName] = useState(editingParcel?.parcel.name ?? "");
  const [areaUnit, setAreaUnit] = useState<AreaUnit>(
    (reg?.preferred_area_unit as AreaUnit) || "acre",
  );
  const [country, setCountry] = useState(reg?.country ?? "India");
  const [stateName, setStateName] = useState(reg?.state ?? "");
  const [district, setDistrict] = useState(reg?.district ?? "");
  const [mandalTaluk, setMandalTaluk] = useState(reg?.mandal_taluk ?? "");
  const [village, setVillage] = useState(reg?.village ?? "");
  const [city, setCity] = useState(reg?.city ?? "");
  const [pinCode, setPinCode] = useState(reg?.pin_code ?? "");
  const [surveyNumber, setSurveyNumber] = useState(reg?.survey_number ?? "");
  const [subdivisionNumber, setSubdivisionNumber] = useState(reg?.subdivision_number ?? "");
  const [landDescription, setLandDescription] = useState(reg?.land_description ?? "");
  const [centroidLat, setCentroidLat] = useState<string>(
    reg?.centroid_lat !== null && reg?.centroid_lat !== undefined ? String(reg.centroid_lat) : "",
  );
  const [centroidLon, setCentroidLon] = useState<string>(
    reg?.centroid_lon !== null && reg?.centroid_lon !== undefined ? String(reg.centroid_lon) : "",
  );
  const [locationSource, setLocationSource] = useState(reg?.location_source ?? "user_entered");
  const [locationConfidence, setLocationConfidence] = useState(
    reg?.location_confidence ?? "User confirmed / manually entered",
  );

  // Optional agricultural/site details
  const [landCategory, setLandCategory] = useState<LandCategory>(
    (reg?.land_category as LandCategory) || "agricultural",
  );
  const [roadAccess, setRoadAccess] = useState(reg?.road_access ?? "");
  const [waterAvailability, setWaterAvailability] = useState(reg?.water_availability ?? "");
  const [irrigationSource, setIrrigationSource] = useState(reg?.irrigation_source ?? "");
  const [soilType, setSoilType] = useState(reg?.soil_type ?? "");
  const [currentLandUse, setCurrentLandUse] = useState(reg?.current_land_use ?? "");

  // Attachments queued for upload on save
  const [queuedFiles, setQueuedFiles] = useState<Array<{ file: File; category: string }>>([]);

  // Step 1 Quick village search
  const [quickQuery, setQuickQuery] = useState("");
  const [quickMatches, setQuickMatches] = useState<GeocodedLocation[]>([]);
  const [step1Status, setStep1Status] = useState<string | null>(null);
  const [voiceNote, setVoiceNote] = useState<string | null>(null);

  // Step 2 Map & Manual outputs
  const initialMapPts = useMemo(() => extractInitialBoundary(editingParcel), [editingParcel]);
  const initialMapFeatures = useMemo(() => extractInitialFeatures(editingParcel), [editingParcel]);

  const [focusLocation, setFocusLocation] = useState<{
    lat: number;
    lon: number;
    label?: string;
    bbox?: number[] | null;
  } | null>(null);
  const [mapMeasurement, setMapMeasurement] = useState<GeoPolygonMeasurement | null>(null);
  const [mapFeatures, setMapFeatures] = useState<DraftLandFeature[]>(initialMapFeatures);
  const [manualCalc, setManualCalc] = useState<ManualShapeCalculatedData | null>(null);

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const applySuggestedLocation = useCallback((loc: GeocodedLocation, sourceTag?: string) => {
    if (loc.country) setCountry(loc.country);
    if (loc.state) setStateName(loc.state);
    if (loc.district) setDistrict(loc.district);
    if (loc.mandal_taluk) setMandalTaluk(loc.mandal_taluk);
    if (loc.village) setVillage(loc.village);
    if (loc.city) setCity(loc.city);
    if (loc.pin_code) setPinCode(loc.pin_code);
    setCentroidLat(loc.lat.toFixed(6));
    setCentroidLon(loc.lon.toFixed(6));
    setLocationSource(sourceTag ?? loc.provider_source);
    setLocationConfidence(loc.confidence_note);
    setFocusLocation({ lat: loc.lat, lon: loc.lon, label: loc.display_name, bbox: loc.bbox });
  }, []);

  const handleBoundaryChange = useCallback(
    (_pts: LatLngPoint[], meas: GeoPolygonMeasurement) => {
      setMapMeasurement(meas);
    },
    [],
  );

  const handleFeaturesChange = useCallback((feats: DraftLandFeature[]) => {
    setMapFeatures(feats);
  }, []);

  function handleStep1Gps() {
    if (!navigator.geolocation) {
      setStep1Status("GPS is unavailable on this browser. Please use Search My Village below.");
      return;
    }
    setStep1Status(isTe ? "మీ GPS లొకేషన్ తీసుకుంటోంది..." : "Getting GPS coordinates...");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const { latitude, longitude } = pos.coords;
        setCentroidLat(latitude.toFixed(6));
        setCentroidLon(longitude.toFixed(6));
        setLocationSource("browser_gps");
        setFocusLocation({ lat: latitude, lon: longitude, label: "My Current Location" });
        setStep1Status(
          `GPS Coordinates ready (${latitude.toFixed(5)}, ${longitude.toFixed(5)}). Detecting village...`,
        );
        void reverseGeocodeLocation(token, latitude, longitude)
          .then((rev) => {
            if (rev.result) {
              applySuggestedLocation(rev.result, "browser_gps + reverse_geocode");
              setStep1Status(`Detected: ${rev.result.display_name}`);
            }
            setStep(2);
          })
          .catch(() => setStep(2));
      },
      () => {
        setStep1Status("GPS permission declined. Search your village or switch to Manual input.");
      },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  }

  async function handleStep1VillageSearch() {
    if (quickQuery.trim().length < 2) return;
    setError(null);
    setStep1Status("Searching village/place...");
    try {
      const res = await geocodeLocation(token, quickQuery.trim(), 5);
      setQuickMatches(res.results);
      setStep1Status(
        res.results.length === 0
          ? "No village match found — try district/state or proceed to Step 2."
          : "Tap your matching village below:",
      );
    } catch (err) {
      setStep1Status(err instanceof Error ? err.message : "Place search unavailable right now.");
    }
  }

  function handleSpeakCurrentStep() {
    const titleByStep: Record<number, string> = {
      1: `${copy.step1Title}. ${copy.step1Desc}`,
      2: `${copy.step2Title}. ${copy.step2Desc}`,
      3: `${copy.step3Title}. ${copy.step3Desc}`,
      4: `${copy.step4Title}. ${copy.step4Desc}`,
      5: `${copy.step5Title}. ${copy.step5Desc}`,
    };
    const ok = speakStepGuidance(titleByStep[step], localLang);
    setVoiceNote(
      ok
        ? isTe
          ? "వాయిస్ సూచన వినిపిస్తోంది."
          : "Playing spoken step guidance."
        : "Browser speech synthesis is unavailable on this device.",
    );
  }

  function resolveIdentificationMethod(): LandIdentificationMethod {
    if (inputMode === "manual") return "manual_measurements";
    if (inputMode === "search") return "place_survey_search";
    return "map_polygon";
  }

  const effectiveAreaSqm = useMemo(() => {
    if (inputMode === "manual" && manualCalc) return manualCalc.preview.area_sqm;
    if (mapMeasurement?.isValid) return mapMeasurement.areaSqm;
    return editingParcel?.parcel.area_sqm ?? 0;
  }, [inputMode, manualCalc, mapMeasurement, editingParcel]);

  const effectivePerimM = useMemo(() => {
    if (inputMode === "manual" && manualCalc) return manualCalc.preview.perimeter_m;
    if (mapMeasurement?.isValid) return mapMeasurement.perimeterM;
    return editingParcel?.parcel.perimeter_m ?? 0;
  }, [inputMode, manualCalc, mapMeasurement, editingParcel]);

  async function handleSaveRegistration(asDraft: boolean) {
    setError(null);
    const derivedName =
      landName.trim() ||
      [village || city || district, surveyNumber ? `Sy ${surveyNumber}` : "Land Parcel"]
        .filter(Boolean)
        .join(" — ") ||
      "My Land Parcel";

    if (!asDraft && effectiveAreaSqm <= 0) {
      setError(
        isTe
          ? "సమర్పించే ముందు దయచేసి మ్యాప్‌లో సరిహద్దు గీయండి లేదా కొలతలు నమోదు చేయండి (లేదా డ్రాఫ్ట్ సేవ్ చేయండి)."
          : "Draw a land boundary on the map or enter manual dimensions before submitting (or Save as Draft).",
      );
      return;
    }

    setSaving(true);
    try {
      const regPayload = {
        is_draft: asDraft,
        registration_status: asDraft
          ? mapMeasurement?.isValid || manualCalc
            ? ("boundary_selected" as const)
            : centroidLat
              ? ("location_detected" as const)
              : ("draft" as const)
          : ("user_submitted" as const),
        identification_method: resolveIdentificationMethod(),
        land_description: landDescription,
        preferred_area_unit: areaUnit,
        country,
        state: stateName,
        district,
        mandal_taluk: mandalTaluk,
        village,
        city,
        pin_code: pinCode,
        centroid_lat: centroidLat ? Number(centroidLat) : null,
        centroid_lon: centroidLon ? Number(centroidLon) : null,
        location_source: locationSource,
        location_confidence: locationConfidence,
        survey_number: surveyNumber,
        subdivision_number: subdivisionNumber,
        shape_type: inputMode === "manual" && manualCalc ? manualCalc.shapeType : ("polygon" as const),
        manual_dimensions_json:
          inputMode === "manual" && manualCalc ? manualCalc.dimensions : undefined,
        land_category: landCategory,
        road_access: roadAccess,
        water_availability: waterAvailability,
        irrigation_source: irrigationSource,
        soil_type: soilType,
        current_land_use: currentLandUse,
      };

      let targetParcelId = editingParcel?.parcel.id ?? "";

      if (!editingParcel) {
        const created = await createParcel(token, projectId, {
          name: derivedName,
          area_unit: areaUnit,
          shape_type: inputMode === "manual" && manualCalc ? manualCalc.shapeType : undefined,
          manual_dimensions:
            inputMode === "manual" && manualCalc ? manualCalc.dimensions : undefined,
          registration: regPayload,
        });
        targetParcelId = created.id;
      } else {
        await updateParcelRegistration(token, targetParcelId, regPayload);
      }

      // Save interactive map-drawn polygon & location features if valid map polygon present
      if (mapMeasurement?.isValid && mapMeasurement.feature) {
        const featurePayloads = mapFeatures
          .map(draftFeatureToSiteFeaturePayload)
          .filter((x): x is NonNullable<typeof x> => x !== null);
        await saveMapBoundaryDraft(token, targetParcelId, {
          geojson: mapMeasurement.feature as unknown as Record<string, unknown>,
          crs: "EPSG:4326",
          notes: asDraft
            ? "Saved map boundary draft with location features"
            : "Submitted user-drawn map boundary with location features",
          submit_registration: !asDraft,
          site_features: featurePayloads,
        });
      }

      // Upload queued photos / documents privately
      for (const item of queuedFiles) {
        const fd = new FormData();
        fd.append("file", item.file);
        fd.append("category", item.category);
        fd.append("notes", `Uploaded during Step 3 (${derivedName})`);
        await uploadParcelAttachment(token, targetParcelId, fd);
      }

      await onCompleted(targetParcelId, asDraft);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save land registration.");
    } finally {
      setSaving(false);
    }
  }

  const allUnits = convertAreaFromSqmAllUnits(effectiveAreaSqm);

  return (
    <div className="space-y-4 rounded-2xl border border-slate-200 bg-slate-50/70 p-4 sm:p-5">
      {/* Header: Language toggle, Voice assist & Step progress */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-base font-bold text-slate-900">
            {editingParcel
              ? isTe
                ? `భూమి సవరణ: ${editingParcel.parcel.name}`
                : `Edit Land Record: ${editingParcel.parcel.name}`
              : isTe
                ? "కొత్త భూమి నమోదు (5 సులభమైన దశలు)"
                : "Register Land Parcel (5 Easy Steps)"}
          </h3>
          <p className="text-xs text-slate-600">{copy.termVerificationTip}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-lg border border-slate-300 bg-white p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setLocalLang("en")}
              className={`rounded px-2 py-1 font-medium ${
                localLang === "en" ? "bg-slate-900 text-white" : "text-slate-700"
              }`}
            >
              English
            </button>
            <button
              type="button"
              onClick={() => setLocalLang("te")}
              className={`rounded px-2 py-1 font-medium ${
                localLang === "te" ? "bg-slate-900 text-white" : "text-slate-700"
              }`}
            >
              తెలుగు
            </button>
          </div>
          <LanguageSelector
            compact
            onSelectLanguage={(code) => setLocalLang(code)}
          />
          <button
            type="button"
            onClick={handleSpeakCurrentStep}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            {copy.btnSpeak}
          </button>
          {onCancel && (
            <button
              type="button"
              onClick={onCancel}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              {isTe ? "మూసివేయండి" : "Close"}
            </button>
          )}
        </div>
      </div>

      {voiceNote && (
        <div className="rounded-lg border border-sky-200 bg-sky-50 px-3 py-1.5 text-xs text-sky-900">
          {voiceNote}
        </div>
      )}

      {/* Touch-friendly 5-Step Progress Strip */}
      <div className="grid grid-cols-5 gap-1.5 text-xs">
        {([1, 2, 3, 4, 5] as const).map((s) => {
          const labelsEn = ["1. Find", "2. Select Land", "3. Details", "4. Review", "5. Save"];
          const labelsTe = ["1. కనుగొనండి", "2. సరిహద్దు", "3. వివరాలు", "4. సమీక్ష", "5. సేవ్"];
          return (
            <button
              key={s}
              type="button"
              onClick={() => setStep(s)}
              className={`min-h-[40px] rounded-lg border px-2 py-1.5 text-center font-semibold transition ${
                step === s
                  ? "border-slate-900 bg-slate-900 text-white"
                  : step > s
                    ? "border-emerald-300 bg-emerald-50 text-emerald-900"
                    : "border-slate-300 bg-white text-slate-600"
              }`}
            >
              {isTe ? labelsTe[s - 1] : labelsEn[s - 1]}
            </button>
          );
        })}
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800"
        >
          {error}
        </div>
      )}

      {/* STEP 1 — FIND YOUR LAND */}
      {step === 1 && (
        <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-4">
          <div>
            <h4 className="text-base font-semibold text-slate-900">{copy.step1Title}</h4>
            <p className="text-xs text-slate-600">{copy.step1Desc}</p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <button
              type="button"
              onClick={handleStep1Gps}
              className="min-h-[56px] rounded-xl border-2 border-emerald-500 bg-emerald-50 px-4 py-3 text-left transition hover:bg-emerald-100"
            >
              <div className="text-sm font-bold text-emerald-950">{copy.btnUseLocation}</div>
              <div className="text-xs text-emerald-800">
                {isTe
                  ? "మీ ఫోన్/బ్రౌజర్ GPS ద్వారా మీ గ్రామం కనుగొనండి"
                  : "Requests GPS permission & suggests village/mandal/district"}
              </div>
            </button>

            <div className="rounded-xl border-2 border-sky-500 bg-sky-50 p-3">
              <div className="text-sm font-bold text-sky-950">{copy.btnSearchVillage}</div>
              <div className="mt-2 flex gap-1.5">
                <input
                  type="text"
                  aria-label="Search my village quick input"
                  value={quickQuery}
                  onChange={(e) => setQuickQuery(e.target.value)}
                  placeholder={isTe ? "గ్రామం, మండలం లేదా PIN..." : "Village, Mandal, District or PIN"}
                  className="w-full rounded-lg border border-sky-300 bg-white px-2.5 py-2 text-xs"
                />
                <button
                  type="button"
                  onClick={() => void handleStep1VillageSearch()}
                  className="shrink-0 rounded-lg bg-sky-700 px-3 py-2 text-xs font-semibold text-white hover:bg-sky-800"
                >
                  {isTe ? "వెతకండి" : "Go"}
                </button>
              </div>
            </div>
          </div>

          {step1Status && (
            <p className="rounded-lg bg-slate-100 px-3 py-2 text-xs text-slate-800">
              {step1Status}
            </p>
          )}

          {quickMatches.length > 0 && (
            <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 text-xs">
              {quickMatches.map((m, idx) => (
                <li key={`${m.lat}-${m.lon}-${idx}`}>
                  <button
                    type="button"
                    onClick={() => {
                      applySuggestedLocation(m);
                      setQuickMatches([]);
                      setStep(2);
                    }}
                    className="flex w-full items-center justify-between gap-2 px-3 py-2.5 text-left hover:bg-sky-50"
                  >
                    <div>
                      <div className="font-semibold text-slate-900">{m.display_name}</div>
                      <div className="text-[11px] text-slate-600">{m.confidence_note}</div>
                    </div>
                    <span className="rounded bg-slate-900 px-2.5 py-1 text-[11px] font-medium text-white">
                      Select →
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}

          <div className="flex flex-wrap justify-between gap-2 pt-2">
            <button
              type="button"
              onClick={() => {
                setInputMode("manual");
                setStep(2);
              }}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              {isTe
                ? "నా దగ్గర కొలతలు ఉన్నాయి (మాన్యువల్)"
                : "Skip to Manual Dimensions (Method B)"}
            </button>
            <button
              type="button"
              onClick={() => setStep(2)}
              className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
            >
              {copy.btnNext}
            </button>
          </div>
        </div>
      )}

      {/* STEP 2 — SELECT BOUNDARY & LAND FEATURES (METHODS A / B / C) */}
      {(step === 2 || visitedStep2) && (
        <div
          hidden={step !== 2}
          aria-hidden={step !== 2}
          className={step === 2 ? "space-y-3" : "hidden"}
        >
          <div className="rounded-xl border border-slate-200 bg-white p-3">
            <h4 className="text-sm font-semibold text-slate-900">{copy.step2Title}</h4>
            <p className="text-xs text-slate-600">{copy.step2Desc}</p>

            <div className="mt-3 grid gap-2 sm:grid-cols-3">
              <button
                type="button"
                onClick={() => setInputMode("map")}
                className={`min-h-[48px] rounded-xl border p-2.5 text-left text-xs transition ${
                  inputMode === "map"
                    ? "border-sky-700 bg-sky-700 text-white"
                    : "border-slate-300 bg-slate-50 text-slate-800"
                }`}
              >
                <div className="font-bold">
                  {isTe ? "విధానం A — మ్యాప్‌లో గీయండి (సులభం)" : "Method A — Select on Map (Primary)"}
                </div>
                <div className="text-[11px] opacity-90">
                  {isTe ? "సరిహద్దు + బోర్‌వెల్/రోడ్డు గుర్తించండి" : "Draw boundary & land features"}
                </div>
              </button>

              <button
                type="button"
                onClick={() => setInputMode("manual")}
                className={`min-h-[48px] rounded-xl border p-2.5 text-left text-xs transition ${
                  inputMode === "manual"
                    ? "border-sky-700 bg-sky-700 text-white"
                    : "border-slate-300 bg-slate-50 text-slate-800"
                }`}
              >
                <div className="font-bold">
                  {isTe ? "విధానం B — కొలతలు నమోదు చేయండి" : "Method B — Enter Measurements"}
                </div>
                <div className="text-[11px] opacity-90">
                  {isTe ? "చతురస్రం, త్రిభుజం, ట్రాపెజాయిడ్, ఇతర" : "Square, Rect, Triangle, Irregular"}
                </div>
              </button>

              <button
                type="button"
                onClick={() => setInputMode("search")}
                className={`min-h-[48px] rounded-xl border p-2.5 text-left text-xs transition ${
                  inputMode === "search"
                    ? "border-sky-700 bg-sky-700 text-white"
                    : "border-slate-300 bg-slate-50 text-slate-800"
                }`}
              >
                <div className="font-bold">
                  {isTe ? "విధానం C — గ్రామం / సర్వే నం. వెతకండి" : "Method C — Search Place / Survey No."}
                </div>
                <div className="text-[11px] opacity-90">
                  {isTe ? "గ్రామం & సర్వే రిఫరెన్స్ శోధన" : "Village hierarchy & survey lookup"}
                </div>
              </button>
            </div>
          </div>

          {inputMode === "map" && (
            <LandRegistrationMap
              token={token}
              language={localLang}
              areaUnit={areaUnit}
              initialBoundaryPoints={initialMapPts}
              initialFeatures={initialMapFeatures}
              focusLocation={focusLocation}
              onBoundaryChange={handleBoundaryChange}
              onFeaturesChange={handleFeaturesChange}
              onLocationSuggested={(loc) => applySuggestedLocation(loc)}
            />
          )}

          {inputMode === "manual" && (
            <ManualShapeInputPanel
              token={token}
              projectId={projectId}
              language={localLang}
              defaultAreaUnit={areaUnit}
              onCalculated={(data) => {
                setManualCalc(data);
                setAreaUnit(data.areaUnit);
              }}
              onSwitchToMap={() => setInputMode("map")}
            />
          )}

          {inputMode === "search" && (
            <PlaceReferenceSearchPanel
              token={token}
              language={localLang}
              initialValues={{
                country,
                state: stateName,
                district,
                mandal_taluk: mandalTaluk,
                village,
                city,
                pin_code: pinCode,
                survey_number: surveyNumber,
                subdivision_number: subdivisionNumber,
              }}
              onValuesChange={(vals: PlaceReferenceValues) => {
                setCountry(vals.country);
                setStateName(vals.state);
                setDistrict(vals.district);
                setMandalTaluk(vals.mandal_taluk);
                setVillage(vals.village);
                setCity(vals.city);
                setPinCode(vals.pin_code);
                setSurveyNumber(vals.survey_number);
                setSubdivisionNumber(vals.subdivision_number);
              }}
              onSelectLocation={(loc, merged) => {
                applySuggestedLocation(loc, "place_search");
                setSurveyNumber(merged.survey_number);
                setSubdivisionNumber(merged.subdivision_number);
                setInputMode("map");
              }}
              onOpenOnMap={() => setInputMode("map")}
            />
          )}

          <div className="flex justify-between pt-1">
            <button
              type="button"
              onClick={() => setStep(1)}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700"
            >
              {copy.btnBack}
            </button>
            <button
              type="button"
              onClick={() => setStep(3)}
              className="rounded-lg bg-slate-900 px-5 py-2 text-xs font-semibold text-white hover:bg-slate-800"
            >
              {copy.btnNext}
            </button>
          </div>
        </div>
      )}

      {/* STEP 3 — ADD DETAILS (OPTIONAL FIELDS + PHOTOS/DOCS) */}
      {step === 3 && (
        <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 text-xs">
          <div>
            <h4 className="text-sm font-semibold text-slate-900">{copy.step3Title}</h4>
            <p className="text-slate-600">{copy.step3Desc}</p>
            <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-slate-600">
              <span className="rounded bg-slate-100 px-2 py-0.5">{copy.termSurveyTip}</span>
              <span className="rounded bg-slate-100 px-2 py-0.5">{copy.termCentsTip}</span>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <div className="sm:col-span-2">
              <label htmlFor="wiz-name" className="block font-medium text-slate-700">
                {isTe ? "భూమి పేరు / వివరణ" : "Land Name / Description"}
              </label>
              <input
                id="wiz-name"
                type="text"
                value={landName}
                onChange={(e) => setLandName(e.target.value)}
                placeholder="e.g. North Canal Paddy Field"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label htmlFor="wiz-unit" className="block font-medium text-slate-700">
                {isTe ? "కొలత యూనిట్" : "Preferred Area Unit"}
              </label>
              <select
                id="wiz-unit"
                value={areaUnit}
                onChange={(e) => setAreaUnit(e.target.value as AreaUnit)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2 text-sm"
              >
                <option value="acre">Acres</option>
                <option value="cent">Cents</option>
                <option value="sqyd">Sq. Yards</option>
                <option value="hectare">Hectares</option>
                <option value="m2">Sq. Metres (m²)</option>
                <option value="sqft">Sq. Feet</option>
              </select>
            </div>
          </div>

          {/* Location Hierarchy + Coordinate Confirmation */}
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-slate-800">
                {isTe
                  ? "స్థలం వివరాలు (తప్పు ఉంటే సరిచేయండి)"
                  : "Location Hierarchy (Confirm or correct suggested details)"}
              </span>
              <span className="text-[11px] text-slate-500">
                Source: {locationSource} — {locationConfidence}
              </span>
            </div>
            <div className="grid gap-2.5 sm:grid-cols-3">
              <input
                type="text"
                aria-label="Detail Country"
                value={country}
                onChange={(e) => setCountry(e.target.value)}
                placeholder="Country"
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-2"
              />
              <input
                type="text"
                aria-label="Detail State"
                value={stateName}
                onChange={(e) => setStateName(e.target.value)}
                placeholder={isTe ? "రాష్ట్రం" : "State"}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-2"
              />
              <input
                type="text"
                aria-label="Detail District"
                value={district}
                onChange={(e) => setDistrict(e.target.value)}
                placeholder={isTe ? "జిల్లా" : "District"}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-2"
              />
              <input
                type="text"
                aria-label="Detail Mandal"
                value={mandalTaluk}
                onChange={(e) => setMandalTaluk(e.target.value)}
                placeholder={isTe ? "మండలం / తాలూకా" : "Mandal / Taluk"}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-2"
              />
              <input
                type="text"
                aria-label="Detail Village"
                value={village}
                onChange={(e) => setVillage(e.target.value)}
                placeholder={isTe ? "గ్రామం" : "Village"}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-2"
              />
              <input
                type="text"
                aria-label="Detail PIN Code"
                value={pinCode}
                onChange={(e) => setPinCode(e.target.value)}
                placeholder="PIN Code"
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-2"
              />
              <input
                type="text"
                aria-label="Detail Survey Number"
                value={surveyNumber}
                onChange={(e) => setSurveyNumber(e.target.value)}
                placeholder={isTe ? "సర్వే నంబర్ (ఐచ్ఛికం)" : "Survey Number (optional)"}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-2"
              />
              <input
                type="text"
                aria-label="Detail Subdivision Number"
                value={subdivisionNumber}
                onChange={(e) => setSubdivisionNumber(e.target.value)}
                placeholder={isTe ? "సబ్-డివిజన్ నంబర్" : "Subdivision No. (optional)"}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-2"
              />
              <div className="flex gap-1.5">
                <input
                  type="text"
                  aria-label="Latitude"
                  value={centroidLat}
                  onChange={(e) => setCentroidLat(e.target.value)}
                  placeholder="Lat"
                  className="w-1/2 rounded-lg border border-slate-300 bg-white px-2 py-2 font-mono text-[11px]"
                />
                <input
                  type="text"
                  aria-label="Longitude"
                  value={centroidLon}
                  onChange={(e) => setCentroidLon(e.target.value)}
                  placeholder="Lon"
                  className="w-1/2 rounded-lg border border-slate-300 bg-white px-2 py-2 font-mono text-[11px]"
                />
              </div>
            </div>
          </div>

          {/* Optional Land Category & Agricultural Metadata */}
          <div className="grid gap-2.5 sm:grid-cols-3">
            <div>
              <label htmlFor="wiz-cat" className="block font-medium text-slate-700">
                {isTe ? "భూమి వర్గం (వినియోగదారు ఎంపిక)" : "Land Category (User Selected)"}
              </label>
              <select
                id="wiz-cat"
                value={landCategory}
                onChange={(e) => setLandCategory(e.target.value as LandCategory)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2"
              >
                {LAND_CATEGORIES.map((c) => (
                  <option key={c.key} value={c.key}>
                    {isTe ? c.te : c.en}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="wiz-road" className="block font-medium text-slate-700">
                Road Access
              </label>
              <input
                id="wiz-road"
                type="text"
                value={roadAccess}
                onChange={(e) => setRoadAccess(e.target.value)}
                placeholder="e.g. Panchayat BT road / Cart track"
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2"
              />
            </div>
            <div>
              <label htmlFor="wiz-water" className="block font-medium text-slate-700">
                Water & Irrigation
              </label>
              <input
                id="wiz-water"
                type="text"
                value={irrigationSource}
                onChange={(e) => setIrrigationSource(e.target.value)}
                placeholder="e.g. Borewell, Canal, Rainfed"
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2"
              />
            </div>
            <input
              type="text"
              aria-label="Water availability"
              value={waterAvailability}
              onChange={(e) => setWaterAvailability(e.target.value)}
              placeholder="Seasonal water availability (optional)"
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-2"
            />
            <input
              type="text"
              aria-label="Soil information"
              value={soilType}
              onChange={(e) => setSoilType(e.target.value)}
              placeholder="Soil type (e.g. Black cotton, Red loam)"
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-2"
            />
            <input
              type="text"
              aria-label="Current land use"
              value={currentLandUse}
              onChange={(e) => setCurrentLandUse(e.target.value)}
              placeholder="Current crop / land use (optional)"
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-2"
            />
          </div>

          <textarea
            rows={2}
            aria-label="Additional land notes"
            value={landDescription}
            onChange={(e) => setLandDescription(e.target.value)}
            placeholder="Optional notes, landmarks, or neighbor details..."
            className="w-full rounded-lg border border-slate-300 bg-white p-2.5"
          />

          {/* Photos & Documents Attach */}
          <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-3">
            <label htmlFor="wiz-files" className="block font-semibold text-slate-800">
              {isTe
                ? "ఫోటోలు లేదా సహాయక పత్రాలు (ఐచ్ఛికం — JPG, PNG, PDF, GeoJSON)"
                : "Photographs & Supporting Documents (Optional — JPG, PNG, PDF, GeoJSON)"}
            </label>
            <input
              id="wiz-files"
              type="file"
              multiple
              accept=".jpg,.jpeg,.png,.webp,.pdf,.geojson,.json"
              onChange={(e) => {
                const files = Array.from(e.target.files ?? []);
                if (files.length === 0) return;
                setQueuedFiles((prev) => [
                  ...prev,
                  ...files.map((file) => ({
                    file,
                    category: file.type.startsWith("image/") ? "photo" : "supporting_doc",
                  })),
                ]);
              }}
              className="mt-1.5 text-xs"
            />
            {queuedFiles.length > 0 && (
              <ul className="mt-2 flex flex-wrap gap-1.5">
                {queuedFiles.map((qf, idx) => (
                  <li
                    key={`${qf.file.name}-${idx}`}
                    className="flex items-center gap-1 rounded bg-white px-2 py-0.5 text-[11px] shadow-xs"
                  >
                    <span>{qf.file.name}</span>
                    <button
                      type="button"
                      onClick={() =>
                        setQueuedFiles((prev) => prev.filter((_, i) => i !== idx))
                      }
                      className="text-rose-600"
                    >
                      ×
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="flex justify-between">
            <button
              type="button"
              onClick={() => setStep(2)}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 font-medium text-slate-700"
            >
              {copy.btnBack}
            </button>
            <button
              type="button"
              onClick={() => setStep(4)}
              className="rounded-lg bg-slate-900 px-5 py-2 font-semibold text-white hover:bg-slate-800"
            >
              {copy.btnNext}
            </button>
          </div>
        </div>
      )}

      {/* STEP 4 — REVIEW */}
      {step === 4 && (
        <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 text-xs">
          <div>
            <h4 className="text-sm font-semibold text-slate-900">{copy.step4Title}</h4>
            <p className="text-slate-600">{copy.step4Desc}</p>
          </div>

          <dl className="grid gap-3 rounded-lg bg-slate-50 p-3 sm:grid-cols-2">
            <div>
              <dt className="text-slate-500">Land Name & Method</dt>
              <dd className="font-semibold text-slate-900">
                {landName || village || "My Land Parcel"} ({resolveIdentificationMethod()})
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Location Hierarchy</dt>
              <dd className="font-semibold text-slate-900">
                {[village || city, mandalTaluk, district, stateName, pinCode, country]
                  .filter(Boolean)
                  .join(", ") || "Not specified"}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Survey / Subdivision No.</dt>
              <dd className="font-semibold text-slate-900">
                {surveyNumber || "Not entered"}
                {subdivisionNumber ? ` / ${subdivisionNumber}` : ""}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Coordinates (Lat, Lon)</dt>
              <dd className="font-mono text-slate-900">
                {centroidLat && centroidLon ? `${centroidLat}, ${centroidLon}` : "Local metric / unset"}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Area ({areaUnit}) & All Units</dt>
              <dd className="font-semibold text-slate-900">
                {effectiveAreaSqm > 0
                  ? `${formatAreaValueInUnit(effectiveAreaSqm, areaUnit)} | ${allUnits.m2.toFixed(1)} m² | ${allUnits.sqyd.toFixed(0)} sq yd`
                  : "Boundary not drawn yet (Draft only)"}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Perimeter & Map Features</dt>
              <dd className="font-semibold text-slate-900">
                {effectivePerimM > 0 ? `${effectivePerimM.toFixed(1)} m` : "—"} •{" "}
                {mapFeatures.length} marked land feature(s) • {queuedFiles.length} queued file(s)
              </dd>
            </div>
          </dl>

          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900">
            <strong>Legal Clarity:</strong> {copy.termVerificationTip}
          </div>

          <div className="flex justify-between">
            <button
              type="button"
              onClick={() => setStep(3)}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 font-medium text-slate-700"
            >
              {copy.btnBack}
            </button>
            <button
              type="button"
              onClick={() => setStep(5)}
              className="rounded-lg bg-slate-900 px-5 py-2 font-semibold text-white hover:bg-slate-800"
            >
              {copy.btnNext}
            </button>
          </div>
        </div>
      )}

      {/* STEP 5 — SAVE & CONTINUE */}
      {step === 5 && (
        <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 text-xs">
          <div>
            <h4 className="text-sm font-semibold text-slate-900">{copy.step5Title}</h4>
            <p className="text-slate-600">{copy.step5Desc}</p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <button
              type="button"
              disabled={saving}
              onClick={() => void handleSaveRegistration(true)}
              className="min-h-[52px] rounded-xl border-2 border-slate-400 bg-white px-4 py-3 text-sm font-semibold text-slate-900 hover:bg-slate-50 disabled:opacity-60"
            >
              {saving ? "Saving..." : copy.btnSaveDraft}
            </button>

            <button
              type="button"
              disabled={saving}
              onClick={() => void handleSaveRegistration(false)}
              className="min-h-[52px] rounded-xl bg-emerald-700 px-4 py-3 text-sm font-bold text-white hover:bg-emerald-800 disabled:opacity-60"
            >
              {saving ? "Saving..." : copy.btnConfirmSave}
            </button>
          </div>

          <div className="flex justify-start">
            <button
              type="button"
              onClick={() => setStep(4)}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 font-medium text-slate-700"
            >
              {copy.btnBack}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
