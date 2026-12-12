"""Transparent per-owner and project-wide fairness scorecard & comparison service."""

from dataclasses import dataclass
from typing import Any

from app.models.enums import LayoutStatus, PreferenceType, ValidationCheckStatus
from app.models.layout import Layout, LayoutValidation, Plot, Road, SharedArea
from app.models.owner import Owner, OwnerPreference


@dataclass
class FairnessWeights:
    """User-configurable criterion weights (always exposed transparently)."""

    area_deviation: float = 0.25
    access: float = 0.25
    shape_usability: float = 0.20
    preference_match: float = 0.20
    shared_area_burden: float = 0.10

    def normalized(self) -> dict[str, float]:
        raw = {
            "area_deviation": max(0.0, self.area_deviation),
            "access": max(0.0, self.access),
            "shape_usability": max(0.0, self.shape_usability),
            "preference_match": max(0.0, self.preference_match),
            "shared_area_burden": max(0.0, self.shared_area_burden),
        }
        total = sum(raw.values())
        if total <= 0:
            return {k: 0.2 for k in raw}
        return {k: v / total for k, v in raw.items()}


def _evaluate_soft_preferences(
    plot: Plot,
    prefs: list[OwnerPreference],
) -> tuple[float, list[str], list[str]]:
    """Evaluate an owner's soft preferences against actual plot geometry."""
    soft_prefs = [p for p in prefs if not p.is_hard_constraint]
    if not soft_prefs:
        return 100.0, ["No soft preferences specified for this owner."], []

    total_w = 0.0
    earned_w = 0.0
    matched: list[str] = []
    unverified: list[str] = []
    is_corner = bool(plot.score_summary.get("is_corner", False))

    for pref in soft_prefs:
        w = max(0.1, float(pref.weight))
        ptype = pref.preference_type
        pval = pref.value_json

        if ptype == PreferenceType.ROAD_ACCESS:
            total_w += w
            if plot.has_road_access:
                earned_w += w
                matched.append(f"Road access satisfied ({plot.frontage_m:.1f} m)")
            else:
                matched.append("Road access NOT satisfied (landlocked)")
        elif ptype == PreferenceType.FRONTAGE_MIN_M:
            req_m = float(pval.get("min_m", 0))
            total_w += w
            if plot.frontage_m >= req_m:
                earned_w += w
                matched.append(f"Frontage {plot.frontage_m:.1f} m >= {req_m:.1f} m")
            else:
                ratio = max(0.0, plot.frontage_m / max(req_m, 0.1))
                earned_w += w * ratio
                matched.append(f"Frontage {plot.frontage_m:.1f} m < desired {req_m:.1f} m")
        elif ptype == PreferenceType.CORNER_PLOT:
            want_corner = bool(pval.get("preferred", True))
            total_w += w
            if is_corner == want_corner:
                earned_w += w
                matched.append("Corner plot preference matched")
            else:
                matched.append("Corner plot preference not matched")
        elif ptype == PreferenceType.TARGET_AREA_SQM:
            req_a = float(pval.get("area_sqm", 0))
            total_w += w
            if req_a > 0:
                err_pct = abs(plot.actual_area - req_a) / req_a
                earned_w += w * max(0.0, 1.0 - err_pct * 5.0)
                matched.append(f"Area {plot.actual_area:.1f} m² vs target {req_a:.1f} m²")
        elif ptype == PreferenceType.PREFERRED_SHAPE:
            total_w += w
            shape_score = min(1.0, plot.compactness / 0.72)
            earned_w += w * shape_score
            matched.append(f"Shape compactness {plot.compactness:.2f}")
        else:
            # privacy / sunlight / amenity / adjacency / garden / notes cannot be fully verified
            # without richer spatial context or explicit comparison; mark honestly!
            unverified.append(
                f"{ptype.value} requires visual/contextual review "
                "(not auto-scored from 2D polygon alone)"
            )

    if total_w <= 0:
        return 100.0, matched, unverified
    return (earned_w / total_w) * 100.0, matched, unverified


