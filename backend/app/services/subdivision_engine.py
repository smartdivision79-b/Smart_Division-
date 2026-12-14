"""Deterministic geometry-based land subdivision and candidate layout engine."""

import random
from dataclasses import dataclass
from typing import Any

from pyproj import CRS, Transformer
from shapely import affinity
from shapely.geometry import MultiPolygon, Point, Polygon, box, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.models.enums import (
    AllocationMode,
    LayoutStatus,
    PreferencePriority,
    PreferenceType,
    SharedAreaPolicy,
    SiteFeatureType,
)
from app.services.geometry_crs import LOCAL_METRIC_CRS, WGS84_CRS, _reproject_geom
from app.services.layout_validator import (
    LayoutValidationSummary,
    validate_layout_geometries,
)
from app.services.preference_matching import (
    PRIORITY_MULTIPLIER,
    _solve_max_weight_matching,
    _zone_similarity,
    _zone_tags_for_point,
)

ALGORITHM_VERSION = "subdivision-engine-v1.0"


class InfeasibleLayoutError(ValueError):
    """Raised with transparent reasons when targets/constraints cannot physically fit."""

    def __init__(self, message: str, details: dict[str, Any]) -> None:
        super().__init__(message)
        self.details = details


@dataclass
class GeneratedPlotSpec:
    key: str
    owner_id: str
    plot_label: str
    target_area: float
    geom: Polygon | MultiPolygon
    wgs84_geojson: dict[str, Any] | None


@dataclass
class GeneratedRoadSpec:
    road_type: str
    width: float
    area: float
    geom: BaseGeometry
    wgs84_geojson: dict[str, Any] | None
    source: str


@dataclass
class GeneratedSharedSpec:
    type: str
    area: float
    geom: BaseGeometry
    wgs84_geojson: dict[str, Any] | None
    allocation_policy: str


@dataclass
class GeneratedCandidateLayout:
    name: str
    strategy: str
    mode: AllocationMode
    shared_area_policy: SharedAreaPolicy
    algorithm_version: str
    seed: int
    parameters_json: dict[str, Any]
    plots: list[GeneratedPlotSpec]
    roads: list[GeneratedRoadSpec]
    shared_areas: list[GeneratedSharedSpec]
    validation: LayoutValidationSummary


def _clean_polygonal(geom: BaseGeometry) -> Polygon | MultiPolygon | None:
    """Extract only valid polygonal area from a Shapely operation result."""
    if geom.is_empty:
        return None
    if isinstance(geom, Polygon):
        return geom if geom.area > 1e-4 else None
    if isinstance(geom, MultiPolygon):
        parts = [p for p in geom.geoms if p.area > 1e-4]
        if not parts:
            return None
        return parts[0] if len(parts) == 1 else MultiPolygon(parts)
    # GeometryCollection -> keep polygons only
    polys: list[Polygon] = []
    for sub in getattr(geom, "geoms", []):
        if isinstance(sub, Polygon) and sub.area > 1e-4:
            polys.append(sub)
        elif isinstance(sub, MultiPolygon):
            polys.extend(p for p in sub.geoms if p.area > 1e-4)
    if not polys:
        return None
    return polys[0] if len(polys) == 1 else MultiPolygon(polys)


def slice_polygon_by_area(
    geom: Polygon | MultiPolygon,
    target_area: float,
    *,
    angle_deg: float = 0.0,
) -> tuple[Polygon | MultiPolygon, Polygon | MultiPolygon | None]:
    """Deterministically cut `target_area` m2 off `geom` along a half-plane at `angle_deg`."""
    if target_area <= 0:
        raise ValueError("Target slice area must be positive.")
    if target_area >= geom.area - 1e-4:
        return geom, None

    origin = geom.centroid
    rotated = affinity.rotate(geom, -angle_deg, origin=origin) if angle_deg != 0.0 else geom
    minx, miny, maxx, maxy = rotated.bounds
    pad = max(maxx - minx, maxy - miny, 10.0)

    lo = minx
    hi = maxx
    for _ in range(64):
        mid = 0.5 * (lo + hi)
        left_half = box(minx - pad, miny - pad, mid, maxy + pad)
        piece = rotated.intersection(left_half)
        if piece.area < target_area:
            lo = mid
        else:
            hi = mid

    cut_x = 0.5 * (lo + hi)
    cut_box = box(minx - pad, miny - pad, cut_x, maxy + pad)
    left_rot = _clean_polygonal(rotated.intersection(cut_box))
    right_rot = _clean_polygonal(rotated.difference(cut_box))

    if left_rot is None:
        raise ValueError("Polygon slice yielded an empty piece.")

    left_final = (
        affinity.rotate(left_rot, angle_deg, origin=origin) if angle_deg != 0.0 else left_rot
    )
    right_final = (
        affinity.rotate(right_rot, angle_deg, origin=origin)
        if (right_rot is not None and angle_deg != 0.0)
        else right_rot
    )
    return left_final, right_final  # type: ignore[return-value]


