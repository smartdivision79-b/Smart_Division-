export type ProjectStatus =
  | "draft"
  | "collecting_requirements"
  | "generating"
  | "under_review"
  | "changes_requested"
  | "owners_agreed"
  | "professional_review"
  | "exported"
  | "archived";

export type UnitSystem = "metric" | "imperial";
export type AreaUnit = "m2" | "hectare" | "sqft" | "sqyd" | "acre" | "cent";
export type LandRegistrationStatus =
  | "draft"
  | "user_submitted"
  | "location_detected"
  | "boundary_selected"
  | "documents_uploaded"
  | "pending_verification"
  | "officially_verified";
export type LandIdentificationMethod =
  | "map_polygon"
  | "manual_measurements"
  | "place_survey_search"
  | "survey_geojson";
export type LandShapeType =
  | "square"
  | "rectangle"
  | "triangle"
  | "trapezoid"
  | "irregular"
  | "polygon";
export type LandCategory =
  | "agricultural"
  | "residential"
  | "commercial"
  | "industrial"
  | "plantation"
  | "forest"
  | "grazing"
  | "vacant"
  | "other";
export type ProjectRole =
  | "project_owner"
  | "participant"
  | "surveyor"
  | "professional_editor"
  | "reviewer"
  | "read_only_viewer";
export type InvitationStatus = "active" | "invited" | "declined" | "removed";
export type AllocationMode = "equal_area" | "ownership_share" | "preference_weighted";
export type SharedAreaPolicy =
  | "deduct_shared_first"
  | "preserve_owner_targets"
  | "owner_selected";

export type PreferenceType =
  | "target_area_sqm"
  | "preferred_location"
  | "road_access"
  | "frontage_min_m"
  | "corner_plot"
  | "preferred_shape"
  | "water_access"
  | "agricultural_use"
  | "distance_from_road_m"
  | "privacy"
  | "sunlight_orientation"
  | "amenity_proximity"
  | "adjacency"
  | "garden_open_space"
  | "special_notes";

export type PreferencePriority = "must_have" | "important" | "nice_to_have";
export type OwnershipVerificationStatus = "unverified" | "records_checked";
export type PreferenceSource =
  | "owner_submitted"
  | "admin_entered"
  | "ai_clarified_confirmed"
  | "rule_derived";

export type ConstraintSource =
  | "user_defined"
  | "rule_document"
  | "professionally_verified";
export type ConstraintSeverity = "hard" | "soft" | "review_required";

export type ParcelSourceStatus =
  | "surveyed_geojson"
  | "manual_unverified"
  | "sketch_unverified";

export type SurveyVerificationStatus = "pending" | "under_review" | "verified" | "rejected";

export type ValidationStatus = "valid" | "invalid" | "review_required";

export type SiteFeatureType =
  | "existing_road"
  | "building"
  | "tree"
  | "water_body"
  | "easement"
  | "access_corridor"
  | "restricted_zone"
  | "shared_facility";

export interface LanguageOption {
  code: string;
  english_name: string;
  native_name: string;
  dir: "ltr" | "rtl";
}

