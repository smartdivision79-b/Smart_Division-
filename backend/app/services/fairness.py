"""Transparent per-owner and project-wide fairness scorecard & comparison service."""

from dataclasses import dataclass
from typing import Any

from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.models.enums import LayoutStatus, ValidationCheckStatus
from app.models.layout import Layout, LayoutValidation, Plot, Road, SharedArea
from app.models.owner import Owner, OwnerPreference
from app.models.parcel import ParcelGeometryVersion, ParcelRegistration
from app.services.preference_matching import (
    _build_parcel_feature_unions,
    _score_owner_against_candidate,
    _zone_tags_for_point,
)

LEGAL_FAIRNESS_DISCLAIMER = (
    "A mathematical fairness score is a quantitative comparison aid—not proof of legal "
    "fairness, equitable partition under property law, or a certified land appraisal."
)

SCORING_METHODOLOGY_STEPS = [
    (
        "Each criterion is measured from verified or provisional parcel/plot geometries in "
        "metric CRS and normalized to 0–100."
    ),
    (
        "Area deviation penalizes percentage difference between actual plot area and owner "
        "policy target."
    ),
    (
        "Access & frontage scores direct road contact and boundary frontage length "
        "(landlocked plots score 0)."
    ),
    (
        "Shape usability uses Polsby-Popper compactness and deducts 25 points for narrow "
        "(< 6.0 m) necks."
    ),
    (
        "Preference matching weights Step 3–8 spatial/site preferences by priority level "
        "(must_have 3×, important 2×, nice_to_have 1×) and rank order."
    ),
    (
        "Hard constraints and surveyor/regulatory checks are always reported separately "
        "and can never be averaged away by soft scores."
    ),
]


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


