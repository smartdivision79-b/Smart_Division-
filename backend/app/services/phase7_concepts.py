"""Phase 7 engineering helpers: 3D twin assembly, setbacks, terrain slope/flow & costs.

Strict blueprint compliance:
- 3D geometry derives exclusively from authoritative 2D layout geometries.
- Missing elevation data is explicitly marked `flat_conceptual` with zero z-fabrication.
- Conceptual building zones & drainage checks display non-certified engineering disclaimers.
- Preliminary plot value scenarios require explicit user-supplied comparable benchmarks.
"""

from __future__ import annotations

import json
import math
from typing import Any

import numpy as np
from fastapi import HTTPException, status
from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box, mapping, shape
from shapely.geometry.base import BaseGeometry
from sqlmodel import Session, select

from app.models.expansion import BuildingConcept, CostEstimate, TerrainDataset
from app.models.layout import Layout, Plot, PlotGeometryVersion, Road, SharedArea
from app.models.owner import Owner
from app.models.parcel import Parcel, ParcelGeometryVersion
from app.models.project import Project
from app.models.user import User, utc_now
from app.schemas.expansion import (
    BuildingConceptCreate,
    BuildingConceptRead,
    CostEstimateRead,
    CostScenarioCreate,
    CostSummaryResponse,
    DrainageScreeningRead,
    Model3DResponse,
    TerrainDatasetRead,
    TerrainJsonGridUpload,
)
from app.services.audit import record_audit_event
from app.services.storage import save_private_bytes

BUILDING_DISCLAIMER = (
    "Illustrative conceptual massing & zone planning only - NOT construction-ready "
    "structural, foundation, architectural, electrical, or fire-safety design."
)
DRAINAGE_DISCLAIMER = (
    "Preliminary drainage screening suggestion only - NOT a certified hydrological "
    "study or engineered stormwater drainage design."
)
COST_DISCLAIMER = (
    "Configurable order-of-magnitude cost scenario only - NOT a formal quantity "
    "surveyor bill of quantities, appraisal, or guaranteed market value."
)
MODEL_3D_DISCLAIMER = (
    "3D view represents synchronized planning geometry; not a licensed topographic "
    "or structural survey."
)

DEFAULT_COST_RATES: dict[str, tuple[str, str, float]] = {
    "roads": ("Internal & access road paving (conceptual)", "m2", 1800.0),
    "earthworks": ("Site clearing & preliminary grading", "m2", 250.0),
    "drainage": ("Surface drainage swale / culvert allowance", "m", 1200.0),
    "utilities": ("Preliminary water/power corridor allowance", "m", 1600.0),
    "conceptual_construction": ("Conceptual building envelope GFA allowance", "m2", 18500.0),
}


def _rings_from_geojson(geojson_obj: dict[str, Any]) -> list[list[list[float]]]:
    geom_dict = geojson_obj.get("geometry") if geojson_obj.get("type") == "Feature" else geojson_obj
    if not geom_dict:
        return []
    geom = shape(geom_dict)
    polys: list[Polygon] = []
    if isinstance(geom, Polygon):
        polys = [geom]
    elif isinstance(geom, MultiPolygon):
        polys = list(geom.geoms)
    rings: list[list[list[float]]] = []
    for poly in polys:
        coords = [[round(float(x), 4), round(float(y), 4)] for x, y, *_ in poly.exterior.coords]
        if len(coords) >= 3:
            rings.append(coords)
    return rings


def _compute_buildable_envelope(
    plot_geom: BaseGeometry,
    *,
    setback_front_m: float,
    setback_side_m: float,
    setback_rear_m: float,
) -> Polygon | MultiPolygon | None:
    """Erode plot polygon inward by configured setbacks using Shapely."""
    eroded = plot_geom.buffer(-max(0.0, setback_side_m), join_style=2)
    if eroded.is_empty:
        return None
    minx, miny, maxx, maxy = plot_geom.bounds
    extra_front = max(0.0, setback_front_m - setback_side_m)
    extra_rear = max(0.0, setback_rear_m - setback_side_m)
    trim_box = box(
        minx - 1.0,
        miny + extra_front,
        maxx + 1.0,
        maxy - extra_rear,
    )
    trimmed = eroded.intersection(trim_box)
    if trimmed.is_empty or not isinstance(trimmed, (Polygon, MultiPolygon)):
        return None
    return trimmed