def _extract_strip_by_area(
    parcel_geom: Polygon | MultiPolygon,
    target_area: float,
    *,
    side: str,
) -> tuple[Polygon | MultiPolygon, Polygon | MultiPolygon | None]:
    """Extract an internal road strip of exact `target_area` along south/north/west/east."""
    angle_map = {
        "west": 0.0,
        "south": 90.0,
        "east": 180.0,
        "north": 270.0,
    }
    angle = angle_map[side]
    return slice_polygon_by_area(parcel_geom, target_area, angle_deg=angle)


def _extract_central_corridor(
    parcel_geom: Polygon | MultiPolygon,
    road_area: float,
    top_area: float,
    *,
    horizontal: bool = True,
) -> tuple[Polygon | MultiPolygon, Polygon | MultiPolygon, Polygon | MultiPolygon]:
    """Split `parcel_geom` into Zone A, central road corridor, and Zone B by exact areas."""
    angle = 90.0 if horizontal else 0.0
    # First cut Zone A (`top_area`), then cut road corridor (`road_area`) from remainder!
    zone_a, rest = slice_polygon_by_area(parcel_geom, top_area, angle_deg=angle)
    if rest is None:
        raise ValueError("Insufficient parcel area for central corridor and Zone B.")
    road_geom, zone_b = slice_polygon_by_area(rest, road_area, angle_deg=angle)
    if zone_b is None:
        raise ValueError("Insufficient parcel area for Zone B after corridor.")
    return zone_a, road_geom, zone_b


def _compute_owner_targets(
    *,
    mode: AllocationMode,
    shared_policy: SharedAreaPolicy,
    parcel_area_sqm: float,
    exclusions_and_shared_sqm: float,
    owners: list[dict[str, Any]],
    prefs_by_owner: dict[str, list[dict[str, Any]]],
) -> tuple[list[tuple[dict[str, Any], float]], float]:
    """Resolve unrounded canonical m2 targets per owner according to mode and policy."""
    allocatable_area = parcel_area_sqm - exclusions_and_shared_sqm
    if allocatable_area <= 1.0:
        raise InfeasibleLayoutError(
            "No allocatable parcel area remains after subtracting shared roads and exclusions.",
            {
                "parcel_area_sqm": parcel_area_sqm,
                "exclusions_and_shared_sqm": exclusions_and_shared_sqm,
                "allocatable_area_sqm": max(0.0, allocatable_area),
                "violated_constraints": ["insufficient_allocatable_area"],
                "suggestions": [
                    "Reduce the reserved shared road or facility area.",
                    "Review exclusion zones marked on the parcel.",
                ],
            },
        )

    n = len(owners)
    if shared_policy == SharedAreaPolicy.PRESERVE_OWNER_TARGETS:
        targets: list[tuple[dict[str, Any], float]] = []
        missing_targets: list[str] = []
        missing_target_ids: list[str] = []
        owner_targets_summary: list[dict[str, Any]] = []
        for owner in owners:
            oid = owner["id"]
            explicit_target = owner.get("preferred_plot_area_sqm")
            for pref in prefs_by_owner.get(oid, []):
                if pref.get("preference_type") == PreferenceType.TARGET_AREA_SQM.value:
                    explicit_target = float(pref["value_json"]["area_sqm"])
            valid_target = (
                float(explicit_target) if explicit_target and explicit_target > 0 else None
            )
            owner_targets_summary.append(
                {
                    "owner_id": oid,
                    "display_name": owner["display_name"],
                    "target_area_sqm": valid_target,
                }
            )
            if valid_target is None:
                missing_targets.append(owner["display_name"])
                missing_target_ids.append(oid)
            else:
                targets.append((owner, valid_target))

        if missing_targets:
            raise InfeasibleLayoutError(
                "Preserve owner targets policy requires a target area for every owner "
                f"(missing: {', '.join(missing_targets)}).",
                {
                    "missing_target_owners": missing_targets,
                    "missing_target_owner_ids": missing_target_ids,
                    "owner_targets_summary": owner_targets_summary,
                    "parcel_area_sqm": parcel_area_sqm,
                    "allocatable_area_sqm": allocatable_area,
                    "violated_constraints": ["missing_owner_target_areas"],
                    "suggestions": [
                        "Enter preferred plot area (m²) for every missing owner in the "
                        "Owner Targets checklist or Owners tab.",
                        "Or switch shared-area policy to 'Deduct shared area first' to "
                        "auto-allocate remaining land.",
                    ],
                },
            )

        requested_total = sum(t for _, t in targets)
        if requested_total > allocatable_area + 0.5:
            shortfall = requested_total - allocatable_area
            raise InfeasibleLayoutError(
                f"Configured owner targets ({requested_total:.2f} m²) plus shared/excluded areas "
                f"({exclusions_and_shared_sqm:.2f} m²) exceed parcel area "
                f"({parcel_area_sqm:.2f} m²) by {shortfall:.2f} m².",
                {
                    "parcel_area_sqm": parcel_area_sqm,
                    "exclusions_and_shared_sqm": exclusions_and_shared_sqm,
                    "allocatable_area_sqm": allocatable_area,
                    "requested_targets_total_sqm": requested_total,
                    "shortfall_sqm": shortfall,
                    "violated_constraints": ["preserve_owner_targets_exceeds_parcel"],
                    "suggestions": [
                        f"Reduce combined owner targets by at least {shortfall:.2f} m².",
                        "Switch shared-area policy to 'deduct_shared_first'.",
                        "Reduce the shared road reserve area.",
                    ],
                },
            )
        return targets, allocatable_area

    # deduct_shared_first or owner_selected
    if mode == AllocationMode.EQUAL_AREA:
        equal_target = allocatable_area / float(n)
        return [(owner, equal_target) for owner in owners], allocatable_area

    if mode == AllocationMode.OWNERSHIP_SHARE:
        missing_shares = [
            o["display_name"]
            for o in owners
            if o.get("ownership_share") is None or float(o["ownership_share"]) <= 0
        ]
        if missing_shares:
            raise InfeasibleLayoutError(
                "Ownership-share mode requires a valid positive ownership share for every owner.",
                {
                    "missing_share_owners": missing_shares,
                    "violated_constraints": ["missing_or_invalid_ownership_shares"],
                    "suggestions": [
                        "Record positive ownership shares for all owners before generating.",
                        "Or switch allocation mode to 'equal_area'.",
                    ],
                },
            )
        total_share = sum(float(o["ownership_share"]) for o in owners)
        return [
            (o, allocatable_area * (float(o["ownership_share"]) / total_share)) for o in owners
        ], allocatable_area

    # preference_weighted: weight by preferred area/priority weights normalized to allocatable
    weights: list[float] = []
    for owner in owners:
        oid = owner["id"]
        pref_area = owner.get("preferred_plot_area_sqm")
        pref_boost = 0.0
        for pref in prefs_by_owner.get(oid, []):
            if pref.get("preference_type") == PreferenceType.TARGET_AREA_SQM.value:
                pref_area = float(pref["value_json"]["area_sqm"])
            prio = pref.get("priority", PreferencePriority.IMPORTANT.value)
            w = float(pref.get("weight", 1.0))
            if prio == PreferencePriority.MUST_HAVE.value:
                pref_boost += 0.1 * w
        if pref_area is not None and pref_area > 0:
            weights.append(float(pref_area))
        elif owner.get("ownership_share") and float(owner["ownership_share"]) > 0:
            weights.append(float(owner["ownership_share"]) * (1.0 + pref_boost))
        else:
            weights.append(1.0 + pref_boost)

    total_w = sum(weights)
    return [
        (owner, allocatable_area * (weights[i] / total_w)) for i, owner in enumerate(owners)
    ], allocatable_area