export interface User {
  id: string;
  email: string;
  display_name: string;
  status: string;
  preferred_language?: string;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface Project {
  id: string;
  name: string;
  location: string;
  description: string;
  status: ProjectStatus;
  default_units: UnitSystem;
  currency: string;
  allocation_mode: AllocationMode;
  shared_area_policy: SharedAreaPolicy;
  estimated_area_value: number | null;
  estimated_area_unit: AreaUnit | null;
  estimated_area_sqm: number | null;
  estimated_area_is_unverified: boolean;
  created_by: string;
  created_at: string;
  updated_at: string;
  current_user_role: ProjectRole;
  current_user_invitation_status: InvitationStatus;
  member_count: number;
  owner_count: number;
  required_approver_count: number;
  next_action: string;
}

export interface ProjectMember {
  id: string;
  project_id: string;
  user_id: string;
  display_name: string;
  email: string | null;
  role: ProjectRole;
  is_required_approver: boolean;
  invitation_status: InvitationStatus;
  created_at: string;
}

export interface OwnerPreference {
  id: string;
  owner_id: string;
  version: number;
  is_current: boolean;
  preference_type: PreferenceType;
  value_json: Record<string, unknown>;
  priority: PreferencePriority;
  priority_rank: number;
  weight: number;
  is_hard_constraint: boolean;
  rationale: string;
  source: PreferenceSource;
  created_by: string;
  created_at: string;
}

export interface OwnerPreferenceInput {
  preference_type: PreferenceType;
  value_json: Record<string, unknown>;
  priority: PreferencePriority;
  priority_rank?: number | null;
  weight: number;
  is_hard_constraint: boolean;
  rationale?: string;
  source: PreferenceSource;
}

export interface Owner {
  id: string;
  project_id: string;
  user_id: string | null;
  display_name: string;
  contact_reference: string | null;
  ownership_share: number | null;
  preferred_plot_area_sqm: number | null;
  ownership_verification_status: OwnershipVerificationStatus;
  supporting_record_reference: string | null;
  status: string;
  created_at: string;
  updated_at: string;
  current_preferences: OwnerPreference[];
}

export interface OwnerShareSummary {
  project_id: string;
  total_owners: number;
  active_owners: number;
  known_share_owners: number;
  unknown_share_owners: number;
  unknown_share_owner_names: string[];
  entered_share_total_pct: number;
  remaining_share_pct: number;
  share_validation_status:
    | "no_owners"
    | "unknown_shares"
    | "valid_100"
    | "incomplete_under_100"
    | "mixed_incomplete_and_unknown"
    | "over_100_invalid";
  share_validation_message: string;
  unverified_owner_count: number;
  records_checked_owner_count: number;
  safeguard_notice: string;
}

export interface OwnerPreferenceHistory {
  owner_id: string;
  current_version: number;
  current_preferences: OwnerPreference[];
  history: OwnerPreference[];
}

export interface RequirementCompatibilityItem {
  title: string;
  owner_names: string[];
  explanation: string;
}

export interface RequirementConflictItem {
  severity: string;
  conflict_type: string;
  owner_names: string[];
  description: string;
  suggested_resolution: string;
}

export interface RequirementGapItem {
  scope: string;
  owner_name: string | null;
  issue: string;
  severity: string;
  recommended_action: string;
}

export interface OwnerPriorityItem {
  rank: number;
  preference_type: PreferenceType;
  summary: string;
  priority: PreferencePriority;
  weight: number;
  is_hard_constraint: boolean;
  rationale: string;
}

export interface OwnerPrioritySummary {
  owner_id: string;
  display_name: string;
  ownership_share: number | null;
  ownership_verification_status: OwnershipVerificationStatus;
  essential_count: number;
  flexible_count: number;
  priorities: OwnerPriorityItem[];
  missing_notes: string[];
}

export interface RequirementAnalysis {
  project_id: string;
  readiness_status: string;
  readiness_message: string;
  active_owner_count: number;
  owners_with_preferences_count: number;
  available_area_sqm: number | null;
  available_area_source: string;
  reserved_area_sqm: number;
  compatible_items: RequirementCompatibilityItem[];
  conflicts: RequirementConflictItem[];
  missing_or_unclear: RequirementGapItem[];
  owner_summaries: OwnerPrioritySummary[];
  disclaimer: string;
}

export interface PreferenceMatchOption {
  target_id: string;
  target_label: string;
  fit_score: number;
  hard_violations: number;
  zone_tags: string[];
  reasons: string[];
  uncertainties: string[];
}

export interface OwnerMatchingRecommendation {
  owner_id: string;
  owner_name: string;
  current_assigned_plot_label: string | null;
  current_fit_score: number | null;
  recommended_plot_label: string;
  recommended_fit_score: number;
  suitable_options: PreferenceMatchOption[];
  primary_reasons: string[];
  uncertainty_notes: string[];
}

export interface MatchingTradeOff {
  title: string;
  affected_owners: string[];
  trade_off_summary: string;
  score_delta: number;
}

export interface LayoutMatchingRank {
  layout_id: string;
  layout_name: string;
  layout_version: number;
  layout_status: string;
  current_mean_fit_score: number;
  optimized_mean_fit_score: number;
  total_hard_violations: number;
}

export interface PreferenceMatchingReport {
  project_id: string;
  mode: string;
  solver_name: string;
  selected_layout_id: string | null;
  selected_layout_name: string | null;
  parcel_is_verified_geometry: boolean;
  layout_rankings: LayoutMatchingRank[];
  owner_matches: OwnerMatchingRecommendation[];
  trade_offs: MatchingTradeOff[];
  uncertainty_flags: string[];
  ai_provider: string;
  ai_narrative: string | null;
  disclaimer: string;
}

export interface LayoutConstraint {
  id: string;
  project_id: string;
  type: string;
  parameters_json: Record<string, unknown>;
  source: ConstraintSource;
  severity: ConstraintSeverity;
  enabled: boolean;
  created_by: string;
  created_at: string;
  updated_at: string;
  unit_conversions?: Record<string, number>;
  registration?: ParcelRegistration | null;
}

export interface ParcelRegistration {
  id: string;
  parcel_id: string;
  project_id: string;
  registration_status: LandRegistrationStatus | string;
  is_draft: boolean;
  identification_method: LandIdentificationMethod | string;
  land_description: string;
  preferred_area_unit: string;
  country: string;
  state: string;
  district: string;
  mandal_taluk: string;
  village: string;
  city: string;
  pin_code: string;
  centroid_lat: number | null;
  centroid_lon: number | null;
  location_source: string;
  location_confidence: string;
  survey_number: string;
  subdivision_number: string;
  shape_type: string;
  manual_dimensions_json: Record<string, unknown>;
  submitted_coordinates_json: Record<string, unknown> | null;
  land_category: LandCategory | string;
  road_access: string;
  water_availability: string;
  irrigation_source: string;
  soil_type: string;
  current_land_use: string;
  estimated_rate_per_sqm?: number | null;
  valuation_source?: string;
  valuation_date?: string | null;
  verification_source: string | null;
  verification_date: string | null;
  verification_notes: string;
  updated_by: string;
  created_at: string;
  updated_at: string;
}

export interface ParcelAttachment {
  id: string;
  project_id: string;
  parcel_id: string;
  category: string;
  original_filename: string;
  content_type: string;
  file_size_bytes: number;
  checksum: string;
  notes: string;
  uploaded_by: string;
  created_at: string;
}

export interface ManualShapePreviewResponse {
  shape_type: LandShapeType;
  area_sqm: number;
  perimeter_m: number;
  edge_lengths_m: number[];
  unit_conversions: Record<string, number>;
  projected_geometry_geojson: Record<string, unknown>;
  warnings: string[];
}

export interface AuditEvent {
  id: string;
  project_id: string | null;
  actor_id: string;
  actor_display_name: string;
  event_type: string;
  object_type: string;
  object_id: string;
  before_json: Record<string, unknown> | null;
  after_json: Record<string, unknown> | null;
  timestamp: string;
}

export interface Parcel {
  id: string;
  project_id: string;
  name: string;
  source_status: ParcelSourceStatus;
  area_value: number;
  area_unit: AreaUnit;
  area_sqm: number;
  perimeter_m: number | null;
  crs: string;
  projected_crs: string | null;
  survey_date: string | null;
  source_authority: string | null;
  stated_accuracy: string | null;
  is_verified_geometry: boolean;
  survey_verification_status?: SurveyVerificationStatus;
  active_version: number;
  created_by: string;
  created_at: string;
  updated_at: string;
  unit_conversions?: Record<string, number>;
  registration?: ParcelRegistration | null;
}

export interface ParcelRegistration {
  id: string;
  parcel_id: string;
  project_id: string;
  registration_status: LandRegistrationStatus | string;
  is_draft: boolean;
  identification_method: LandIdentificationMethod | string;
  land_description: string;
  preferred_area_unit: string;
  country: string;
  state: string;
  district: string;
  mandal_taluk: string;
  village: string;
  city: string;
  pin_code: string;
  centroid_lat: number | null;
  centroid_lon: number | null;
  location_source: string;
  location_confidence: string;
  survey_number: string;
  subdivision_number: string;
  shape_type: string;
  manual_dimensions_json: Record<string, unknown>;
  submitted_coordinates_json: Record<string, unknown> | null;
  land_category: LandCategory | string;
  road_access: string;
  water_availability: string;
  irrigation_source: string;
  soil_type: string;
  current_land_use: string;
  estimated_rate_per_sqm?: number | null;
  valuation_source?: string;
  valuation_date?: string | null;
  verification_source: string | null;
  verification_date: string | null;
  verification_notes: string;
  updated_by: string;
  created_at: string;
  updated_at: string;
}

export interface ParcelAttachment {
  id: string;
  project_id: string;
  parcel_id: string;
  category: string;
  original_filename: string;
  content_type: string;
  file_size_bytes: number;
  checksum: string;
  notes: string;
  uploaded_by: string;
  created_at: string;
}

export interface ManualShapePreviewResponse {
  shape_type: LandShapeType;
  area_sqm: number;
  perimeter_m: number;
  edge_lengths_m: number[];
  unit_conversions: Record<string, number>;
  projected_geometry_geojson: Record<string, unknown>;
  warnings: string[];
}

export interface SurveyDocument {
  id: string;
  project_id: string;
  parcel_id: string | null;
  original_filename: string;
  file_type: string;
  file_size_bytes: number;
  checksum: string;
  source: string | null;
  survey_date: string | null;
  crs: string;
  units: string;
  stated_accuracy: string | null;
  uploaded_by: string;
  created_at: string;
}

export interface SiteFeature {
  id: string;
  feature_type: SiteFeatureType;
  label: string;
  notes: string;
  projected_geometry: Record<string, unknown>;
  display_wgs84_geometry: Record<string, unknown> | null;
  area_sqm: number;
  length_m: number;
  inside_parcel: boolean;
}

export interface ValidationCheckDetail {
  check: string;
  status: string;
  message: string;
}

export interface ParcelGeometryVersion {
  id: string;
  parcel_id: string;
  version: number;
  is_immutable_source: boolean;
  geometry_geojson: Record<string, unknown>;
  projected_geometry_geojson: Record<string, unknown>;
  display_wgs84_geojson: Record<string, unknown> | null;
  site_features_json: SiteFeature[];
  area_sqm: number;
  perimeter_m: number;
  edge_lengths_m: number[];
  bounds_projected: number[];
  centroid_projected: number[];
  crs: string;
  projected_crs: string;
  validation_status: ValidationStatus;
  validation_details_json: ValidationCheckDetail[];
  source_file_id: string | null;
  checksum: string;
  notes: string;
  created_by: string;
  created_at: string;
}

export interface SurveyVerificationRecord {
  id: string;
  parcel_id: string;
  project_id: string;
  from_status: SurveyVerificationStatus;
  to_status: SurveyVerificationStatus;
  decision_by: string;
  reviewer_name?: string | null;
  reviewer_role: string;
  source_authority?: string | null;
  survey_date?: string | null;
  evidence_document_id?: string | null;
  notes: string;
  review_scope_note: string;
  created_at: string;
}

export interface ParcelGeometryResponse {
  parcel: Parcel;
  active_geometry: ParcelGeometryVersion | null;
  source_document: SurveyDocument | null;
  registration?: ParcelRegistration | null;
  attachments?: ParcelAttachment[];
  verification_history?: SurveyVerificationRecord[];
  versions: ParcelGeometryVersion[];
}

export interface GisLayerSpec {
  id: string;
  name: string;
  category: "base" | "overlay" | "data" | string;
  status:
    | "available"
    | "available_dev_tier"
    | "requires_api_key"
    | "requires_authorized_dataset"
    | string;
  provider_name: string;
  tile_url: string | null;
  overlay_url: string | null;
  wms_layers: string | null;
  attribution: string;
  max_zoom: number;
  dataset_source: string | null;
  dataset_date: string | null;
  limitations: string;
  is_official_legal_layer: boolean;
}

export interface StreetViewCapabilities {
  available: boolean;
  provider_name: string;
  requires_api_key: boolean;
  reason: string;
  legal_disclaimer: string;
}

export interface CadastralCapabilities {
  connected: boolean;
  provider_name: string;
  notice: string;
}

export interface GisProvidersResponse {
  active_geocoding_provider: string;
  layers: GisLayerSpec[];
  street_view: StreetViewCapabilities;
  cadastral_lookup: CadastralCapabilities;
  general_disclaimer: string;
}

export interface GeocodedLocation {
  display_name: string;
  country: string;
  state: string;
  district: string;
  mandal_taluk: string;
  village: string;
  city: string;
  pin_code: string;
  lat: number;
  lon: number;
  bbox: number[] | null;
  provider_source: string;
  precision_level: string;
  confidence_note: string;
}

export interface GeocodeSearchResponse {
  query: string;
  provider_source: string;
  results: GeocodedLocation[];
}

export interface ReverseGeocodeResponse {
  result: GeocodedLocation | null;
  provider_source: string;
  notice: string;
}

export interface StreetViewStatusResponse {
  available: boolean;
  lat: number;
  lon: number;
  provider_name: string;
  image_proxy_url: string | null;
  capture_date: string | null;
  reason: string;
  legal_disclaimer: string;
}

export interface LandReferenceSearchResponse {
  query_summary: string;
  cadastral_connected: boolean;
  cadastral_notice: string;
  official_parcel: Record<string, unknown> | null;
  location_matches: GeocodedLocation[];
}

export interface DownloadLinkResponse {
  doc_id: string;
  expires_in_seconds: number;
  download_url: string;
}

export type LayoutStatus = "valid" | "review_required" | "invalid" | "locked";
export type ValidationCheckStatus = "pass" | "fail" | "review_required";

export interface PlotItem {
  id: string;
  layout_id: string;
  owner_id: string | null;
  owner_name: string | null;
  plot_label: string;
  target_area: number;
  actual_area: number;
  perimeter_m: number;
  frontage_m: number;
  min_width_m: number;
  compactness: number;
  has_road_access: boolean;
  active_version: number;
  score_summary: Record<string, unknown>;
  geometry_geojson: Record<string, unknown>;
  display_wgs84_geojson: Record<string, unknown> | null;
}

export interface RoadItem {
  id: string;
  layout_id: string;
  road_type: string;
  width: number;
  area: number;
  geometry_geojson: Record<string, unknown>;
  display_wgs84_geojson: Record<string, unknown> | null;
  source: string;
}

export interface SharedAreaItem {
  id: string;
  layout_id: string;
  type: string;
  area: number;
  geometry_geojson: Record<string, unknown>;
  display_wgs84_geojson: Record<string, unknown> | null;
  allocation_policy: string;
}

export interface LayoutValidationItem {
  id: string;
  layout_id: string;
  check_type: string;
  status: ValidationCheckStatus;
  severity: ConstraintSeverity;
  details_json: Record<string, unknown>;
  checked_at: string;
}

export interface LayoutSummary {
  id: string;
  project_id: string;
  parcel_id: string;
  parcel_version_id: string;
  name: string;
  mode: AllocationMode;
  shared_area_policy: SharedAreaPolicy;
  status: LayoutStatus;
  version: number;
  algorithm_version: string;
  parameters_json: Record<string, unknown>;
  seed: number;
  is_locked: boolean;
  plot_count: number;
  total_plots_area_sqm: number;
  total_roads_area_sqm: number;
  created_at: string;
  updated_at: string;
}

export interface LayoutDetail extends LayoutSummary {
  projected_crs: string;
  parcel_bounds_projected: number[];
  parcel_geometry_geojson: Record<string, unknown>;
  parcel_wgs84_geojson: Record<string, unknown> | null;
  parcel_site_features?: SiteFeature[];
  plots: PlotItem[];
  roads: RoadItem[];
  shared_areas: SharedAreaItem[];
  validations: LayoutValidationItem[];
}

export interface FairnessCriterion {
  criterion: string;
  weight: number;
  measured_value: number;
  unit: string;
  score: number;
  data_source: string;
  uncertainty: string;
  explanation: string;
}

export interface OwnerPreferenceBreakdownItem {
  preference_type: string;
  priority: string;
  priority_rank: number;
  is_hard_constraint: boolean;
  fit_score: number;
  status: "satisfied" | "partial" | "missed" | "needs_review" | string;
  detail: string;
  rationale: string;
}

export interface OwnerFairnessCard {
  owner_id: string | null;
  owner_name: string;
  plot_id: string;
  plot_label: string;
  actual_area_sqm: number;
  target_area_sqm: number;
  frontage_m: number;
  min_width_m: number;
  compactness: number;
  has_road_access: boolean;
  is_corner: boolean;
  weighted_soft_score: number;
  overall_preference_match_pct?: number;
  constraint_status: string;
  zone_tags?: string[];
  water_distance_m?: number | null;
  estimated_value?: number | null;
  value_share_pct?: number | null;
  valuation_currency?: string | null;
  preference_details?: OwnerPreferenceBreakdownItem[];
  criteria: FairnessCriterion[];
}

export interface LayoutScorecard {
  layout_id: string;
  layout_name: string;
  layout_version: number;
  layout_status: string;
  weights: Record<string, number>;
  hard_constraint_status: string;
  hard_failures: Array<Record<string, unknown>>;
  review_flags: Array<Record<string, unknown>>;
  project_summary: Record<string, unknown>;
  scoring_methodology?: string[];
  legal_fairness_disclaimer?: string;
  trade_off_explanations: string[];
  owners: OwnerFairnessCard[];
}

export interface LayoutComparison {
  anchor_layout_id: string;
  weights: Record<string, number>;
  comparison_explanations: string[];
  scorecards: LayoutScorecard[];
}

export interface CommentItem {
  id: string;
  project_id: string;
  layout_id: string | null;
  plot_id: string | null;
  author_id: string;
  author_display_name: string;
  map_x: number | null;
  map_y: number | null;
  body: string;
  created_at: string;
}

export interface ApproverVoteStatus {
  user_id: string;
  display_name: string;
  current_layout_id: string | null;
  current_layout_name: string | null;
  current_layout_version: number | null;
  has_valid_active_vote: boolean;
}

export interface VoteDistribution {
  layout_id: string;
  layout_name: string;
  layout_version: number;
  vote_count: number;
  voter_names: string[];
}

export interface VoteRecord {
  id: string;
  project_id: string;
  layout_id: string;
  layout_name: string;
  layout_version: number;
  owner_id: string | null;
  voter_user_id: string;
  voter_display_name: string;
  vote_status: "active" | "superseded" | "withdrawn" | "stale";
  rationale: string;
  created_at: string;
  updated_at: string;
}

export interface VoteTally {
  project_id: string;
  project_status: string;
  consensus_status: string;
  required_approver_count: number;
  active_valid_vote_count: number;
  unanimous_layout_id: string | null;
  unanimous_layout_version: number | null;
  approvers: ApproverVoteStatus[];
  distribution: VoteDistribution[];
  history: VoteRecord[];
}

export interface ApprovalRecord {
  id: string;
  project_id: string;
  layout_id: string;
  approver_id: string;
  approver_display_name: string;
  decision: string;
  layout_version: number;
  timestamp: string;
  notice_version: string;
  notice_text: string;
}

export interface RevisionItem {
  id: string;
  project_id: string;
  layout_id: string;
  revision_number: number;
  snapshot_ref: Record<string, unknown>;
  summary: string;
  created_by: string;
  created_by_name: string;
  created_at: string;
}

export type AiIntent =
  | "explain"
  | "collect"
  | "generate"
  | "compare"
  | "edit_request"
  | "why_explain"
  | "approval"
  | "clarification";

export type AiActionStatus =
  | "pending_confirmation"
  | "confirmed_executed"
  | "rejected"
  | "failed";

export interface AiMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | string;
  intent: AiIntent;
  content: string;
  tool_trace: Record<string, unknown>;
  created_at: string;
}

