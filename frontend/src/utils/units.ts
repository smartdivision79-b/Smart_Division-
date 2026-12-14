import type {
  AllocationMode,
  ParcelSourceStatus,
  PreferenceType,
  ProjectRole,
  ProjectStatus,
  SharedAreaPolicy,
  SiteFeatureType,
  UnitSystem,
} from "../types/api";

const SQ_FT_PER_SQ_M = 1 / (0.3048 * 0.3048);
const SQ_YD_TO_SQ_M = 0.9144 * 0.9144;
const FT_PER_M = 1 / 0.3048;
const ACRE_IN_SQ_M = 43560 * 0.3048 * 0.3048;
const CENT_IN_SQ_M = ACRE_IN_SQ_M / 100;

export function convertAreaFromSqmAllUnits(sqm: number): {
  m2: number;
  hectare: number;
  sqft: number;
  sqyd: number;
  acre: number;
  cent: number;
} {
  const safe = Number.isFinite(sqm) && sqm >= 0 ? sqm : 0;
  return {
    m2: safe,
    hectare: safe / 10000,
    sqft: safe * SQ_FT_PER_SQ_M,
    sqyd: safe / SQ_YD_TO_SQ_M,
    acre: safe / ACRE_IN_SQ_M,
    cent: safe / CENT_IN_SQ_M,
  };
}

export function formatAreaValueInUnit(sqm: number, unit: string): string {
  const conv = convertAreaFromSqmAllUnits(sqm);
  switch (unit) {
    case "acre":
      return `${conv.acre.toFixed(4)} acres (${conv.cent.toFixed(1)} cents)`;
    case "cent":
      return `${conv.cent.toFixed(2)} cents (${conv.acre.toFixed(4)} acres)`;
    case "hectare":
      return `${conv.hectare.toFixed(4)} ha`;
    case "sqyd":
      return `${conv.sqyd.toLocaleString("en-IN", { maximumFractionDigits: 1 })} sq yd`;
    case "sqft":
      return `${conv.sqft.toLocaleString("en-US", { maximumFractionDigits: 1 })} sq ft`;
    default:
      return `${conv.m2.toLocaleString("en-IN", { maximumFractionDigits: 2 })} m²`;
  }
}

export function formatLengthFromMeters(
  meters: number | null | undefined,
  unitSystem: UnitSystem,
): string {
  if (meters === null || meters === undefined || !Number.isFinite(meters)) {
    return "Not set";
  }
  if (unitSystem === "metric") {
    return `${meters.toLocaleString("en-IN", { maximumFractionDigits: 2 })} m`;
  }
  return `${(meters * FT_PER_M).toLocaleString("en-US", { maximumFractionDigits: 2 })} ft`;
}

export function formatAreaFromSqm(sqm: number | null | undefined, unitSystem: UnitSystem): string {
  if (sqm === null || sqm === undefined || !Number.isFinite(sqm)) {
    return "Not set";
  }

  if (unitSystem === "metric") {
    const formattedSqm = sqm.toLocaleString("en-IN", { maximumFractionDigits: 2 });
    if (sqm >= 10000) {
      const ha = (sqm / 10000).toLocaleString("en-IN", { maximumFractionDigits: 3 });
      return `${formattedSqm} m² (${ha} ha)`;
    }
    return `${formattedSqm} m²`;
  }

  const sqft = (sqm * SQ_FT_PER_SQ_M).toLocaleString("en-US", {
    maximumFractionDigits: 1,
  });
  const acres = (sqm / ACRE_IN_SQ_M).toLocaleString("en-US", {
    maximumFractionDigits: 3,
  });
  return `${sqft} sq ft (${acres} acres)`;
}

export const PROJECT_STATUS_META: Record<
  ProjectStatus,
  { label: string; badgeClass: string }
