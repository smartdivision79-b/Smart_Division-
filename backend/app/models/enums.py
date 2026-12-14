"""Domain enumerations for Phase 1 models and validation."""

from enum import StrEnum


class UserStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"


class OrganizationType(StrEnum):
    FAMILY_GROUP = "family_group"
    SURVEY_FIRM = "survey_firm"
    ENGINEERING_FIRM = "engineering_firm"
    ARCHITECTURE_FIRM = "architecture_firm"
    DEVELOPER = "developer"
    OTHER = "other"


class ProjectStatus(StrEnum):
    DRAFT = "draft"
    COLLECTING_REQUIREMENTS = "collecting_requirements"
    GENERATING = "generating"
    UNDER_REVIEW = "under_review"
    CHANGES_REQUESTED = "changes_requested"
    OWNERS_AGREED = "owners_agreed"
    PROFESSIONAL_REVIEW = "professional_review"
    EXPORTED = "exported"
    ARCHIVED = "archived"


class UnitSystem(StrEnum):
    METRIC = "metric"
    IMPERIAL = "imperial"


class AreaUnit(StrEnum):
    SQ_M = "m2"
    HECTARE = "hectare"
    SQ_FT = "sqft"
    SQ_YD = "sqyd"
    ACRE = "acre"
    CENT = "cent"


class ProjectRole(StrEnum):
    PROJECT_OWNER = "project_owner"
    PARTICIPANT = "participant"
    SURVEYOR = "surveyor"
    PROFESSIONAL_EDITOR = "professional_editor"
    REVIEWER = "reviewer"
    READ_ONLY_VIEWER = "read_only_viewer"


class InvitationStatus(StrEnum):
    ACTIVE = "active"
    INVITED = "invited"
    DECLINED = "declined"
    REMOVED = "removed"


class SharedAreaPolicy(StrEnum):
    DEDUCT_SHARED_FIRST = "deduct_shared_first"
    PRESERVE_OWNER_TARGETS = "preserve_owner_targets"
    OWNER_SELECTED = "owner_selected"


class AllocationMode(StrEnum):
    EQUAL_AREA = "equal_area"
    OWNERSHIP_SHARE = "ownership_share"
    PREFERENCE_WEIGHTED = "preference_weighted"


class PreferenceType(StrEnum):
    TARGET_AREA_SQM = "target_area_sqm"
    PREFERRED_LOCATION = "preferred_location"
    ROAD_ACCESS = "road_access"
    FRONTAGE_MIN_M = "frontage_min_m"
    CORNER_PLOT = "corner_plot"
    PREFERRED_SHAPE = "preferred_shape"
    WATER_ACCESS = "water_access"
    AGRICULTURAL_USE = "agricultural_use"
    DISTANCE_FROM_ROAD_M = "distance_from_road_m"
    PRIVACY = "privacy"
    SUNLIGHT_ORIENTATION = "sunlight_orientation"
    AMENITY_PROXIMITY = "amenity_proximity"
    ADJACENCY = "adjacency"
    GARDEN_OPEN_SPACE = "garden_open_space"
    SPECIAL_NOTES = "special_notes"


class PreferencePriority(StrEnum):
    MUST_HAVE = "must_have"
    IMPORTANT = "important"
    NICE_TO_HAVE = "nice_to_have"


class OwnershipVerificationStatus(StrEnum):
    UNVERIFIED = "unverified"
    RECORDS_CHECKED = "records_checked"


class PreferenceSource(StrEnum):
    OWNER_SUBMITTED = "owner_submitted"
    ADMIN_ENTERED = "admin_entered"
    AI_CLARIFIED_CONFIRMED = "ai_clarified_confirmed"
    RULE_DERIVED = "rule_derived"


class ConstraintSource(StrEnum):
    USER_DEFINED = "user_defined"
    RULE_DOCUMENT = "rule_document"
    PROFESSIONALLY_VERIFIED = "professionally_verified"


class ConstraintSeverity(StrEnum):
    HARD = "hard"
    SOFT = "soft"
    REVIEW_REQUIRED = "review_required"


class ParcelSourceStatus(StrEnum):
    SURVEYED_GEOJSON = "surveyed_geojson"
    MANUAL_UNVERIFIED = "manual_unverified"
    SKETCH_UNVERIFIED = "sketch_unverified"


class SurveyVerificationStatus(StrEnum):
    PENDING = "pending"
    UNDER_REVIEW = "under_review"
    VERIFIED = "verified"
    REJECTED = "rejected"


class ValidationStatus(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    REVIEW_REQUIRED = "review_required"


class SiteFeatureType(StrEnum):
    EXISTING_ROAD = "existing_road"
    BUILDING = "building"
    TREE = "tree"
    WATER_BODY = "water_body"
    EASEMENT = "easement"
    ACCESS_CORRIDOR = "access_corridor"
    RESTRICTED_ZONE = "restricted_zone"
    SHARED_FACILITY = "shared_facility"


class LayoutStatus(StrEnum):
    VALID = "valid"
    REVIEW_REQUIRED = "review_required"
    INVALID = "invalid"
    LOCKED = "locked"


class ValidationCheckStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    REVIEW_REQUIRED = "review_required"


class VoteStatus(StrEnum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    WITHDRAWN = "withdrawn"
    STALE = "stale"


class ChangeRequestStatus(StrEnum):
    OPEN = "open"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    RESOLVED = "resolved"


class AiIntent(StrEnum):
    EXPLAIN = "explain"
    COLLECT = "collect"
    GENERATE = "generate"
    COMPARE = "compare"
    EDIT_REQUEST = "edit_request"
    WHY_EXPLAIN = "why_explain"
    APPROVAL = "approval"
    CLARIFICATION = "clarification"


class AiActionStatus(StrEnum):
    PENDING_CONFIRMATION = "pending_confirmation"
    CONFIRMED_EXECUTED = "confirmed_executed"
    REJECTED = "rejected"
    FAILED = "failed"


class LandRegistrationStatus(StrEnum):
    DRAFT = "draft"
    USER_SUBMITTED = "user_submitted"
    LOCATION_DETECTED = "location_detected"
    BOUNDARY_SELECTED = "boundary_selected"
    DOCUMENTS_UPLOADED = "documents_uploaded"
    PENDING_VERIFICATION = "pending_verification"
    OFFICIALLY_VERIFIED = "officially_verified"


class LandIdentificationMethod(StrEnum):
    MAP_POLYGON = "map_polygon"
    MANUAL_MEASUREMENTS = "manual_measurements"
    PLACE_SURVEY_SEARCH = "place_survey_search"
    SURVEY_GEOJSON = "survey_geojson"


class LandShapeType(StrEnum):
    SQUARE = "square"
    RECTANGLE = "rectangle"
    TRIANGLE = "triangle"
    TRAPEZOID = "trapezoid"
    IRREGULAR = "irregular"
    POLYGON = "polygon"


class LandCategory(StrEnum):
    AGRICULTURAL = "agricultural"
    RESIDENTIAL = "residential"
    COMMERCIAL = "commercial"
    INDUSTRIAL = "industrial"
    PLANTATION = "plantation"
    FOREST = "forest"
    GRAZING = "grazing"
    VACANT = "vacant"
    OTHER = "other"