export interface AiAction {
  id: string;
  project_id: string;
  conversation_id: string | null;
  requester_id: string;
  action_type: string;
  payload_json: Record<string, unknown>;
  status: AiActionStatus;
  confirmation: Record<string, unknown> | null;
  result_ref: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface AssistantTurnResponse {
  conversation_id: string;
  user_message: AiMessage;
  assistant_message: AiMessage;
  pending_action: AiAction | null;
}

export interface AssistantHistoryResponse {
  conversation_id: string | null;
  messages: AiMessage[];
  actions: AiAction[];
}

export interface AiActionConfirmResponse {
  action: AiAction;
  message: string;
}

export interface PlotGeometryInput {
  plot_id?: string | null;
  owner_id?: string | null;
  plot_label: string;
  target_area?: number | null;
  geometry_geojson: Record<string, unknown>;
}

export interface RoadGeometryInput {
  road_id?: string | null;
  road_type?: string;
  width?: number;
  source?: string;
  geometry_geojson: Record<string, unknown>;
}

export interface PlotPreviewMetric {
  key: string;
  plot_id: string | null;
  owner_id: string | null;
  plot_label: string;
  target_area: number;
  actual_area: number;
  perimeter_m: number;
  frontage_m: number;
  min_width_m: number;
  compactness: number;
  has_road_access: boolean;
  area_diff_sqm: number;
  geometry_geojson: Record<string, unknown>;
}

export interface ValidationCheckPreview {
  check_type: string;
  status: ValidationCheckStatus;
  severity: ConstraintSeverity;
  details_json: Record<string, unknown>;
}

export interface AffectedPreferenceDelta {
  preference_type: string;
  priority: string;
  priority_rank: number;
  before_fit_score: number | null;
  after_fit_score: number;
  delta_score: number;
  impact_status: "improved" | "worsened" | "unchanged" | "new";
  detail: string;
}

export interface OwnerEditImpact {
  owner_id: string | null;
  owner_name: string;
  plot_label: string;
  area_before_sqm: number | null;
  area_after_sqm: number;
  area_delta_sqm: number;
  frontage_before_m: number | null;
  frontage_after_m: number;
  frontage_delta_m: number;
  preference_score_before: number | null;
  preference_score_after: number;
  preference_score_delta: number;
  estimated_value_delta?: number | null;
  valuation_currency?: string | null;
  affected_preferences: AffectedPreferenceDelta[];
}

export interface LayoutEditPreviewResponse {
  layout_id: string;
  current_version: number;
  overall_status: LayoutStatus;
  can_commit: boolean;
  total_plots_area_sqm: number;
  total_roads_area_sqm: number;
  plots: PlotPreviewMetric[];
  validations: ValidationCheckPreview[];
  blocking_reasons: string[];
  owner_impacts?: OwnerEditImpact[];
  impact_summary?: string[];
}

export type ChangeRequestStatus = "open" | "accepted" | "declined" | "resolved";

export interface ChangeRequestItem {
  id: string;
  project_id: string;
  layout_id: string | null;
  layout_name: string | null;
  plot_id: string | null;
  layout_version: number | null;
  requester_id: string;
  requester_display_name: string;
  category: string;
  title: string;
  description: string;
  status: ChangeRequestStatus;
  response_note: string;
  responded_by: string | null;
  responded_by_display_name: string | null;
  responded_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentExportItem {
  id: string;
  project_id: string;
  layout_id: string;
  layout_version: number;
  type: "pdf" | "dxf" | string;
  filename: string;
  checksum: string;
  file_size_bytes: number;
  generated_at: string;
  metadata_json: Record<string, unknown>;
  download_url: string;
}

export interface BuildingConceptItem {
  id: string;
  plot_id: string;
  layout_id: string;
  concept_type: string;
  footprint_geometry: Record<string, unknown>;
  parameters_json: Record<string, unknown>;
  status: string;
  created_at: string;
  disclaimer: string;
}

export interface TerrainDatasetItem {
  id: string;
  parcel_id: string;
  resolution: number;
  vertical_datum: string;
  source: string;
  date: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface DrainageScreeningResult {
  layout_id: string;
  has_elevation_data: boolean;
  screening_basis: string;
  summary: string;
  flow_paths: number[][][];
  low_lying_zones: Array<{ x: number; y: number; elevation_m: number }>;
  plot_warnings: Array<{ plot_id: string; plot_label: string; reason: string }>;
  suggestions: string[];
  disclaimer: string;
}

export interface CostEstimateLine {
  id: string;
  project_id: string;
  layout_id: string;
  category: string;
  item_label: string;
  quantity: number;
  unit: string;
  unit_rate: number;
  total_amount: number;
  currency: string;
  assumptions_json: Record<string, unknown>;
  estimate_date: string;
}

export interface CostSummaryResponse {
  layout_id: string;
  currency: string;
  total_development_cost: number;
  preliminary_estimated_gross_value: number | null;
  items: CostEstimateLine[];
  disclaimer: string;
}

export interface Model3DScene {
  layout_id: string;
  layout_name: string;
  layout_version: number;
  projected_crs: string;
  bounds_projected: number[];
  has_terrain_elevation: boolean;
  surface_mode: "flat_conceptual" | "dem_elevation";
  surface_label: string;
  terrain_metadata: Record<string, unknown> | null;
  parcel_rings: number[][][];
  plots: Array<{
    id: string;
    owner_id: string | null;
    owner_name: string;
    plot_label: string;
    actual_area: number;
    frontage_m: number;
    rings: number[][][];
    centroid: [number, number];
    color_index: number;
  }>;
  roads: Array<{
    id: string;
    road_type: string;
    width: number;
    rings: number[][][];
  }>;
  shared_areas: Array<{
    id: string;
    type: string;
    rings: number[][][];
  }>;
  site_features: Array<{
    feature_type: string;
    label: string;
    rings: number[][][];
    point: number[] | null;
  }>;
  buildings: BuildingConceptItem[];
  flow_paths: number[][][];
  disclaimer: string;
}

export interface RuleSourceItem {
  id: string;
  project_id: string;
  jurisdiction: string;
  title: string;
  authority: string;
  publication_date: string | null;
  effective_date: string | null;
  source_reference: string;
  checksum: string;
  created_at: string;
}

export interface ExtractedRuleItem {
  id: string;
  project_id: string;
  rule_source_id: string;
  source_title: string;
  jurisdiction: string;
  effective_date: string | null;
  section_citation: string;
  rule_category: string;
  extracted_value_json: Record<string, unknown>;
  extracted_text: string;
  interpretation_note: string;
  provenance_status: string;
  conflict_details: string | null;
  applied_constraint_id: string | null;
  created_at: string;
}

export interface RulesOverviewResponse {
  project_id: string;
  sources: RuleSourceItem[];
  rules: ExtractedRuleItem[];
  missing_categories: string[];
  conflicts_detected: number;
  statutory_disclaimer: string;
}
