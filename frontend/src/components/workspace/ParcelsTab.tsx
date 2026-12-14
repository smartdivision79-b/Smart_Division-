import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  downloadAuthenticatedBlob,
  getParcelAttachmentLink,
  getParcelGeometry,
  getSurveyDownloadLink,
  importParcelGeojson,
  submitSurveyVerification,
  updateSiteFeatures,
  uploadParcelAttachment,
} from "../../api/client";
import type {
  Parcel,
  ParcelGeometryResponse,
  ProjectRole,
  SiteFeatureType,
  SurveyVerificationStatus,
  UnitSystem,
} from "../../types/api";
import { useI18n } from "../../i18n/I18nContext";
import { getRegistrationStatusBadge, type AppLanguage } from "../../utils/i18n";
import {
  convertAreaFromSqmAllUnits,
  formatAreaFromSqm,
  formatLengthFromMeters,
  isTechnicalEditorRole,
  PARCEL_SOURCE_LABELS,
  SITE_FEATURE_LABELS,
} from "../../utils/units";
import { FarmerLandWizard } from "../gis/FarmerLandWizard";
import { ParcelMap2D } from "../ParcelMap2D";

interface ParcelsTabProps {
  token: string;
  projectId: string;
  currentUserRole: ProjectRole;
  unitSystem: UnitSystem;
  language?: AppLanguage;
  parcels: Parcel[];
  onRefresh: () => Promise<void>;
}

