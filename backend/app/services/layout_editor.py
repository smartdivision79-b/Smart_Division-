"""2D interactive layout edit preview, validation gate, commit, and revision restore."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from pyproj import CRS, Transformer
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from sqlalchemy import func
from sqlmodel import Session, select

from app.models.collaboration import Comment, Revision
from app.models.enums import ConstraintSeverity, LayoutStatus, ValidationCheckStatus
from app.models.layout import (
    Layout,
    LayoutValidation,
    Plot,
    PlotGeometryVersion,
    Road,
    SharedArea,
)
from app.models.owner import OwnerPreference
from app.models.parcel import Parcel, ParcelGeometryVersion, ParcelRegistration
from app.models.project import Project
from app.models.user import User, utc_now
from app.routers.layouts import _load_constraints, _load_owners_and_prefs
from app.schemas.editing import (
    AffectedPreferenceDeltaRead,
    LayoutEditCommitRequest,
    LayoutEditPreviewRequest,
    LayoutEditPreviewResponse,
    OwnerEditImpactRead,
    PlotGeometryInput,
    PlotPreviewMetricRead,
    RoadGeometryInput,
    SharedAreaGeometryInput,
    ValidationCheckPreview,
)
from app.services.audit import record_audit_event
from app.services.geometry_crs import LOCAL_METRIC_CRS, WGS84_CRS
from app.services.layout_validator import LayoutValidationSummary, validate_layout_geometries
from app.services.preference_matching import (
    _build_parcel_feature_unions,
    _score_owner_against_candidate,
    _zone_tags_for_point,
)
from app.services.revisions import create_layout_revision, invalidate_stale_votes_for_layout
from app.services.subdivision_engine import _to_wgs_feature


def _score_plot_geometry_for_owner(
    *,
    geom: BaseGeometry,
    target_label: str,
    area_sqm: float,
    frontage_m: float,
    min_width_m: float,
    compactness: float,
    has_road_access: bool,
    is_corner: bool,
    prefs: list[OwnerPreference],
    parcel_bounds: tuple[float, float, float, float],
    roads_union: BaseGeometry | None,
    water_union: BaseGeometry | None,
    parcel_reg: ParcelRegistration | None,
    parcel_verified: bool,
) -> tuple[float, dict[str, tuple[float, str]]]:
    """Compute overall fit score and per-preference scores for one plot geometry."""
    centroid = geom.centroid
    tags = _zone_tags_for_point(centroid.x, centroid.y, parcel_bounds)
    road_dist = (
        0.0
        if has_road_access or roads_union is None
        else round(float(geom.distance(roads_union)), 2)
    )
    water_dist = round(float(geom.distance(water_union)), 2) if water_union is not None else None

    overall_fit, _, _, _, _ = _score_owner_against_candidate(
        prefs=prefs,
        target_label=target_label,
        area_sqm=area_sqm,
        frontage_m=frontage_m,
        min_width_m=min_width_m,
        compactness=compactness,
        has_road_access=has_road_access,
        is_corner=is_corner,
        zone_tags=tags,
        road_distance_m=road_dist,
        water_distance_m=water_dist,
        parcel_reg=parcel_reg,
        parcel_verified=parcel_verified,
    )
    per_pref: dict[str, tuple[float, str]] = {}
    for pref in prefs:
        p_fit, _, _, reasons, uncs = _score_owner_against_candidate(
            prefs=[pref],
            target_label=target_label,
            area_sqm=area_sqm,
            frontage_m=frontage_m,
            min_width_m=min_width_m,
            compactness=compactness,
            has_road_access=has_road_access,
            is_corner=is_corner,
            zone_tags=tags,
            road_distance_m=road_dist,
            water_distance_m=water_dist,
            parcel_reg=parcel_reg,
            parcel_verified=parcel_verified,
        )
        per_pref[pref.id] = (p_fit, reasons[0] if reasons else (uncs[0] if uncs else ""))
    return overall_fit, per_pref


def _parse_polygonal_geojson(geojson_obj: dict[str, Any], label: str) -> BaseGeometry:
    """Parse Feature or Polygon/MultiPolygon GeoJSON without silently hiding invalid rings."""
    geom_dict = geojson_obj.get("geometry") if geojson_obj.get("type") == "Feature" else geojson_obj
    if not isinstance(geom_dict, dict) or geom_dict.get("type") not in {"Polygon", "MultiPolygon"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{label}: Expected GeoJSON Polygon or MultiPolygon geometry.",
        )
    try:
        geom = shape(geom_dict)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{label}: Malformed GeoJSON coordinates ({exc}).",
        ) from exc
    if geom.is_empty:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{label}: Geometry cannot be empty.",
        )
    return geom


def _evaluate_edit_candidate(
    session: Session,
    *,
    layout: Layout,
    payload: LayoutEditPreviewRequest,
) -> tuple[
    LayoutEditPreviewResponse,
    LayoutValidationSummary,
    ParcelGeometryVersion,
    list[dict[str, Any]],
    list[tuple[RoadGeometryInput, BaseGeometry]],
    list[tuple[SharedAreaGeometryInput, BaseGeometry]],
]:
    if payload.expected_version is not None and payload.expected_version != layout.version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Layout version conflict: expected v{payload.expected_version}, "
                f"current version is v{layout.version}. Refresh before committing edits."
            ),
        )

    parcel_ver = session.get(ParcelGeometryVersion, layout.parcel_version_id)
    if parcel_ver is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Associated parcel geometry version not found.",
        )
    parcel_geom_raw = shape(parcel_ver.projected_geometry_geojson["geometry"])
    assert isinstance(parcel_geom_raw, (Polygon, MultiPolygon))

    existing_plots = {
        p.id: p for p in session.exec(select(Plot).where(Plot.layout_id == layout.id)).all()
    }

    parsed_plots: list[dict[str, Any]] = []
    for idx, p_in in enumerate(payload.plots):
        geom = _parse_polygonal_geojson(p_in.geometry_geojson, p_in.plot_label)
        existing_plot = existing_plots.get(p_in.plot_id) if p_in.plot_id else None
        target_area = (
            float(p_in.target_area)
            if p_in.target_area is not None
            else (
                existing_plot.target_area
                if existing_plot is not None
                else round(float(geom.area), 4)
            )
        )
        key = p_in.plot_id or f"new_plot_{idx}"
        parsed_plots.append(
            {
                "key": key,
                "plot_id": p_in.plot_id,
                "owner_id": p_in.owner_id,
                "plot_label": p_in.plot_label.strip(),
                "target_area": target_area,
                "geom": geom,
            }
        )

    parsed_roads: list[tuple[RoadGeometryInput, BaseGeometry]] = []
    if payload.roads is not None:
        for idx, r_in in enumerate(payload.roads):
            r_geom = _parse_polygonal_geojson(r_in.geometry_geojson, f"Road {idx + 1}")
            parsed_roads.append((r_in, r_geom))
    else:
        for road in session.exec(select(Road).where(Road.layout_id == layout.id)).all():
            r_geom = shape(road.geometry_geojson["geometry"])
            parsed_roads.append(
                (
                    RoadGeometryInput(
                        road_id=road.id,
                        road_type=road.road_type,
                        width=road.width,
                        source=road.source,
                        geometry_geojson=road.geometry_geojson,
                    ),
                    r_geom,
                )
            )

    parsed_shared: list[tuple[SharedAreaGeometryInput, BaseGeometry]] = []
    if payload.shared_areas is not None:
        for idx, s_in in enumerate(payload.shared_areas):
            s_geom = _parse_polygonal_geojson(s_in.geometry_geojson, f"Shared area {idx + 1}")
            parsed_shared.append((s_in, s_geom))
    else:
        for sa in session.exec(select(SharedArea).where(SharedArea.layout_id == layout.id)).all():
            s_geom = shape(sa.geometry_geojson["geometry"])
            parsed_shared.append(
                (
                    SharedAreaGeometryInput(
                        shared_id=sa.id,
                        type=sa.type,
                        allocation_policy=sa.allocation_policy,
                        geometry_geojson=sa.geometry_geojson,
                    ),
                    s_geom,
                )
            )

    owners_list, prefs_by_owner, _ = _load_owners_and_prefs(session, layout.project_id)
    constraints = _load_constraints(session, layout.project_id)
    parcel = session.get(Parcel, layout.parcel_id)
    has_unverified_owners = any(
        o.get("ownership_verification_status") == "unverified" for o in owners_list
    )
    water_body_present = any(
        sf.get("feature_type") == "water_body" for sf in (parcel_ver.site_features_json or [])
    )
    area_tol = float((layout.parameters_json or {}).get("area_tolerance_pct", 0.5))

    validation = validate_layout_geometries(
        parcel_geom=parcel_geom_raw,
        projected_crs=parcel_ver.projected_crs,
        shared_area_policy=layout.shared_area_policy,
        plots_data=parsed_plots,
        roads_geoms=[g for _, g in parsed_roads],
        shared_geoms=[g for _, g in parsed_shared],
        constraints=constraints,
        owner_preferences_by_owner=prefs_by_owner,
        area_tolerance_pct=area_tol,
        parcel_is_verified=bool(parcel and parcel.is_verified_geometry),
        parcel_survey_verification_status=(
            parcel.survey_verification_status.value if parcel else None
        ),
        parcel_validation_status=parcel_ver.validation_status.value,
        has_unverified_owners=has_unverified_owners,
        water_body_present=water_body_present,
    )

    plot_previews: list[PlotPreviewMetricRead] = []
    for p_item in parsed_plots:
        pm = validation.plot_metrics[p_item["key"]]
        plot_previews.append(
            PlotPreviewMetricRead(
                key=p_item["key"],
                plot_id=p_item["plot_id"],
                owner_id=p_item["owner_id"],
                plot_label=p_item["plot_label"],
                target_area=p_item["target_area"],
                actual_area=pm.actual_area,
                perimeter_m=pm.perimeter_m,
                frontage_m=pm.frontage_m,
                min_width_m=pm.min_width_m,
                compactness=pm.compactness,
                has_road_access=pm.has_road_access,
                area_diff_sqm=pm.actual_area - p_item["target_area"],
                geometry_geojson={
                    "type": "Feature",
                    "properties": {"plot_label": p_item["plot_label"]},
                    "geometry": mapping(p_item["geom"]),
                },
            )
        )

    # Step 11 Division Impact Simulator: measure which owners and preferences changed
    owner_names_by_id = {o["id"]: o["display_name"] for o in owners_list}
    owner_ids_all = list(owner_names_by_id.keys())
    prefs_orm_by_owner: dict[str, list[OwnerPreference]] = {oid: [] for oid in owner_ids_all}
    if owner_ids_all:
        pref_orm_rows = session.exec(
            select(OwnerPreference)
            .where(
                OwnerPreference.owner_id.in_(owner_ids_all),
                OwnerPreference.is_current.is_(True),
            )
            .order_by(OwnerPreference.priority_rank.asc(), OwnerPreference.created_at.asc())
        ).all()
        for p_row in pref_orm_rows:
            prefs_orm_by_owner[p_row.owner_id].append(p_row)

    parcel_reg = session.exec(
        select(ParcelRegistration).where(ParcelRegistration.parcel_id == layout.parcel_id)
    ).first()
    project = session.get(Project, layout.project_id)
    water_union, ex_road_union, parcel_bounds = _build_parcel_feature_unions(parcel_ver)
    preview_road_geoms = [g for _, g in parsed_roads]
    if ex_road_union is not None:
        preview_road_geoms.append(ex_road_union)
    preview_roads_union = unary_union(preview_road_geoms) if preview_road_geoms else None

    existing_plot_ids = [p.id for p in existing_plots.values()]
    before_geoms_by_plot: dict[str, BaseGeometry] = {}
    if existing_plot_ids:
        for gv in session.exec(
            select(PlotGeometryVersion).where(PlotGeometryVersion.plot_id.in_(existing_plot_ids))
        ).all():
            ep = existing_plots.get(gv.plot_id)
            if ep and gv.version == ep.active_version and gv.geometry_geojson:
                before_geoms_by_plot[gv.plot_id] = shape(gv.geometry_geojson["geometry"])

    baseline_roads = list(session.exec(select(Road).where(Road.layout_id == layout.id)).all())
    base_road_geoms = [
        shape(r.geometry_geojson["geometry"]) for r in baseline_roads if r.geometry_geojson
    ]
    if ex_road_union is not None:
        base_road_geoms.append(ex_road_union)
    base_roads_union = unary_union(base_road_geoms) if base_road_geoms else None

    active_val_rate = (
        float(parcel_reg.estimated_rate_per_sqm)
        if (
            parcel_reg is not None
            and parcel_reg.estimated_rate_per_sqm is not None
            and parcel_reg.estimated_rate_per_sqm > 0
            and parcel_reg.valuation_source.strip()
        )
        else None
    )
    parcel_verified = bool(parcel and parcel.is_verified_geometry)
    owner_impacts: list[OwnerEditImpactRead] = []
    impact_summary: list[str] = []

    for p_item in parsed_plots:
        pm = validation.plot_metrics[p_item["key"]]
        oid = p_item["owner_id"]
        owner_name = owner_names_by_id.get(oid or "", "Unassigned")
        owner_prefs = prefs_orm_by_owner.get(oid or "", [])
        existing_plot = existing_plots.get(p_item["plot_id"]) if p_item["plot_id"] else None

        after_fit, after_pref_map = _score_plot_geometry_for_owner(
            geom=p_item["geom"],
            target_label=p_item["plot_label"],
            area_sqm=pm.actual_area,
            frontage_m=pm.frontage_m,
            min_width_m=pm.min_width_m,
            compactness=pm.compactness,
            has_road_access=pm.has_road_access,
            is_corner=pm.is_corner,
            prefs=owner_prefs,
            parcel_bounds=parcel_bounds,
            roads_union=preview_roads_union,
            water_union=water_union,
            parcel_reg=parcel_reg,
            parcel_verified=parcel_verified,
        )

        before_fit: float | None = None
        before_pref_map: dict[str, tuple[float, str]] = {}
        area_before: float | None = None
        frontage_before: float | None = None
        if existing_plot is not None:
            area_before = round(existing_plot.actual_area, 2)
            frontage_before = round(existing_plot.frontage_m, 2)
            b_geom = before_geoms_by_plot.get(existing_plot.id)
            if b_geom is not None:
                before_fit, before_pref_map = _score_plot_geometry_for_owner(
                    geom=b_geom,
                    target_label=existing_plot.plot_label,
                    area_sqm=existing_plot.actual_area,
                    frontage_m=existing_plot.frontage_m,
                    min_width_m=existing_plot.min_width_m,
                    compactness=existing_plot.compactness,
                    has_road_access=existing_plot.has_road_access,
                    is_corner=bool((existing_plot.score_summary or {}).get("is_corner", False)),
                    prefs=owner_prefs,
                    parcel_bounds=parcel_bounds,
                    roads_union=base_roads_union,
                    water_union=water_union,
                    parcel_reg=parcel_reg,
                    parcel_verified=parcel_verified,
                )

        area_delta = (
            round(pm.actual_area - area_before, 2)
            if area_before is not None
            else round(pm.actual_area, 2)
        )
        frontage_delta = (
            round(pm.frontage_m - frontage_before, 2)
            if frontage_before is not None
            else round(pm.frontage_m, 2)
        )
        pref_delta = round(after_fit - before_fit, 2) if before_fit is not None else 0.0
        est_val_delta = (
            round(area_delta * active_val_rate, 2) if active_val_rate is not None else None
        )

        affected_prefs: list[AffectedPreferenceDeltaRead] = []
        changed_pref_labels: list[str] = []
        for pref in owner_prefs:
            a_score, a_detail = after_pref_map.get(pref.id, (after_fit, ""))
            if pref.id in before_pref_map:
                b_score, _ = before_pref_map[pref.id]
                d_score = round(a_score - b_score, 1)
                if d_score > 0.5:
                    i_status = "improved"
                    changed_pref_labels.append(f"{pref.preference_type.value} (+{d_score:.1f})")
                elif d_score < -0.5:
                    i_status = "worsened"
                    changed_pref_labels.append(f"{pref.preference_type.value} ({d_score:.1f})")
                else:
                    i_status = "unchanged"
            else:
                b_score = None
                d_score = 0.0
                i_status = "new"
            affected_prefs.append(
                AffectedPreferenceDeltaRead(
                    preference_type=pref.preference_type.value,
                    priority=pref.priority.value,
                    priority_rank=pref.priority_rank,
                    before_fit_score=round(b_score, 1) if b_score is not None else None,
                    after_fit_score=round(a_score, 1),
                    delta_score=d_score,
                    impact_status=i_status,  # type: ignore[arg-type]
                    detail=a_detail,
                )
            )

        owner_impacts.append(
            OwnerEditImpactRead(
                owner_id=oid,
                owner_name=owner_name,
                plot_label=p_item["plot_label"],
                area_before_sqm=area_before,
                area_after_sqm=round(pm.actual_area, 2),
                area_delta_sqm=area_delta,
                frontage_before_m=frontage_before,
                frontage_after_m=round(pm.frontage_m, 2),
                frontage_delta_m=frontage_delta,
                preference_score_before=round(before_fit, 2) if before_fit is not None else None,
                preference_score_after=round(after_fit, 2),
                preference_score_delta=pref_delta,
                estimated_value_delta=est_val_delta,
                valuation_currency=(
                    project.currency if (project and active_val_rate is not None) else None
                ),
                affected_preferences=affected_prefs,
            )
        )

        if abs(area_delta) >= 0.5 or abs(frontage_delta) >= 0.2 or abs(pref_delta) >= 0.5:
            summary_bits = [
                f"area {area_delta:+.1f} m²",
                f"frontage {frontage_delta:+.1f} m",
                f"preference fit {pref_delta:+.1f} pts",
            ]
            if changed_pref_labels:
                summary_bits.append(f"affected: {', '.join(changed_pref_labels)}")
            impact_summary.append(
                f"{p_item['plot_label']} ({owner_name}): {', '.join(summary_bits)}."
            )

    blocking = [
        str(chk.details.get("message", chk.check_type))
        for chk in validation.checks
        if chk.status == ValidationCheckStatus.FAIL and chk.severity == ConstraintSeverity.HARD
    ]
    can_commit = validation.overall_status != LayoutStatus.INVALID

    preview = LayoutEditPreviewResponse(
        layout_id=layout.id,
        current_version=layout.version,
        overall_status=validation.overall_status,
        can_commit=can_commit,
        total_plots_area_sqm=sum(p.actual_area for p in plot_previews),
        total_roads_area_sqm=sum(float(g.area) for _, g in parsed_roads),
        plots=plot_previews,
        validations=[
            ValidationCheckPreview(
                check_type=chk.check_type,
                status=chk.status,
                severity=chk.severity,
                details_json=chk.details,
            )
            for chk in validation.checks
        ],
        blocking_reasons=blocking,
        owner_impacts=owner_impacts,
        impact_summary=impact_summary,
    )
    return preview, validation, parcel_ver, parsed_plots, parsed_roads, parsed_shared


def preview_layout_edits(
    session: Session,
    *,
    layout: Layout,
    payload: LayoutEditPreviewRequest,
) -> LayoutEditPreviewResponse:
    """Compute live geometry metrics and validation status without modifying database state."""
    preview, _, _, _, _, _ = _evaluate_edit_candidate(session, layout=layout, payload=payload)
    return preview


def _persist_layout_geometry_state(
    session: Session,
    *,
    layout: Layout,
    current_user: User,
    parcel_ver: ParcelGeometryVersion,
    parsed_plots: list[dict[str, Any]],
    parsed_roads: list[tuple[RoadGeometryInput, BaseGeometry]],
    parsed_shared: list[tuple[SharedAreaGeometryInput, BaseGeometry]],
    validation: LayoutValidationSummary,
    replace_roads: bool,
    replace_shared: bool,
    summary: str,
    audit_event_type: str,
) -> Layout:
    to_wgs: Transformer | None = None
    if parcel_ver.projected_crs != LOCAL_METRIC_CRS:
        to_wgs = Transformer.from_crs(
            CRS.from_user_input(parcel_ver.projected_crs),
            CRS.from_user_input(WGS84_CRS),
            always_xy=True,
        )

    existing_plots = {
        p.id: p for p in session.exec(select(Plot).where(Plot.layout_id == layout.id)).all()
    }
    kept_plot_ids: set[str] = set()

    for p_item in parsed_plots:
        pm = validation.plot_metrics[p_item["key"]]
        area_diff = pm.actual_area - p_item["target_area"]
        area_diff_pct = (
            (area_diff / p_item["target_area"] * 100.0) if p_item["target_area"] > 0 else 0.0
        )
        score_summary = {
            "area_diff_sqm": area_diff,
            "area_diff_pct": area_diff_pct,
            "is_corner": pm.is_corner,
        }

        existing = existing_plots.get(p_item["plot_id"]) if p_item["plot_id"] else None
        if existing is not None:
            max_gv = session.exec(
                select(func.coalesce(func.max(PlotGeometryVersion.version), 0)).where(
                    PlotGeometryVersion.plot_id == existing.id
                )
            ).one()
            next_gv = int(max_gv) + 1
            existing.owner_id = p_item["owner_id"]
            existing.plot_label = p_item["plot_label"]
            existing.target_area = p_item["target_area"]
            existing.actual_area = pm.actual_area
            existing.perimeter_m = pm.perimeter_m
            existing.frontage_m = pm.frontage_m
            existing.min_width_m = pm.min_width_m
            existing.compactness = pm.compactness
            existing.has_road_access = pm.has_road_access
            existing.active_version = next_gv
            existing.score_summary = score_summary
            session.add(existing)
            plot_obj = existing
        else:
            next_gv = 1
            plot_obj = Plot(
                layout_id=layout.id,
                owner_id=p_item["owner_id"],
                plot_label=p_item["plot_label"],
                target_area=p_item["target_area"],
                actual_area=pm.actual_area,
                perimeter_m=pm.perimeter_m,
                frontage_m=pm.frontage_m,
                min_width_m=pm.min_width_m,
                compactness=pm.compactness,
                has_road_access=pm.has_road_access,
                active_version=next_gv,
                score_summary=score_summary,
            )
            session.add(plot_obj)
            session.flush()

        kept_plot_ids.add(plot_obj.id)
        session.add(
            PlotGeometryVersion(
                plot_id=plot_obj.id,
                version=next_gv,
                geometry_geojson={
                    "type": "Feature",
                    "properties": {"plot_label": plot_obj.plot_label},
                    "geometry": mapping(p_item["geom"]),
                },
                display_wgs84_geojson=_to_wgs_feature(p_item["geom"], to_wgs),
                area=pm.actual_area,
                perimeter=pm.perimeter_m,
            )
        )

    # Cleanly remove plots merged away (detaching plot comments & removing plot versions first)
    for pid, old_plot in existing_plots.items():
        if pid in kept_plot_ids:
            continue
        linked_comments = session.exec(select(Comment).where(Comment.plot_id == pid)).all()
        for c in linked_comments:
            c.plot_id = None
            session.add(c)
        old_gvs = session.exec(
            select(PlotGeometryVersion).where(PlotGeometryVersion.plot_id == pid)
        ).all()
        for gv in old_gvs:
            session.delete(gv)
        session.delete(old_plot)

    if replace_roads:
        for old_road in session.exec(select(Road).where(Road.layout_id == layout.id)).all():
            session.delete(old_road)
        for r_in, r_geom in parsed_roads:
            session.add(
                Road(
                    layout_id=layout.id,
                    road_type=r_in.road_type,
                    width=r_in.width,
                    area=float(r_geom.area),
                    geometry_geojson={
                        "type": "Feature",
                        "properties": {"road_type": r_in.road_type},
                        "geometry": mapping(r_geom),
                    },
                    display_wgs84_geojson=_to_wgs_feature(r_geom, to_wgs),
                    source=r_in.source,
                )
            )

    if replace_shared:
        for old_sa in session.exec(
            select(SharedArea).where(SharedArea.layout_id == layout.id)
        ).all():
            session.delete(old_sa)
        for s_in, s_geom in parsed_shared:
            session.add(
                SharedArea(
                    layout_id=layout.id,
                    type=s_in.type,
                    area=float(s_geom.area),
                    geometry_geojson={
                        "type": "Feature",
                        "properties": {"type": s_in.type},
                        "geometry": mapping(s_geom),
                    },
                    display_wgs84_geojson=_to_wgs_feature(s_geom, to_wgs),
                    allocation_policy=s_in.allocation_policy,
                )
            )

    # Replace stored validations cleanly so old validation records are never reused
    for old_val in session.exec(
        select(LayoutValidation).where(LayoutValidation.layout_id == layout.id)
    ).all():
        session.delete(old_val)
    for chk in validation.checks:
        session.add(
            LayoutValidation(
                layout_id=layout.id,
                check_type=chk.check_type,
                status=chk.status,
                severity=chk.severity,
                details_json=chk.details,
            )
        )

    prev_version = layout.version
    layout.version = prev_version + 1
    layout.status = validation.overall_status
    layout.updated_at = utc_now()
    session.add(layout)
    session.flush()

    stale_count = invalidate_stale_votes_for_layout(session, layout=layout)
    rev = create_layout_revision(
        session,
        layout=layout,
        actor_id=current_user.id,
        summary=summary,
    )

    record_audit_event(
        session,
        project_id=layout.project_id,
        actor_id=current_user.id,
        event_type=audit_event_type,
        object_type="layout",
        object_id=layout.id,
        before={"layout_version": prev_version},
        after={
            "layout_version": layout.version,
            "revision_number": rev.revision_number,
            "status": layout.status.value,
            "invalidated_stale_votes": stale_count,
            "summary": summary,
        },
    )

    session.commit()
    session.refresh(layout)
    return layout


def commit_layout_edits(
    session: Session,
    *,
    layout: Layout,
    current_user: User,
    payload: LayoutEditCommitRequest,
) -> Layout:
    """Validate manual edits, reject invalid geometries, increment version & invalidate votes."""
    if layout.is_locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Locked unanimous layout cannot be edited. Clone or generate a new option.",
        )

    preview, validation, parcel_ver, parsed_plots, parsed_roads, parsed_shared = (
        _evaluate_edit_candidate(session, layout=layout, payload=payload)
    )
    if not preview.can_commit:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": "Manual geometry edit fails mandatory validation and cannot be saved.",
                "blocking_reasons": preview.blocking_reasons,
                "validations": [v.model_dump(mode="json") for v in preview.validations],
            },
        )

    return _persist_layout_geometry_state(
        session,
        layout=layout,
        current_user=current_user,
        parcel_ver=parcel_ver,
        parsed_plots=parsed_plots,
        parsed_roads=parsed_roads,
        parsed_shared=parsed_shared,
        validation=validation,
        replace_roads=payload.roads is not None,
        replace_shared=payload.shared_areas is not None,
        summary=payload.summary.strip(),
        audit_event_type="layout.edited",
    )


def restore_layout_from_revision(
    session: Session,
    *,
    layout: Layout,
    revision: Revision,
    current_user: User,
) -> Layout:
    """Restore layout geometry cleanly from an immutable revision snapshot and re-validate."""
    if layout.is_locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Locked unanimous layout cannot restore revisions directly.",
        )
    if revision.layout_id != layout.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Revision does not belong to the selected layout.",
        )

    snap = revision.snapshot_ref or {}
    snap_plots = snap.get("plots", [])
    if not snap_plots:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Revision snapshot has no plot geometry records.",
        )

    req = LayoutEditCommitRequest(
        expected_version=layout.version,
        summary=f"Restored revision #{revision.revision_number}: {revision.summary}"[:300],
        plots=[
            PlotGeometryInput(
                plot_id=p.get("plot_id"),
                owner_id=p.get("owner_id"),
                plot_label=p.get("plot_label", f"Plot {i + 1}"),
                target_area=p.get("target_area"),
                geometry_geojson=p["geometry_geojson"],
            )
            for i, p in enumerate(snap_plots)
        ],
        roads=[
            RoadGeometryInput(
                road_type=r.get("road_type", "shared_access_road"),
                width=float(r.get("width", 6.0)),
                source=r.get("source", "restored_revision"),
                geometry_geojson=r["geometry_geojson"],
            )
            for r in snap.get("roads", [])
        ],
        shared_areas=[
            SharedAreaGeometryInput(
                type=s.get("type", "shared_facility"),
                allocation_policy=s.get("allocation_policy", layout.shared_area_policy.value),
                geometry_geojson=s["geometry_geojson"],
            )
            for s in snap.get("shared_areas", [])
        ],
    )
    preview, validation, parcel_ver, parsed_plots, parsed_roads, parsed_shared = (
        _evaluate_edit_candidate(session, layout=layout, payload=req)
    )
    if not preview.can_commit:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": (
                    f"Revision #{revision.revision_number} fails current mandatory validation "
                    "checks and cannot be restored as a valid layout."
                ),
                "blocking_reasons": preview.blocking_reasons,
            },
        )

    return _persist_layout_geometry_state(
        session,
        layout=layout,
        current_user=current_user,
        parcel_ver=parcel_ver,
        parsed_plots=parsed_plots,
        parsed_roads=parsed_roads,
        parsed_shared=parsed_shared,
        validation=validation,
        replace_roads=True,
        replace_shared=True,
        summary=req.summary,
        audit_event_type="layout.revision_restored",
    )
