"""Step 5 Requirement Analysis engine: cross-owner compatibility, conflicts, and clarity gaps."""

from __future__ import annotations

from collections import defaultdict

from sqlmodel import Session, select

from app.models.enums import OwnershipVerificationStatus, PreferenceType
from app.models.owner import Owner, OwnerPreference
from app.models.parcel import Parcel, ParcelGeometryVersion, ParcelRegistration
from app.models.project import LayoutConstraint, Project
from app.schemas.owner import (
    OwnerPriorityItemRead,
    OwnerPrioritySummaryRead,
    RequirementAnalysisRead,
    RequirementCompatibilityItem,
    RequirementConflictItem,
    RequirementGapItem,
)


def _format_pref_human(pref: OwnerPreference) -> str:
    """Render structured preference JSON into a clear beginner-friendly description."""
    val = pref.value_json or {}
    ptype = pref.preference_type
    if ptype == PreferenceType.TARGET_AREA_SQM and val.get("area_sqm") is not None:
        return f"Target area {float(val['area_sqm']):,.1f} m²"
    if ptype == PreferenceType.PREFERRED_LOCATION and val.get("zone"):
        return f"Preferred zone: {val['zone']}"
    if ptype == PreferenceType.FRONTAGE_MIN_M and val.get("min_m") is not None:
        return f"Minimum frontage {float(val['min_m']):.1f} m"
    if ptype == PreferenceType.PREFERRED_SHAPE and val.get("shape"):
        return f"Shape: {val['shape']}"
    if ptype == PreferenceType.WATER_ACCESS:
        if val.get("preferred") is False:
            return "Water access not required"
        return f"Water access ({val.get('source', 'any')})"
    if ptype == PreferenceType.AGRICULTURAL_USE and val.get("intended_use"):
        return f"Agricultural use: {val['intended_use']}"
    if ptype == PreferenceType.DISTANCE_FROM_ROAD_M:
        if val.get("min_m") is not None and val.get("max_m") is not None:
            return f"{val['min_m']}–{val['max_m']} m from road"
        if val.get("max_m") is not None:
            return f"Within {val['max_m']} m of road"
        if val.get("min_m") is not None:
            return f"At least {val['min_m']} m road setback"
        if val.get("target_m") is not None:
            return f"~{val['target_m']} m from road"
    if ptype == PreferenceType.CORNER_PLOT:
        return (
            "Corner plot preferred" if val.get("preferred", True) else "Non-corner plot preferred"
        )
    if ptype == PreferenceType.ROAD_ACCESS:
        return f"Road access ({val.get('access', val.get('detail', 'direct'))})"
    if ptype == PreferenceType.SPECIAL_NOTES:
        return str(val.get("note") or val.get("detail") or "Special note")
    return str(val.get("detail") or val)


def _extract_target_area(owner: Owner, prefs: list[OwnerPreference]) -> float | None:
    """Return owner's requested target area in m² from structured prefs or fallback field."""
    for pref in prefs:
        if pref.preference_type == PreferenceType.TARGET_AREA_SQM:
            raw = pref.value_json.get("area_sqm")
            if isinstance(raw, int | float) and raw > 0:
                return float(raw)
    if owner.preferred_plot_area_sqm is not None and owner.preferred_plot_area_sqm > 0:
        return float(owner.preferred_plot_area_sqm)
    return None