export function ParcelsTab({
  token,
  projectId,
  currentUserRole,
  unitSystem,
  language = "en",
  parcels,
  onRefresh,
}: ParcelsTabProps) {
  const { language: contextLanguage, t } = useI18n();
  const activeLanguage = language || contextLanguage;
  const isTe = activeLanguage === "te";
  const canEdit = isTechnicalEditorRole(currentUserRole);
  const canVerifySurvey =
    currentUserRole === "project_owner" || currentUserRole === "surveyor";

  const [selectedParcelId, setSelectedParcelId] = useState<string | null>(
    parcels[0]?.id ?? null,
  );
  const [selectedVersion, setSelectedVersion] = useState<number | undefined>(undefined);
  const [detail, setDetail] = useState<ParcelGeometryResponse | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // 5-Step Bilingual Farmer Wizard toggle (open automatically when no parcels exist)
  const [wizardOpen, setWizardOpen] = useState<boolean>(canEdit && parcels.length === 0);
  const [editingInWizard, setEditingInWizard] = useState<ParcelGeometryResponse | null>(null);

  // Surveyor GeoJSON import form
  const [geoFile, setGeoFile] = useState<File | null>(null);
  const [crs, setCrs] = useState("AUTO");
  const [surveyDate, setSurveyDate] = useState("");
  const [sourceAuthority, setSourceAuthority] = useState("");
  const [statedAccuracy, setStatedAccuracy] = useState("");
  const [importing, setImporting] = useState(false);

  // Formal Survey Verification Workflow state (authorized surveyor / project_owner)
  const [verifyAuthority, setVerifyAuthority] = useState("");
  const [verifyDate, setVerifyDate] = useState("");
  const [verifyNotes, setVerifyNotes] = useState("");
  const [submittingVerification, setSubmittingVerification] = useState(false);

  // Attachment upload state
  const [attFile, setAttFile] = useState<File | null>(null);
  const [attCategory, setAttCategory] = useState("photo");
  const [uploadingAtt, setUploadingAtt] = useState(false);

  // Raw site feature fallback form (surveyors)
  const [sfType, setSfType] = useState<SiteFeatureType>("existing_road");
  const [sfLabel, setSfLabel] = useState("South Access Road");
  const [sfGeoJsonText, setSfGeoJsonText] = useState(
    '{"type":"Polygon","coordinates":[[[0,0],[100,0],[100,6],[0,6],[0,0]]]}',
  );
  const [savingFeatures, setSavingFeatures] = useState(false);

  useEffect(() => {
    if (!selectedParcelId && parcels.length > 0) {
      setSelectedParcelId(parcels[0].id);
    } else if (selectedParcelId && !parcels.some((p) => p.id === selectedParcelId)) {
      setSelectedParcelId(parcels[0]?.id ?? null);
    }
  }, [parcels, selectedParcelId]);

  const loadDetail = useCallback(async () => {
    if (!selectedParcelId) {
      setDetail(null);
      return;
    }
    setLoadingDetail(true);
    try {
      const data = await getParcelGeometry(token, selectedParcelId, selectedVersion);
      setDetail(data);
      setVerifyAuthority(data.parcel.source_authority ?? "");
      setVerifyDate(data.parcel.survey_date ?? "");
      setVerifyNotes("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load parcel geometry.");
    } finally {
      setLoadingDetail(false);
    }
  }, [token, selectedParcelId, selectedVersion]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  async function handleWizardCompleted(parcelId: string, savedAsDraft: boolean) {
    setWizardOpen(false);
    setEditingInWizard(null);
    setSelectedVersion(undefined);
    setSelectedParcelId(parcelId);
    await onRefresh();
    const updated = await getParcelGeometry(token, parcelId);
    setDetail(updated);
    setNotice(
      savedAsDraft
        ? isTe
          ? "భూమి వివరాలు డ్రాఫ్ట్‌గా సేవ్ చేయబడ్డాయి."
          : "Land registration saved as draft. Reopen anytime to finish or export."
        : isTe
          ? "భూమి నమోదు సేవ్ చేయబడింది."
          : "Land registration saved. You can now generate subdivision layouts or download PDF/GeoJSON reports.",
    );
  }

  async function handleImportGeojson(event: FormEvent) {
    event.preventDefault();
    if (!selectedParcelId || !geoFile) {
      setError("Please select a GeoJSON (.geojson or .json) file.");
      return;
    }
    setError(null);
    setNotice(null);
    setImporting(true);
    try {
      const formData = new FormData();
      formData.append("file", geoFile);
      formData.append("crs", crs);
      if (surveyDate.trim()) formData.append("survey_date", surveyDate.trim());
      if (sourceAuthority.trim()) formData.append("source_authority", sourceAuthority.trim());
      if (statedAccuracy.trim()) formData.append("stated_accuracy", statedAccuracy.trim());
      formData.append("units", "metre");

      const res = await importParcelGeojson(token, selectedParcelId, formData);
      setDetail(res);
      setSelectedVersion(undefined);
      setGeoFile(null);
      await onRefresh();
      setNotice("Survey GeoJSON imported, validated, and locked as immutable source version.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to import GeoJSON.");
    } finally {
      setImporting(false);
    }
  }

  async function handleUploadAttachment(event: FormEvent) {
    event.preventDefault();
    if (!selectedParcelId || !attFile) return;
    setError(null);
    setUploadingAtt(true);
    try {
      const fd = new FormData();
      fd.append("file", attFile);
      fd.append("category", attCategory);
      await uploadParcelAttachment(token, selectedParcelId, fd);
      setAttFile(null);
      await loadDetail();
      setNotice("Supporting photo/document uploaded securely.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploadingAtt(false);
    }
  }

  async function handleSurveyVerificationDecision(targetStatus: SurveyVerificationStatus) {
    if (!selectedParcelId) return;
    setError(null);
    setNotice(null);
    setSubmittingVerification(true);
    try {
      const updated = await submitSurveyVerification(token, selectedParcelId, {
        status: targetStatus,
        source_authority: verifyAuthority.trim() || undefined,
        survey_date: verifyDate.trim() || undefined,
        evidence_document_id: detail?.source_document?.id,
        notes: verifyNotes.trim(),
      });
      setDetail(updated);
      setVerifyNotes("");
      await onRefresh();
      setNotice(`Survey verification status updated to '${targetStatus}'.`);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not update survey verification status.",
      );
    } finally {
      setSubmittingVerification(false);
    }
  }

  async function handleAddSiteFeature(event: FormEvent) {
    event.preventDefault();
    if (!selectedParcelId || !detail?.active_geometry) return;
    setError(null);
    setNotice(null);

    let parsedGeom: Record<string, unknown>;
    try {
      parsedGeom = JSON.parse(sfGeoJsonText) as Record<string, unknown>;
    } catch {
      setError("Site feature geometry must be valid GeoJSON JSON.");
      return;
    }

    setSavingFeatures(true);
    try {
      const existing = detail.active_geometry.site_features_json.map((f) => ({
        feature_type: f.feature_type,
        label: f.label,
        geometry: f.projected_geometry,
        crs: detail.active_geometry?.projected_crs,
        notes: f.notes,
      }));

      const updated = await updateSiteFeatures(token, selectedParcelId, {
        notes: `Added ${sfLabel}`,
        features: [
          ...existing,
          {
            feature_type: sfType,
            label: sfLabel,
            geometry: parsedGeom,
            crs: detail.active_geometry.projected_crs,
            notes: "",
          },
        ],
      });
      setDetail(updated);
      setSelectedVersion(undefined);
      await onRefresh();
      setNotice("Site feature added on a new working version (original source v1 preserved).");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add site feature.");
    } finally {
      setSavingFeatures(false);
    }
  }

  async function triggerDownload(relativeUrl: string, filename: string) {
    setError(null);
    try {
      const blob = await downloadAuthenticatedBlob(token, relativeUrl);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Download failed.");
    }
  }

  async function handleDownloadOriginal(docId: string, filename: string) {
    try {
      const linkInfo = await getSurveyDownloadLink(token, docId);
      await triggerDownload(linkInfo.download_url, filename);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not download survey file.");
    }
  }

  async function handleDownloadAttachment(attId: string, filename: string) {
    try {
      const linkInfo = await getParcelAttachmentLink(token, attId);
      await triggerDownload(linkInfo.download_url, filename);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not download file.");
    }
  }

  const reg = detail?.registration ?? detail?.parcel.registration ?? null;
  const regBadge = getRegistrationStatusBadge(reg?.registration_status ?? "draft", activeLanguage);

  return (
    <div className="space-y-5">
      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800"
        >
          {error}
        </div>
      )}

      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
          {notice}
        </div>
      )}

      {/* Action Header for Map-First Farmer Land Registration */}
      {canEdit && !wizardOpen && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-sky-200 bg-sky-50/70 p-3.5">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              {t("parcels.wizardHeaderTitle")}
            </h3>
            <p className="text-xs text-slate-600">{t("parcels.wizardHeaderDesc")}</p>
          </div>
          <button
            type="button"
            onClick={() => {
              setEditingInWizard(null);
              setWizardOpen(true);
            }}
            className="min-h-[42px] rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
          >
            {t("parcels.registerLandBtn")}
          </button>
        </div>
      )}

      {canEdit && wizardOpen && (
        <FarmerLandWizard
          token={token}
          projectId={projectId}
          language={activeLanguage}
          editingParcel={editingInWizard}
          onCompleted={handleWizardCompleted}
          onCancel={
            parcels.length > 0
              ? () => {
                  setWizardOpen(false);
                  setEditingInWizard(null);
                }
              : undefined
          }
        />
      )}

      {parcels.length === 0 && !wizardOpen ? (
        <div className="rounded-xl border border-dashed border-slate-300 p-8 text-center text-sm text-slate-600">
          {t("parcels.noParcels")}
        </div>
      ) : (
        parcels.length > 0 && (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2">
              {parcels.map((p) => {
                const statusInfo = getRegistrationStatusBadge(
                  p.registration?.registration_status ?? "draft",
                  activeLanguage,
                );
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => {
                      setSelectedParcelId(p.id);
                      setSelectedVersion(undefined);
                    }}
                    className={`rounded-lg border px-3 py-2 text-left text-xs font-medium transition ${
                      selectedParcelId === p.id
                        ? "border-slate-900 bg-slate-900 text-white"
                        : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                    }`}
                  >
                    <div>
                      {p.name} ({formatAreaFromSqm(p.area_sqm, unitSystem)})
                    </div>
                    <div
                      className={`text-[10px] ${
                        selectedParcelId === p.id ? "text-slate-300" : "text-slate-500"
                      }`}
                    >
                      {p.registration?.village ? `${p.registration.village} • ` : ""}
                      {statusInfo.label}
                    </div>
                  </button>
                );
              })}
            </div>

            {loadingDetail ? (
              <div className="rounded-xl border border-slate-200 bg-white p-6 text-center text-xs text-slate-500">
                Loading parcel geometry and provenance...
              </div>
            ) : (
              detail && (
                <div className="space-y-4">
                  {/* Provenance, Registration Info & Export Actions */}
                  <div className="rounded-xl border border-slate-200 bg-white p-4">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <h4 className="text-base font-semibold text-slate-900">
                          {detail.parcel.name}
                        </h4>
                        <p className="text-xs text-slate-500">
                          Source: {PARCEL_SOURCE_LABELS[detail.parcel.source_status]} • Input CRS:{" "}
                          {detail.parcel.crs} → Metric CRS:{" "}
                          {detail.parcel.projected_crs ?? "None"}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${regBadge.cls}`}
                        >
                          {regBadge.label}
                        </span>
                        <span
                          className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                            detail.parcel.is_verified_geometry
                              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                              : "border-amber-200 bg-amber-50 text-amber-800"
                          }`}
                        >
                          {detail.parcel.is_verified_geometry
                            ? t("parcels.verifiedGeojsonBadge")
                            : t("parcels.unverifiedManualBadge")}
                        </span>
                        {(() => {
                          const svStatus: SurveyVerificationStatus =
                            detail.parcel.survey_verification_status ?? "pending";
                          const svMeta: Record<
                            SurveyVerificationStatus,
                            { label: string; cls: string }
                          > = {
                            pending: {
                              label: t("parcels.surveyReviewPending"),
                              cls: "border-slate-300 bg-slate-100 text-slate-800",
                            },
                            under_review: {
                              label: t("parcels.surveyReviewUnderReview"),
                              cls: "border-sky-300 bg-sky-50 text-sky-900",
                            },
                            verified: {
                              label: t("parcels.surveyReviewVerified"),
                              cls: "border-emerald-300 bg-emerald-50 text-emerald-900",
                            },
                            rejected: {
                              label: t("parcels.surveyReviewRejected"),
                              cls: "border-rose-300 bg-rose-50 text-rose-900",
                            },
                          };
                          const info = svMeta[svStatus] ?? svMeta.pending;
                          return (
                            <span
                              className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${info.cls}`}
                            >
                              {info.label}
                            </span>
                          );
                        })()}
                      </div>
                    </div>

                    {detail.parcel.survey_verification_status !== "verified" && (
                      <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs text-amber-900">
                        {detail.parcel.survey_verification_status === "rejected"
                          ? t("parcels.surveyRejectedBanner")
                          : !detail.parcel.is_verified_geometry
                            ? t("parcels.surveyProvisionalBanner")
                            : t("parcels.surveyAwaitingBanner")}
                      </p>
                    )}

                    {detail.active_geometry && (
                      <>
                        {(() => {
                          const c = convertAreaFromSqmAllUnits(
                            detail.active_geometry.area_sqm,
                          );
                          const isMapOrManual = !detail.parcel.is_verified_geometry;
                          return (
                            <dl
                              dir="ltr"
                              className="mt-3 grid gap-2 rounded-lg bg-slate-50 p-3 text-xs sm:grid-cols-5"
                            >
                              <div>
                                <dt className="text-slate-500">
                                  Measured Area ({isMapOrManual ? "Map/Manual Draft" : "Survey CRS"})
                                </dt>
                                <dd className="font-semibold text-slate-900">
                                  {formatAreaFromSqm(detail.active_geometry.area_sqm, unitSystem)}
                                </dd>
                              </div>
                              <div>
                                <dt className="text-slate-500">Metric (m² / Hectares)</dt>
                                <dd className="font-semibold text-slate-900">
                                  {c.m2.toLocaleString("en-IN", { maximumFractionDigits: 2 })} m² (
                                  {c.hectare.toFixed(4)} ha)
                                </dd>
                              </div>
                              <div>
                                <dt className="text-slate-500">Imperial (Sq Ft / Sq Yd)</dt>
                                <dd className="font-semibold text-slate-900">
                                  {c.sqft.toLocaleString("en-US", { maximumFractionDigits: 1 })} sq ft /{" "}
                                  {c.sqyd.toFixed(0)} sq yd
                                </dd>
                              </div>
                              <div>
                                <dt className="text-slate-500">Indian Revenue (Acres / Cents)</dt>
                                <dd className="font-semibold text-slate-900">
                                  {c.acre.toFixed(4)} ac ({c.cent.toFixed(2)} cents)
                                </dd>
                              </div>
                              <div>
                                <dt className="text-slate-500">Perimeter / Version</dt>
                                <dd className="font-semibold text-slate-900">
                                  {formatLengthFromMeters(
                                    detail.active_geometry.perimeter_m,
                                    unitSystem,
                                  )}{" "}
                                  • v{detail.active_geometry.version}{" "}
                                  {detail.active_geometry.is_immutable_source
                                    ? "(Source)"
                                    : "(Draft)"}
                                </dd>
                              </div>
                            </dl>
                          );
                        })()}
                      </>
                    )}

                    {/* Registered Location, Source Provenance & Verification Details */}
                    <div className="mt-3 grid gap-2 border-t border-slate-100 pt-2.5 text-xs text-slate-700 sm:grid-cols-3">
                      <div>
                        <span className="text-slate-500">Source Authority:</span>{" "}
                        {detail.parcel.source_authority ||
                          reg?.verification_source ||
                          PARCEL_SOURCE_LABELS[detail.parcel.source_status]}
                      </div>
                      <div>
                        <span className="text-slate-500">Survey / Record Date:</span>{" "}
                        {detail.parcel.survey_date ||
                          reg?.verification_date ||
                          "Not recorded (provisional)"}
                      </div>
                      <div>
                        <span className="text-slate-500">Stated Accuracy:</span>{" "}
                        {detail.parcel.stated_accuracy ||
                          (detail.parcel.is_verified_geometry
                            ? "Surveyed CRS coordinates"
                            : "Provisional draft — verify with surveyor")}
                      </div>
                    </div>

                    {reg && (
                      <div className="mt-2 grid gap-2 border-t border-slate-100 pt-2 text-xs text-slate-700 sm:grid-cols-3">
                        <div>
                          <span className="text-slate-500">Location:</span>{" "}
                          {[reg.village || reg.city, reg.mandal_taluk, reg.district, reg.state]
                            .filter(Boolean)
                            .join(", ") || "Not set"}
                          {reg.pin_code ? ` (${reg.pin_code})` : ""}
                        </div>
                        <div>
                          <span className="text-slate-500">Survey Ref:</span>{" "}
                          {reg.survey_number || "—"}
                          {reg.subdivision_number ? ` / ${reg.subdivision_number}` : ""}
                        </div>
                        <div>
                          <span className="text-slate-500">Category / Irrigation:</span>{" "}
                          {reg.land_category}
                          {reg.irrigation_source ? ` • ${reg.irrigation_source}` : ""}
                        </div>
                      </div>
                    )}

                    {/* Actions: Reopen in Wizard, Export PDF, Export GeoJSON, Print */}
                    <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3 text-xs">
                      {canEdit && (
                        <button
                          type="button"
                          onClick={() => {
                            setEditingInWizard(detail);
                            setWizardOpen(true);
                          }}
                          className="rounded-lg border border-sky-300 bg-sky-50 px-3 py-1.5 font-semibold text-sky-900 hover:bg-sky-100"
                        >
                          {t("parcels.editInWizardBtn")}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() =>
                          void triggerDownload(
                            `/parcels/${detail.parcel.id}/export/summary-pdf`,
                            `${detail.parcel.name.toLowerCase().replace(/\s+/g, "_")}_summary.pdf`,
                          )
                        }
                        className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-800 hover:bg-slate-50"
                      >
                        {t("parcels.downloadPdfBtn")}
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void triggerDownload(
                            `/parcels/${detail.parcel.id}/export/geojson`,
                            `${detail.parcel.name.toLowerCase().replace(/\s+/g, "_")}_boundary.geojson`,
                          )
                        }
                        className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-800 hover:bg-slate-50"
                      >
                        {t("parcels.downloadGeojsonBtn")}
                      </button>
                      <button
                        type="button"
                        onClick={() => window.print()}
                        className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-800 hover:bg-slate-50"
                      >
                        {t("parcels.printSummaryBtn")}
                      </button>
                    </div>

                    {detail.source_document && (
                      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-xs text-slate-600">
                        <span>
                          File: <strong>{detail.source_document.original_filename}</strong> (SHA-256:{" "}
                          <code>{detail.source_document.checksum.slice(0, 12)}…</code>)
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            void handleDownloadOriginal(
                              detail.source_document!.id,
                              detail.source_document!.original_filename,
                            )
                          }
                          className="rounded border border-slate-300 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-50"
                        >
                          Download original GeoJSON
                        </button>
                      </div>
                    )}
                  </div>

                  {/* Formal Survey Verification Workflow & Audit History */}
                  <div className="rounded-xl border border-slate-200 bg-white p-4 text-xs">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <h4 className="text-sm font-semibold text-slate-900">
                          {t("parcels.workflowTitle")}
                        </h4>
                        <p className="mt-0.5 text-[11px] text-slate-600">
                          {t("parcels.workflowScopeNote")}
                        </p>
                      </div>
                      <span className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 font-medium text-slate-700">
                        Status: {detail.parcel.survey_verification_status ?? "pending"}
                      </span>
                    </div>

                    {canVerifySurvey ? (
                      <div className="mt-3 space-y-2 rounded-lg border border-slate-200 bg-slate-50/70 p-3">
                        <div className="grid gap-2 sm:grid-cols-3">
                          <input
                            type="text"
                            aria-label="Verification authority"
                            value={verifyAuthority}
                            onChange={(e) => setVerifyAuthority(e.target.value)}
                            placeholder="Licensed surveyor / revenue office"
                            className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                          />
                          <input
                            type="text"
                            aria-label="Verification survey date"
                            value={verifyDate}
                            onChange={(e) => setVerifyDate(e.target.value)}
                            placeholder="Survey date (YYYY-MM-DD)"
                            className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                          />
                          <input
                            type="text"
                            aria-label="Verification review notes"
                            value={verifyNotes}
                            onChange={(e) => setVerifyNotes(e.target.value)}
                            placeholder="Review notes / rejection reason"
                            className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                          />
                        </div>
                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            disabled={submittingVerification}
                            onClick={() => void handleSurveyVerificationDecision("under_review")}
                            className="rounded border border-sky-300 bg-sky-50 px-2.5 py-1 font-medium text-sky-900 hover:bg-sky-100 disabled:opacity-50"
                          >
                            Mark Under Review
                          </button>
                          <button
                            type="button"
                            disabled={submittingVerification}
                            onClick={() => void handleSurveyVerificationDecision("verified")}
                            className="rounded border border-emerald-600 bg-emerald-600 px-2.5 py-1 font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
                          >
                            Verify Survey Docs
                          </button>
                          <button
                            type="button"
                            disabled={submittingVerification}
                            onClick={() => void handleSurveyVerificationDecision("rejected")}
                            className="rounded border border-rose-300 bg-rose-50 px-2.5 py-1 font-medium text-rose-800 hover:bg-rose-100 disabled:opacity-50"
                          >
                            Reject Survey
                          </button>
                        </div>
                      </div>
                    ) : (
                      <p className="mt-2 text-[11px] text-slate-500">
                        Only the project owner or an assigned surveyor can mark a parcel survey
                        under review, verified, or rejected.
                      </p>
                    )}

                    {(detail.verification_history?.length ?? 0) > 0 && (
                      <ul className="mt-3 space-y-1.5">
                        {detail.verification_history?.map((rec) => (
                          <li
                            key={rec.id}
                            className="rounded border border-slate-100 bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-700"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span>
                                <strong>
                                  {rec.from_status} → {rec.to_status}
                                </strong>{" "}
                                by {rec.reviewer_name ?? rec.decision_by} ({rec.reviewer_role})
                              </span>
                              <span className="text-slate-500">
                                {new Date(rec.created_at).toLocaleString()}
                              </span>
                            </div>
                            {rec.notes && <p className="mt-0.5 text-slate-600">{rec.notes}</p>}
                            <p className="mt-0.5 text-[10px] text-slate-500">
                              {rec.review_scope_note}
                            </p>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {/* Supporting Photos & Documents Panel */}
                  <div className="rounded-xl border border-slate-200 bg-white p-4 text-xs">
                    <h4 className="text-sm font-semibold text-slate-900">
                      Supporting Photos &amp; Land Documents ({detail.attachments?.length ?? 0})
                    </h4>
                    {(detail.attachments?.length ?? 0) > 0 && (
                      <ul className="mt-2 space-y-1.5">
                        {detail.attachments?.map((att) => (
                          <li
                            key={att.id}
                            className="flex items-center justify-between gap-2 rounded bg-slate-50 px-2.5 py-1.5"
                          >
                            <span>
                              <strong>{att.original_filename}</strong> ({att.category},{" "}
                              {(att.file_size_bytes / 1024).toFixed(1)} KB)
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                void handleDownloadAttachment(att.id, att.original_filename)
                              }
                              className="rounded border border-slate-300 bg-white px-2 py-0.5 font-medium text-slate-700 hover:bg-slate-100"
                            >
                              Download
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}
                    {canEdit && (
                      <form
                        onSubmit={(e) => void handleUploadAttachment(e)}
                        className="mt-3 flex flex-wrap items-center gap-2"
                      >
                        <select
                          aria-label="Attachment category"
                          value={attCategory}
                          onChange={(e) => setAttCategory(e.target.value)}
                          className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                        >
                          <option value="photo">Site Photo</option>
                          <option value="fmb_sketch">FMB / Sketch</option>
                          <option value="title_record">Land Document / Record</option>
                          <option value="supporting_doc">Other Document</option>
                        </select>
                        <input
                          type="file"
                          aria-label="Upload parcel attachment"
                          accept=".jpg,.jpeg,.png,.webp,.pdf,.geojson,.json"
                          onChange={(e) => setAttFile(e.target.files?.[0] ?? null)}
                          className="text-xs"
                        />
                        <button
                          type="submit"
                          disabled={!attFile || uploadingAtt}
                          className="rounded bg-slate-900 px-3 py-1 font-medium text-white disabled:opacity-50"
                        >
                          {uploadingAtt ? "Uploading..." : "Upload File"}
                        </button>
                      </form>
                    )}
                  </div>

                  {/* Surveyor GeoJSON import panel when not yet verified source */}
                  {canEdit && !detail.parcel.is_verified_geometry && (
                    <form
                      onSubmit={(e) => void handleImportGeojson(e)}
                      className="rounded-xl border border-sky-200 bg-sky-50/50 p-4"
                    >
                      <h4 className="text-sm font-semibold text-slate-900">
                        Import Surveyed GeoJSON Boundary (Surveyors)
                      </h4>
                      <p className="mt-0.5 text-xs text-slate-600">
                        Original surveyed boundary is stored as read-only source data (v1). Area and
                        perimeter are always projected to metres before calculation.
                      </p>
                      <div className="mt-3 grid gap-3 sm:grid-cols-2">
                        <div>
                          <label
                            htmlFor="geojson-file"
                            className="block text-xs font-medium text-slate-700"
                          >
                            GeoJSON file (.geojson / .json)
                          </label>
                          <input
                            id="geojson-file"
                            type="file"
                            accept=".geojson,.json,application/geo+json,application/json"
                            onChange={(e) => setGeoFile(e.target.files?.[0] ?? null)}
                            className="mt-1 w-full text-xs"
                          />
                        </div>

                        <div>
                          <label
                            htmlFor="geojson-crs"
                            className="block text-xs font-medium text-slate-700"
                          >
                            Coordinate Reference System (CRS)
                          </label>
                          <select
                            id="geojson-crs"
                            value={crs}
                            onChange={(e) => setCrs(e.target.value)}
                            className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                          >
                            <option value="AUTO">Auto-detect from GeoJSON / WGS84</option>
                            <option value="EPSG:4326">EPSG:4326 (WGS84 Lat/Lon)</option>
                            <option value="EPSG:32643">EPSG:32643 (UTM Zone 43N India)</option>
                            <option value="EPSG:32644">EPSG:32644 (UTM Zone 44N India)</option>
                            <option value="LOCAL:METRIC">LOCAL:METRIC (Metres)</option>
                          </select>
                        </div>

                        <input
                          type="text"
                          aria-label="Survey source or authority"
                          value={sourceAuthority}
                          onChange={(e) => setSourceAuthority(e.target.value)}
                          placeholder="Survey authority / licensed surveyor (optional)"
                          className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                        />
                        <input
                          type="text"
                          aria-label="Survey date"
                          value={surveyDate}
                          onChange={(e) => setSurveyDate(e.target.value)}
                          placeholder="Survey date (YYYY-MM-DD, optional)"
                          className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                        />
                        <input
                          type="text"
                          aria-label="Stated accuracy"
                          value={statedAccuracy}
                          onChange={(e) => setStatedAccuracy(e.target.value)}
                          placeholder="Stated accuracy (e.g. +/- 0.05m)"
                          className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                        />
                        <button
                          type="submit"
                          disabled={importing}
                          className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                        >
                          {importing ? "Validating & Importing..." : "Import Verified GeoJSON"}
                        </button>
                      </div>
                    </form>
                  )}

                  {/* 2D Map / Metric Plan */}
                  {detail.active_geometry && (
                    <>
                      <ParcelMap2D
                        geometryVersion={detail.active_geometry}
                        unitSystem={unitSystem}
                      />

                      {/* Validation details */}
                      <div className="rounded-xl border border-slate-200 bg-white p-4">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h4 className="text-sm font-semibold text-slate-900">
                            Geometry &amp; CRS Validation Checks
                          </h4>
                          {detail.versions.length > 1 && (
                            <select
                              aria-label="Select geometry version"
                              value={detail.active_geometry.version}
                              onChange={(e) => setSelectedVersion(Number(e.target.value))}
                              className="rounded border border-slate-300 px-2 py-1 text-xs"
                            >
                              {detail.versions.map((v) => (
                                <option key={v.id} value={v.version}>
                                  v{v.version} {v.is_immutable_source ? "(Immutable Source)" : ""}
                                </option>
                              ))}
                            </select>
                          )}
                        </div>
                        <ul className="mt-2 space-y-1.5 text-xs">
                          {detail.active_geometry.validation_details_json.map((chk, idx) => (
                            <li
                              key={`${chk.check}-${idx}`}
                              className={`rounded px-2.5 py-1.5 ${
                                chk.status === "pass"
                                  ? "bg-emerald-50 text-emerald-900"
                                  : "bg-amber-50 text-amber-900"
                              }`}
                            >
                              <strong>{chk.check}</strong> ({chk.status}): {chk.message}
                            </li>
                          ))}
                        </ul>
                      </div>

                      {/* Raw GeoJSON site feature form for advanced users */}
                      {canEdit && (
                        <form
                          onSubmit={(e) => void handleAddSiteFeature(e)}
                          className="rounded-xl border border-slate-200 bg-slate-50 p-4"
                        >
                          <h4 className="text-sm font-semibold text-slate-900">
                            Mark Existing Site Feature (Creates New Working Copy)
                          </h4>
                          <div className="mt-2 grid gap-2 sm:grid-cols-3">
                            <select
                              aria-label="Site feature type"
                              value={sfType}
                              onChange={(e) => setSfType(e.target.value as SiteFeatureType)}
                              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                            >
                              {Object.entries(SITE_FEATURE_LABELS).map(([val, label]) => (
                                <option key={val} value={val}>
                                  {label}
                                </option>
                              ))}
                            </select>
                            <input
                              type="text"
                              required
                              aria-label="Site feature label"
                              value={sfLabel}
                              onChange={(e) => setSfLabel(e.target.value)}
                              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                            />
                            <button
                              type="submit"
                              disabled={savingFeatures}
                              className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                            >
                              {savingFeatures ? "Saving..." : "+ Add Feature to Working Copy"}
                            </button>
                          </div>
                          <textarea
                            rows={2}
                            aria-label="Site feature GeoJSON geometry"
                            value={sfGeoJsonText}
                            onChange={(e) => setSfGeoJsonText(e.target.value)}
                            className="mt-2 w-full rounded-lg border border-slate-300 bg-white p-2 font-mono text-[11px]"
                          />
                        </form>
                      )}
                    </>
                  )}
                </div>
              )
            )}
          </div>
        )
      )}
    </div>
  );
}
