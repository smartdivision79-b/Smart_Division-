import type {
  AiActionConfirmResponse,
  AllocationMode,
  ApprovalRecord,
  AreaUnit,
  AssistantHistoryResponse,
  AssistantTurnResponse,
  AuditEvent,
  BuildingConceptItem,
  CommentItem,
  ConstraintSeverity,
  ConstraintSource,
  CostSummaryResponse,
  DocumentExportItem,
  DownloadLinkResponse,
  DrainageScreeningResult,
  GeocodeSearchResponse,
  GisProvidersResponse,
  InvitationStatus,
  LandCategory,
  LandIdentificationMethod,
  LandReferenceSearchResponse,
  LandRegistrationStatus,
  LandShapeType,
  LanguageOption,
  LayoutComparison,
  LayoutConstraint,
  LayoutDetail,
  LayoutEditPreviewResponse,
  LayoutScorecard,
  LayoutSummary,
  LayoutValidationItem,
  ManualShapePreviewResponse,
  Model3DScene,
  Owner,
  OwnerPreferenceHistory,
  OwnerPreferenceInput,
  OwnerShareSummary,
  PreferenceMatchingReport,
  RequirementAnalysis,
  Parcel,
  ParcelAttachment,
  ParcelGeometryResponse,
  PlotGeometryInput,
  Project,
  ProjectMember,
  ProjectRole,
  ProjectStatus,
  ReverseGeocodeResponse,
  RevisionItem,
  RoadGeometryInput,
  RulesOverviewResponse,
  SharedAreaPolicy,
  SiteFeatureType,
  StreetViewStatusResponse,
  SurveyVerificationStatus,
  TerrainDatasetItem,
  TokenResponse,
  UnitSystem,
  User,
  VoteTally,
} from "../types/api";

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  details?: Record<string, unknown>;

  constructor(message: string, status: number, details?: Record<string, unknown>) {
    super(message);
    this.status = status;
    this.details = details;
  }
}

