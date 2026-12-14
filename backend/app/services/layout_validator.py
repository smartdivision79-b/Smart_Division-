"""Mandatory geometry, topology, access, and constraint validation engine."""

import math
from dataclasses import dataclass
from typing import Any

from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.validation import explain_validity, make_valid

from app.models.enums import (
    ConstraintSeverity,
    LayoutStatus,
    PreferenceType,
    SharedAreaPolicy,
    ValidationCheckStatus,
)
from app.services.geometry_crs import LOCAL_METRIC_CRS, WGS84_CRS


@dataclass
class PlotComputedMetrics:
    """Freshly computed geometric metrics for a single plot polygon."""

    actual_area: float
    perimeter_m: float
    frontage_m: float
    min_width_m: float
    compactness: float
    has_road_access: bool
    is_corner: bool


@dataclass
class ValidationCheckResult:
    """Single validation check output ready for persistence."""

    check_type: str
    status: ValidationCheckStatus
    severity: ConstraintSeverity
    details: dict[str, Any]


@dataclass
class LayoutValidationSummary:
    """Complete validation outcome for a candidate or edited layout."""

    overall_status: LayoutStatus
    checks: list[ValidationCheckResult]
    plot_metrics: dict[str, PlotComputedMetrics]


def compute_min_width_and_compactness(geom: BaseGeometry) -> tuple[float, float]:
    """Compute Polsby-Popper compactness and minimum rotated rectangle width in metres."""
    area = float(geom.area)
    perim = float(geom.length)
    compactness = (4.0 * math.pi * area / (perim * perim)) if perim > 0 else 0.0

    min_width = 0.0
    try:
        mrr = geom.minimum_rotated_rectangle
        coords = list(mrr.exterior.coords) if isinstance(mrr, Polygon) else []
        if len(coords) >= 4:
            e1 = math.hypot(coords[1][0] - coords[0][0], coords[1][1] - coords[0][1])
            e2 = math.hypot(coords[2][0] - coords[1][0], coords[2][1] - coords[1][1])
            min_width = min(e1, e2)
    except Exception:
        min_width = 0.0

    return min_width, compactness