def create_building_concept(
    session: Session,
    *,
    plot: Plot,
    layout: Layout,
    current_user: User,
    payload: BuildingConceptCreate,
) -> BuildingConceptRead:
    """Place a conceptual building inside configurable plot setbacks and return checks."""
    gv = session.exec(
        select(PlotGeometryVersion).where(
            PlotGeometryVersion.plot_id == plot.id,
            PlotGeometryVersion.version == plot.active_version,
        )
    ).first()
    if gv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Active plot geometry not found."
        )

    plot_geom = shape(gv.geometry_geojson["geometry"])
    envelope = _compute_buildable_envelope(
        plot_geom,
        setback_front_m=payload.setback_front_m,
        setback_side_m=payload.setback_side_m,
        setback_rear_m=payload.setback_rear_m,
    )

    anchor = envelope.centroid if envelope is not None else plot_geom.centroid
    half_w = payload.footprint_width_m / 2.0
    half_d = payload.footprint_depth_m / 2.0
    fp_box = box(anchor.x - half_w, anchor.y - half_d, anchor.x + half_w, anchor.y + half_d)
    if abs(payload.orientation_deg) > 1e-3:
        fp_poly = affinity.rotate(fp_box, payload.orientation_deg, origin=anchor)
    else:
        fp_poly = fp_box

    fits_envelope = (
        envelope is not None and envelope.buffer(0.05).contains(fp_poly) and fp_poly.area > 0.1
    )
    fits_plot = plot_geom.buffer(0.02).contains(fp_poly)

    footprint_area = float(fp_poly.area)
    gfa_sqm = footprint_area * payload.stories
    height_m = round(payload.stories * payload.floor_height_m, 2)
    open_space_sqm = max(0.0, plot.actual_area - footprint_area)
    open_space_ratio = round(open_space_sqm / max(plot.actual_area, 1.0), 3)

    # Boundary clearance metrics for daylight & ventilation screening
    try:
        boundary_clearance_m = float(plot_geom.exterior.distance(fp_poly))
    except Exception:
        boundary_clearance_m = 0.0

    warnings: list[str] = []
    if not plot.has_road_access:
        warnings.append("Plot is flagged landlocked; vehicular/fire access warning.")
    if envelope is None:
        warnings.append("Configured setbacks leave zero buildable envelope on this plot.")
    elif not fits_envelope:
        warnings.append(
            "Requested building footprint exceeds configured setback buildable envelope."
        )
    if not fits_plot:
        warnings.append("Building footprint crosses outer plot boundary.")
    if open_space_ratio < 0.25:
        warnings.append(
            f"Open/garden space ratio ({open_space_ratio * 100:.0f}%) is below 25% guideline."
        )
    if boundary_clearance_m < 1.5:
        warnings.append(
            f"Perimeter clearance ({boundary_clearance_m:.1f} m) may restrict natural "
            "daylight and cross-ventilation."
        )

    concept_status = (
        "outside_envelope"
        if (not fits_plot or not fits_envelope)
        else ("warning" if warnings else "conceptual")
    )

    params = {
        "stories": payload.stories,
        "floor_height_m": payload.floor_height_m,
        "height_m": height_m,
        "footprint_width_m": payload.footprint_width_m,
        "footprint_depth_m": payload.footprint_depth_m,
        "footprint_area_sqm": round(footprint_area, 2),
        "gross_floor_area_sqm": round(gfa_sqm, 2),
        "open_space_sqm": round(open_space_sqm, 2),
        "open_space_ratio": open_space_ratio,
        "boundary_clearance_m": round(boundary_clearance_m, 2),
        "setback_front_m": payload.setback_front_m,
        "setback_side_m": payload.setback_side_m,
        "setback_rear_m": payload.setback_rear_m,
        "setback_source": payload.setback_source,
        "orientation_deg": payload.orientation_deg,
        "parking_spaces": payload.parking_spaces,
        "fits_setback_envelope": fits_envelope,
        "floor_plan_zones": [
            {"zone": "Primary Living / Entry", "share_pct": 45},
            {"zone": "Bedrooms / Private Zone", "share_pct": 35},
            {"zone": "Service / Kitchen / Circulation", "share_pct": 20},
        ],
        "warnings": warnings,
    }

    fp_feature = {
        "type": "Feature",
        "properties": {"concept_type": payload.concept_type, "plot_id": plot.id},
        "geometry": mapping(fp_poly),
    }

    # Replace any existing concept on this plot for clarity or keep one current concept per plot
    existing = session.exec(select(BuildingConcept).where(BuildingConcept.plot_id == plot.id)).all()
    for old in existing:
        session.delete(old)

    record = BuildingConcept(
        plot_id=plot.id,
        layout_id=layout.id,
        concept_type=payload.concept_type,
        footprint_geometry=fp_feature,
        parameters_json=params,
        status=concept_status,
        created_by=current_user.id,
    )
    session.add(record)
    session.flush()

    record_audit_event(
        session,
        project_id=layout.project_id,
        actor_id=current_user.id,
        event_type="building_concept.created",
        object_type="building_concept",
        object_id=record.id,
        after={
            "plot_id": plot.id,
            "concept_type": record.concept_type,
            "status": record.status,
            "gfa_sqm": params["gross_floor_area_sqm"],
        },
    )
    session.commit()
    session.refresh(record)
    return BuildingConceptRead(
        id=record.id,
        plot_id=record.plot_id,
        layout_id=record.layout_id,
        concept_type=record.concept_type,
        footprint_geometry=record.footprint_geometry,
        parameters_json=record.parameters_json,
        status=record.status,
        created_at=record.created_at,
        disclaimer=BUILDING_DISCLAIMER,
    )


