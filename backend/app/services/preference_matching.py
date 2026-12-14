"""Step 8 AI & Constraint-Optimization Owner Preference Matching Engine.

Uses measured Shapely geometries + exact Hungarian maximum-weight bipartite
matching to evaluate each co-owner's ranked requirements against land/plot
characteristics, surface conflict trade-offs, and keep estimates clearly provisional.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from sqlmodel import Session, select

from app.core.config import settings
from app.models.enums import PreferencePriority, PreferenceType
from app.models.layout import Layout, Plot, PlotGeometryVersion, Road
from app.models.owner import Owner, OwnerPreference
from app.models.parcel import Parcel, ParcelGeometryVersion, ParcelRegistration
from app.models.project import Project
from app.schemas.owner import (
    LayoutMatchingRankRead,
    MatchingTradeOffRead,
    OwnerMatchingRecommendationRead,
    PreferenceMatchingReportRead,
    PreferenceMatchOptionRead,
)

PRIORITY_MULTIPLIER: dict[PreferencePriority, float] = {
    PreferencePriority.MUST_HAVE: 3.0,
    PreferencePriority.IMPORTANT: 2.0,
    PreferencePriority.NICE_TO_HAVE: 1.0,
}


def _solve_max_weight_matching(utilities: list[list[float]]) -> dict[int, int]:
    """Exact O(n^3) Hungarian algorithm maximizing total utility for 1-to-1 matching."""
    n_rows = len(utilities)
    if n_rows == 0:
        return {}
    n_cols = len(utilities[0])
    if n_cols == 0:
        return {}

    m = max(n_rows, n_cols)
    max_u = max(u for row in utilities for u in row)
    min_u = min(u for row in utilities for u in row)
    dummy_cost = (max_u - min_u) * max(1, n_rows) + 1e6

    u = [0.0] * (n_rows + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)
    way = [0] * (m + 1)

    for i in range(1, n_rows + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            row_i0 = utilities[i0 - 1]
            for j in range(1, m + 1):
                if not used[j]:
                    c_ij = (max_u - row_i0[j - 1]) if j <= n_cols else dummy_cost
                    cur = c_ij - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break

    assignment: dict[int, int] = {}
    for j in range(1, m + 1):
        if p[j] != 0:
            row_idx = p[j] - 1
            if j <= n_cols:
                assignment[row_idx] = j - 1
            else:
                assignment[row_idx] = max(range(n_cols), key=lambda c: utilities[row_idx][c])
    return assignment


def _zone_tags_for_point(
    cx: float, cy: float, bounds: tuple[float, float, float, float]
) -> list[str]:
    """Classify a point's position inside the parcel bounding box."""
    minx, miny, maxx, maxy = bounds
    dx = max(maxx - minx, 1e-6)
    dy = max(maxy - miny, 1e-6)
    rx = (cx - minx) / dx
    ry = (cy - miny) / dy

    tags: list[str] = []
    if ry >= 0.55:
        tags.append("north")
    elif ry <= 0.45:
        tags.append("south")
    if rx >= 0.55:
        tags.append("east")
    elif rx <= 0.45:
        tags.append("west")
    if 0.30 <= rx <= 0.70 and 0.30 <= ry <= 0.70:
        tags.append("central")
    return tags or ["central"]


def _zone_similarity(requested_zone: str, candidate_tags: list[str]) -> float:
    req = requested_zone.strip().lower()
    if req in candidate_tags:
        return 1.0
    # Compound names like "northeast" / "north_east"
    matched_parts = sum(
        1
        for tag in ("north", "south", "east", "west", "central")
        if tag in req and tag in candidate_tags
    )
    total_parts = sum(1 for tag in ("north", "south", "east", "west", "central") if tag in req)
    if total_parts > 0 and matched_parts > 0:
        return matched_parts / total_parts
    if "central" in candidate_tags:
        return 0.45
    return 0.1