async function request<T>(
  path: string,
  options: {
    method?: string;
    token?: string | null;
    body?: unknown;
  } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (options.token) {
    headers["Authorization"] = `Bearer ${options.token}`;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  if (!response.ok) {
    let detail = `Request failed (HTTP ${response.status})`;
    let detailObj: Record<string, unknown> | undefined;
    try {
      const errJson = (await response.json()) as {
        detail?:
          | string
          | Record<string, unknown>
          | Array<{ msg?: string; loc?: Array<string | number> }>;
      };
      if (typeof errJson.detail === "string") {
        detail = errJson.detail;
      } else if (Array.isArray(errJson.detail) && errJson.detail.length > 0) {
        detail = errJson.detail
          .map((item) => item.msg ?? "Validation error")
          .join("; ");
      } else if (
        errJson.detail &&
        typeof errJson.detail === "object" &&
        !Array.isArray(errJson.detail)
      ) {
        const obj = errJson.detail;
        detailObj = obj;
        if (typeof obj.message === "string") {
          detail = obj.message;
        }
      }
    } catch {
      // Keep fallback message when response body is not JSON
    }
    throw new ApiError(detail, response.status, detailObj);
  }

  return (await response.json()) as T;
}

export function registerUser(payload: {
  email: string;
  display_name: string;
  password: string;
  preferred_language?: string;
}): Promise<TokenResponse> {
  return request<TokenResponse>("/auth/register", { method: "POST", body: payload });
}

export function loginUser(payload: {
  email: string;
  password: string;
}): Promise<TokenResponse> {
  return request<TokenResponse>("/auth/login", { method: "POST", body: payload });
}

export function fetchCurrentUser(token: string): Promise<User> {
  return request<User>("/auth/me", { token });
}

export function updateUserProfile(
  token: string,
  payload: { preferred_language?: string; display_name?: string },
): Promise<User> {
  return request<User>("/auth/me", { method: "PATCH", token, body: payload });
}

export function getSupportedLanguages(): Promise<LanguageOption[]> {
  return request<LanguageOption[]>("/auth/languages");
}

export function listProjects(
  token: string,
  filters: {
    q?: string;
    status?: ProjectStatus | "";
    role?: ProjectRole | "";
    include_archived?: boolean;
  } = {},
): Promise<Project[]> {
  const params = new URLSearchParams();
  if (filters.q?.trim()) params.set("q", filters.q.trim());
  if (filters.status) params.set("status", filters.status);
  if (filters.role) params.set("role", filters.role);
  if (filters.include_archived) params.set("include_archived", "true");
  const qs = params.toString();
  return request<Project[]>(`/projects${qs ? `?${qs}` : ""}`, { token });
}

export function createProject(
  token: string,
  payload: {
    name: string;
    location: string;
    description: string;
    default_units: UnitSystem;
    currency: string;
    allocation_mode: AllocationMode;
    shared_area_policy: SharedAreaPolicy;
    estimated_area_value?: number;
    estimated_area_unit?: AreaUnit;
  },
): Promise<Project> {
  return request<Project>("/projects", { method: "POST", token, body: payload });
}

export function getProject(token: string, projectId: string): Promise<Project> {
  return request<Project>(`/projects/${projectId}`, { token });
}

export function updateProject(
  token: string,
  projectId: string,
  payload: Partial<{
    name: string;
    location: string;
    description: string;
    status: ProjectStatus;
    default_units: UnitSystem;
    currency: string;
    allocation_mode: AllocationMode;
    shared_area_policy: SharedAreaPolicy;
    estimated_area_value: number;
    estimated_area_unit: AreaUnit;
  }>,
): Promise<Project> {
  return request<Project>(`/projects/${projectId}`, {
    method: "PATCH",
    token,
    body: payload,
  });
}

export function listMembers(token: string, projectId: string): Promise<ProjectMember[]> {
  return request<ProjectMember[]>(`/projects/${projectId}/members`, { token });
}

export function inviteMember(
  token: string,
  projectId: string,
  payload: {
    email: string;
    role: ProjectRole;
    is_required_approver: boolean;
    invitation_status: InvitationStatus;
  },
): Promise<ProjectMember> {
  return request<ProjectMember>(`/projects/${projectId}/members`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function updateMember(
  token: string,
  projectId: string,
  memberId: string,
  payload: Partial<{
    role: ProjectRole;
    is_required_approver: boolean;
    invitation_status: InvitationStatus;
  }>,
): Promise<ProjectMember> {
  return request<ProjectMember>(`/projects/${projectId}/members/${memberId}`, {
    method: "PATCH",
    token,
    body: payload,
  });
}

export function respondToInvitation(
  token: string,
  projectId: string,
  decision: "accept" | "decline",
): Promise<ProjectMember> {
  return request<ProjectMember>(`/projects/${projectId}/members/respond`, {
    method: "POST",
    token,
    body: { decision },
  });
}

export function listOwners(token: string, projectId: string): Promise<Owner[]> {
  return request<Owner[]>(`/projects/${projectId}/owners`, { token });
}

export function getOwnersSummary(token: string, projectId: string): Promise<OwnerShareSummary> {
  return request<OwnerShareSummary>(`/projects/${projectId}/owners/summary`, { token });
}

export function getRequirementAnalysis(
  token: string,
  projectId: string,
): Promise<RequirementAnalysis> {
  return request<RequirementAnalysis>(`/projects/${projectId}/owners/requirement-analysis`, {
    token,
  });
}

export function getPreferenceMatching(
  token: string,
  projectId: string,
  options: { layoutId?: string; useAi?: boolean } = {},
): Promise<PreferenceMatchingReport> {
  const params = new URLSearchParams();
  if (options.layoutId) params.set("layout_id", options.layoutId);
  if (options.useAi) params.set("use_ai", "true");
  const qs = params.toString();
  return request<PreferenceMatchingReport>(
    `/projects/${projectId}/preference-matching${qs ? `?${qs}` : ""}`,
    { token },
  );
}

export function addOwner(
  token: string,
  projectId: string,
  payload: {
    display_name: string;
    user_id?: string | null;
    contact_reference?: string | null;
    ownership_share?: number | null;
    preferred_plot_area_sqm?: number | null;
    supporting_record_reference?: string | null;
  },
): Promise<Owner> {
  return request<Owner>(`/projects/${projectId}/owners`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function addOwners(
  token: string,
  projectId: string,
  owners: Array<{
    display_name: string;
    user_id?: string | null;
    contact_reference?: string | null;
    ownership_share?: number | null;
    preferred_plot_area_sqm?: number | null;
    supporting_record_reference?: string | null;
  }>,
): Promise<Owner[]> {
  return request<Owner[]>(`/projects/${projectId}/owners/bulk`, {
    method: "POST",
    token,
    body: { owners },
  });
}

export function updateOwner(
  token: string,
  ownerId: string,
  payload: Partial<{
    display_name: string;
    user_id: string | null;
    contact_reference: string | null;
    ownership_share: number | null;
    preferred_plot_area_sqm: number | null;
    ownership_verification_status: "unverified" | "records_checked";
    supporting_record_reference: string | null;
  }>,
): Promise<Owner> {
  return request<Owner>(`/owners/${ownerId}`, {
    method: "PATCH",
    token,
    body: payload,
  });
}

export function putOwnerPreferences(
  token: string,
  ownerId: string,
  preferences: OwnerPreferenceInput[],
): Promise<OwnerPreferenceHistory> {
  return request<OwnerPreferenceHistory>(`/owners/${ownerId}/preferences`, {
    method: "PUT",
    token,
    body: { preferences },
  });
}

export function getOwnerPreferences(
  token: string,
  ownerId: string,
  includeHistory = true,
): Promise<OwnerPreferenceHistory> {
  return request<OwnerPreferenceHistory>(
    `/owners/${ownerId}/preferences?include_history=${includeHistory ? "true" : "false"}`,
    { token },
  );
}

export function listConstraints(
  token: string,
  projectId: string,
): Promise<LayoutConstraint[]> {
  return request<LayoutConstraint[]>(`/projects/${projectId}/constraints`, { token });
}

export function createConstraint(
  token: string,
  projectId: string,
  payload: {
    type: string;
    parameters_json: Record<string, unknown>;
    source: ConstraintSource;
    severity: ConstraintSeverity;
    enabled: boolean;
  },
): Promise<LayoutConstraint> {
  return request<LayoutConstraint>(`/projects/${projectId}/constraints`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function updateConstraint(
  token: string,
  projectId: string,
  constraintId: string,
  payload: Partial<{
    parameters_json: Record<string, unknown>;
    source: ConstraintSource;
    severity: ConstraintSeverity;
    enabled: boolean;
  }>,
): Promise<LayoutConstraint> {
  return request<LayoutConstraint>(`/projects/${projectId}/constraints/${constraintId}`, {
    method: "PATCH",
    token,
    body: payload,
  });
}

export function listAuditEvents(
  token: string,
  projectId: string,
): Promise<AuditEvent[]> {
  return request<AuditEvent[]>(`/projects/${projectId}/audit-events`, { token });
}

export function listParcels(token: string, projectId: string): Promise<Parcel[]> {
  return request<Parcel[]>(`/projects/${projectId}/parcels`, { token });
}

export interface ParcelRegistrationPayload {
  registration_status?: LandRegistrationStatus;
  is_draft?: boolean;
  identification_method?: LandIdentificationMethod;
  land_description?: string;
  preferred_area_unit?: AreaUnit;
  country?: string;
  state?: string;
  district?: string;
  mandal_taluk?: string;
  village?: string;
  city?: string;
  pin_code?: string;
  centroid_lat?: number | null;
  centroid_lon?: number | null;
  location_source?: string;
  location_confidence?: string;
  survey_number?: string;
  subdivision_number?: string;
  shape_type?: LandShapeType;
  manual_dimensions_json?: Record<string, unknown>;
  land_category?: LandCategory;
  road_access?: string;
  water_availability?: string;
  irrigation_source?: string;
  soil_type?: string;
  current_land_use?: string;
}

export function createParcel(
  token: string,
  projectId: string,
  payload: {
    name: string;
    area_value?: number;
    area_unit?: AreaUnit;
    length_m?: number;
    width_m?: number;
    shape_type?: LandShapeType;
    manual_dimensions?: Record<string, unknown>;
    crs?: string;
    survey_date?: string;
    source_authority?: string;
    stated_accuracy?: string;
    registration?: ParcelRegistrationPayload;
  },
): Promise<Parcel> {
  return request<Parcel>(`/projects/${projectId}/parcels`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function previewManualShape(
  token: string,
  projectId: string,
  payload: {
    shape_type: LandShapeType;
    dimensions: Record<string, unknown>;
    area_unit?: AreaUnit;
  },
): Promise<ManualShapePreviewResponse> {
  return request<ManualShapePreviewResponse>(`/projects/${projectId}/parcels/manual-shape-preview`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function updateParcelRegistration(
  token: string,
  parcelId: string,
  payload: ParcelRegistrationPayload,
): Promise<ParcelGeometryResponse> {
  return request<ParcelGeometryResponse>(`/parcels/${parcelId}/registration`, {
    method: "PATCH",
    token,
    body: payload,
  });
}

export function saveMapBoundaryDraft(
  token: string,
  parcelId: string,
  payload: {
    geojson: Record<string, unknown>;
    crs?: string;
    notes?: string;
    submit_registration?: boolean;
    site_features?: Array<{
      id?: string;
      feature_type: SiteFeatureType;
      label: string;
      geometry: Record<string, unknown>;
      crs?: string;
      notes?: string;
    }>;
  },
): Promise<ParcelGeometryResponse> {
  return request<ParcelGeometryResponse>(`/parcels/${parcelId}/boundary-draft`, {
    method: "POST",
    token,
    body: payload,
  });
}

export async function uploadParcelAttachment(
  token: string,
  parcelId: string,
  formData: FormData,
): Promise<ParcelAttachment> {
  const response = await fetch(`${API_BASE_URL}/parcels/${parcelId}/attachments`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: formData,
  });
  if (!response.ok) {
    let detail = `Upload failed (HTTP ${response.status})`;
    try {
      const errJson = (await response.json()) as { detail?: string };
      if (typeof errJson.detail === "string") detail = errJson.detail;
    } catch {
      // Ignore non-JSON error
    }
    throw new ApiError(detail, response.status);
  }
  return (await response.json()) as ParcelAttachment;
}

export function getParcelAttachmentLink(
  token: string,
  attachmentId: string,
): Promise<DownloadLinkResponse> {
  return request<DownloadLinkResponse>(`/parcel-attachments/${attachmentId}/link`, { token });
}

export async function downloadAuthenticatedBlob(
  token: string,
  relativePath: string,
): Promise<Blob> {
  const response = await fetch(`${API_BASE_URL}${relativePath}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) {
    throw new ApiError(`Download failed (HTTP ${response.status})`, response.status);
  }
  return response.blob();
}

export async function importParcelGeojson(
  token: string,
  parcelId: string,
  formData: FormData,
): Promise<ParcelGeometryResponse> {
  const response = await fetch(`${API_BASE_URL}/parcels/${parcelId}/imports`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: formData,
  });
  if (!response.ok) {
    let detail = `Import failed (HTTP ${response.status})`;
    try {
      const errJson = (await response.json()) as { detail?: string };
      if (typeof errJson.detail === "string") detail = errJson.detail;
    } catch {
      // Keep fallback message
    }
    throw new ApiError(detail, response.status);
  }
  return (await response.json()) as ParcelGeometryResponse;
}

export function getParcelGeometry(
  token: string,
  parcelId: string,
  version?: number,
): Promise<ParcelGeometryResponse> {
  const qs = version !== undefined ? `?version=${version}` : "";
  return request<ParcelGeometryResponse>(`/parcels/${parcelId}/geometry${qs}`, { token });
}

export function submitSurveyVerification(
  token: string,
  parcelId: string,
  payload: {
    status: SurveyVerificationStatus;
    source_authority?: string;
    survey_date?: string;
    evidence_document_id?: string;
    notes?: string;
  },
): Promise<ParcelGeometryResponse> {
  return request<ParcelGeometryResponse>(`/parcels/${parcelId}/survey-verification`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function updateSiteFeatures(
  token: string,
  parcelId: string,
  payload: {
    notes: string;
    features: Array<{
      feature_type: SiteFeatureType;
      label: string;
      geometry: Record<string, unknown>;
      crs?: string;
      notes?: string;
    }>;
  },
): Promise<ParcelGeometryResponse> {
  return request<ParcelGeometryResponse>(`/parcels/${parcelId}/site-features`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function getSurveyDownloadLink(
  token: string,
  docId: string,
): Promise<DownloadLinkResponse> {
  return request<DownloadLinkResponse>(`/survey-documents/${docId}/link`, { token });
}

export function generateLayouts(
  token: string,
  projectId: string,
  payload: {
    parcel_id?: string;
    mode?: AllocationMode;
    shared_area_policy?: SharedAreaPolicy;
    shared_road_area_sqm?: number;
    road_width_m?: number;
    seed?: number;
    num_alternatives?: number;
  },
): Promise<LayoutDetail[]> {
  return request<LayoutDetail[]>(`/projects/${projectId}/layouts/generate`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function listLayouts(token: string, projectId: string): Promise<LayoutSummary[]> {
  return request<LayoutSummary[]>(`/projects/${projectId}/layouts`, { token });
}

export function getLayoutDetail(token: string, layoutId: string): Promise<LayoutDetail> {
  return request<LayoutDetail>(`/layouts/${layoutId}`, { token });
}

export function validateLayout(
  token: string,
  layoutId: string,
): Promise<LayoutValidationItem[]> {
  return request<LayoutValidationItem[]>(`/layouts/${layoutId}/validate`, {
    method: "POST",
    token,
  });
}

export function getLayoutMetrics(
  token: string,
  layoutId: string,
  weights?: {
    w_area: number;
    w_access: number;
    w_shape: number;
    w_pref: number;
    w_burden: number;
  },
  valuation?: {
    rate_per_sqm?: number;
    valuation_source?: string;
    valuation_date?: string;
  },
): Promise<LayoutScorecard> {
  const params = new URLSearchParams();
  if (weights) {
    params.set("w_area", String(weights.w_area));
    params.set("w_access", String(weights.w_access));
    params.set("w_shape", String(weights.w_shape));
    params.set("w_pref", String(weights.w_pref));
    params.set("w_burden", String(weights.w_burden));
  }
  if (valuation?.rate_per_sqm && valuation.rate_per_sqm > 0 && valuation.valuation_source) {
    params.set("rate_per_sqm", String(valuation.rate_per_sqm));
    params.set("valuation_source", valuation.valuation_source);
    if (valuation.valuation_date) params.set("valuation_date", valuation.valuation_date);
  }
  const qs = params.toString();
  return request<LayoutScorecard>(`/layouts/${layoutId}/metrics${qs ? `?${qs}` : ""}`, {
    token,
  });
}

export function getLayoutComparison(
  token: string,
  layoutId: string,
  weights?: {
    w_area: number;
    w_access: number;
    w_shape: number;
    w_pref: number;
    w_burden: number;
  },
  valuation?: {
    rate_per_sqm?: number;
    valuation_source?: string;
    valuation_date?: string;
  },
): Promise<LayoutComparison> {
  const params = new URLSearchParams();
  if (weights) {
    params.set("w_area", String(weights.w_area));
    params.set("w_access", String(weights.w_access));
    params.set("w_shape", String(weights.w_shape));
    params.set("w_pref", String(weights.w_pref));
    params.set("w_burden", String(weights.w_burden));
  }
  if (valuation?.rate_per_sqm && valuation.rate_per_sqm > 0 && valuation.valuation_source) {
    params.set("rate_per_sqm", String(valuation.rate_per_sqm));
    params.set("valuation_source", valuation.valuation_source);
    if (valuation.valuation_date) params.set("valuation_date", valuation.valuation_date);
  }
  const qs = params.toString();
  return request<LayoutComparison>(
    `/layouts/${layoutId}/comparison${qs ? `?${qs}` : ""}`,
    { token },
  );
}

export function listComments(token: string, projectId: string): Promise<CommentItem[]> {
  return request<CommentItem[]>(`/projects/${projectId}/comments`, { token });
}

export function createComment(
  token: string,
  projectId: string,
  payload: {
    layout_id?: string | null;
    plot_id?: string | null;
    map_x?: number | null;
    map_y?: number | null;
    body: string;
  },
): Promise<CommentItem> {
  return request<CommentItem>(`/projects/${projectId}/comments`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function getProjectVotes(token: string, projectId: string): Promise<VoteTally> {
  return request<VoteTally>(`/projects/${projectId}/votes`, { token });
}

export function castVote(
  token: string,
  projectId: string,
  payload: { layout_id: string; layout_version?: number; rationale?: string },
): Promise<VoteTally> {
  return request<VoteTally>(`/projects/${projectId}/votes`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function finalizeApproval(
  token: string,
  projectId: string,
  payload: { layout_id: string; layout_version: number; acknowledge_notice: boolean },
): Promise<ApprovalRecord> {
  return request<ApprovalRecord>(`/projects/${projectId}/approvals`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function listApprovals(token: string, projectId: string): Promise<ApprovalRecord[]> {
  return request<ApprovalRecord[]>(`/projects/${projectId}/approvals`, { token });
}

export function listRevisions(token: string, projectId: string): Promise<RevisionItem[]> {
  return request<RevisionItem[]>(`/projects/${projectId}/revisions`, { token });
}

export function listChangeRequests(
  token: string,
  projectId: string,
): Promise<import("../types/api").ChangeRequestItem[]> {
  return request<import("../types/api").ChangeRequestItem[]>(
    `/projects/${projectId}/change-requests`,
    { token },
  );
}

export function createChangeRequest(
  token: string,
  projectId: string,
  payload: {
    layout_id?: string | null;
    plot_id?: string | null;
    category: string;
    title: string;
    description: string;
  },
): Promise<import("../types/api").ChangeRequestItem> {
  return request<import("../types/api").ChangeRequestItem>(
    `/projects/${projectId}/change-requests`,
    {
      method: "POST",
      token,
      body: payload,
    },
  );
}

export function respondToChangeRequest(
  token: string,
  requestId: string,
  payload: {
    status: import("../types/api").ChangeRequestStatus;
    response_note: string;
  },
): Promise<import("../types/api").ChangeRequestItem> {
  return request<import("../types/api").ChangeRequestItem>(
    `/change-requests/${requestId}/respond`,
    {
      method: "POST",
      token,
      body: payload,
    },
  );
}

export function getAssistantHistory(
  token: string,
  projectId: string,
): Promise<AssistantHistoryResponse> {
  return request<AssistantHistoryResponse>(`/projects/${projectId}/assistant/messages`, {
    token,
  });
}

export function postAssistantMessage(
  token: string,
  projectId: string,
  payload: { content: string; source_layout_id?: string | null; language?: string },
): Promise<AssistantTurnResponse> {
  return request<AssistantTurnResponse>(`/projects/${projectId}/assistant/messages`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function confirmAiAction(
  token: string,
  actionId: string,
  payload: { decision: "confirm" | "reject"; note?: string },
): Promise<AiActionConfirmResponse> {
  return request<AiActionConfirmResponse>(`/ai-actions/${actionId}/confirm`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function previewLayoutEdits(
  token: string,
  layoutId: string,
  payload: {
    expected_version?: number | null;
    plots: PlotGeometryInput[];
    roads?: RoadGeometryInput[] | null;
  },
): Promise<LayoutEditPreviewResponse> {
  return request<LayoutEditPreviewResponse>(`/layouts/${layoutId}/edit-preview`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function commitLayoutEdits(
  token: string,
  layoutId: string,
  payload: {
    expected_version: number;
    summary: string;
    plots: PlotGeometryInput[];
    roads?: RoadGeometryInput[] | null;
  },
): Promise<LayoutDetail> {
  return request<LayoutDetail>(`/layouts/${layoutId}/commit-edit`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function restoreLayoutRevision(
  token: string,
  layoutId: string,
  revisionId: string,
): Promise<LayoutDetail> {
  return request<LayoutDetail>(`/layouts/${layoutId}/restore-revision/${revisionId}`, {
    method: "POST",
    token,
  });
}

export function exportLayoutDocument(
  token: string,
  layoutId: string,
  format: "pdf" | "dxf",
): Promise<DocumentExportItem> {
  return request<DocumentExportItem>(`/layouts/${layoutId}/exports`, {
    method: "POST",
    token,
    body: { format },
  });
}

export function listProjectDocuments(
  token: string,
  projectId: string,
): Promise<DocumentExportItem[]> {
  return request<DocumentExportItem[]>(`/projects/${projectId}/documents`, { token });
}

export function getLayoutModel3D(token: string, layoutId: string): Promise<Model3DScene> {
  return request<Model3DScene>(`/layouts/${layoutId}/model-3d`, { token });
}

export function createBuildingConcept(
  token: string,
  plotId: string,
  payload: {
    concept_type: string;
    stories: number;
    floor_height_m: number;
    footprint_width_m: number;
    footprint_depth_m: number;
    setback_front_m: number;
    setback_side_m: number;
    setback_rear_m: number;
    setback_source: string;
    orientation_deg: number;
    parking_spaces: number;
  },
): Promise<BuildingConceptItem> {
  return request<BuildingConceptItem>(`/plots/${plotId}/building-concepts`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function analyzeParcelTerrain(
  token: string,
  parcelId: string,
  payload: {
    x_min: number;
    y_min: number;
    resolution_m: number;
    vertical_datum: string;
    source: string;
    date?: string | null;
    grid: number[][];
  },
): Promise<TerrainDatasetItem> {
  return request<TerrainDatasetItem>(`/parcels/${parcelId}/terrain-analysis`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function runDrainageScreening(
  token: string,
  layoutId: string,
): Promise<DrainageScreeningResult> {
  return request<DrainageScreeningResult>(`/layouts/${layoutId}/drainage-screening`, {
    method: "POST",
    token,
  });
}

export function getCostEstimates(token: string, layoutId: string): Promise<CostSummaryResponse> {
  return request<CostSummaryResponse>(`/layouts/${layoutId}/cost-estimates`, { token });
}

export function saveCostScenario(
  token: string,
  layoutId: string,
  payload: {
    scenario_name: string;
    currency?: string;
    comparable_value_per_sqm?: number | null;
    comparable_source?: string | null;
    overrides: Array<{
      category: string;
      unit_rate: number;
      source: string;
      assumptions: string;
    }>;
  },
): Promise<CostSummaryResponse> {
  return request<CostSummaryResponse>(`/layouts/${layoutId}/cost-estimates`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function getProjectRules(token: string, projectId: string): Promise<RulesOverviewResponse> {
  return request<RulesOverviewResponse>(`/projects/${projectId}/rules`, { token });
}

export function uploadRuleSource(
  token: string,
  projectId: string,
  payload: {
    jurisdiction: string;
    title: string;
    authority?: string;
    effective_date?: string | null;
    raw_text: string;
  },
): Promise<RulesOverviewResponse> {
  return request<RulesOverviewResponse>(`/projects/${projectId}/rule-sources`, {
    method: "POST",
    token,
    body: payload,
  });
}

export function promoteRuleToConstraint(
  token: string,
  projectId: string,
  ruleId: string,
): Promise<LayoutConstraint> {
  return request<LayoutConstraint>(
    `/projects/${projectId}/rules/${ruleId}/promote-constraint`,
    { method: "POST", token },
  );
}

export function getGisProviders(token: string): Promise<GisProvidersResponse> {
  return request<GisProvidersResponse>("/gis/providers", { token });
}

export function geocodeLocation(
  token: string,
  query: string,
  limit = 6,
): Promise<GeocodeSearchResponse> {
  const q = encodeURIComponent(query);
  return request<GeocodeSearchResponse>(`/gis/geocode?q=${q}&limit=${limit}`, { token });
}

export function reverseGeocodeLocation(
  token: string,
  lat: number,
  lon: number,
): Promise<ReverseGeocodeResponse> {
  return request<ReverseGeocodeResponse>(`/gis/reverse?lat=${lat}&lon=${lon}`, { token });
}

export function getStreetViewStatus(
  token: string,
  lat: number,
  lon: number,
): Promise<StreetViewStatusResponse> {
  return request<StreetViewStatusResponse>(`/gis/streetview/status?lat=${lat}&lon=${lon}`, {
    token,
  });
}

export function searchLandReference(
  token: string,
  payload: {
    country?: string;
    state?: string;
    district?: string;
    mandal_taluk?: string;
    village?: string;
    city?: string;
    pin_code?: string;
    survey_number?: string;
    subdivision_number?: string;
  },
): Promise<LandReferenceSearchResponse> {
  return request<LandReferenceSearchResponse>("/gis/search-land-reference", {
    method: "POST",
    token,
    body: payload,
  });
}