> = {
  draft: { label: "Draft", badgeClass: "bg-slate-100 text-slate-700 border-slate-300" },
  collecting_requirements: {
    label: "Collecting requirements",
    badgeClass: "bg-sky-50 text-sky-800 border-sky-200",
  },
  generating: {
    label: "Generating",
    badgeClass: "bg-indigo-50 text-indigo-800 border-indigo-200",
  },
  under_review: {
    label: "Under review",
    badgeClass: "bg-amber-50 text-amber-800 border-amber-200",
  },
  changes_requested: {
    label: "Changes requested",
    badgeClass: "bg-orange-50 text-orange-800 border-orange-200",
  },
  owners_agreed: {
    label: "Owners agreed",
    badgeClass: "bg-emerald-50 text-emerald-800 border-emerald-200",
  },
  professional_review: {
    label: "Professional review",
    badgeClass: "bg-teal-50 text-teal-800 border-teal-200",
  },
  exported: {
    label: "Exported",
    badgeClass: "bg-purple-50 text-purple-800 border-purple-200",
  },
  archived: {
    label: "Archived",
    badgeClass: "bg-zinc-100 text-zinc-600 border-zinc-300",
  },
};

export const ROLE_LABELS: Record<ProjectRole, string> = {
  project_owner: "Administrator (Project Owner)",
  participant: "Co-Owner (Participant)",
  surveyor: "Surveyor",
  professional_editor: "Professional Editor",
  reviewer: "Reviewer",
  read_only_viewer: "Viewer (Read-Only)",
};

export function isTechnicalEditorRole(role: ProjectRole): boolean {
  return role === "project_owner" || role === "surveyor" || role === "professional_editor";
}

export type TranslateFn = (key: string, vars?: Record<string, string | number>, fallback?: string) => string;

export function getRoleLabel(role: ProjectRole, t: TranslateFn): string {
  return t(`enums.roles.${role}`, undefined, ROLE_LABELS[role]);
}

export function getAllocationModeLabel(mode: AllocationMode, t: TranslateFn): string {
  return t(`enums.allocationMode.${mode}`, undefined, ALLOCATION_MODE_LABELS[mode]);
}

export function getSharedPolicyLabel(policy: SharedAreaPolicy, t: TranslateFn): string {
  return t(`enums.sharedPolicy.${policy}`, undefined, SHARED_POLICY_LABELS[policy]);
}

export function getProjectStatusLabel(status: ProjectStatus, t: TranslateFn): string {
  return t(`enums.projectStatus.${status}`, undefined, PROJECT_STATUS_META[status].label);
}

export const ALLOCATION_MODE_LABELS: Record<AllocationMode, string> = {
  equal_area: "Equal area",
  ownership_share: "Ownership share-based",
  preference_weighted: "Preference-weighted",
};

export const SHARED_POLICY_LABELS: Record<SharedAreaPolicy, string> = {
  deduct_shared_first: "Deduct shared roads/areas first",
  preserve_owner_targets: "Preserve owner target areas",
  owner_selected: "Owner-selected policy",
};

export const PREFERENCE_TYPE_LABELS: Record<PreferenceType, string> = {
  target_area_sqm: "Target area (m²)",
  preferred_location: "Preferred parcel location / zone",
  road_access: "Road access",
  frontage_min_m: "Minimum frontage (m)",
  corner_plot: "Corner plot",
  preferred_shape: "Preferred plot shape",
  water_access: "Water access",
  agricultural_use: "Agricultural use",
  distance_from_road_m: "Distance from road (m)",
  privacy: "Privacy",
  sunlight_orientation: "Sunlight / orientation",
  amenity_proximity: "Proximity to amenities",
  adjacency: "Adjacency to another owner",
  garden_open_space: "Garden / open space",
  special_notes: "Special notes",
};

export const PARCEL_SOURCE_LABELS: Record<ParcelSourceStatus, string> = {
  surveyed_geojson: "Verified GeoJSON Survey",
  manual_unverified: "Manual Entry (Unverified)",
  sketch_unverified: "Sketch (Unverified)",
};

export const SITE_FEATURE_LABELS: Record<SiteFeatureType, string> = {
  existing_road: "Existing road",
  building: "Existing building",
  tree: "Protected / notable tree",
  water_body: "Water body / stream",
  easement: "Easement",
  access_corridor: "Access corridor",
  restricted_zone: "Restricted zone",
  shared_facility: "Shared facility",
};

export const SITE_FEATURE_COLORS: Record<SiteFeatureType, string> = {
  existing_road: "#64748b",
  building: "#b45309",
  tree: "#15803d",
  water_body: "#0284c7",
  easement: "#9333ea",
  access_corridor: "#0f766e",
  restricted_zone: "#dc2626",
  shared_facility: "#2563eb",
};