def _build_parcel_feature_unions(
    parcel_ver: ParcelGeometryVersion | None,
) -> tuple[BaseGeometry | None, BaseGeometry | None, tuple[float, float, float, float]]:
    if parcel_ver is None or not parcel_ver.projected_geometry_geojson:
        return None, None, (0.0, 0.0, 100.0, 100.0)
    parcel_geom = shape(parcel_ver.projected_geometry_geojson["geometry"])
    water_geoms: list[BaseGeometry] = []
    road_geoms: list[BaseGeometry] = []
    for feat in parcel_ver.site_features_json or []:
        raw_geom = feat.get("projected_geometry")
        if not isinstance(raw_geom, dict):
            continue
        try:
            g = shape(raw_geom)
        except Exception:
            continue
        ftype = feat.get("feature_type")
        if ftype == "water_body":
            water_geoms.append(g)
        elif ftype == "existing_road":
            road_geoms.append(g)
    water_union = unary_union(water_geoms) if water_geoms else None
    road_union = unary_union(road_geoms) if road_geoms else None
    return water_union, road_union, parcel_geom.bounds


def _score_owner_against_candidate(
    *,
    prefs: list[OwnerPreference],
    target_label: str,
    area_sqm: float,
    frontage_m: float,
    min_width_m: float,
    compactness: float,
    has_road_access: bool,
    is_corner: bool,
    zone_tags: list[str],
    road_distance_m: float,
    water_distance_m: float | None,
    parcel_reg: ParcelRegistration | None,
    parcel_verified: bool,
) -> tuple[float, float, int, list[str], list[str]]:
    """Return (fit_score_0_100, optimizer_utility, hard_violations, reasons, uncertainties)."""
    uncertainties: list[str] = []
    if not parcel_verified:
        uncertainties.append("Based on provisional/unverified parcel boundary geometry.")

    if not prefs:
        base_score = 75.0 if has_road_access else 40.0
        reasons = [
            f"{target_label} provides {area_sqm:,.1f} m² and {frontage_m:.1f} m road frontage"
            if has_road_access
            else f"{target_label} lacks direct road access"
        ]
        uncertainties.append("No owner preferences recorded; scored using road access only.")
        return base_score, base_score, 0, reasons, uncertainties

    total_w = 0.0
    earned_w = 0.0
    hard_violations = 0
    reasons: list[str] = []

    for pref in prefs:
        prio_mult = PRIORITY_MULTIPLIER.get(pref.priority, 1.5)
        rank_boost = max(0.55, 1.5 - 0.1 * (max(1, pref.priority_rank) - 1))
        w = max(0.2, float(pref.weight)) * prio_mult * rank_boost
        ptype = pref.preference_type
        pval = pref.value_json or {}
        score_ratio: float | None = None

        if ptype == PreferenceType.TARGET_AREA_SQM and pval.get("area_sqm"):
            req = float(pval["area_sqm"])
            err = abs(area_sqm - req) / max(req, 1.0)
            score_ratio = max(0.0, 1.0 - err * 2.5)
            reasons.append(f"Area {area_sqm:,.1f} m² vs requested {req:,.1f} m²")
        elif ptype == PreferenceType.PREFERRED_LOCATION:
            zone_req = str(pval.get("zone") or pval.get("detail") or "")
            score_ratio = _zone_similarity(zone_req, zone_tags)
            reasons.append(f"Zone match ({', '.join(zone_tags)}) vs preferred '{zone_req}'")
        elif ptype == PreferenceType.ROAD_ACCESS:
            score_ratio = 1.0 if has_road_access else 0.0
            reasons.append(
                f"Direct road access ({frontage_m:.1f} m frontage)"
                if has_road_access
                else "No road access detected"
            )
        elif ptype == PreferenceType.FRONTAGE_MIN_M and pval.get("min_m") is not None:
            req_m = float(pval["min_m"])
            score_ratio = 1.0 if frontage_m >= req_m else max(0.0, frontage_m / max(req_m, 0.1))
            reasons.append(f"Frontage {frontage_m:.1f} m vs min {req_m:.1f} m")
        elif ptype == PreferenceType.CORNER_PLOT:
            want_corner = bool(pval.get("preferred", True))
            score_ratio = 1.0 if is_corner == want_corner else 0.2
            reasons.append(
                "Matches corner preference"
                if is_corner == want_corner
                else ("Interior plot (non-corner)" if want_corner else "Corner plot")
            )
        elif ptype == PreferenceType.PREFERRED_SHAPE:
            score_ratio = min(1.0, compactness / 0.72) if compactness > 0 else 0.5
            reasons.append(f"Compactness index {compactness:.2f}")
        elif ptype == PreferenceType.DISTANCE_FROM_ROAD_M:
            min_d = pval.get("min_m")
            max_d = pval.get("max_m")
            tgt_d = pval.get("target_m")
            if min_d is not None and max_d is not None:
                lo, hi = float(min_d), float(max_d)
                if lo <= road_distance_m <= hi:
                    score_ratio = 1.0
                else:
                    dist_gap = (
                        (lo - road_distance_m) if road_distance_m < lo else (road_distance_m - hi)
                    )
                    score_ratio = max(0.0, 1.0 - dist_gap / max(20.0, hi))
            elif max_d is not None:
                hi = float(max_d)
                score_ratio = (
                    1.0
                    if road_distance_m <= hi
                    else max(0.0, 1.0 - (road_distance_m - hi) / max(20.0, hi))
                )
            elif min_d is not None:
                lo = float(min_d)
                score_ratio = (
                    1.0 if road_distance_m >= lo else max(0.0, road_distance_m / max(lo, 1.0))
                )
            elif tgt_d is not None:
                t = float(tgt_d)
                score_ratio = max(0.0, 1.0 - abs(road_distance_m - t) / max(25.0, t))
            if score_ratio is not None:
                reasons.append(f"Road distance {road_distance_m:.1f} m")
        elif ptype == PreferenceType.WATER_ACCESS:
            want_water = bool(pval.get("preferred", True))
            if not want_water:
                score_ratio = 1.0
            elif water_distance_m is not None:
                score_ratio = max(0.1, 1.0 - water_distance_m / 120.0)
                reasons.append(f"{water_distance_m:.1f} m from mapped water feature")
            elif parcel_reg and (
                parcel_reg.water_availability.strip() or parcel_reg.irrigation_source.strip()
            ):
                score_ratio = 0.6
                reasons.append("Parcel-level irrigation recorded; exact plot water edge unmapped")
                uncertainties.append(
                    "Water access scored provisionally (no water polygon mapped on parcel GIS)."
                )
            else:
                score_ratio = 0.25
                reasons.append("Water access requested but no water source mapped")
                uncertainties.append("Verify water/borewell/canal location on the ground.")
        elif ptype == PreferenceType.AGRICULTURAL_USE:
            intended = str(pval.get("intended_use") or "farming")
            cat_match = parcel_reg is not None and parcel_reg.land_category in {
                "agricultural",
                "plantation",
                "grazing",
            }
            usable = min_width_m >= 8.0 and compactness >= 0.45
            score_ratio = (0.75 if cat_match else 0.45) + (0.25 if usable else 0.0)
            category_label = parcel_reg.land_category if parcel_reg else "unknown"
            reasons.append(
                f"Suitability for {intended} (category={category_label}, "
                f"min width {min_width_m:.1f} m)"
            )
            uncertainties.append(
                f"Agricultural suitability for '{intended}' depends on field soil & "
                "water inspection."
            )
        else:
            uncertainties.append(
                f"Qualitative item '{ptype.value}' scored conservatively (needs owner/site review)."
            )
            score_ratio = 0.65

        if score_ratio is not None:
            total_w += w
            earned_w += w * score_ratio
            if pref.is_hard_constraint and score_ratio < 0.7:
                hard_violations += 1

    fit_score = round((earned_w / total_w) * 100.0, 2) if total_w > 0 else 75.0
    optimizer_utility = fit_score - (hard_violations * 25.0)
    return (
        fit_score,
        optimizer_utility,
        hard_violations,
        reasons[:4],
        list(dict.fromkeys(uncertainties)),
    )