def build_project_requirement_analysis(
    session: Session, project: Project
) -> RequirementAnalysisRead:
    """Compare requirements across all active project owners without hiding missing data."""
    owners = list(
        session.exec(
            select(Owner)
            .where(Owner.project_id == project.id, Owner.status == "active")
            .order_by(Owner.created_at.asc())
        ).all()
    )
    owner_ids = [o.id for o in owners]
    prefs_by_owner: dict[str, list[OwnerPreference]] = {oid: [] for oid in owner_ids}
    if owner_ids:
        pref_rows = session.exec(
            select(OwnerPreference)
            .where(
                OwnerPreference.owner_id.in_(owner_ids),
                OwnerPreference.is_current.is_(True),
            )
            .order_by(OwnerPreference.priority_rank.asc(), OwnerPreference.created_at.asc())
        ).all()
        for pref in pref_rows:
            prefs_by_owner[pref.owner_id].append(pref)

    parcels = list(
        session.exec(
            select(Parcel).where(Parcel.project_id == project.id).order_by(Parcel.created_at.asc())
        ).all()
    )
    active_parcel = next(
        (p for p in parcels if p.active_version >= 1), parcels[0] if parcels else None
    )
    parcel_ver: ParcelGeometryVersion | None = None
    parcel_reg: ParcelRegistration | None = None
    if active_parcel is not None:
        parcel_reg = session.exec(
            select(ParcelRegistration).where(ParcelRegistration.parcel_id == active_parcel.id)
        ).first()
        if active_parcel.active_version >= 1:
            parcel_ver = session.exec(
                select(ParcelGeometryVersion).where(
                    ParcelGeometryVersion.parcel_id == active_parcel.id,
                    ParcelGeometryVersion.version == active_parcel.active_version,
                )
            ).first()

    constraints = list(
        session.exec(
            select(LayoutConstraint).where(
                LayoutConstraint.project_id == project.id,
                LayoutConstraint.enabled.is_(True),
            )
        ).all()
    )

    reserved_area_sqm = 0.0
    for c in constraints:
        params = c.parameters_json or {}
        if isinstance(params.get("area_sqm"), int | float) and float(params["area_sqm"]) > 0:
            reserved_area_sqm += float(params["area_sqm"])

    available_area_sqm: float | None = None
    available_area_source = "missing"
    if parcel_ver is not None and parcel_ver.area_sqm > 0:
        available_area_sqm = float(parcel_ver.area_sqm)
        available_area_source = "parcel_geometry"
    elif project.estimated_area_sqm is not None and project.estimated_area_sqm > 0:
        available_area_sqm = float(project.estimated_area_sqm)
        available_area_source = "unverified_project_estimate"

    compatible_items: list[RequirementCompatibilityItem] = []
    conflicts: list[RequirementConflictItem] = []
    missing_or_unclear: list[RequirementGapItem] = []
    owner_summaries: list[OwnerPrioritySummaryRead] = []

    zone_owners: dict[str, list[tuple[Owner, OwnerPreference]]] = defaultdict(list)
    corner_hard_owners: list[str] = []
    corner_all_owners: list[str] = []
    road_access_owners: list[str] = []
    water_owners: list[tuple[Owner, OwnerPreference]] = []
    frontage_requests: list[tuple[str, float]] = []
    target_areas: list[tuple[str, float]] = []
    known_shares: list[float] = []
    unknown_share_names: list[str] = []
    owners_with_prefs = 0

    for owner in owners:
        prefs = prefs_by_owner.get(owner.id, [])
        if prefs:
            owners_with_prefs += 1
        if owner.ownership_share is not None:
            known_shares.append(float(owner.ownership_share))
        else:
            unknown_share_names.append(owner.display_name)

        owner_missing_notes: list[str] = []
        if owner.ownership_share is None:
            owner_missing_notes.append("Ownership share % not yet entered")
            missing_or_unclear.append(
                RequirementGapItem(
                    scope="owner",
                    owner_name=owner.display_name,
                    issue="Ownership share percentage is unknown / missing.",
                    severity="warning",
                    recommended_action=(
                        "Enter ownership % in Owners tab or confirm how land splits apply."
                    ),
                )
            )
        if owner.ownership_verification_status != OwnershipVerificationStatus.RECORDS_CHECKED:
            owner_missing_notes.append("Ownership records still marked unverified")

        if not prefs:
            owner_missing_notes.append("No requirements or priorities submitted yet")
            missing_or_unclear.append(
                RequirementGapItem(
                    scope="owner",
                    owner_name=owner.display_name,
                    issue="No requirements or priorities have been submitted yet.",
                    severity="warning",
                    recommended_action=(
                        f"Ask {owner.display_name} to add ranked requirements in Owners tab."
                    ),
                )
            )

        target_a = _extract_target_area(owner, prefs)
        if target_a is not None:
            target_areas.append((owner.display_name, target_a))

        essential_count = sum(1 for p in prefs if p.is_hard_constraint)
        flexible_count = len(prefs) - essential_count
        priority_items: list[OwnerPriorityItemRead] = []

        for pref in prefs:
            summary_str = _format_pref_human(pref)
            priority_items.append(
                OwnerPriorityItemRead(
                    rank=pref.priority_rank,
                    preference_type=pref.preference_type,
                    summary=summary_str,
                    priority=pref.priority,
                    weight=pref.weight,
                    is_hard_constraint=pref.is_hard_constraint,
                    rationale=pref.rationale,
                )
            )

            ptype = pref.preference_type
            pval = pref.value_json or {}
            if ptype == PreferenceType.PREFERRED_LOCATION:
                zone_key = str(pval.get("zone") or pval.get("detail") or "").strip().lower()
                if zone_key:
                    zone_owners[zone_key].append((owner, pref))
            elif ptype == PreferenceType.CORNER_PLOT and pval.get("preferred", True):
                corner_all_owners.append(owner.display_name)
                if pref.is_hard_constraint:
                    corner_hard_owners.append(owner.display_name)
            elif ptype == PreferenceType.ROAD_ACCESS:
                road_access_owners.append(owner.display_name)
            elif ptype == PreferenceType.WATER_ACCESS and pval.get("preferred", True):
                water_owners.append((owner, pref))
            elif ptype == PreferenceType.FRONTAGE_MIN_M and isinstance(
                pval.get("min_m"), int | float
            ):
                frontage_requests.append((owner.display_name, float(pval["min_m"])))
            elif ptype == PreferenceType.SPECIAL_NOTES:
                missing_or_unclear.append(
                    RequirementGapItem(
                        scope="owner",
                        owner_name=owner.display_name,
                        issue=(
                            f"Unstructured special note submitted ('{summary_str}'); "
                            "free text is advisory only."
                        ),
                        severity="info",
                        recommended_action=(
                            "Convert measurable rules into structured preferences or constraints."
                        ),
                    )
                )
            elif str(pval.get("detail", "")).strip().lower() == "preferred" and len(pval) == 1:
                missing_or_unclear.append(
                    RequirementGapItem(
                        scope="owner",
                        owner_name=owner.display_name,
                        issue=(
                            f"Preference '{ptype.value}' has a generic 'preferred' value "
                            "without concrete details."
                        ),
                        severity="info",
                        recommended_action="Clarify exact target criteria or add a comment.",
                    )
                )

            if pref.is_hard_constraint and not pref.rationale.strip():
                owner_missing_notes.append(
                    f"Essential constraint #{pref.priority_rank} ({ptype.value}) lacks explanation"
                )

        owner_summaries.append(
            OwnerPrioritySummaryRead(
                owner_id=owner.id,
                display_name=owner.display_name,
                ownership_share=owner.ownership_share,
                ownership_verification_status=owner.ownership_verification_status,
                essential_count=essential_count,
                flexible_count=flexible_count,
                priorities=priority_items,
                missing_notes=owner_missing_notes,
            )
        )

    # Check ownership share completeness at project level
    share_total = round(sum(known_shares), 2)
    if owners and not unknown_share_names and abs(share_total - 100.0) <= 0.01:
        compatible_items.append(
            RequirementCompatibilityItem(
                title="Complete 100% ownership shares",
                owner_names=[o.display_name for o in owners],
                explanation=f"All {len(owners)} active owner(s) have shares totaling 100.0%.",
            )
        )
    elif owners and known_shares and share_total < 99.99:
        missing_or_unclear.append(
            RequirementGapItem(
                scope="project",
                owner_name=None,
                issue=(
                    f"Entered shares total {share_total:.1f}% "
                    f"({100.0 - share_total:.1f}% unallocated)."
                ),
                severity="warning",
                recommended_action="Confirm remaining shares so total equals 100%.",
            )
        )

    # Check parcel availability & area feasibility across all owners
    if available_area_sqm is None:
        missing_or_unclear.append(
            RequirementGapItem(
                scope="project",
                owner_name=None,
                issue="No parcel geometry or estimated total land area has been entered yet.",
                severity="warning",
                recommended_action=(
                    "Enter parcel area or boundary in Parcels & GIS so target-area conflicts "
                    "can be verified."
                ),
            )
        )
    elif target_areas:
        total_requested = sum(area for _, area in target_areas)
        net_available = max(0.0, available_area_sqm - reserved_area_sqm)
        source_note = (
            "measured parcel area"
            if available_area_source == "parcel_geometry"
            else "unverified project area estimate"
        )
        if total_requested > net_available + 0.01:
            conflicts.append(
                RequirementConflictItem(
                    severity="hard_conflict",
                    conflict_type="target_area_exceeds_available",
                    owner_names=[name for name, _ in target_areas],
                    description=(
                        f"Combined requested plot areas total {total_requested:,.1f} m², exceeding "
                        f"net available {source_note} ({net_available:,.1f} m² after "
                        f"{reserved_area_sqm:,.1f} m² reserved)."
                    ),
                    suggested_resolution=(
                        "Switch allocation mode to Ownership Share / Deduct Shared First, reduce "
                        "requested areas proportionally, or verify parcel boundaries."
                    ),
                )
            )
        elif len(target_areas) >= 2:
            compatible_items.append(
                RequirementCompatibilityItem(
                    title="Target plot areas fit within parcel capacity",
                    owner_names=[name for name, _ in target_areas],
                    explanation=(
                        f"Requested areas total {total_requested:,.1f} m², fitting inside "
                        f"{net_available:,.1f} m² net {source_note}."
                    ),
                )
            )

    # Check location zone compatibility vs competing requests
    distinct_zones = list(zone_owners.items())
    for zone, pairs in distinct_zones:
        if len(pairs) > 1:
            has_hard = any(p.is_hard_constraint for _, p in pairs)
            conflicts.append(
                RequirementConflictItem(
                    severity="hard_conflict" if has_hard else "soft_tension",
                    conflict_type="competing_location_zone",
                    owner_names=[o.display_name for o, _ in pairs],
                    description=(
                        f"{len(pairs)} owners all requested the '{zone}' parcel zone "
                        f"({', '.join(o.display_name for o, _ in pairs)})."
                    ),
                    suggested_resolution=(
                        f"Check if the '{zone}' edge is wide enough to split into side-by-side "
                        "plots, or adjust priority/rank trade-offs."
                    ),
                )
            )
    if len(distinct_zones) >= 2 and all(len(pairs) == 1 for _, pairs in distinct_zones):
        compatible_items.append(
            RequirementCompatibilityItem(
                title="Non-overlapping preferred zones",
                owner_names=[pairs[0][0].display_name for _, pairs in distinct_zones],
                explanation=(
                    "Owners chose complementary parcel zones ("
                    + ", ".join(f"{pairs[0][0].display_name}: {z}" for z, pairs in distinct_zones)
                    + ")."
                ),
            )
        )

    # Corner plot contention (> 2 hard requests or > 4 total corner requests)
    if len(corner_hard_owners) >= 3 or len(corner_all_owners) > 4:
        conflicts.append(
            RequirementConflictItem(
                severity="hard_conflict" if len(corner_hard_owners) >= 3 else "soft_tension",
                conflict_type="excess_corner_requests",
                owner_names=corner_hard_owners
                if len(corner_hard_owners) >= 3
                else corner_all_owners,
                description=(
                    f"{len(corner_all_owners)} owners requested corner plots "
                    f"({len(corner_hard_owners)} marked essential); typical rectangular parcels "
                    "provide at most 2–4 road-facing corners."
                ),
                suggested_resolution=(
                    "Use internal T-junction roads to create interior corners or "
                    "convert lower-rank corner requests to flexible frontage preferences."
                ),
            )
        )

    # Water access vs site feature / registration availability
    if water_owners:
        has_water_feature = bool(
            parcel_ver
            and any(f.get("type") == "water_body" for f in (parcel_ver.site_features_json or []))
        )
        has_reg_water = bool(
            parcel_reg
            and (parcel_reg.water_availability.strip() or parcel_reg.irrigation_source.strip())
        )
        if not has_water_feature and not has_reg_water:
            conflicts.append(
                RequirementConflictItem(
                    severity="soft_tension",
                    conflict_type="unverified_water_source",
                    owner_names=[o.display_name for o, _ in water_owners],
                    description=(
                        "Owners requested water access, but no water body is mapped on the parcel "
                        "and no water/irrigation source is recorded yet."
                    ),
                    suggested_resolution=(
                        "Mark any well/borewell/canal on the GIS parcel map or record irrigation "
                        "availability in Land Details."
                    ),
                )
            )
        elif len(water_owners) >= 2:
            compatible_items.append(
                RequirementCompatibilityItem(
                    title="Shared water-access alignment",
                    owner_names=[o.display_name for o, _ in water_owners],
                    explanation=(
                        "Multiple owners prioritize water access; plots can border the mapped "
                        "water feature or share a pipeline/channel corridor."
                    ),
                )
            )

    if len(road_access_owners) >= 2:
        compatible_items.append(
            RequirementCompatibilityItem(
                title="Aligned internal road-access needs",
                owner_names=road_access_owners,
                explanation=(
                    f"{len(road_access_owners)} owners require road access, aligning well with a "
                    "shared internal access road corridor."
                ),
            )
        )

    if len(frontage_requests) >= 2 and parcel_ver and parcel_ver.perimeter_m > 0:
        total_front = sum(m for _, m in frontage_requests)
        if total_front > parcel_ver.perimeter_m * 0.85:
            conflicts.append(
                RequirementConflictItem(
                    severity="soft_tension",
                    conflict_type="high_frontage_demand",
                    owner_names=[name for name, _ in frontage_requests],
                    description=(
                        f"Combined minimum frontage requests ({total_front:.1f} m) are high "
                        f"relative to parcel perimeter ({parcel_ver.perimeter_m:.1f} m)."
                    ),
                    suggested_resolution=(
                        "Plan an internal spine or cul-de-sac road to increase "
                        "usable plot frontage."
                    ),
                )
            )

    if not owners:
        readiness_status = "needs_clarification"
        readiness_message = "Add at least two co-owners before analyzing requirements."
    elif conflicts:
        readiness_status = "conflicts_detected"
        readiness_message = (
            f"Detected {len(conflicts)} potential conflict(s) or feasibility tension(s) across "
            f"{len(owners)} owner(s) that should be reviewed before generating divisions."
        )
    elif missing_or_unclear:
        readiness_status = "needs_clarification"
        readiness_message = (
            f"No direct requirement conflicts found across {len(owners)} owner(s), though "
            f"{len(missing_or_unclear)} missing or unclear item(s) should be clarified."
        )
    else:
        readiness_status = "ready_for_matching"
        readiness_message = (
            f"All {len(owners)} active owner(s) have complete shares and clear, compatible "
            "requirements ready for land intelligence & preference matching."
        )

    return RequirementAnalysisRead(
        project_id=project.id,
        readiness_status=readiness_status,
        readiness_message=readiness_message,
        active_owner_count=len(owners),
        owners_with_preferences_count=owners_with_prefs,
        available_area_sqm=round(available_area_sqm, 2) if available_area_sqm is not None else None,
        available_area_source=available_area_source,
        reserved_area_sqm=round(reserved_area_sqm, 2),
        compatible_items=compatible_items,
        conflicts=conflicts,
        missing_or_unclear=missing_or_unclear,
        owner_summaries=owner_summaries,
        disclaimer=(
            "This requirement analysis highlights mathematical feasibility tensions, overlaps, and "
            "missing data based solely on entered records. Provisional estimates do not substitute "
            "for statutory boundary verification or legal advice."
        ),
    )