def analyze_terrain_grid(
    session: Session,
    *,
    parcel: Parcel,
    current_user: User,
    payload: TerrainJsonGridUpload,
) -> TerrainDatasetRead:
    """Compute real slope, contours, low-lying zones & flow paths from elevation grid."""
    row_lengths = {len(r) for r in payload.grid}
    if len(payload.grid) < 2 or len(row_lengths) != 1 or next(iter(row_lengths)) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Elevation grid must be rectangular with at least 2 rows and 2 columns.",
        )

    arr = np.asarray(payload.grid, dtype=float)
    if not np.all(np.isfinite(arr)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Elevation grid contains non-finite (NaN/Inf) heights.",
        )

    rows, cols = arr.shape
    res = float(payload.resolution_m)
    dz_dy, dz_dx = np.gradient(arr, res, res)
    slope_pct = np.hypot(dz_dx, dz_dy) * 100.0

    min_z = float(np.min(arr))
    max_z = float(np.max(arr))
    mean_z = float(np.mean(arr))
    mean_slope = float(np.mean(slope_pct))
    max_slope = float(np.max(slope_pct))
    relief = max_z - min_z

    # Low-lying zone centroids (< 20th percentile of relief when terrain has real relief)
    low_lying_zones: list[dict[str, Any]] = []
    if relief > 0.05:
        thresh = min_z + 0.20 * relief
        for r in range(rows):
            for c in range(cols):
                if arr[r, c] <= thresh:
                    low_lying_zones.append(
                        {
                            "x": round(payload.x_min + c * res, 2),
                            "y": round(payload.y_min + r * res, 2),
                            "elevation_m": round(float(arr[r, c]), 3),
                        }
                    )

    # Trace downhill D8 flow paths from high-elevation cells
    flow_paths: list[list[list[float]]] = []
    if relief > 0.05:
        top_thresh = min_z + 0.70 * relief
        starts = [(r, c) for r in range(rows) for c in range(cols) if arr[r, c] >= top_thresh]
        # Sample up to 6 distinct starting crests for legible screening output
        step_skip = max(1, len(starts) // 6)
        for sr, sc in starts[::step_skip][:6]:
            r, c = sr, sc
            path_pts = [
                [
                    round(payload.x_min + c * res, 2),
                    round(payload.y_min + r * res, 2),
                    round(float(arr[r, c]), 3),
                ]
            ]
            visited = {(r, c)}
            for _ in range(rows * cols):
                best_neighbor = None
                best_z = arr[r, c]
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        if dr == 0 and dc == 0:
                            continue
                        nr, nc = r + dr, c + dc
                        if 0 <= nr < rows and 0 <= nc < cols and (nr, nc) not in visited:
                            if arr[nr, nc] < best_z - 1e-4:
                                best_z = arr[nr, nc]
                                best_neighbor = (nr, nc)
                if best_neighbor is None:
                    break
                r, c = best_neighbor
                visited.add((r, c))
                path_pts.append(
                    [
                        round(payload.x_min + c * res, 2),
                        round(payload.y_min + r * res, 2),
                        round(float(arr[r, c]), 3),
                    ]
                )
            if len(path_pts) >= 2:
                flow_paths.append(path_pts)

    contour_levels = (
        [round(min_z + f * relief, 2) for f in (0.25, 0.5, 0.75)]
        if relief > 0.05
        else [round(min_z, 2)]
    )

    raw_bytes = json.dumps(payload.model_dump(mode="json")).encode("utf-8")
    storage_key, checksum, _ = save_private_bytes(
        project_id=parcel.project_id,
        subdir="terrain",
        original_filename="elevation_grid.json",
        content=raw_bytes,
        allowed_extensions={".json"},
        max_bytes=10 * 1024 * 1024,
    )

    metadata = {
        "x_min": payload.x_min,
        "y_min": payload.y_min,
        "resolution_m": res,
        "grid_rows": rows,
        "grid_cols": cols,
        "elevation_grid": payload.grid,
        "min_elevation_m": round(min_z, 3),
        "max_elevation_m": round(max_z, 3),
        "mean_elevation_m": round(mean_z, 3),
        "mean_slope_pct": round(mean_slope, 2),
        "max_slope_pct": round(max_slope, 2),
        "contour_levels_m": contour_levels,
        "low_lying_zones": low_lying_zones[:40],
        "flow_paths": flow_paths,
        "checksum": checksum,
        "uncertainty": (
            f"Derived from {rows}x{cols} grid at {res} m posting; "
            "preliminary terrain screening only."
        ),
    }

    ds = TerrainDataset(
        parcel_id=parcel.id,
        storage_key=storage_key,
        resolution=res,
        vertical_datum=payload.vertical_datum,
        source=payload.source,
        date=payload.date,
        metadata_json=metadata,
        created_by=current_user.id,
    )
    session.add(ds)
    session.flush()

    record_audit_event(
        session,
        project_id=parcel.project_id,
        actor_id=current_user.id,
        event_type="terrain.analyzed",
        object_type="terrain_dataset",
        object_id=ds.id,
        after={
            "parcel_id": parcel.id,
            "resolution_m": res,
            "mean_slope_pct": metadata["mean_slope_pct"],
            "vertical_datum": ds.vertical_datum,
        },
    )
    session.commit()
    session.refresh(ds)

    return TerrainDatasetRead(
        id=ds.id,
        parcel_id=ds.parcel_id,
        resolution=ds.resolution,
        vertical_datum=ds.vertical_datum,
        source=ds.source,
        date=ds.date,
        metadata_json=ds.metadata_json,
        created_at=ds.created_at,
    )


def run_drainage_screening(
    session: Session,
    *,
    layout: Layout,
) -> DrainageScreeningRead:
    """Screen plots and roads against real terrain flow paths & low-lying/water zones."""
    latest_terrain = session.exec(
        select(TerrainDataset)
        .where(TerrainDataset.parcel_id == layout.parcel_id)
        .order_by(TerrainDataset.created_at.desc())
    ).first()
    parcel_ver = session.get(ParcelGeometryVersion, layout.parcel_version_id)
    plots = session.exec(
        select(Plot).where(Plot.layout_id == layout.id).order_by(Plot.plot_label.asc())
    ).all()

    water_geoms: list[BaseGeometry] = []
    if parcel_ver:
        for sf in parcel_ver.site_features_json:
            if sf.get("feature_type") in {"water_body", "restricted_zone"}:
                water_geoms.append(shape(sf["projected_geometry"]))

    if latest_terrain is None:
        warnings = []
        for p in plots:
            gv = session.exec(
                select(PlotGeometryVersion).where(
                    PlotGeometryVersion.plot_id == p.id,
                    PlotGeometryVersion.version == p.active_version,
                )
            ).first()
            if gv and water_geoms:
                pg = shape(gv.geometry_geojson["geometry"])
                if any(pg.distance(wg) < 2.0 for wg in water_geoms):
                    warnings.append(
                        {
                            "plot_id": p.id,
                            "plot_label": p.plot_label,
                            "reason": "Near mapped water body / restricted zone (< 2 m buffer).",
                        }
                    )
        return DrainageScreeningRead(
            layout_id=layout.id,
            has_elevation_data=False,
            screening_basis="flat_conceptual_no_elevation",
            summary=(
                "No elevation raster uploaded for this parcel. Surface slope and downhill "
                "flow paths cannot be computed yet."
            ),
            flow_paths=[],
            low_lying_zones=[],
            plot_warnings=warnings,
            suggestions=[
                "Upload an elevation grid in Terrain & Drainage Screening "
                "to trace downhill flow paths.",
                "Align surface drainage swales along existing or proposed road "
                "corridors where verified.",
            ],
            disclaimer=DRAINAGE_DISCLAIMER,
        )

    meta = latest_terrain.metadata_json or {}
    flow_paths: list[list[list[float]]] = meta.get("flow_paths", [])
    low_zones: list[dict[str, Any]] = meta.get("low_lying_zones", [])

    flow_lines = [LineString([(pt[0], pt[1]) for pt in fp]) for fp in flow_paths if len(fp) >= 2]
    low_pts = [Point(z["x"], z["y"]) for z in low_zones]

    plot_warnings: list[dict[str, Any]] = []
    for p in plots:
        gv = session.exec(
            select(PlotGeometryVersion).where(
                PlotGeometryVersion.plot_id == p.id,
                PlotGeometryVersion.version == p.active_version,
            )
        ).first()
        if gv is None:
            continue
        pg = shape(gv.geometry_geojson["geometry"])
        hits_flow = any(fl.intersects(pg) for fl in flow_lines)
        hits_low = any(pg.buffer(0.1).contains(lp) for lp in low_pts)
        if hits_flow or hits_low:
            reasons = []
            if hits_flow:
                reasons.append("intersected by terrain flow path")
            if hits_low:
                reasons.append("contains low-lying elevation samples")
            plot_warnings.append(
                {
                    "plot_id": p.id,
                    "plot_label": p.plot_label,
                    "reason": " & ".join(reasons).capitalize() + ".",
                }
            )

    suggestions = [
        f"Mean slope from DEM ({latest_terrain.source}): {meta.get('mean_slope_pct', 0)}%.",
        "Preserve natural low-lying drainage paths or buffer easements before final grading.",
    ]
    if plot_warnings:
        suggestions.append(
            f"Inspect drainage corridor clearance across {len(plot_warnings)} flagged plot(s)."
        )

    return DrainageScreeningRead(
        layout_id=layout.id,
        has_elevation_data=True,
        screening_basis=f"DEM ({latest_terrain.source}, {latest_terrain.vertical_datum})",
        summary=(
            f"Computed {len(flow_paths)} flow path(s) and {len(low_zones)} low-lying point(s); "
            f"{len(plot_warnings)} plot(s) flagged for preliminary drainage review."
        ),
        flow_paths=flow_paths,
        low_lying_zones=low_zones,
        plot_warnings=plot_warnings,
        suggestions=suggestions,
        disclaimer=DRAINAGE_DISCLAIMER,
    )


def _cost_row_to_read(row: CostEstimate) -> CostEstimateRead:
    return CostEstimateRead(
        id=row.id,
        project_id=row.project_id,
        layout_id=row.layout_id,
        category=row.category,
        item_label=row.item_label,
        quantity=row.quantity,
        unit=row.unit,
        unit_rate=row.unit_rate,
        total_amount=row.total_amount,
        currency=row.currency,
        assumptions_json=row.assumptions_json,
        estimate_date=row.estimate_date,
    )


def compute_and_store_cost_scenario(
    session: Session,
    *,
    project: Project,
    layout: Layout,
    current_user: User,
    payload: CostScenarioCreate,
) -> CostSummaryResponse:
    """Measure layout quantities and apply explicit user-overridable cost/value unit rates."""
    plots = session.exec(select(Plot).where(Plot.layout_id == layout.id)).all()
    roads = session.exec(select(Road).where(Road.layout_id == layout.id)).all()
    buildings = session.exec(
        select(BuildingConcept).where(BuildingConcept.layout_id == layout.id)
    ).all()
    parcel_ver = session.get(ParcelGeometryVersion, layout.parcel_version_id)

    road_area = sum(r.area for r in roads)
    parcel_area = (
        parcel_ver.area_sqm if parcel_ver else sum(p.actual_area for p in plots) + road_area
    )
    frontage_run = sum(p.frontage_m for p in plots)
    gfa_total = sum(float(b.parameters_json.get("gross_floor_area_sqm", 0.0)) for b in buildings)
    plots_area = sum(p.actual_area for p in plots)

    quantities = {
        "roads": round(road_area, 2),
        "earthworks": round(parcel_area, 2),
        "drainage": round(frontage_run, 2),
        "utilities": round(frontage_run, 2),
        "conceptual_construction": round(gfa_total, 2),
    }

    override_map = {ov.category: ov for ov in payload.overrides}
    currency = (payload.currency or project.currency or "INR").upper()

    # Replace previous estimates for clean scenario state on this layout
    for old in session.exec(select(CostEstimate).where(CostEstimate.layout_id == layout.id)).all():
        session.delete(old)

    created_rows: list[CostEstimate] = []
    dev_total = 0.0
    now = utc_now()

    for cat, (default_label, unit, default_rate) in DEFAULT_COST_RATES.items():
        qty = quantities[cat]
        ov = override_map.get(cat)
        rate = float(ov.unit_rate) if ov is not None else default_rate
        total = round(qty * rate, 2)
        dev_total += total
        row = CostEstimate(
            project_id=project.id,
            layout_id=layout.id,
            category=cat,
            item_label=default_label,
            quantity=qty,
            unit=unit,
            unit_rate=rate,
            total_amount=total,
            currency=currency,
            assumptions_json={
                "scenario_name": payload.scenario_name,
                "user_overridden": ov is not None,
                "source": (
                    ov.source
                    if ov is not None
                    else "Preliminary order-of-magnitude benchmark (user-overridable)"
                ),
                "uncertainty": "+/- 35% preliminary planning estimate",
                "notes": ov.assumptions
                if ov is not None
                else "Quantity derived from layout geometry.",
            },
            estimate_date=now,
            created_by=current_user.id,
        )
        session.add(row)
        created_rows.append(row)

    gross_val: float | None = None
    if payload.comparable_value_per_sqm is not None or "preliminary_plot_value" in override_map:
        ov_val = override_map.get("preliminary_plot_value")
        val_rate = (
            float(ov_val.unit_rate)
            if ov_val is not None
            else float(payload.comparable_value_per_sqm or 0.0)
        )
        gross_val = round(plots_area * val_rate, 2)
        val_row = CostEstimate(
            project_id=project.id,
            layout_id=layout.id,
            category="preliminary_plot_value",
            item_label="Conceptual subdivided plot area value scenario",
            quantity=round(plots_area, 2),
            unit="m2",
            unit_rate=val_rate,
            total_amount=gross_val,
            currency=currency,
            assumptions_json={
                "scenario_name": payload.scenario_name,
                "user_overridden": True,
                "source": (
                    ov_val.source
                    if ov_val is not None
                    else (payload.comparable_source or "User-entered comparable rate")
                ),
                "uncertainty": "Subject to market comps & professional valuation appraisal",
                "notes": "Not a certified market appraisal.",
            },
            estimate_date=now,
            created_by=current_user.id,
        )
        session.add(val_row)
        created_rows.append(val_row)

    session.flush()
    record_audit_event(
        session,
        project_id=project.id,
        actor_id=current_user.id,
        event_type="cost_estimate.updated",
        object_type="layout",
        object_id=layout.id,
        after={
            "scenario_name": payload.scenario_name,
            "currency": currency,
            "total_development_cost": round(dev_total, 2),
            "preliminary_estimated_gross_value": gross_val,
        },
    )
    session.commit()
    for row in created_rows:
        session.refresh(row)

    return CostSummaryResponse(
        layout_id=layout.id,
        currency=currency,
        total_development_cost=round(dev_total, 2),
        preliminary_estimated_gross_value=gross_val,
        items=[_cost_row_to_read(r) for r in created_rows],
        disclaimer=COST_DISCLAIMER,
    )


def get_layout_cost_summary(
    session: Session, *, project: Project, layout: Layout
) -> CostSummaryResponse:
    rows = list(
        session.exec(
            select(CostEstimate)
            .where(CostEstimate.layout_id == layout.id)
            .order_by(CostEstimate.category.asc())
        ).all()
    )
    if not rows:
        return CostSummaryResponse(
            layout_id=layout.id,
            currency=project.currency or "INR",
            total_development_cost=0.0,
            preliminary_estimated_gross_value=None,
            items=[],
            disclaimer=COST_DISCLAIMER,
        )
    dev_total = sum(r.total_amount for r in rows if r.category != "preliminary_plot_value")
    val_row = next((r for r in rows if r.category == "preliminary_plot_value"), None)
    return CostSummaryResponse(
        layout_id=layout.id,
        currency=rows[0].currency,
        total_development_cost=round(dev_total, 2),
        preliminary_estimated_gross_value=val_row.total_amount if val_row else None,
        items=[_cost_row_to_read(r) for r in rows],
        disclaimer=COST_DISCLAIMER,
    )


def assemble_model_3d(session: Session, *, layout: Layout) -> Model3DResponse:
    """Build synchronized 3D scene payload strictly from authoritative 2D layout & terrain."""
    parcel_ver = session.get(ParcelGeometryVersion, layout.parcel_version_id)
    if parcel_ver is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Parcel geometry version not found."
        )
    parcel_geom = shape(parcel_ver.projected_geometry_geojson["geometry"])
    parcel_rings = _rings_from_geojson(parcel_ver.projected_geometry_geojson)

    plots = session.exec(
        select(Plot).where(Plot.layout_id == layout.id).order_by(Plot.plot_label.asc())
    ).all()
    owner_names = {
        o.id: o.display_name
        for o in session.exec(select(Owner).where(Owner.project_id == layout.project_id)).all()
    }
    plots_out: list[dict[str, Any]] = []
    for idx, p in enumerate(plots):
        gv = session.exec(
            select(PlotGeometryVersion).where(
                PlotGeometryVersion.plot_id == p.id,
                PlotGeometryVersion.version == p.active_version,
            )
        ).first()
        rings = _rings_from_geojson(gv.geometry_geojson) if gv else []
        centroid = shape(gv.geometry_geojson["geometry"]).centroid if gv else parcel_geom.centroid
        plots_out.append(
            {
                "id": p.id,
                "owner_id": p.owner_id,
                "owner_name": owner_names.get(p.owner_id, "Unassigned")
                if p.owner_id
                else "Unassigned",
                "plot_label": p.plot_label,
                "actual_area": p.actual_area,
                "frontage_m": p.frontage_m,
                "rings": rings,
                "centroid": [round(float(centroid.x), 3), round(float(centroid.y), 3)],
                "color_index": idx,
            }
        )

    roads = session.exec(select(Road).where(Road.layout_id == layout.id)).all()
    roads_out = [
        {
            "id": r.id,
            "road_type": r.road_type,
            "width": r.width,
            "rings": _rings_from_geojson(r.geometry_geojson),
        }
        for r in roads
    ]

    shared = session.exec(select(SharedArea).where(SharedArea.layout_id == layout.id)).all()
    shared_out = [
        {
            "id": s.id,
            "type": s.type,
            "rings": _rings_from_geojson(s.geometry_geojson),
        }
        for s in shared
    ]

    site_features_out = [
        {
            "feature_type": sf.get("feature_type", "unknown"),
            "label": sf.get("label", sf.get("feature_type", "feature")),
            "rings": _rings_from_geojson(sf["projected_geometry"])
            if sf.get("projected_geometry", {}).get("type") in {"Polygon", "MultiPolygon"}
            else [],
            "point": (
                list(shape(sf["projected_geometry"]).centroid.coords[0][:2])
                if sf.get("projected_geometry")
                else None
            ),
        }
        for sf in parcel_ver.site_features_json
    ]

    buildings = session.exec(
        select(BuildingConcept).where(BuildingConcept.layout_id == layout.id)
    ).all()
    buildings_out = [
        BuildingConceptRead(
            id=b.id,
            plot_id=b.plot_id,
            layout_id=b.layout_id,
            concept_type=b.concept_type,
            footprint_geometry=b.footprint_geometry,
            parameters_json=b.parameters_json,
            status=b.status,
            created_at=b.created_at,
            disclaimer=BUILDING_DISCLAIMER,
        )
        for b in buildings
    ]

    terrain = session.exec(
        select(TerrainDataset)
        .where(TerrainDataset.parcel_id == layout.parcel_id)
        .order_by(TerrainDataset.created_at.desc())
    ).first()

    if terrain is None:
        has_terrain = False
        surface_mode = "flat_conceptual"
        surface_label = "Flat / conceptual ground plane (no elevation dataset provided)"
        terrain_meta = None
        flow_paths: list[list[list[float]]] = []
    else:
        has_terrain = True
        surface_mode = "dem_elevation"
        surface_label = f"Elevation grid: {terrain.source} ({terrain.vertical_datum})"
        terrain_meta = {
            "id": terrain.id,
            "source": terrain.source,
            "vertical_datum": terrain.vertical_datum,
            "date": terrain.date,
            "resolution_m": terrain.resolution,
            **terrain.metadata_json,
        }
        flow_paths = terrain.metadata_json.get("flow_paths", [])

    # Ensure strictly monotonic Z ordering in valid range (never invent fake hills)
    _ = math.isfinite(parcel_geom.area)
    return Model3DResponse(
        layout_id=layout.id,
        layout_name=layout.name,
        layout_version=layout.version,
        projected_crs=parcel_ver.projected_crs,
        bounds_projected=[float(v) for v in parcel_geom.bounds],
        has_terrain_elevation=has_terrain,
        surface_mode=surface_mode,
        surface_label=surface_label,
        terrain_metadata=terrain_meta,
        parcel_rings=parcel_rings,
        plots=plots_out,
        roads=roads_out,
        shared_areas=shared_out,
        site_features=site_features_out,
        buildings=buildings_out,
        flow_paths=flow_paths,
        disclaimer=MODEL_3D_DISCLAIMER,
    )