def _optional_ai_tradeoff_narrative(
    *,
    selected_layout_name: str | None,
    rankings: list[LayoutMatchingRankRead],
    owner_matches: list[OwnerMatchingRecommendationRead],
    trade_offs: list[MatchingTradeOffRead],
    uncertainty_flags: list[str],
) -> tuple[str, str | None]:
    """Optionally generate a concise grounded OpenAI summary without inventing metrics."""
    if not (settings.ai_provider.strip().lower() == "openai" and settings.ai_api_key.strip()):
        return "deterministic_solver", None

    payload = {
        "selected_layout": selected_layout_name,
        "rankings": [r.model_dump() for r in rankings[:4]],
        "owner_matches": [
            {
                "owner_name": m.owner_name,
                "current_plot": m.current_assigned_plot_label,
                "current_score": m.current_fit_score,
                "recommended_plot": m.recommended_plot_label,
                "recommended_score": m.recommended_fit_score,
                "reasons": m.primary_reasons,
            }
            for m in owner_matches
        ],
        "trade_offs": [t.model_dump() for t in trade_offs],
        "uncertainty_flags": uncertainty_flags,
    }
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{settings.ai_base_url.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.ai_api_key.strip()}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": settings.ai_model,
                    "temperature": 0.2,
                    "max_tokens": 350,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "Summarize the deterministic owner preference matching results "
                                "and conflict trade-offs in 3-5 beginner-friendly bullet points. "
                                "Use ONLY numbers in the JSON and remind the user all outputs "
                                "are provisional."
                            ),
                        },
                        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                    ],
                },
            )
            resp.raise_for_status()
            data = resp.json()
        text = str((data.get("choices") or [{}])[0].get("message", {}).get("content") or "").strip()
        if text:
            return "openai", text
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        pass
    return "openai_fallback_deterministic", None


