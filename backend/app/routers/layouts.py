"""Subdivision layout generation, inspection, and mandatory validation endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from shapely.geometry import mapping, shape
from sqlmodel import Session, select

from app.core.security import TECHNICAL_EDITOR_ROLES, get_current_user, require_project_access
from app.db.session import get_session
from app.models.enums import AllocationMode, ProjectStatus, SharedAreaPolicy
from app.models.layout import (
    Layout,
    LayoutValidation,
    Plot,
    PlotGeometryVersion,
    Road,
    SharedArea,
)
from app.models.owner import Owner, OwnerPreference
from app.models.parcel import Parcel, ParcelGeometryVersion
from app.models.project import LayoutConstraint, Project
from app.models.user import User, utc_now
from app.schemas.layout import (
    LayoutDetailRead,
    LayoutGenerateRequest,
    LayoutSummaryRead,
    LayoutValidationRead,
    PlotRead,
    RoadRead,
    SharedAreaRead,
)
from app.services.audit import record_audit_event
from app.services.layout_validator import validate_layout_geometries
from app.services.revisions import create_layout_revision, invalidate_stale_votes_for_layout
from app.services.subdivision_engine import InfeasibleLayoutError, generate_candidate_layouts

router = APIRouter(tags=["layouts"])


def _load_owners_and_prefs(
    session: Session, project_id: str
) -> tuple[list[dict], dict[str, list[dict]], dict[str, str]]:
    owners = session.exec(
        select(Owner)
        .where(Owner.project_id == project_id, Owner.status == "active")
        .order_by(Owner.created_at.asc())
    ).all()
    owner_ids = [o.id for o in owners]
    prefs_by_owner: dict[str, list[dict]] = {oid: [] for oid in owner_ids}
    if owner_ids:
        prefs = session.exec(
            select(OwnerPreference).where(
                OwnerPreference.owner_id.in_(owner_ids),
                OwnerPreference.is_current.is_(True),
            )
        ).all()
        for p in prefs:
            prefs_by_owner[p.owner_id].append(
                {
                    "preference_type": p.preference_type.value,
                    "value_json": p.value_json,
                    "priority": p.priority.value,
                    "priority_rank": p.priority_rank,
                    "weight": p.weight,
                    "is_hard_constraint": p.is_hard_constraint,
                    "rationale": p.rationale,
                }
            )
    owner_dicts = [
        {
            "id": o.id,
            "display_name": o.display_name,
            "ownership_share": o.ownership_share,
            "preferred_plot_area_sqm": o.preferred_plot_area_sqm,
            "ownership_verification_status": o.ownership_verification_status.value,
        }
        for o in owners
    ]
    owner_names = {o.id: o.display_name for o in owners}
    return owner_dicts, prefs_by_owner, owner_names


def _load_constraints(session: Session, project_id: str) -> list[dict]:
    rows = session.exec(
        select(LayoutConstraint).where(
            LayoutConstraint.project_id == project_id,
            LayoutConstraint.enabled.is_(True),
        )
    ).all()
    return [
        {
            "type": c.type,
            "parameters_json": c.parameters_json,
            "source": c.source.value,
            "severity": c.severity.value,
            "enabled": c.enabled,
        }
        for c in rows
    ]


def build_layout_detail(session: Session, layout: Layout) -> LayoutDetailRead:
    """Assemble full LayoutDetailRead including geometries, owners, and validations."""
    parcel_ver = session.get(ParcelGeometryVersion, layout.parcel_version_id)
    assert parcel_ver is not None

    plots = session.exec(
        select(Plot).where(Plot.layout_id == layout.id).order_by(Plot.plot_label.asc())
    ).all()
    plot_ids = [p.id for p in plots]
    geom_by_plot: dict[str, PlotGeometryVersion] = {}
    if plot_ids:
        geoms = session.exec(
            select(PlotGeometryVersion).where(PlotGeometryVersion.plot_id.in_(plot_ids))
        ).all()
        for g in geoms:
            plot_obj = next((p for p in plots if p.id == g.plot_id), None)
            if plot_obj and g.version == plot_obj.active_version:
                geom_by_plot[g.plot_id] = g

    owner_ids = [p.owner_id for p in plots if p.owner_id]
    owner_names: dict[str, str] = {}
    if owner_ids:
        for o in session.exec(select(Owner).where(Owner.id.in_(owner_ids))).all():
            owner_names[o.id] = o.display_name

    roads = session.exec(select(Road).where(Road.layout_id == layout.id)).all()
    shared_areas = session.exec(select(SharedArea).where(SharedArea.layout_id == layout.id)).all()
    validations = session.exec(
        select(LayoutValidation)
        .where(LayoutValidation.layout_id == layout.id)
        .order_by(LayoutValidation.check_type.asc())
    ).all()

    parcel_geom = shape(parcel_ver.projected_geometry_geojson["geometry"])
    plot_reads: list[PlotRead] = []
    for p in plots:
        gv = geom_by_plot.get(p.id)
        plot_reads.append(
            PlotRead(
                id=p.id,
                layout_id=p.layout_id,
                owner_id=p.owner_id,
                owner_name=owner_names.get(p.owner_id) if p.owner_id else None,
                plot_label=p.plot_label,
                target_area=p.target_area,
                actual_area=p.actual_area,
                perimeter_m=p.perimeter_m,
                frontage_m=p.frontage_m,
                min_width_m=p.min_width_m,
                compactness=p.compactness,
                has_road_access=p.has_road_access,
                active_version=p.active_version,
                score_summary=p.score_summary,
                geometry_geojson=gv.geometry_geojson if gv else {},
                display_wgs84_geojson=gv.display_wgs84_geojson if gv else None,
            )
        )

    return LayoutDetailRead(
        id=layout.id,
        project_id=layout.project_id,
        parcel_id=layout.parcel_id,
        parcel_version_id=layout.parcel_version_id,
        name=layout.name,
        mode=layout.mode,
        shared_area_policy=layout.shared_area_policy,
        status=layout.status,
        version=layout.version,
        algorithm_version=layout.algorithm_version,
        parameters_json=layout.parameters_json,
        seed=layout.seed,
        is_locked=layout.is_locked,
        plot_count=len(plot_reads),
        total_plots_area_sqm=sum(p.actual_area for p in plot_reads),
        total_roads_area_sqm=sum(r.area for r in roads),
        created_at=layout.created_at,
        updated_at=layout.updated_at,
        projected_crs=parcel_ver.projected_crs,
        parcel_bounds_projected=[float(v) for v in parcel_geom.bounds],
        parcel_geometry_geojson=parcel_ver.projected_geometry_geojson,
        parcel_wgs84_geojson=parcel_ver.display_wgs84_geojson,
        parcel_site_features=list(parcel_ver.site_features_json or []),
        plots=plot_reads,
        roads=[
            RoadRead(
                id=r.id,
                layout_id=r.layout_id,
                road_type=r.road_type,
                width=r.width,
                area=r.area,
                geometry_geojson=r.geometry_geojson,
                display_wgs84_geojson=r.display_wgs84_geojson,
                source=r.source,
            )
            for r in roads
        ],
        shared_areas=[
            SharedAreaRead(
                id=s.id,
                layout_id=s.layout_id,
                type=s.type,
                area=s.area,
                geometry_geojson=s.geometry_geojson,
                display_wgs84_geojson=s.display_wgs84_geojson,
                allocation_policy=s.allocation_policy,
            )
            for s in shared_areas
        ],
        validations=[
            LayoutValidationRead(
                id=v.id,
                layout_id=v.layout_id,
                check_type=v.check_type,
                status=v.status,
                severity=v.severity,
                details_json=v.details_json,
                checked_at=v.checked_at,
            )
            for v in validations
        ],
    )


def _to_summary(session: Session, layout: Layout) -> LayoutSummaryRead:
    plots = session.exec(select(Plot).where(Plot.layout_id == layout.id)).all()
    roads = session.exec(select(Road).where(Road.layout_id == layout.id)).all()
    return LayoutSummaryRead(
        id=layout.id,
        project_id=layout.project_id,
        parcel_id=layout.parcel_id,
        parcel_version_id=layout.parcel_version_id,
        name=layout.name,
        mode=layout.mode,
        shared_area_policy=layout.shared_area_policy,
        status=layout.status,
        version=layout.version,
        algorithm_version=layout.algorithm_version,
        parameters_json=layout.parameters_json,
        seed=layout.seed,
        is_locked=layout.is_locked,
        plot_count=len(plots),
        total_plots_area_sqm=sum(p.actual_area for p in plots),
        total_roads_area_sqm=sum(r.area for r in roads),
        created_at=layout.created_at,
        updated_at=layout.updated_at,
    )


def execute_layout_generation(
    session: Session,
    *,
    project: Project,
    current_user: User,
    parcel_id: str | None = None,
    mode: AllocationMode | None = None,
    shared_area_policy: SharedAreaPolicy | None = None,
    shared_road_area_sqm: float | None = None,
    road_width_m: float = 6.0,
    seed: int = 42,
    num_alternatives: int = 3,
    area_tolerance_pct: float = 0.5,
    preferred_road_side: str | None = None,
) -> list[Layout]:
    """Generate, validate, persist, and audit candidate layouts for a project."""
    project_id = project.id
    if parcel_id:
        parcel = session.get(Parcel, parcel_id)
        if parcel is None or parcel.project_id != project_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found in project."
            )
    else:
        parcel = session.exec(
            select(Parcel)
            .where(Parcel.project_id == project_id, Parcel.active_version >= 1)
            .order_by(Parcel.is_verified_geometry.desc(), Parcel.created_at.asc())
        ).first()
        if parcel is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No parcel with geometry found. Import GeoJSON or enter dimensions first.",
            )

    if parcel.active_version < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Selected parcel has no boundary geometry yet. Import GeoJSON first.",
        )

    parcel_ver = session.exec(
        select(ParcelGeometryVersion).where(
            ParcelGeometryVersion.parcel_id == parcel.id,
            ParcelGeometryVersion.version == parcel.active_version,
        )
    ).first()
    assert parcel_ver is not None

    owners, prefs_by_owner, _ = _load_owners_and_prefs(session, project_id)
    constraints = _load_constraints(session, project_id)
    resolved_mode = mode or project.allocation_mode
    resolved_shared_policy = shared_area_policy or project.shared_area_policy

    try:
        candidates = generate_candidate_layouts(
            parcel_projected_geojson=parcel_ver.projected_geometry_geojson,
            projected_crs=parcel_ver.projected_crs,
            site_features=parcel_ver.site_features_json,
            owners=owners,
            prefs_by_owner=prefs_by_owner,
            constraints=constraints,
            mode=resolved_mode,
            shared_area_policy=resolved_shared_policy,
            shared_road_area_sqm=shared_road_area_sqm,
            road_width_m=road_width_m,
            seed=seed,
            num_alternatives=num_alternatives,
            area_tolerance_pct=area_tolerance_pct,
            preferred_road_side=preferred_road_side,
            parcel_is_verified=parcel.is_verified_geometry,
            parcel_survey_verification_status=parcel.survey_verification_status.value,
            parcel_validation_status=parcel_ver.validation_status.value,
        )
    except InfeasibleLayoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"message": str(exc), **exc.details},
        ) from exc

    created_layouts: list[Layout] = []
    for cand in candidates:
        layout = Layout(
            project_id=project_id,
            parcel_id=parcel.id,
            parcel_version_id=parcel_ver.id,
            name=cand.name,
            mode=cand.mode,
            shared_area_policy=cand.shared_area_policy,
            status=cand.validation.overall_status,
            version=1,
            algorithm_version=cand.algorithm_version,
            parameters_json=cand.parameters_json,
            seed=cand.seed,
            is_locked=False,
            created_by=current_user.id,
        )
        session.add(layout)
        session.flush()

        for p_spec in cand.plots:
            pm = cand.validation.plot_metrics[p_spec.key]
            area_diff = pm.actual_area - p_spec.target_area
            area_diff_pct = (
                (area_diff / p_spec.target_area * 100.0) if p_spec.target_area > 0 else 0.0
            )
            plot = Plot(
                layout_id=layout.id,
                owner_id=p_spec.owner_id,
                plot_label=p_spec.plot_label,
                target_area=p_spec.target_area,
                actual_area=pm.actual_area,
                perimeter_m=pm.perimeter_m,
                frontage_m=pm.frontage_m,
                min_width_m=pm.min_width_m,
                compactness=pm.compactness,
                has_road_access=pm.has_road_access,
                active_version=1,
                score_summary={
                    "area_diff_sqm": area_diff,
                    "area_diff_pct": area_diff_pct,
                    "is_corner": pm.is_corner,
                },
            )
            session.add(plot)
            session.flush()

            plot_geom_ver = PlotGeometryVersion(
                plot_id=plot.id,
                version=1,
                geometry_geojson={
                    "type": "Feature",
                    "properties": {"plot_label": p_spec.plot_label},
                    "geometry": mapping(p_spec.geom),
                },
                display_wgs84_geojson=p_spec.wgs84_geojson,
                area=pm.actual_area,
                perimeter=pm.perimeter_m,
            )
            session.add(plot_geom_ver)

        for r_spec in cand.roads:
            session.add(
                Road(
                    layout_id=layout.id,
                    road_type=r_spec.road_type,
                    width=r_spec.width,
                    area=r_spec.area,
                    geometry_geojson={
                        "type": "Feature",
                        "properties": {"road_type": r_spec.road_type},
                        "geometry": mapping(r_spec.geom),
                    },
                    display_wgs84_geojson=r_spec.wgs84_geojson,
                    source=r_spec.source,
                )
            )

        for s_spec in cand.shared_areas:
            session.add(
                SharedArea(
                    layout_id=layout.id,
                    type=s_spec.type,
                    area=s_spec.area,
                    geometry_geojson={
                        "type": "Feature",
                        "properties": {"type": s_spec.type},
                        "geometry": mapping(s_spec.geom),
                    },
                    display_wgs84_geojson=s_spec.wgs84_geojson,
                    allocation_policy=s_spec.allocation_policy,
                )
            )

        for chk in cand.validation.checks:
            session.add(
                LayoutValidation(
                    layout_id=layout.id,
                    check_type=chk.check_type,
                    status=chk.status,
                    severity=chk.severity,
                    details_json=chk.details,
                )
            )

        session.flush()
        create_layout_revision(
            session,
            layout=layout,
            actor_id=current_user.id,
            summary=f"Generated {layout.name} (seed={layout.seed})",
        )

        created_layouts.append(layout)

    if project.status in {ProjectStatus.DRAFT, ProjectStatus.COLLECTING_REQUIREMENTS}:
        project.status = ProjectStatus.UNDER_REVIEW
        project.updated_at = utc_now()
        session.add(project)

    record_audit_event(
        session,
        project_id=project_id,
        actor_id=current_user.id,
        event_type="layout.generated",
        object_type="layout_batch",
        object_id=created_layouts[0].id,
        after={
            "generated_count": len(created_layouts),
            "layout_ids": [lay.id for lay in created_layouts],
            "mode": resolved_mode.value,
            "shared_area_policy": resolved_shared_policy.value,
            "seed": seed,
            "preferred_road_side": preferred_road_side,
        },
    )

    session.commit()
    return created_layouts


@router.post(
    "/projects/{project_id}/layouts/generate",
    response_model=list[LayoutDetailRead],
    status_code=status.HTTP_201_CREATED,
)
def generate_layouts_endpoint(
    project_id: str,
    payload: LayoutGenerateRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[LayoutDetailRead]:
    """Generate distinct deterministic candidate subdivision layouts from parcel geometry."""
    project, _ = require_project_access(
        session,
        project_id,
        current_user,
        allowed_roles=TECHNICAL_EDITOR_ROLES,
    )
    created_layouts = execute_layout_generation(
        session,
        project=project,
        current_user=current_user,
        parcel_id=payload.parcel_id,
        mode=payload.mode,
        shared_area_policy=payload.shared_area_policy,
        shared_road_area_sqm=payload.shared_road_area_sqm,
        road_width_m=payload.road_width_m,
        seed=payload.seed,
        num_alternatives=payload.num_alternatives,
        area_tolerance_pct=payload.area_tolerance_pct,
        preferred_road_side=payload.preferred_road_side,
    )
    return [build_layout_detail(session, lay) for lay in created_layouts]


@router.get("/projects/{project_id}/layouts", response_model=list[LayoutSummaryRead])
def list_project_layouts(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[LayoutSummaryRead]:
    """List all generated candidate layouts for a project."""
    require_project_access(session, project_id, current_user)
    layouts = session.exec(
        select(Layout)
        .where(Layout.project_id == project_id)
        .order_by(Layout.created_at.desc(), Layout.name.asc())
    ).all()
    return [_to_summary(session, lay) for lay in layouts]


@router.get("/layouts/{layout_id}", response_model=LayoutDetailRead)
def get_layout_detail(
    layout_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> LayoutDetailRead:
    """Retrieve complete layout geometry, plots, roads, shared areas, and validations."""
    layout = session.get(Layout, layout_id)
    if layout is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Layout not found.")
    require_project_access(session, layout.project_id, current_user)
    return build_layout_detail(session, layout)


@router.post("/layouts/{layout_id}/validate", response_model=list[LayoutValidationRead])
def revalidate_layout(
    layout_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[LayoutValidationRead]:
    """Re-run mandatory geometry and rule validation directly from stored geometries."""
    layout = session.get(Layout, layout_id)
    if layout is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Layout not found.")

    require_project_access(
        session,
        layout.project_id,
        current_user,
        allowed_roles=TECHNICAL_EDITOR_ROLES,
    )

    parcel_ver = session.get(ParcelGeometryVersion, layout.parcel_version_id)
    assert parcel_ver is not None
    parcel = session.get(Parcel, layout.parcel_id)
    parcel_geom = shape(parcel_ver.projected_geometry_geojson["geometry"])

    plots = session.exec(
        select(Plot).where(Plot.layout_id == layout.id).order_by(Plot.plot_label.asc())
    ).all()
    plots_data = []
    plot_by_key: dict[str, Plot] = {}
    for p in plots:
        gv = session.exec(
            select(PlotGeometryVersion).where(
                PlotGeometryVersion.plot_id == p.id,
                PlotGeometryVersion.version == p.active_version,
            )
        ).first()
        if gv is None:
            continue
        key = p.id
        plot_by_key[key] = p
        plots_data.append(
            {
                "key": key,
                "owner_id": p.owner_id,
                "plot_label": p.plot_label,
                "target_area": p.target_area,
                "geom": shape(gv.geometry_geojson["geometry"]),
            }
        )

    roads = session.exec(select(Road).where(Road.layout_id == layout.id)).all()
    shared_areas = session.exec(select(SharedArea).where(SharedArea.layout_id == layout.id)).all()
    owners_list, prefs_by_owner, _ = _load_owners_and_prefs(session, layout.project_id)
    constraints = _load_constraints(session, layout.project_id)

    has_unverified_owners = any(
        o.get("ownership_verification_status") == "unverified" for o in owners_list
    )
    water_body_present = any(
        sf.get("feature_type") == "water_body" for sf in (parcel_ver.site_features_json or [])
    )

    tolerance_pct = float(layout.parameters_json.get("area_tolerance_pct", 0.5))
    summary = validate_layout_geometries(
        parcel_geom=parcel_geom,  # type: ignore[arg-type]
        projected_crs=parcel_ver.projected_crs,
        shared_area_policy=layout.shared_area_policy,
        plots_data=plots_data,
        roads_geoms=[shape(r.geometry_geojson["geometry"]) for r in roads],
        shared_geoms=[shape(s.geometry_geojson["geometry"]) for s in shared_areas],
        constraints=constraints,
        owner_preferences_by_owner=prefs_by_owner,
        area_tolerance_pct=tolerance_pct,
        parcel_is_verified=bool(parcel and parcel.is_verified_geometry),
        parcel_survey_verification_status=(
            parcel.survey_verification_status.value if parcel else None
        ),
        parcel_validation_status=parcel_ver.validation_status.value,
        has_unverified_owners=has_unverified_owners,
        water_body_present=water_body_present,
    )

    for key, pm in summary.plot_metrics.items():
        p = plot_by_key[key]
        p.actual_area = pm.actual_area
        p.perimeter_m = pm.perimeter_m
        p.frontage_m = pm.frontage_m
        p.min_width_m = pm.min_width_m
        p.compactness = pm.compactness
        p.has_road_access = pm.has_road_access
        p.score_summary = {
            "area_diff_sqm": pm.actual_area - p.target_area,
            "area_diff_pct": (
                ((pm.actual_area - p.target_area) / p.target_area * 100.0)
                if p.target_area > 0
                else 0.0
            ),
            "is_corner": pm.is_corner,
        }
        session.add(p)

    # Delete previous validation rows for this layout and persist fresh ones
    old_vals = session.exec(
        select(LayoutValidation).where(LayoutValidation.layout_id == layout.id)
    ).all()
    for ov in old_vals:
        session.delete(ov)

    new_rows: list[LayoutValidation] = []
    for chk in summary.checks:
        lv = LayoutValidation(
            layout_id=layout.id,
            check_type=chk.check_type,
            status=chk.status,
            severity=chk.severity,
            details_json=chk.details,
        )
        session.add(lv)
        new_rows.append(lv)

    if not layout.is_locked:
        layout.status = summary.overall_status
        layout.updated_at = utc_now()
        session.add(layout)

    invalidate_stale_votes_for_layout(session, layout=layout)

    record_audit_event(
        session,
        project_id=layout.project_id,
        actor_id=current_user.id,
        event_type="layout.validated",
        object_type="layout",
        object_id=layout.id,
        after={"status": layout.status.value, "check_count": len(new_rows)},
    )

    session.commit()
    return [
        LayoutValidationRead(
            id=v.id,
            layout_id=v.layout_id,
            check_type=v.check_type,
            status=v.status,
            severity=v.severity,
            details_json=v.details_json,
            checked_at=v.checked_at,
        )
        for v in new_rows
    ]


@router.get("/layouts/{layout_id}/validations", response_model=list[LayoutValidationRead])
def get_layout_validations(
    layout_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[LayoutValidationRead]:
    """Retrieve validation checks for a layout."""
    layout = session.get(Layout, layout_id)
    if layout is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Layout not found.")
    require_project_access(session, layout.project_id, current_user)

    rows = session.exec(
        select(LayoutValidation)
        .where(LayoutValidation.layout_id == layout.id)
        .order_by(LayoutValidation.check_type.asc())
    ).all()
    return [
        LayoutValidationRead(
            id=v.id,
            layout_id=v.layout_id,
            check_type=v.check_type,
            status=v.status,
            severity=v.severity,
            details_json=v.details_json,
            checked_at=v.checked_at,
        )
        for v in rows
    ]