def compute_layout_fairness_scorecard(
    *,
    layout: Layout,
    plots: list[Plot],
    roads: list[Road],
    shared_areas: list[SharedArea],
    validations: list[LayoutValidation],
    owners_by_id: dict[str, Owner],
    prefs_by_owner: dict[str, list[OwnerPreference]],
    projected_crs: str,
    weights: FairnessWeights | None = None,
) -> dict[str, Any]:
    """Compute transparent multi-criterion fairness scorecard without hiding trade-offs."""
    w_norm = (weights or FairnessWeights()).normalized()
    total_roads_area = sum(r.area for r in roads)
    total_shared_area = sum(s.area for s in shared_areas)
    total_deducted_area = total_roads_area + total_shared_area
    total_plots_area = sum(p.actual_area for p in plots)
    gross_area = total_plots_area + total_deducted_area
    shared_burden_pct = (total_deducted_area / gross_area * 100.0) if gross_area > 0 else 0.0

    hard_failures = [
        {
            "check_type": v.check_type,
            "severity": v.severity.value,
            "message": v.details_json.get("message", ""),
        }
        for v in validations
        if v.status == ValidationCheckStatus.FAIL
    ]
    review_flags = [
        {
            "check_type": v.check_type,
            "severity": v.severity.value,
            "message": v.details_json.get("message", ""),
        }
        for v in validations
        if v.status == ValidationCheckStatus.REVIEW_REQUIRED
    ]

    constraint_status_str = (
        "fail"
        if hard_failures or layout.status == LayoutStatus.INVALID
        else ("review_required" if review_flags else "pass")
    )

    per_owner_cards: list[dict[str, Any]] = []
    for plot in plots:
        owner = owners_by_id.get(plot.owner_id) if plot.owner_id else None
        owner_name = owner.display_name if owner else plot.plot_label
        prefs = prefs_by_owner.get(plot.owner_id, []) if plot.owner_id else []

        # 1. Area deviation
        abs_dev = plot.actual_area - plot.target_area
        pct_dev = (abs(abs_dev) / plot.target_area * 100.0) if plot.target_area > 0 else 0.0
        area_score = max(0.0, 100.0 - pct_dev * 10.0)

        # 2. Access & frontage
        access_score = (
            0.0 if not plot.has_road_access else min(100.0, 50.0 + min(plot.frontage_m, 25.0) * 2.0)
        )

        # 3. Shape usability (compactness + narrow-neck check)
        narrow_neck = plot.min_width_m < 6.0
        comp_score = min(100.0, (plot.compactness / 0.785) * 100.0)
        width_penalty = 25.0 if narrow_neck else 0.0
        shape_score = max(0.0, comp_score - width_penalty)

        # 4. Soft preference match
        pref_score, pref_notes, pref_unverified = _evaluate_soft_preferences(plot, prefs)

        # 5. Shared-area burden
        owner_share_ratio = (plot.actual_area / total_plots_area) if total_plots_area > 0 else 0.0
        owner_burden_sqm = total_deducted_area * owner_share_ratio
        burden_score = max(0.0, 100.0 - shared_burden_pct * 2.0)

        weighted_soft_index = (
            w_norm["area_deviation"] * area_score
            + w_norm["access"] * access_score
            + w_norm["shape_usability"] * shape_score
            + w_norm["preference_match"] * pref_score
            + w_norm["shared_area_burden"] * burden_score
        )

        criteria = [
            {
                "criterion": "area_deviation",
                "weight": round(w_norm["area_deviation"], 4),
                "measured_value": round(pct_dev, 3),
                "unit": "%",
                "score": round(area_score, 2),
                "data_source": f"Projected plot geometry ({projected_crs}) vs policy target",
                "uncertainty": "±0.5% polygon slicing tolerance",
                "explanation": (
                    f"Actual {plot.actual_area:.2f} m² vs target {plot.target_area:.2f} m² "
                    f"({abs_dev:+.2f} m² / {pct_dev:.2f}%)."
                ),
            },
            {
                "criterion": "access",
                "weight": round(w_norm["access"], 4),
                "measured_value": round(plot.frontage_m, 2),
                "unit": "m",
                "score": round(access_score, 2),
                "data_source": "Plot boundary intersection with road polygons",
                "uncertainty": "±0.05 m boundary contact snap",
                "explanation": (
                    f"Accessible with {plot.frontage_m:.2f} m road frontage."
                    if plot.has_road_access
                    else "Landlocked — no direct road frontage detected."
                ),
            },
            {
                "criterion": "shape_usability",
                "weight": round(w_norm["shape_usability"], 4),
                "measured_value": round(plot.compactness, 3),
                "unit": "compactness_ratio",
                "score": round(shape_score, 2),
                "data_source": "Polsby-Popper ratio & minimum rotated rectangle width",
                "uncertainty": "Conceptual geometry without building setbacks",
                "explanation": (
                    f"Compactness {plot.compactness:.2f}, min width {plot.min_width_m:.1f} m"
                    + (
                        " (narrow neck < 6 m warning)."
                        if narrow_neck
                        else " (regular usable width)."
                    )
                ),
            },
            {
                "criterion": "preference_match",
                "weight": round(w_norm["preference_match"], 4),
                "measured_value": round(pref_score, 1),
                "unit": "score_0_100",
                "score": round(pref_score, 2),
                "data_source": "Owner soft preferences (hard constraints tracked separately)",
                "uncertainty": (
                    "Some qualitative preferences require human review"
                    if pref_unverified
                    else "Evaluated from current geometry"
                ),
                "explanation": "; ".join([*pref_notes, *pref_unverified]) or "No soft preferences.",
            },
            {
                "criterion": "shared_area_burden",
                "weight": round(w_norm["shared_area_burden"], 4),
                "measured_value": round(owner_burden_sqm, 2),
                "unit": "m2",
                "score": round(burden_score, 2),
                "data_source": "Layout roads & shared areas proportional contribution",
                "uncertainty": "Depends on selected shared-area policy",
                "explanation": (
                    f"Proportional share of {total_deducted_area:.1f} m² shared/road reserve "
                    f"({shared_burden_pct:.1f}% of gross parcel)."
                ),
            },
        ]

        per_owner_cards.append(
            {
                "owner_id": plot.owner_id,
                "owner_name": owner_name,
                "plot_id": plot.id,
                "plot_label": plot.plot_label,
                "actual_area_sqm": plot.actual_area,
                "target_area_sqm": plot.target_area,
                "frontage_m": plot.frontage_m,
                "min_width_m": plot.min_width_m,
                "compactness": plot.compactness,
                "has_road_access": plot.has_road_access,
                "is_corner": bool(plot.score_summary.get("is_corner", False)),
                "weighted_soft_score": round(weighted_soft_index, 2),
                "constraint_status": constraint_status_str,
                "criteria": criteria,
            }
        )

    # Project-wide summary metrics
    def _avg(key: str) -> float:
        return (
            sum(float(c[key]) for c in per_owner_cards) / len(per_owner_cards)
            if per_owner_cards
            else 0.0
        )

    mean_frontage = _avg("frontage_m")
    mean_compactness = _avg("compactness")
    mean_soft = _avg("weighted_soft_score")
    max_area_dev_pct = (
        max(
            (
                abs(c["actual_area_sqm"] - c["target_area_sqm"]) / c["target_area_sqm"] * 100.0
                if c["target_area_sqm"] > 0
                else 0.0
            )
            for c in per_owner_cards
        )
        if per_owner_cards
        else 0.0
    )

    trade_off_notes = [
        "Equal area alone does not make a layout fair; inspect frontage, access, "
        "shape usability, shared-area burden, and owner preferences together.",
        f"Mean road frontage is {mean_frontage:.1f} m across {len(per_owner_cards)} plots "
        f"(compactness avg {mean_compactness:.2f}).",
        f"Shared roads and exclusions occupy {total_deducted_area:.1f} m² "
        f"({shared_burden_pct:.1f}% of gross parcel).",
    ]
    if hard_failures:
        trade_off_notes.insert(
            0,
            f"HARD CONSTRAINT FAILURE: {len(hard_failures)} mandatory check(s) failed — "
            "this layout is invalid regardless of soft preference scores.",
        )

    return {
        "layout_id": layout.id,
        "layout_name": layout.name,
        "layout_version": layout.version,
        "layout_status": layout.status.value,
        "weights": {k: round(v, 4) for k, v in w_norm.items()},
        "hard_constraint_status": constraint_status_str,
        "hard_failures": hard_failures,
        "review_flags": review_flags,
        "project_summary": {
            "weighted_soft_score_mean": round(mean_soft, 2),
            "max_area_deviation_pct": round(max_area_dev_pct, 3),
            "mean_frontage_m": round(mean_frontage, 2),
            "mean_compactness": round(mean_compactness, 3),
            "shared_area_burden_pct": round(shared_burden_pct, 2),
            "all_plots_accessible": all(c["has_road_access"] for c in per_owner_cards),
            "estimated_value_status": (
                "Not estimated — no comparable market dataset supplied (never fabricated)"
            ),
        },
        "trade_off_explanations": trade_off_notes,
        "owners": per_owner_cards,
    }