def build_preference_matching_report(
    session: Session,
    project: Project,
    *,
    layout_id: str | None = None,
    use_ai: bool = False,
) -> PreferenceMatchingReportRead:
    """Solve owner-to-plot (or pre-layout zone) matching via Hungarian optimal assignment."""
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

    parcel_verified = bool(active_parcel and active_parcel.is_verified_geometry)
    water_union, existing_road_union, parcel_bounds = _build_parcel_feature_unions(parcel_ver)
    uncertainty_flags: list[str] = []
    if active_parcel is None or parcel_ver is None:
        uncertainty_flags.append(
            "No parcel boundary geometry imported yet; zone suitability uses conceptual bounds."
        )
    elif not parcel_verified:
        uncertainty_flags.append(
            "Active parcel geometry is unverified/provisional and must be surveyed before "
            "final use."
        )
    if water_union is None:
        uncertainty_flags.append(
            "No water body features mapped on GIS layers; water proximity cannot be "
            "measured geometrically."
        )

    layouts = list(
        session.exec(
            select(Layout)
            .where(Layout.project_id == project.id)
            .order_by(Layout.created_at.desc(), Layout.name.asc())
        ).all()
    )

    if not owners:
        return PreferenceMatchingReportRead(
            project_id=project.id,
            mode="empty",
            solver_name="hungarian_optimal_assignment",
            selected_layout_id=None,
            selected_layout_name=None,
            parcel_is_verified_geometry=parcel_verified,
            layout_rankings=[],
            owner_matches=[],
            trade_offs=[],
            uncertainty_flags=["Add co-owners and preferences to run matching analysis."],
            ai_provider="deterministic_solver",
            ai_narrative=None,
            disclaimer=(
                "AI preference matching provides decision-support rankings only—not legal advice "
                "or verified survey allocations."
            ),
        )

    # Pre-layout mode: match against conceptual N/S/E/W land zones
    if not layouts:
        est_area = (
            parcel_ver.area_sqm
            if parcel_ver is not None and parcel_ver.area_sqm > 0
            else float(project.estimated_area_sqm or 4000.0)
        )
        zone_area = est_area / max(1, len(owners))
        minx, miny, maxx, maxy = parcel_bounds
        midx, midy = (minx + maxx) / 2.0, (miny + maxy) / 2.0
        conceptual_zones = [
            ("north", "Northern Zone", (midx, maxy - (maxy - miny) * 0.2)),
            ("south", "Southern Zone", (midx, miny + (maxy - miny) * 0.2)),
            ("east", "Eastern Zone", (maxx - (maxx - minx) * 0.2, midy)),
            ("west", "Western Zone", (minx + (maxx - minx) * 0.2, midy)),
            ("central", "Central Zone", (midx, midy)),
        ]
        while len(conceptual_zones) < len(owners):
            idx = len(conceptual_zones) + 1
            conceptual_zones.append((f"zone_{idx}", f"Zone {idx}", (midx, midy)))

        n_o, n_z = len(owners), len(conceptual_zones)
        util_matrix = [[0.0] * n_z for _ in range(n_o)]
        cell_details: dict[tuple[int, int], PreferenceMatchOptionRead] = {}

        for i, owner in enumerate(owners):
            prefs = prefs_by_owner.get(owner.id, [])
            for j, (zid, zlabel, (cx, cy)) in enumerate(conceptual_zones):
                tags = _zone_tags_for_point(cx, cy, parcel_bounds)
                road_dist = 0.0 if parcel_reg and parcel_reg.road_access else 15.0
                water_dist = (
                    float(shape({"type": "Point", "coordinates": [cx, cy]}).distance(water_union))
                    if water_union is not None
                    else None
                )
                fit, util, viol, reasons, uncs = _score_owner_against_candidate(
                    prefs=prefs,
                    target_label=zlabel,
                    area_sqm=zone_area,
                    frontage_m=15.0,
                    min_width_m=max(10.0, (zone_area**0.5) * 0.7),
                    compactness=0.72,
                    has_road_access=bool(parcel_reg and parcel_reg.road_access) or True,
                    is_corner=zid in {"north", "south"},
                    zone_tags=tags,
                    road_distance_m=road_dist,
                    water_distance_m=water_dist,
                    parcel_reg=parcel_reg,
                    parcel_verified=parcel_verified,
                )
                util_matrix[i][j] = util
                cell_details[(i, j)] = PreferenceMatchOptionRead(
                    target_id=zid,
                    target_label=zlabel,
                    fit_score=fit,
                    hard_violations=viol,
                    zone_tags=tags,
                    reasons=reasons,
                    uncertainties=uncs,
                )

        assign_map = _solve_max_weight_matching(util_matrix)
        owner_matches: list[OwnerMatchingRecommendationRead] = []
        for i, owner in enumerate(owners):
            best_j = assign_map[i]
            ranked_opts = sorted(
                [cell_details[(i, j)] for j in range(n_z)],
                key=lambda x: (x.hard_violations, -x.fit_score),
            )
            chosen = cell_details[(i, best_j)]
            owner_matches.append(
                OwnerMatchingRecommendationRead(
                    owner_id=owner.id,
                    owner_name=owner.display_name,
                    current_assigned_plot_label=None,
                    current_fit_score=None,
                    recommended_plot_label=chosen.target_label,
                    recommended_fit_score=chosen.fit_score,
                    suitable_options=ranked_opts[:3],
                    primary_reasons=chosen.reasons,
                    uncertainty_notes=list(
                        dict.fromkeys(
                            [
                                *chosen.uncertainties,
                                "Conceptual zone match only; generate subdivision layouts to "
                                "measure exact plot geometry.",
                            ]
                        )
                    ),
                )
            )
        uncertainty_flags.append(
            "No subdivision layouts exist yet; showing pre-layout zone suitability estimates."
        )
        ai_provider, ai_narrative = (
            _optional_ai_tradeoff_narrative(
                selected_layout_name=None,
                rankings=[],
                owner_matches=owner_matches,
                trade_offs=[],
                uncertainty_flags=uncertainty_flags,
            )
            if use_ai
            else ("deterministic_solver", None)
        )
        return PreferenceMatchingReportRead(
            project_id=project.id,
            mode="pre_layout_zone_suitability",
            solver_name="hungarian_optimal_assignment",
            selected_layout_id=None,
            selected_layout_name=None,
            parcel_is_verified_geometry=parcel_verified,
            layout_rankings=[],
            owner_matches=owner_matches,
            trade_offs=[],
            uncertainty_flags=uncertainty_flags,
            ai_provider=ai_provider,
            ai_narrative=ai_narrative,
            disclaimer=(
                "Zone suitability estimates are provisional planning guidance until boundary "
                "layouts are generated and verified by a surveyor."
            ),
        )

    # Full layout optimization mode across generated layouts
    layout_evaluations: list[dict[str, Any]] = []
    for lay in layouts:
        lay_pv = session.get(ParcelGeometryVersion, lay.parcel_version_id)
        w_union, ex_road_union, l_bounds = _build_parcel_feature_unions(lay_pv)
        plots = list(
            session.exec(
                select(Plot).where(Plot.layout_id == lay.id).order_by(Plot.plot_label.asc())
            ).all()
        )
        roads = list(session.exec(select(Road).where(Road.layout_id == lay.id)).all())
        if not plots:
            continue

        plot_ids = [p.id for p in plots]
        geom_by_plot: dict[str, BaseGeometry] = {}
        for gv in session.exec(
            select(PlotGeometryVersion).where(PlotGeometryVersion.plot_id.in_(plot_ids))
        ).all():
            plot_obj = next((p for p in plots if p.id == gv.plot_id), None)
            if plot_obj and gv.version == plot_obj.active_version and gv.geometry_geojson:
                geom_by_plot[gv.plot_id] = shape(gv.geometry_geojson["geometry"])

        road_geoms = [shape(r.geometry_geojson["geometry"]) for r in roads if r.geometry_geojson]
        if ex_road_union is not None:
            road_geoms.append(ex_road_union)
        roads_union = unary_union(road_geoms) if road_geoms else None

        n_o, n_p = len(owners), len(plots)
        util_matrix = [[0.0] * n_p for _ in range(n_o)]
        cells: dict[tuple[int, int], PreferenceMatchOptionRead] = {}
        current_scores: list[float] = []

        for i, owner in enumerate(owners):
            prefs = prefs_by_owner.get(owner.id, [])
            for j, plot in enumerate(plots):
                pgeom = geom_by_plot.get(plot.id)
                if pgeom is not None:
                    centroid = pgeom.centroid
                    tags = _zone_tags_for_point(centroid.x, centroid.y, l_bounds)
                    road_dist = (
                        0.0
                        if plot.has_road_access or roads_union is None
                        else round(float(pgeom.distance(roads_union)), 2)
                    )
                    water_dist = (
                        round(float(pgeom.distance(w_union)), 2) if w_union is not None else None
                    )
                else:
                    tags = ["central"]
                    road_dist = 0.0 if plot.has_road_access else 15.0
                    water_dist = None

                is_corner = bool((plot.score_summary or {}).get("is_corner", False))
                fit, util, viol, reasons, uncs = _score_owner_against_candidate(
                    prefs=prefs,
                    target_label=plot.plot_label,
                    area_sqm=plot.actual_area,
                    frontage_m=plot.frontage_m,
                    min_width_m=plot.min_width_m,
                    compactness=plot.compactness,
                    has_road_access=plot.has_road_access,
                    is_corner=is_corner,
                    zone_tags=tags,
                    road_distance_m=road_dist,
                    water_distance_m=water_dist,
                    parcel_reg=parcel_reg,
                    parcel_verified=parcel_verified,
                )
                util_matrix[i][j] = util
                cells[(i, j)] = PreferenceMatchOptionRead(
                    target_id=plot.id,
                    target_label=plot.plot_label,
                    fit_score=fit,
                    hard_violations=viol,
                    zone_tags=tags,
                    reasons=reasons,
                    uncertainties=uncs,
                )
                if plot.owner_id == owner.id:
                    current_scores.append(fit)

        assign_map = _solve_max_weight_matching(util_matrix)
        opt_scores = [cells[(i, assign_map[i])].fit_score for i in range(len(assign_map))]
        opt_violations = sum(
            cells[(i, assign_map[i])].hard_violations for i in range(len(assign_map))
        )
        cur_mean = round(sum(current_scores) / len(current_scores), 2) if current_scores else 0.0
        opt_mean = round(sum(opt_scores) / len(opt_scores), 2) if opt_scores else 0.0

        layout_evaluations.append(
            {
                "layout": lay,
                "plots": plots,
                "cells": cells,
                "assign_map": assign_map,
                "ranking": LayoutMatchingRankRead(
                    layout_id=lay.id,
                    layout_name=lay.name,
                    layout_version=lay.version,
                    layout_status=lay.status.value,
                    current_mean_fit_score=cur_mean,
                    optimized_mean_fit_score=opt_mean,
                    total_hard_violations=opt_violations,
                ),
            }
        )

    rankings = sorted(
        [ev["ranking"] for ev in layout_evaluations],
        key=lambda r: (r.total_hard_violations, -r.optimized_mean_fit_score),
    )
    selected_eval = (
        next((ev for ev in layout_evaluations if ev["layout"].id == layout_id), None)
        if layout_id
        else next(
            (
                ev
                for ev in layout_evaluations
                if rankings and ev["layout"].id == rankings[0].layout_id
            ),
            None,
        )
    )

    if selected_eval is None:
        return PreferenceMatchingReportRead(
            project_id=project.id,
            mode="empty",
            solver_name="hungarian_optimal_assignment",
            selected_layout_id=None,
            selected_layout_name=None,
            parcel_is_verified_geometry=parcel_verified,
            layout_rankings=[],
            owner_matches=[],
            trade_offs=[],
            uncertainty_flags=uncertainty_flags,
            ai_provider="deterministic_solver",
            ai_narrative=None,
            disclaimer="No subdivided plots found in generated layouts.",
        )

    sel_layout: Layout = selected_eval["layout"]
    sel_plots: list[Plot] = selected_eval["plots"]
    sel_cells: dict[tuple[int, int], PreferenceMatchOptionRead] = selected_eval["cells"]
    sel_assign: dict[int, int] = selected_eval["assign_map"]

    owner_matches_out: list[OwnerMatchingRecommendationRead] = []
    trade_offs: list[MatchingTradeOffRead] = []
    top_choice_claims: dict[int, list[tuple[str, float]]] = {}

    for i, owner in enumerate(owners):
        cur_idx = next((j for j, p in enumerate(sel_plots) if p.owner_id == owner.id), None)
        rec_j = sel_assign.get(i, 0)
        rec_cell = sel_cells[(i, rec_j)]
        cur_cell = sel_cells[(i, cur_idx)] if cur_idx is not None else None
        ranked_opts = sorted(
            [sel_cells[(i, j)] for j in range(len(sel_plots))],
            key=lambda x: (x.hard_violations, -x.fit_score),
        )
        # Track individual unconstrained #1 choices to surface real competition conflicts
        best_solo_j = max(range(len(sel_plots)), key=lambda j: sel_cells[(i, j)].fit_score)
        top_choice_claims.setdefault(best_solo_j, []).append(
            (owner.display_name, sel_cells[(i, best_solo_j)].fit_score)
        )

        owner_matches_out.append(
            OwnerMatchingRecommendationRead(
                owner_id=owner.id,
                owner_name=owner.display_name,
                current_assigned_plot_label=cur_cell.target_label if cur_cell else None,
                current_fit_score=cur_cell.fit_score if cur_cell else None,
                recommended_plot_label=rec_cell.target_label,
                recommended_fit_score=rec_cell.fit_score,
                suitable_options=ranked_opts[:3],
                primary_reasons=rec_cell.reasons,
                uncertainty_notes=rec_cell.uncertainties,
            )
        )

        if cur_cell is not None and rec_cell.target_id != cur_cell.target_id:
            delta = round(rec_cell.fit_score - cur_cell.fit_score, 2)
            if delta > 0.5:
                trade_offs.append(
                    MatchingTradeOffRead(
                        title=f"Reassignment improves match for {owner.display_name}",
                        affected_owners=[owner.display_name],
                        trade_off_summary=(
                            f"Moving {owner.display_name} from {cur_cell.target_label} "
                            f"({cur_cell.fit_score:.1f}) to {rec_cell.target_label} "
                            f"({rec_cell.fit_score:.1f}) improves priority fit by +{delta:.1f} pts."
                        ),
                        score_delta=delta,
                    )
                )

    for j_idx, claimants in top_choice_claims.items():
        if len(claimants) > 1:
            plot_lbl = sel_plots[j_idx].plot_label
            names = [c[0] for c in claimants]
            trade_offs.append(
                MatchingTradeOffRead(
                    title=f"Competing top choice on {plot_lbl}",
                    affected_owners=names,
                    trade_off_summary=(
                        f"{', '.join(names)} all score highest on {plot_lbl}. Hungarian optimal "
                        "assignment resolves this competition to maximize combined group fairness."
                    ),
                    score_delta=0.0,
                )
            )

    ai_provider, ai_narrative = (
        _optional_ai_tradeoff_narrative(
            selected_layout_name=sel_layout.name,
            rankings=rankings,
            owner_matches=owner_matches_out,
            trade_offs=trade_offs,
            uncertainty_flags=uncertainty_flags,
        )
        if use_ai
        else ("deterministic_solver", None)
    )

    return PreferenceMatchingReportRead(
        project_id=project.id,
        mode="layout_optimization",
        solver_name="hungarian_optimal_assignment",
        selected_layout_id=sel_layout.id,
        selected_layout_name=sel_layout.name,
        parcel_is_verified_geometry=parcel_verified,
        layout_rankings=rankings,
        owner_matches=owner_matches_out,
        trade_offs=trade_offs,
        uncertainty_flags=list(dict.fromkeys(uncertainty_flags)),
        ai_provider=ai_provider,
        ai_narrative=ai_narrative,
        disclaimer=(
            "Matching scores and plot assignments are solver-generated planning guidance only. "
            "Estimates are provisional until boundaries are verified by a qualified surveyor."
        ),
    )