def _estimate_slot_positions(
    n: int,
    *,
    strategy_key: str,
    parcel_bounds: tuple[float, float, float, float],
    has_internal_road: bool,
) -> list[tuple[float, float, bool, float]]:
    """Return estimated (cx, cy, is_corner, approx_road_dist_m) for each plot slot 0..n-1."""
    minx, miny, maxx, maxy = parcel_bounds
    dx = max(maxx - minx, 1e-6)
    dy = max(maxy - miny, 1e-6)
    span_x_ge_y = dx >= dy

    if strategy_key in {"edge_road_south_vertical", "edge_road_north_vertical"}:
        ry = 0.55 if strategy_key == "edge_road_south_vertical" else 0.45
        return [
            (
                minx + dx * ((idx + 0.5) / n),
                miny + dy * ry,
                idx == 0 or idx == n - 1,
                0.0 if has_internal_road else min(dx, dy) * 0.15,
            )
            for idx in range(n)
        ]

    if strategy_key in {"edge_road_west_horizontal", "edge_road_east_horizontal"}:
        rx = 0.55 if strategy_key == "edge_road_west_horizontal" else 0.45
        return [
            (
                minx + dx * rx,
                miny + dy * ((idx + 0.5) / n),
                idx == 0 or idx == n - 1,
                0.0 if has_internal_road else min(dx, dy) * 0.15,
            )
            for idx in range(n)
        ]

    split_idx = max(1, n // 2)
    second_count = max(1, n - split_idx)
    if strategy_key == "central_spine_opposing" and span_x_ge_y:
        out: list[tuple[float, float, bool, float]] = []
        for idx in range(split_idx):
            out.append(
                (
                    minx + dx * ((idx + 0.5) / split_idx),
                    miny + dy * 0.25,
                    idx == 0 or idx == split_idx - 1,
                    0.0,
                )
            )
        for off in range(second_count):
            out.append(
                (
                    minx + dx * ((off + 0.5) / second_count),
                    miny + dy * 0.75,
                    off == 0 or off == second_count - 1,
                    0.0,
                )
            )
        return out

    # central_spine vertical OR vertical_spine_opposing
    out = []
    for idx in range(split_idx):
        out.append(
            (
                minx + dx * 0.25,
                miny + dy * ((idx + 0.5) / split_idx),
                idx == 0 or idx == split_idx - 1,
                0.0,
            )
        )
    for off in range(second_count):
        out.append(
            (
                minx + dx * 0.75,
                miny + dy * ((off + 0.5) / second_count),
                off == 0 or off == second_count - 1,
                0.0,
            )
        )
    return out


def _order_owners_for_slots(
    owner_targets: list[tuple[dict[str, Any], float]],
    prefs_by_owner: dict[str, list[dict[str, Any]]],
    *,
    seed: int,
    variant_index: int,
    strategy_key: str,
    parcel_bounds: tuple[float, float, float, float],
    water_union: BaseGeometry | None,
    has_internal_road: bool,
) -> list[tuple[dict[str, Any], float]]:
    """Solve deterministic Step 3-9 Hungarian owner-to-slot placement for this strategy."""
    n = len(owner_targets)
    if n <= 1:
        return list(owner_targets)

    slots = _estimate_slot_positions(
        n,
        strategy_key=strategy_key,
        parcel_bounds=parcel_bounds,
        has_internal_road=has_internal_road,
    )
    rng = random.Random(seed + variant_index * 17)
    util_matrix: list[list[float]] = []

    for i, (owner, _) in enumerate(owner_targets):
        row: list[float] = []
        prefs = prefs_by_owner.get(owner["id"], [])
        for j, (sx, sy, is_end, road_dist) in enumerate(slots):
            slot_tags = _zone_tags_for_point(sx, sy, parcel_bounds)
            water_dist = (
                float(Point(sx, sy).distance(water_union)) if water_union is not None else None
            )
            score = 0.0
            for pref in prefs:
                ptype = pref.get("preference_type")
                pval = pref.get("value_json") or {}
                w = max(0.2, float(pref.get("weight", 1.0)))
                prio_val = str(pref.get("priority", PreferencePriority.IMPORTANT.value))
                try:
                    prio_enum = PreferencePriority(prio_val)
                except ValueError:
                    prio_enum = PreferencePriority.IMPORTANT
                prio_mult = PRIORITY_MULTIPLIER.get(prio_enum, 2.0)
                rank = max(1, int(pref.get("priority_rank", 1)))
                rank_boost = max(0.55, 1.5 - 0.1 * (rank - 1))
                eff_w = w * prio_mult * rank_boost

                if ptype == PreferenceType.PREFERRED_LOCATION.value:
                    zone_req = str(pval.get("zone") or pval.get("detail") or "")
                    score += eff_w * _zone_similarity(zone_req, slot_tags)
                elif (
                    ptype == PreferenceType.WATER_ACCESS.value
                    and bool(pval.get("preferred", True))
                    and water_dist is not None
                ):
                    score += eff_w * max(0.1, 1.0 - water_dist / 120.0)
                elif ptype == PreferenceType.DISTANCE_FROM_ROAD_M.value:
                    max_d = pval.get("max_m")
                    min_d = pval.get("min_m")
                    if max_d is not None and road_dist <= float(max_d):
                        score += eff_w
                    elif min_d is not None and road_dist >= float(min_d):
                        score += eff_w
                elif ptype == PreferenceType.CORNER_PLOT.value:
                    want_corner = bool(pval.get("preferred", True))
                    score += eff_w if is_end == want_corner else -(eff_w * 0.35)
                elif ptype == PreferenceType.PRIVACY.value:
                    score += eff_w * ((j / max(1, n - 1)) * 0.7 + (0.0 if is_end else 0.3))
                elif ptype == PreferenceType.AGRICULTURAL_USE.value:
                    score += eff_w * (1.0 if not is_end or n <= 2 else 0.75)
                elif ptype == PreferenceType.ROAD_ACCESS.value:
                    score += eff_w * (1.0 if road_dist <= 0.1 else 0.3)

            # Tiny deterministic tie-breaker so identical utilities vary stably with seed
            score += rng.uniform(0.0, 1e-4) + (i * 0.0)
            row.append(score)
        util_matrix.append(row)

    assign_owner_to_slot = _solve_max_weight_matching(util_matrix)
    slot_to_owner: dict[int, int] = {
        slot_j: owner_i for owner_i, slot_j in assign_owner_to_slot.items()
    }
    return [owner_targets[slot_to_owner[slot_j]] for slot_j in range(n)]


def _slice_zone_into_plots(
    zone_geom: Polygon | MultiPolygon,
    assigned_targets: list[tuple[dict[str, Any], float]],
    *,
    cut_angle_deg: float,
    start_index: int,
    to_wgs_transformer: Transformer | None,
) -> list[GeneratedPlotSpec]:
    """Slice a single zone polygon sequentially into owner plots."""
    remaining: Polygon | MultiPolygon | None = zone_geom
    plots: list[GeneratedPlotSpec] = []

    for offset, (owner, target_area) in enumerate(assigned_targets):
        if remaining is None or remaining.area < 0.5:
            raise ValueError(
                "Remaining allocatable area exhausted before all owners received plots."
            )

        is_last = offset == len(assigned_targets) - 1
        if is_last and abs(remaining.area - target_area) <= max(1.0, target_area * 0.01):
            piece = remaining
            remaining = None
        else:
            piece, remaining = slice_polygon_by_area(
                remaining, min(target_area, remaining.area), angle_deg=cut_angle_deg
            )

        wgs_geojson = None
        if to_wgs_transformer is not None:
            wgs_geom = _reproject_geom(piece, to_wgs_transformer)
            wgs_geojson = {"type": "Feature", "properties": {}, "geometry": mapping(wgs_geom)}

        slot_idx = start_index + offset
        label = f"Plot {chr(65 + slot_idx)}" if slot_idx < 26 else f"Plot {slot_idx + 1}"
        plots.append(
            GeneratedPlotSpec(
                key=f"plot_{slot_idx}",
                owner_id=owner["id"],
                plot_label=label,
                target_area=target_area,
                geom=piece,
                wgs84_geojson=wgs_geojson,
            )
        )

    return plots


def _to_wgs_feature(geom: BaseGeometry, transformer: Transformer | None) -> dict[str, Any] | None:
    if transformer is None:
        return None
    return {
        "type": "Feature",
        "properties": {},
        "geometry": mapping(_reproject_geom(geom, transformer)),
    }


def generate_candidate_layouts(
    *,
    parcel_projected_geojson: dict[str, Any],
    projected_crs: str,
    site_features: list[dict[str, Any]],
    owners: list[dict[str, Any]],
    prefs_by_owner: dict[str, list[dict[str, Any]]],
    constraints: list[dict[str, Any]],
    mode: AllocationMode,
    shared_area_policy: SharedAreaPolicy,
    shared_road_area_sqm: float | None = None,
    road_width_m: float = 6.0,
    seed: int = 42,
    num_alternatives: int = 3,
    area_tolerance_pct: float = 0.5,
    preferred_road_side: str | None = None,
    parcel_is_verified: bool = True,
    parcel_survey_verification_status: str | None = None,
    parcel_validation_status: str | None = None,
) -> list[GeneratedCandidateLayout]:
    """Generate genuinely distinct, deterministic candidate subdivision layouts."""
    if not owners:
        raise InfeasibleLayoutError(
            "At least one active owner is required to subdivide a parcel.",
            {"violated_constraints": ["no_active_owners"], "suggestions": ["Add owners first."]},
        )

    parcel_geom_raw = shape(parcel_projected_geojson["geometry"])
    parcel_geom = _clean_polygonal(parcel_geom_raw)
    if parcel_geom is None or not parcel_geom.is_valid:
        raise InfeasibleLayoutError(
            "Source parcel geometry is invalid or empty.",
            {"violated_constraints": ["invalid_parcel_geometry"], "suggestions": []},
        )

    to_wgs: Transformer | None = None
    if projected_crs != LOCAL_METRIC_CRS:
        to_wgs = Transformer.from_crs(
            CRS.from_user_input(projected_crs),
            CRS.from_user_input(WGS84_CRS),
            always_xy=True,
        )

    # Extract site feature exclusions and existing roads
    exclusion_specs: list[tuple[str, BaseGeometry]] = []
    existing_road_geoms: list[BaseGeometry] = []
    water_geoms_all: list[BaseGeometry] = []
    for sf in site_features:
        ftype = sf.get("feature_type")
        sf_geom = shape(sf["projected_geometry"])
        if ftype == SiteFeatureType.WATER_BODY.value:
            water_geoms_all.append(sf_geom)
        inside = sf_geom.intersection(parcel_geom)
        if inside.is_empty or inside.area <= 0.1:
            continue
        if ftype in {
            SiteFeatureType.EXISTING_ROAD.value,
            SiteFeatureType.ACCESS_CORRIDOR.value,
        }:
            existing_road_geoms.append(inside)
        elif ftype in {
            SiteFeatureType.RESTRICTED_ZONE.value,
            SiteFeatureType.WATER_BODY.value,
            SiteFeatureType.EASEMENT.value,
            SiteFeatureType.SHARED_FACILITY.value,
            SiteFeatureType.BUILDING.value,
        }:
            exclusion_specs.append((str(ftype), inside))

    water_union = unary_union(water_geoms_all) if water_geoms_all else None
    has_unverified_owners = any(
        o.get("ownership_verification_status") == "unverified" for o in owners
    )

    # Determine shared road reserve area from explicit param or project constraints
    reserve_area = shared_road_area_sqm
    if reserve_area is None:
        for c in constraints:
            if not c.get("enabled", True):
                continue
            if c.get("type") == "shared_road_reserve":
                params = c.get("parameters_json", {})
                if isinstance(params.get("area_sqm"), (int, float)):
                    reserve_area = float(params["area_sqm"])
                if isinstance(params.get("width_m"), (int, float)):
                    road_width_m = float(params["width_m"])

    # If still unset and there are no existing internal roads, reserve a strip of road_width_m
    minx, miny, maxx, maxy = parcel_geom.bounds
    span_x = maxx - minx
    span_y = maxy - miny
    if reserve_area is None:
        reserve_area = (
            0.0
            if existing_road_geoms
            else min(parcel_geom.area * 0.12, road_width_m * max(span_x, span_y))
        )

    exclusions_union = (
        unary_union([g for _, g in exclusion_specs]) if exclusion_specs else Polygon()
    )
    existing_road_union = unary_union(existing_road_geoms) if existing_road_geoms else Polygon()
    fixed_deductions = unary_union(
        [g for g in [exclusions_union, existing_road_union] if not g.is_empty]
    )
    fixed_deduction_area = float(fixed_deductions.area) if not fixed_deductions.is_empty else 0.0

    # Avoid double-charging if existing internal roads already cover reserve
    additional_road_area = (
        float(reserve_area) if shared_road_area_sqm is not None or not existing_road_geoms else 0.0
    )

    owner_targets, _ = _compute_owner_targets(
        mode=mode,
        shared_policy=shared_area_policy,
        parcel_area_sqm=float(parcel_geom.area),
        exclusions_and_shared_sqm=fixed_deduction_area + additional_road_area,
        owners=owners,
        prefs_by_owner=prefs_by_owner,
    )

    working_parcel = (
        _clean_polygonal(parcel_geom.difference(fixed_deductions))
        if not fixed_deductions.is_empty
        else parcel_geom
    )
    if working_parcel is None:
        raise InfeasibleLayoutError(
            "Site exclusions consume the entire parcel.",
            {"violated_constraints": ["no_allocatable_area"], "suggestions": []},
        )

    edge_road_specs: dict[str, tuple[str, str, float]] = {
        "edge_road_south_vertical": (
            "Option A — South Access Road + Vertical Plots",
            "south",
            0.0,
        ),
        "edge_road_north_vertical": (
            "Option N — North Access Road + Vertical Plots",
            "north",
            0.0,
        ),
        "edge_road_west_horizontal": (
            "Option C — West Access Road + Horizontal Tiers",
            "west",
            90.0,
        ),
        "edge_road_east_horizontal": (
            "Option E — East Access Road + Horizontal Tiers",
            "east",
            90.0,
        ),
    }
    side_to_strategy = {
        "south": "edge_road_south_vertical",
        "north": "edge_road_north_vertical",
        "west": "edge_road_west_horizontal",
        "east": "edge_road_east_horizontal",
    }

    base_catalog = [
        ("edge_road_south_vertical", edge_road_specs["edge_road_south_vertical"][0]),
        ("central_spine_opposing", "Option B — Central Spine Road + Opposing Plots"),
        ("edge_road_west_horizontal", edge_road_specs["edge_road_west_horizontal"][0]),
        ("vertical_spine_opposing", "Option D — Vertical Spine Road + Opposing Plots"),
        ("edge_road_north_vertical", edge_road_specs["edge_road_north_vertical"][0]),
        ("edge_road_east_horizontal", edge_road_specs["edge_road_east_horizontal"][0]),
    ]
    preferred_strategy = (
        side_to_strategy.get(preferred_road_side.lower()) if preferred_road_side else None
    )
    if preferred_strategy:
        strategy_catalog = [(preferred_strategy, edge_road_specs[preferred_strategy][0])] + [
            item for item in base_catalog if item[0] != preferred_strategy
        ]
    else:
        strategy_catalog = base_catalog

    target_count = max(2, num_alternatives)
    candidates: list[GeneratedCandidateLayout] = []
    for idx, (strategy_key, title) in enumerate(strategy_catalog):
        clean_count = sum(
            1
            for cand in candidates
            if cand.validation.overall_status != LayoutStatus.INVALID
            and all(pm.min_width_m >= 6.0 for pm in cand.validation.plot_metrics.values())
        )
        if clean_count >= target_count:
            break

        ordered = _order_owners_for_slots(
            owner_targets,
            prefs_by_owner,
            seed=seed,
            variant_index=idx,
            strategy_key=strategy_key,
            parcel_bounds=parcel_geom.bounds,
            water_union=water_union,
            has_internal_road=additional_road_area > 0.5 or bool(existing_road_geoms),
        )
        roads: list[GeneratedRoadSpec] = [
            GeneratedRoadSpec(
                road_type="existing_road",
                width=road_width_m,
                area=float(rg.area),
                geom=rg,
                wgs84_geojson=_to_wgs_feature(rg, to_wgs),
                source="existing_site_feature",
            )
            for rg in existing_road_geoms
        ]
        shared_areas: list[GeneratedSharedSpec] = [
            GeneratedSharedSpec(
                type=stype,
                area=float(sg.area),
                geom=sg,
                wgs84_geojson=_to_wgs_feature(sg, to_wgs),
                allocation_policy=shared_area_policy.value,
            )
            for stype, sg in exclusion_specs
        ]

        try:
            if strategy_key in edge_road_specs:
                _, road_side, cut_angle = edge_road_specs[strategy_key]
                edge_span = span_x if road_side in {"north", "south"} else span_y
                if additional_road_area > 0.5:
                    road_geom, alloc_geom = _extract_strip_by_area(
                        working_parcel, additional_road_area, side=road_side
                    )
                    roads.append(
                        GeneratedRoadSpec(
                            road_type="shared_access_road",
                            width=round(road_geom.area / max(edge_span, 1.0), 3),
                            area=float(road_geom.area),
                            geom=road_geom,
                            wgs84_geojson=_to_wgs_feature(road_geom, to_wgs),
                            source="generated",
                        )
                    )
                else:
                    alloc_geom = working_parcel
                assert alloc_geom is not None
                plots = _slice_zone_into_plots(
                    alloc_geom,
                    ordered,
                    cut_angle_deg=cut_angle,
                    start_index=0,
                    to_wgs_transformer=to_wgs,
                )

            elif strategy_key == "central_spine_opposing":
                if len(ordered) < 2 or additional_road_area <= 0.5:
                    # Need >= 2 owners and an internal corridor to create opposing sides
                    road_geom, alloc_geom = (
                        _extract_strip_by_area(
                            working_parcel,
                            additional_road_area if additional_road_area > 0.5 else 0.01,
                            side="north",
                        )
                        if additional_road_area > 0.5
                        else (Polygon(), working_parcel)
                    )
                    if additional_road_area > 0.5:
                        roads.append(
                            GeneratedRoadSpec(
                                road_type="shared_access_road",
                                width=round(road_geom.area / max(span_x, 1.0), 3),
                                area=float(road_geom.area),
                                geom=road_geom,
                                wgs84_geojson=_to_wgs_feature(road_geom, to_wgs),
                                source="generated",
                            )
                        )
                    assert alloc_geom is not None
                    plots = _slice_zone_into_plots(
                        alloc_geom,
                        ordered,
                        cut_angle_deg=0.0,
                        start_index=0,
                        to_wgs_transformer=to_wgs,
                    )
                else:
                    split_idx = len(ordered) // 2
                    group_top = ordered[:split_idx]
                    group_bot = ordered[split_idx:]
                    top_target = sum(t for _, t in group_top)
                    bot_target = sum(t for _, t in group_bot)
                    horizontal = span_x >= span_y

                    zone_a, spine_road, zone_b = _extract_central_corridor(
                        working_parcel,
                        additional_road_area,
                        top_target,
                        horizontal=horizontal,
                    )
                    # Preserve_owner_targets may leave excess remainder in zone_b
                    if zone_b.area + 0.5 < bot_target:
                        raise ValueError("Central spine Zone B smaller than target.")

                    roads.append(
                        GeneratedRoadSpec(
                            road_type="central_spine_road",
                            width=round(
                                spine_road.area / max(span_x if horizontal else span_y, 1.0),
                                3,
                            ),
                            area=float(spine_road.area),
                            geom=spine_road,
                            wgs84_geojson=_to_wgs_feature(spine_road, to_wgs),
                            source="generated",
                        )
                    )
                    cut_angle = 0.0 if horizontal else 90.0
                    plots_a = _slice_zone_into_plots(
                        zone_a,
                        group_top,
                        cut_angle_deg=cut_angle,
                        start_index=0,
                        to_wgs_transformer=to_wgs,
                    )
                    plots_b = _slice_zone_into_plots(
                        zone_b,
                        group_bot,
                        cut_angle_deg=cut_angle,
                        start_index=len(group_top),
                        to_wgs_transformer=to_wgs,
                    )
                    plots = [*plots_a, *plots_b]

            else:  # vertical_spine_opposing
                if len(ordered) >= 2 and additional_road_area > 0.5:
                    split_idx = len(ordered) // 2
                    group_left = ordered[:split_idx]
                    group_right = ordered[split_idx:]
                    left_target = sum(t for _, t in group_left)
                    right_target = sum(t for _, t in group_right)

                    zone_left, v_spine, zone_right = _extract_central_corridor(
                        working_parcel,
                        additional_road_area,
                        left_target,
                        horizontal=False,
                    )
                    if zone_right.area + 0.5 < right_target:
                        raise ValueError("Vertical spine right zone smaller than target.")

                    roads.append(
                        GeneratedRoadSpec(
                            road_type="vertical_spine_road",
                            width=round(v_spine.area / max(span_y, 1.0), 3),
                            area=float(v_spine.area),
                            geom=v_spine,
                            wgs84_geojson=_to_wgs_feature(v_spine, to_wgs),
                            source="generated",
                        )
                    )
                    plots_left = _slice_zone_into_plots(
                        zone_left,
                        group_left,
                        cut_angle_deg=90.0,
                        start_index=0,
                        to_wgs_transformer=to_wgs,
                    )
                    plots_right = _slice_zone_into_plots(
                        zone_right,
                        group_right,
                        cut_angle_deg=90.0,
                        start_index=len(group_left),
                        to_wgs_transformer=to_wgs,
                    )
                    plots = [*plots_left, *plots_right]
                else:
                    if additional_road_area > 0.5:
                        road_geom, alloc_geom = _extract_strip_by_area(
                            working_parcel, additional_road_area, side="east"
                        )
                        roads.append(
                            GeneratedRoadSpec(
                                road_type="shared_access_road",
                                width=round(road_geom.area / max(span_y, 1.0), 3),
                                area=float(road_geom.area),
                                geom=road_geom,
                                wgs84_geojson=_to_wgs_feature(road_geom, to_wgs),
                                source="generated",
                            )
                        )
                    else:
                        alloc_geom = working_parcel
                    assert alloc_geom is not None
                    plots = _slice_zone_into_plots(
                        alloc_geom,
                        ordered,
                        cut_angle_deg=90.0,
                        start_index=0,
                        to_wgs_transformer=to_wgs,
                    )

        except ValueError:
            continue

        validation = validate_layout_geometries(
            parcel_geom=parcel_geom,
            projected_crs=projected_crs,
            shared_area_policy=shared_area_policy,
            plots_data=[
                {
                    "key": p.key,
                    "owner_id": p.owner_id,
                    "plot_label": p.plot_label,
                    "target_area": p.target_area,
                    "geom": p.geom,
                }
                for p in plots
            ],
            roads_geoms=[r.geom for r in roads],
            shared_geoms=[s.geom for s in shared_areas],
            constraints=constraints,
            owner_preferences_by_owner=prefs_by_owner,
            area_tolerance_pct=area_tolerance_pct,
            parcel_is_verified=parcel_is_verified,
            parcel_survey_verification_status=parcel_survey_verification_status,
            parcel_validation_status=parcel_validation_status,
            has_unverified_owners=has_unverified_owners,
            water_body_present=water_union is not None,
        )

        allocated_total = (
            sum(float(p.geom.area) for p in plots)
            + sum(float(r.area) for r in roads)
            + sum(float(s.area) for s in shared_areas)
        )
        leftover_area_sqm = round(max(0.0, float(parcel_geom.area) - allocated_total), 4)

        candidates.append(
            GeneratedCandidateLayout(
                name=title,
                strategy=strategy_key,
                mode=mode,
                shared_area_policy=shared_area_policy,
                algorithm_version=ALGORITHM_VERSION,
                seed=seed,
                parameters_json={
                    "strategy": strategy_key,
                    "preferred_road_side": preferred_road_side,
                    "seed": seed,
                    "shared_road_area_sqm": additional_road_area,
                    "road_width_m": road_width_m,
                    "area_tolerance_pct": area_tolerance_pct,
                    "leftover_area_sqm": leftover_area_sqm,
                    "owner_order": [p.owner_id for p in plots],
                    "preference_aware_assignment": True,
                    "parcel_is_verified": parcel_is_verified,
                    "water_feature_count": len(water_geoms_all),
                },
                plots=plots,
                roads=roads,
                shared_areas=shared_areas,
                validation=validation,
            )
        )

    if not candidates:
        raise InfeasibleLayoutError(
            "Unable to partition parcel geometry under current constraints.",
            {
                "violated_constraints": ["geometric_partition_infeasible"],
                "suggestions": ["Adjust road reserve area or relax hard geometry constraints."],
            },
        )

    # Prefer valid, non-narrow, minimal-leftover candidates first; keep preferred side tie-breaker
    candidates.sort(
        key=lambda c: (
            0
            if c.validation.overall_status == LayoutStatus.VALID
            else (1 if c.validation.overall_status == LayoutStatus.REVIEW_REQUIRED else 2),
            sum(
                1
                for pm in c.validation.plot_metrics.values()
                if pm.min_width_m < 6.0 or pm.compactness < 0.35
            ),
            0 if preferred_strategy and c.strategy == preferred_strategy else 1,
            round(float(c.parameters_json.get("leftover_area_sqm", 0.0)), 2),
        )
    )
    return candidates[:target_count]