def validate_layout_geometries(
    *,
    parcel_geom: Polygon | MultiPolygon,
    projected_crs: str,
    shared_area_policy: SharedAreaPolicy,
    plots_data: list[dict[str, Any]],
    roads_geoms: list[BaseGeometry],
    shared_geoms: list[BaseGeometry],
    constraints: list[dict[str, Any]],
    owner_preferences_by_owner: dict[str, list[dict[str, Any]]],
    area_tolerance_pct: float = 0.5,
    parcel_is_verified: bool = True,
    parcel_survey_verification_status: str | None = None,
    parcel_validation_status: str | None = None,
    has_unverified_owners: bool = False,
    water_body_present: bool = False,
) -> LayoutValidationSummary:
    """Run all mandatory blueprint Section 9.3 validation checks from actual geometry."""
    checks: list[ValidationCheckResult] = []
    plot_metrics: dict[str, PlotComputedMetrics] = {}

    # 1. CRS & units check
    crs_ok = projected_crs != WGS84_CRS and (
        projected_crs == LOCAL_METRIC_CRS or projected_crs.startswith("EPSG:")
    )
    checks.append(
        ValidationCheckResult(
            check_type="crs_and_units",
            status=ValidationCheckStatus.PASS if crs_ok else ValidationCheckStatus.FAIL,
            severity=ConstraintSeverity.HARD,
            details={
                "projected_crs": projected_crs,
                "message": (
                    f"Metrics computed in projected metre CRS ({projected_crs})."
                    if crs_ok
                    else f"Invalid non-metric CRS '{projected_crs}' for subdivision."
                ),
            },
        )
    )

    # 2. Geometry validity of every plot, road, and shared space
    invalid_items: list[str] = []
    for item in plots_data:
        geom = item["geom"]
        if geom.is_empty or not geom.is_valid or not isinstance(geom, (Polygon, MultiPolygon)):
            invalid_items.append(f"{item['plot_label']}: {explain_validity(geom)}")
    for idx, rgeom in enumerate(roads_geoms):
        if rgeom.is_empty or not rgeom.is_valid:
            invalid_items.append(f"road_{idx + 1}: {explain_validity(rgeom)}")
    for idx, sgeom in enumerate(shared_geoms):
        if sgeom.is_empty or not sgeom.is_valid:
            invalid_items.append(f"shared_{idx + 1}: {explain_validity(sgeom)}")

    checks.append(
        ValidationCheckResult(
            check_type="geometry_validity",
            status=(
                ValidationCheckStatus.PASS if not invalid_items else ValidationCheckStatus.FAIL
            ),
            severity=ConstraintSeverity.HARD,
            details={
                "invalid_count": len(invalid_items),
                "issues": invalid_items,
                "message": (
                    "All plot, road, and shared-area geometries are valid."
                    if not invalid_items
                    else f"Invalid geometry detected: {'; '.join(invalid_items)}"
                ),
            },
        )
    )

    # Helper valid geometries for downstream topological ops (raw validity already checked above)
    safe_plots: list[dict[str, Any]] = []
    for item in plots_data:
        raw_g = item["geom"]
        safe_g = raw_g if raw_g.is_valid else make_valid(raw_g)
        safe_plots.append({**item, "safe_geom": safe_g})

    safe_roads = [g if g.is_valid else make_valid(g) for g in roads_geoms]
    safe_shared = [g if g.is_valid else make_valid(g) for g in shared_geoms]

    # 3. Inside parcel containment
    parcel_buf = parcel_geom.buffer(0.02)
    out_of_bounds: list[str] = []
    for item in safe_plots:
        if not parcel_buf.contains(item["safe_geom"]):
            out_of_bounds.append(item["plot_label"])
    for idx, rgeom in enumerate(safe_roads):
        if not parcel_buf.contains(rgeom):
            out_of_bounds.append(f"road_{idx + 1}")

    checks.append(
        ValidationCheckResult(
            check_type="inside_parcel",
            status=(
                ValidationCheckStatus.PASS if not out_of_bounds else ValidationCheckStatus.FAIL
            ),
            severity=ConstraintSeverity.HARD,
            details={
                "out_of_bound_items": out_of_bounds,
                "message": (
                    "Every plot and internal road lies within the source parcel boundary."
                    if not out_of_bounds
                    else f"Out-of-bound geometry detected: {', '.join(out_of_bounds)}"
                ),
            },
        )
    )

    # 4. Pairwise plot overlaps and plot-road overlaps
    overlaps: list[dict[str, Any]] = []
    for i in range(len(safe_plots)):
        for j in range(i + 1, len(safe_plots)):
            inter = safe_plots[i]["safe_geom"].intersection(safe_plots[j]["safe_geom"])
            if inter.area > 1e-2:
                overlaps.append(
                    {
                        "a": safe_plots[i]["plot_label"],
                        "b": safe_plots[j]["plot_label"],
                        "overlap_sqm": round(float(inter.area), 4),
                    }
                )
        for r_idx, rgeom in enumerate(safe_roads):
            inter_r = safe_plots[i]["safe_geom"].intersection(rgeom)
            if inter_r.area > 1e-2:
                overlaps.append(
                    {
                        "a": safe_plots[i]["plot_label"],
                        "b": f"road_{r_idx + 1}",
                        "overlap_sqm": round(float(inter_r.area), 4),
                    }
                )

    checks.append(
        ValidationCheckResult(
            check_type="no_overlaps",
            status=ValidationCheckStatus.PASS if not overlaps else ValidationCheckStatus.FAIL,
            severity=ConstraintSeverity.HARD,
            details={
                "overlap_count": len(overlaps),
                "overlaps": overlaps,
                "message": (
                    "No unintended overlaps between plots or roads."
                    if not overlaps
                    else f"Detected {len(overlaps)} overlapping geometry pair(s)."
                ),
            },
        )
    )

    # 5. Gaps, slivers, and area reconciliation
    parcel_area = float(parcel_geom.area)
    plots_union = (
        unary_union([item["safe_geom"] for item in safe_plots]) if safe_plots else Polygon()
    )
    roads_union = unary_union(safe_roads) if safe_roads else Polygon()
    shared_union = unary_union(safe_shared) if safe_shared else Polygon()
    allocated_union = unary_union(
        [g for g in [plots_union, roads_union, shared_union] if not g.is_empty]
    )
    remainder_geom = parcel_geom.difference(allocated_union)
    remainder_area = float(remainder_geom.area) if not remainder_geom.is_empty else 0.0

    sum_plots_area = sum(float(item["safe_geom"].area) for item in safe_plots)
    sum_roads_area = sum(float(g.area) for g in safe_roads)
    sum_shared_area = sum(float(g.area) for g in safe_shared)
    reconciled_sum = sum_plots_area + sum_roads_area + sum_shared_area + remainder_area
    recon_diff = abs(reconciled_sum - parcel_area)
    recon_tol = max(0.5, parcel_area * (area_tolerance_pct / 100.0))

    target_deviations: list[dict[str, Any]] = []
    for item in safe_plots:
        target = float(item["target_area"])
        actual = float(item["safe_geom"].area)
        if target > 0:
            dev_pct = abs(actual - target) / target * 100.0
            if dev_pct > area_tolerance_pct:
                target_deviations.append(
                    {
                        "plot_label": item["plot_label"],
                        "target_area": round(target, 2),
                        "actual_area": round(actual, 2),
                        "deviation_pct": round(dev_pct, 3),
                    }
                )

    unexplained_gap = (
        remainder_area > recon_tol and shared_area_policy != SharedAreaPolicy.PRESERVE_OWNER_TARGETS
    )
    gap_status = (
        ValidationCheckStatus.REVIEW_REQUIRED
        if (remainder_area > 0.5 and shared_area_policy == SharedAreaPolicy.PRESERVE_OWNER_TARGETS)
        else (ValidationCheckStatus.FAIL if unexplained_gap else ValidationCheckStatus.PASS)
    )
    checks.append(
        ValidationCheckResult(
            check_type="gaps_and_slivers",
            status=gap_status,
            severity=(
                ConstraintSeverity.REVIEW_REQUIRED
                if gap_status == ValidationCheckStatus.REVIEW_REQUIRED
                else ConstraintSeverity.HARD
            ),
            details={
                "unallocated_remainder_sqm": round(remainder_area, 4),
                "tolerance_sqm": round(recon_tol, 4),
                "message": (
                    f"Unallocated remainder / slivers = {remainder_area:.2f} m² "
                    f"(tolerance {recon_tol:.2f} m²)."
                ),
            },
        )
    )

    recon_ok = recon_diff <= recon_tol and not target_deviations
    checks.append(
        ValidationCheckResult(
            check_type="area_reconciliation",
            status=ValidationCheckStatus.PASS if recon_ok else ValidationCheckStatus.FAIL,
            severity=ConstraintSeverity.HARD,
            details={
                "parcel_area_sqm": round(parcel_area, 4),
                "plots_area_sqm": round(sum_plots_area, 4),
                "roads_area_sqm": round(sum_roads_area, 4),
                "shared_area_sqm": round(sum_shared_area, 4),
                "remainder_area_sqm": round(remainder_area, 4),
                "reconciliation_diff_sqm": round(recon_diff, 4),
                "target_deviations": target_deviations,
                "message": (
                    f"Parcel ({parcel_area:.2f} m²) reconciles within tolerance "
                    f"(diff {recon_diff:.3f} m²)."
                    if recon_ok
                    else f"Area or target reconciliation failed (diff {recon_diff:.2f} m²)."
                ),
            },
        )
    )

    # 6. Access & Frontage check
    min_frontage_req = 3.0
    road_access_required = True
    min_plot_area_req: float | None = None
    min_plot_width_req: float | None = None
    min_road_width_req: float | None = None
    front_setback_req: float | None = None
    side_setback_req: float | None = None

    for c in constraints:
        if not c.get("enabled", True):
            continue
        ctype = c.get("type")
        params = c.get("parameters_json", {})
        if ctype == "min_frontage_m" and isinstance(params.get("min_m"), (int, float)):
            min_frontage_req = float(params["min_m"])
        elif ctype == "min_plot_area_sqm" and isinstance(params.get("min_sqm"), (int, float)):
            min_plot_area_req = float(params["min_sqm"])
        elif ctype == "min_plot_width_m" and isinstance(params.get("min_m"), (int, float)):
            min_plot_width_req = float(params["min_m"])
        elif ctype == "min_road_width_m" and isinstance(params.get("min_m"), (int, float)):
            min_road_width_req = float(params["min_m"])
        elif ctype == "front_setback_m" and isinstance(params.get("min_m"), (int, float)):
            front_setback_req = float(params["min_m"])
        elif ctype == "side_setback_m" and isinstance(params.get("min_m"), (int, float)):
            side_setback_req = float(params["min_m"])
        elif ctype == "road_access_required" and isinstance(params.get("required"), bool):
            road_access_required = bool(params["required"])

    parcel_boundary = parcel_geom.boundary

    landlocked_plots: list[str] = []
    low_frontage_plots: list[dict[str, Any]] = []

    for item in safe_plots:
        geom = item["safe_geom"]
        actual = float(geom.area)
        perim = float(geom.length)
        min_w, compactness = compute_min_width_and_compactness(geom)

        if not roads_union.is_empty:
            frontage_inter = geom.boundary.intersection(roads_union.buffer(0.05))
        else:
            frontage_inter = geom.boundary.intersection(parcel_boundary.buffer(0.05))
        frontage_m = float(frontage_inter.length)

        # Corner plot check: touches outer parcel boundary plus road or multiple edges
        ext_touch = geom.boundary.intersection(parcel_boundary.buffer(0.05))
        is_corner = bool(ext_touch.length > frontage_m + 1.0) or (
            not roads_union.is_empty and ext_touch.length > 1.0 and frontage_m >= 1.0
        )

        has_access = frontage_m >= 0.5
        if not has_access:
            landlocked_plots.append(item["plot_label"])
        elif frontage_m < min_frontage_req:
            low_frontage_plots.append(
                {
                    "plot_label": item["plot_label"],
                    "frontage_m": round(frontage_m, 2),
                    "required_m": min_frontage_req,
                }
            )

        plot_metrics[item["key"]] = PlotComputedMetrics(
            actual_area=actual,
            perimeter_m=perim,
            frontage_m=frontage_m,
            min_width_m=min_w,
            compactness=compactness,
            has_road_access=has_access,
            is_corner=is_corner,
        )

    access_ok = (not landlocked_plots) and (not low_frontage_plots)
    access_status = (
        ValidationCheckStatus.PASS
        if access_ok
        else (
            ValidationCheckStatus.FAIL
            if road_access_required
            else ValidationCheckStatus.REVIEW_REQUIRED
        )
    )
    access_plot_issues: list[dict[str, str]] = [
        {
            "plot_label": lbl,
            "code": "landlocked",
            "reason": "Plot has < 0.5 m frontage on any internal road or parcel boundary.",
        }
        for lbl in landlocked_plots
    ] + [
        {
            "plot_label": str(item["plot_label"]),
            "code": "low_frontage",
            "reason": (
                f"Frontage {item['frontage_m']} m is below required {item['required_m']} m."
            ),
        }
        for item in low_frontage_plots
    ]

    checks.append(
        ValidationCheckResult(
            check_type="road_access",
            status=access_status,
            severity=(
                ConstraintSeverity.HARD
                if road_access_required
                else ConstraintSeverity.REVIEW_REQUIRED
            ),
            details={
                "landlocked_plots": landlocked_plots,
                "low_frontage_plots": low_frontage_plots,
                "plot_issues": access_plot_issues,
                "min_frontage_m": min_frontage_req,
                "access_reference": "internal_roads"
                if not roads_union.is_empty
                else "parcel_boundary",
                "message": (
                    f"All plots have valid access (>= {min_frontage_req:.1f} m frontage)."
                    if access_ok
                    else (
                        f"Access issue: landlocked={landlocked_plots}, "
                        f"low_frontage={low_frontage_plots}."
                    )
                ),
            },
        )
    )

    # 7. Hard constraints (project rules, road/setback rules & owner must-have constraints)
    hard_violations: list[str] = []
    plot_issues: list[dict[str, str]] = []

    if min_road_width_req is not None:
        for idx, rgeom in enumerate(roads_geoms):
            if rgeom.is_empty:
                continue
            r_min_w, _ = compute_min_width_and_compactness(rgeom)
            if r_min_w > 0 and r_min_w < min_road_width_req - 0.1:
                msg = (
                    f"road_{idx + 1} width {r_min_w:.1f} m < min required "
                    f"{min_road_width_req:.1f} m"
                )
                hard_violations.append(msg)
                plot_issues.append(
                    {"plot_label": f"road_{idx + 1}", "code": "min_road_width_m", "reason": msg}
                )

    for item in safe_plots:
        pm = plot_metrics[item["key"]]
        if min_plot_area_req is not None and pm.actual_area < min_plot_area_req - 0.1:
            reason = (
                f"{item['plot_label']} area {pm.actual_area:.1f} m² "
                f"< min {min_plot_area_req:.1f} m²"
            )
            hard_violations.append(reason)
            plot_issues.append(
                {"plot_label": item["plot_label"], "code": "min_plot_area_sqm", "reason": reason}
            )
        if min_plot_width_req is not None and pm.min_width_m < min_plot_width_req - 0.1:
            reason = (
                f"{item['plot_label']} width {pm.min_width_m:.1f} m "
                f"< min {min_plot_width_req:.1f} m"
            )
            hard_violations.append(reason)
            plot_issues.append(
                {"plot_label": item["plot_label"], "code": "min_plot_width_m", "reason": reason}
            )
        if side_setback_req is not None and side_setback_req > 0:
            required_min_width = side_setback_req * 2.0 + 3.0
            if pm.min_width_m < required_min_width - 0.1:
                reason = (
                    f"{item['plot_label']} width {pm.min_width_m:.1f} m leaves < 3.0 m buildable "
                    f"core after 2x {side_setback_req:.1f} m side setbacks"
                )
                hard_violations.append(reason)
                plot_issues.append(
                    {"plot_label": item["plot_label"], "code": "side_setback_m", "reason": reason}
                )
        if front_setback_req is not None and front_setback_req > 0:
            envelope = item["safe_geom"].buffer(-min(front_setback_req, side_setback_req or 0.5))
            if envelope.is_empty or envelope.area < 4.0:
                reason = (
                    f"{item['plot_label']} has insufficient buildable depth (< 4.0 m²) after "
                    f"{front_setback_req:.1f} m front setback"
                )
                hard_violations.append(reason)
                plot_issues.append(
                    {"plot_label": item["plot_label"], "code": "front_setback_m", "reason": reason}
                )

        owner_id = item.get("owner_id")
        if owner_id and owner_id in owner_preferences_by_owner:
            for pref in owner_preferences_by_owner[owner_id]:
                if not pref.get("is_hard_constraint"):
                    continue
                ptype = pref.get("preference_type")
                pval = pref.get("value_json", {})
                if ptype == PreferenceType.ROAD_ACCESS.value and not pm.has_road_access:
                    hard_violations.append(f"{item['plot_label']} violates hard road_access")
                elif ptype == PreferenceType.FRONTAGE_MIN_M.value:
                    req_m = float(pval.get("min_m", 0))
                    if pm.frontage_m < req_m - 0.1:
                        hard_violations.append(
                            f"{item['plot_label']} frontage {pm.frontage_m:.1f} m "
                            f"< hard min {req_m:.1f} m"
                        )
                elif ptype == PreferenceType.CORNER_PLOT.value and pval.get("preferred") is True:
                    if not pm.is_corner:
                        hard_violations.append(
                            f"{item['plot_label']} is not a corner plot (hard constraint)"
                        )
                elif ptype == PreferenceType.TARGET_AREA_SQM.value:
                    req_a = float(pval.get("area_sqm", 0))
                    tol = max(1.0, req_a * (area_tolerance_pct / 100.0))
                    if abs(pm.actual_area - req_a) > tol:
                        hard_violations.append(
                            f"{item['plot_label']} area {pm.actual_area:.1f} m² "
                            f"!= hard target {req_a:.1f} m²"
                        )

    checks.append(
        ValidationCheckResult(
            check_type="hard_constraints",
            status=(
                ValidationCheckStatus.PASS if not hard_violations else ValidationCheckStatus.FAIL
            ),
            severity=ConstraintSeverity.HARD,
            details={
                "violations": hard_violations,
                "plot_issues": plot_issues,
                "message": (
                    "All hard project and owner constraints passed."
                    if not hard_violations
                    else f"Hard constraint failures: {'; '.join(hard_violations)}"
                ),
            },
        )
    )

    # 8. Step 9 Surveyor & regulatory review flags
    review_reasons: list[str] = []
    advisories: list[str] = []
    if parcel_survey_verification_status == "rejected":
        review_reasons.append(
            "Submitted parcel survey verification was REJECTED by reviewer; re-upload corrected "
            "survey documents before relying on this layout."
        )
    elif not parcel_is_verified or parcel_validation_status == "review_required":
        review_reasons.append(
            "Source parcel boundary is unverified/provisional; a qualified surveyor must verify "
            "dimensions and coordinates before legal division."
        )
    elif parcel_survey_verification_status in {"pending", "under_review"}:
        advisories.append(
            f"Survey document verification workflow is '{parcel_survey_verification_status}'; "
            "survey files were imported, pending authorized surveyor sign-off "
            "(does not certify title)."
        )

    narrow_or_irregular = [
        item["plot_label"]
        for item in safe_plots
        if plot_metrics[item["key"]].min_width_m < 6.0
        or plot_metrics[item["key"]].compactness < 0.35
    ]
    if narrow_or_irregular:
        review_reasons.append(
            f"Narrow or irregular geometry on {', '.join(narrow_or_irregular)} "
            "(< 6.0 m min width or < 0.35 compactness) needs surveyor & building setback check."
        )

    reg_constraints = [
        c.get("type", "rule")
        for c in constraints
        if c.get("enabled", True) and c.get("severity") == ConstraintSeverity.REVIEW_REQUIRED.value
    ]
    if reg_constraints:
        review_reasons.append(
            f"Active regulatory / planning constraints ({', '.join(reg_constraints)}) require "
            "municipal or authority sign-off."
        )

    if water_body_present:
        review_reasons.append(
            "Mapped water feature(s) exist on or adjacent to parcel; verify statutory riparian "
            "setbacks and drainage easements with a qualified surveyor."
        )

    if has_unverified_owners:
        advisories.append(
            "One or more co-owner records are still unverified against title deeds; confirm "
            "ownership records before legal execution."
        )

    checks.append(
        ValidationCheckResult(
            check_type="surveyor_regulatory_review",
            status=(
                ValidationCheckStatus.REVIEW_REQUIRED
                if review_reasons
                else ValidationCheckStatus.PASS
            ),
            severity=ConstraintSeverity.REVIEW_REQUIRED,
            details={
                "review_reasons": review_reasons,
                "advisories": advisories,
                "parcel_is_verified": parcel_is_verified,
                "message": (
                    "; ".join(review_reasons)
                    if review_reasons
                    else (
                        "Automated surveyor-geometry and regulatory screening passed "
                        "(official survey and legal title review still required externally)."
                    )
                ),
            },
        )
    )

    # Determine overall layout status
    has_hard_fail = any(
        c.status == ValidationCheckStatus.FAIL and c.severity == ConstraintSeverity.HARD
        for c in checks
    )
    has_review = any(c.status == ValidationCheckStatus.REVIEW_REQUIRED for c in checks)
    if has_hard_fail:
        overall = LayoutStatus.INVALID
    elif has_review:
        overall = LayoutStatus.REVIEW_REQUIRED
    else:
        overall = LayoutStatus.VALID

    return LayoutValidationSummary(
        overall_status=overall,
        checks=checks,
        plot_metrics=plot_metrics,
    )