def build_layout_comparison_summary(scorecards: list[dict[str, Any]]) -> list[str]:
    """Generate plain-language trade-off comparisons across candidate layouts."""
    if len(scorecards) < 2:
        return ["Generate at least two candidate layouts to compare geometric trade-offs."]

    explanations: list[str] = []
    best_frontage = max(scorecards, key=lambda s: s["project_summary"]["mean_frontage_m"])
    best_shape = max(scorecards, key=lambda s: s["project_summary"]["mean_compactness"])
    lowest_burden = min(scorecards, key=lambda s: s["project_summary"]["shared_area_burden_pct"])

    explanations.append(
        f"Highest average road frontage: '{best_frontage['layout_name']}' "
        f"({best_frontage['project_summary']['mean_frontage_m']:.1f} m avg)."
    )
    explanations.append(
        f"Most compact/regular plot shapes: '{best_shape['layout_name']}' "
        f"(avg compactness {best_shape['project_summary']['mean_compactness']:.2f})."
    )
    explanations.append(
        f"Lowest shared-road/exclusion area ratio: '{lowest_burden['layout_name']}' "
        f"({lowest_burden['project_summary']['shared_area_burden_pct']:.1f}% of gross parcel)."
    )

    invalid_names = [s["layout_name"] for s in scorecards if s["hard_constraint_status"] == "fail"]
    if invalid_names:
        explanations.append(
            f"Hard constraint failures exclude {', '.join(invalid_names)} from unanimous selection."
        )
    return explanations