def _evaluate_preferences_for_fairness(
    *,
    plot: Plot,
    prefs: list[OwnerPreference],
    zone_tags: list[str],
    road_distance_m: float,
    water_distance_m: float | None,
    parcel_reg: ParcelRegistration | None,
    parcel_verified: bool,
) -> tuple[float, float, list[str], list[str], list[dict[str, Any]]]:
    """Evaluate soft preferences for Criterion 4 plus full per-preference breakdown."""
    is_corner = bool(plot.score_summary.get("is_corner", False))
    soft_prefs = [p for p in prefs if not p.is_hard_constraint]

    if soft_prefs:
        soft_fit, _, _, soft_reasons, soft_uncs = _score_owner_against_candidate(
            prefs=soft_prefs,
            target_label=plot.plot_label,
            area_sqm=plot.actual_area,
            frontage_m=plot.frontage_m,
            min_width_m=plot.min_width_m,
            compactness=plot.compactness,
            has_road_access=plot.has_road_access,
            is_corner=is_corner,
            zone_tags=zone_tags,
            road_distance_m=road_distance_m,
            water_distance_m=water_distance_m,
            parcel_reg=parcel_reg,
            parcel_verified=parcel_verified,
        )
    else:
        soft_fit = 100.0
        soft_reasons = ["No soft preferences specified for this owner."]
        soft_uncs = []

    if prefs:
        all_fit, _, _, _, _ = _score_owner_against_candidate(
            prefs=prefs,
            target_label=plot.plot_label,
            area_sqm=plot.actual_area,
            frontage_m=plot.frontage_m,
            min_width_m=plot.min_width_m,
            compactness=plot.compactness,
            has_road_access=plot.has_road_access,
            is_corner=is_corner,
            zone_tags=zone_tags,
            road_distance_m=road_distance_m,
            water_distance_m=water_distance_m,
            parcel_reg=parcel_reg,
            parcel_verified=parcel_verified,
        )
    else:
        all_fit = 100.0

    # Individual breakdown per recorded preference so owners see how well the layout fits each one
    breakdown: list[dict[str, Any]] = []
    for pref in sorted(prefs, key=lambda p: (p.priority_rank, str(p.created_at))):
        one_fit, _, _, one_reasons, one_uncs = _score_owner_against_candidate(
            prefs=[pref],
            target_label=plot.plot_label,
            area_sqm=plot.actual_area,
            frontage_m=plot.frontage_m,
            min_width_m=plot.min_width_m,
            compactness=plot.compactness,
            has_road_access=plot.has_road_access,
            is_corner=is_corner,
            zone_tags=zone_tags,
            road_distance_m=road_distance_m,
            water_distance_m=water_distance_m,
            parcel_reg=parcel_reg,
            parcel_verified=parcel_verified,
        )
        # Distinguish qualitative review items cleanly from scored geometry checks
        if any("requires" in u.lower() or "scored conservatively" in u.lower() for u in one_uncs):
            item_status = "needs_review"
        elif one_fit >= 80.0:
            item_status = "satisfied"
        elif one_fit >= 45.0:
            item_status = "partial"
        else:
            item_status = "missed"
        breakdown.append(
            {
                "preference_type": pref.preference_type.value,
                "priority": pref.priority.value,
                "priority_rank": pref.priority_rank,
                "is_hard_constraint": pref.is_hard_constraint,
                "fit_score": round(one_fit, 1),
                "status": item_status,
                "detail": one_reasons[0] if one_reasons else (one_uncs[0] if one_uncs else ""),
                "rationale": pref.rationale,
            }
        )

    return soft_fit, all_fit, soft_reasons, soft_uncs, breakdown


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
    parcel_ver: ParcelGeometryVersion | None = None,
    parcel_reg: ParcelRegistration | None = None,
    parcel_verified: bool = True,
    plot_geoms_by_id: dict[str, BaseGeometry] | None = None,
    valuation_rate_per_sqm: float | None = None,
    valuation_source: str = "",
    valuation_date: str | None = None,
    currency: str = "INR",
) -> dict[str, Any]:
    """Compute transparent multi-criterion fairness scorecard with optional sourced valuation."""
    w_norm = (weights or FairnessWeights()).normalized()
    total_roads_area = sum(r.area for r in roads)
    total_shared_area = sum(s.area for s in shared_areas)
    total_deducted_area = total_roads_area + total_shared_area
    total_plots_area = sum(p.actual_area for p in plots)
    gross_area = total_plots_area + total_deducted_area
    shared_burden_pct = (total_deducted_area / gross_area * 100.0) if gross_area > 0 else 0.0

    water_union, ex_road_union, parcel_bounds = _build_parcel_feature_unions(parcel_ver)
    road_geoms = [shape(r.geometry_geojson["geometry"]) for r in roads if r.geometry_geojson]
    if ex_road_union is not None:
        road_geoms.append(ex_road_union)
    roads_union = unary_union(road_geoms) if road_geoms else None

    # Resolve valuation ONLY when a reliable source-backed rate exists (never fabricate rates)
    active_rate: float | None = None
    active_val_source = ""
    active_val_date: str | None = None
    if (
        valuation_rate_per_sqm is not None
        and valuation_rate_per_sqm > 0
        and valuation_source.strip()
    ):
        active_rate = float(valuation_rate_per_sqm)
        active_val_source = valuation_source.strip()
        active_val_date = (valuation_date or "").strip() or None
    elif (
        parcel_reg is not None
        and parcel_reg.estimated_rate_per_sqm is not None
        and parcel_reg.estimated_rate_per_sqm > 0
        and parcel_reg.valuation_source.strip()
    ):
        active_rate = float(parcel_reg.estimated_rate_per_sqm)
        active_val_source = parcel_reg.valuation_source.strip()
        active_val_date = parcel_reg.valuation_date

    total_estimated_value = (
        round(sum(p.actual_area * active_rate for p in plots), 2)
        if active_rate is not None
        else None
    )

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

        pgeom = (plot_geoms_by_id or {}).get(plot.id)
        if pgeom is not None:
            centroid = pgeom.centroid
            zone_tags = _zone_tags_for_point(centroid.x, centroid.y, parcel_bounds)
            road_distance_m = (
                0.0
                if plot.has_road_access or roads_union is None
                else round(float(pgeom.distance(roads_union)), 2)
            )
            water_distance_m = (
                round(float(pgeom.distance(water_union)), 2) if water_union is not None else None
            )
        else:
            zone_tags = ["central"]
            road_distance_m = 0.0 if plot.has_road_access else 15.0
            water_distance_m = None

        # 4. Step 3-8 Preference match
        pref_score, all_pref_pct, pref_notes, pref_unverified, pref_breakdown = (
            _evaluate_preferences_for_fairness(
                plot=plot,
                prefs=prefs,
                zone_tags=zone_tags,
                road_distance_m=road_distance_m,
                water_distance_m=water_distance_m,
                parcel_reg=parcel_reg,
                parcel_verified=parcel_verified,
            )
        )

        # Optional provisional valuation (only when sourced rate exists)
        est_value = round(plot.actual_area * active_rate, 2) if active_rate is not None else None
        val_share_pct = (
            round((est_value / total_estimated_value) * 100.0, 2)
            if (est_value is not None and total_estimated_value and total_estimated_value > 0)
            else None
        )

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
                "overall_preference_match_pct": round(all_pref_pct, 2),
                "constraint_status": constraint_status_str,
                "zone_tags": zone_tags,
                "water_distance_m": water_distance_m,
                "estimated_value": est_value,
                "value_share_pct": val_share_pct,
                "valuation_currency": currency if active_rate is not None else None,
                "preference_details": pref_breakdown,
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
    mean_pref_match = _avg("overall_preference_match_pct")
    est_vals = [
        float(c["estimated_value"]) for c in per_owner_cards if c["estimated_value"] is not None
    ]
    min_est_val = min(est_vals) if est_vals else None
    max_est_val = max(est_vals) if est_vals else None
    val_spread_pct = (
        round(((max_est_val - min_est_val) / max_est_val) * 100.0, 2)
        if (min_est_val is not None and max_est_val is not None and max_est_val > 0)
        else None
    )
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
    if active_rate is not None:
        trade_off_notes.append(
            f"Provisional value estimate ({currency} {active_rate:,.2f}/m² via "
            f"{active_val_source}): total {currency} {total_estimated_value:,.2f}; "
            f"plot spread {val_spread_pct:.1f}%. Uniform unit rates do not account for "
            "frontage, corner premium, or soil differences."
        )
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
            "overall_preference_match_mean": round(mean_pref_match, 2),
            "max_area_deviation_pct": round(max_area_dev_pct, 3),
            "mean_frontage_m": round(mean_frontage, 2),
            "mean_compactness": round(mean_compactness, 3),
            "shared_area_burden_pct": round(shared_burden_pct, 2),
            "all_plots_accessible": all(c["has_road_access"] for c in per_owner_cards),
            "valuation_status": (
                "provisional_rate_applied"
                if active_rate is not None
                else "unavailable_no_reliable_rate"
            ),
            "valuation_is_provisional": True,
            "valuation_rate_per_sqm": round(active_rate, 2) if active_rate is not None else None,
            "valuation_currency": currency if active_rate is not None else None,
            "valuation_source": active_val_source or None,
            "valuation_date": active_val_date,
            "total_estimated_value": total_estimated_value,
            "min_estimated_value": min_est_val,
            "max_estimated_value": max_est_val,
            "estimated_value_spread_pct": val_spread_pct,
            "estimated_value_status": (
                f"Provisional ({currency} {active_rate:,.2f}/m² via {active_val_source})"
                " — not a certified appraisal"
                if active_rate is not None
                else (
                    "Not estimated — no reliable market/circle rate dataset supplied "
                    "(never fabricated)"
                )
            ),
        },
        "scoring_methodology": SCORING_METHODOLOGY_STEPS,
        "legal_fairness_disclaimer": LEGAL_FAIRNESS_DISCLAIMER,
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
    best_pref = max(
        scorecards,
        key=lambda s: s["project_summary"].get(
            "overall_preference_match_mean", s["project_summary"]["weighted_soft_score_mean"]
        ),
    )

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

    best_pref_avg = best_pref["project_summary"].get(
        "overall_preference_match_mean",
        best_pref["project_summary"]["weighted_soft_score_mean"],
    )
    explanations.append(
        f"Highest overall owner preference fulfillment: '{best_pref['layout_name']}' "
        f"({best_pref_avg:.1f}% avg)."
    )
    if any(
        s["project_summary"].get("valuation_status") == "provisional_rate_applied"
        for s in scorecards
    ):
        val_best = max(
            scorecards,
            key=lambda s: s["project_summary"].get("min_estimated_value") or 0.0,
        )
        val_src = val_best["project_summary"].get("valuation_source")
        explanations.append(
            f"Provisional valuation baseline applied ({val_src}): compare area & value "
            "shares as guidance only, not certified market appraisals."
        )

    invalid_names = [s["layout_name"] for s in scorecards if s["hard_constraint_status"] == "fail"]
    if invalid_names:
        explanations.append(
            f"Hard constraint failures exclude {', '.join(invalid_names)} from unanimous selection."
        )
    return explanations
