"""CRS-aware GeoJSON parsing, projection, metric calculation, and validation."""

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from pyproj import CRS, Transformer
from pyproj.exceptions import CRSError
from shapely import transform as shapely_coord_transform
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.validation import explain_validity

from app.models.enums import SiteFeatureType, ValidationStatus

LOCAL_METRIC_CRS = "LOCAL:METRIC"
WGS84_CRS = "EPSG:4326"
MIN_PARCEL_AREA_SQM = 1.0


class GeometryValidationError(ValueError):
    """Raised when GeoJSON structure, CRS, coordinates, or topology is invalid."""


@dataclass
class ProcessedParcelGeometry:
    """Validated parcel geometry in source, projected metric, and display WGS84 forms."""

    source_crs: str
    projected_crs: str
    source_geojson: dict[str, Any]
    projected_geojson: dict[str, Any]
    display_wgs84_geojson: dict[str, Any] | None
    area_sqm: float
    perimeter_m: float
    edge_lengths_m: list[float]
    bounds_projected: list[float]
    centroid_projected: list[float]
    has_holes: bool
    validation_status: ValidationStatus
    validation_details: list[dict[str, Any]]


def _assert_finite_coords(coords: Any) -> None:
    if isinstance(coords, (list, tuple)):
        if coords and isinstance(coords[0], (int, float)):
            if len(coords) < 2:
                raise GeometryValidationError("Coordinate must have at least [x, y].")
            for num in coords[:2]:
                if not isinstance(num, (int, float)) or not math.isfinite(num):
                    raise GeometryValidationError("Coordinates contain non-finite NaN/Inf values.")
        else:
            for item in coords:
                _assert_finite_coords(item)


def _check_ring_closures(raw_geom: dict[str, Any]) -> None:
    gtype = raw_geom.get("type")
    coords = raw_geom.get("coordinates")
    if not isinstance(coords, list) or not coords:
        raise GeometryValidationError("GeoJSON geometry coordinates cannot be empty.")

    _assert_finite_coords(coords)

    rings_to_check: list[list[Any]] = []
    if gtype == "Polygon":
        rings_to_check = coords
    elif gtype == "MultiPolygon":
        for poly in coords:
            if not isinstance(poly, list) or not poly:
                raise GeometryValidationError("MultiPolygon part cannot be empty.")
            rings_to_check.extend(poly)

    for ring in rings_to_check:
        if not isinstance(ring, list) or len(ring) < 4:
            raise GeometryValidationError(
                "Each polygon ring must have at least 4 coordinates (closed loop)."
            )
        first, last = ring[0], ring[-1]
        if first[0] != last[0] or first[1] != last[1]:
            raise GeometryValidationError(
                "Polygon ring is not closed (first coordinate must equal last coordinate)."
            )


def _extract_geojson_crs_hint(geojson: dict[str, Any]) -> str | None:
    crs_block = geojson.get("crs")
    if isinstance(crs_block, dict):
        props = crs_block.get("properties")
        if isinstance(props, dict) and isinstance(props.get("name"), str):
            name = props["name"].strip()
            if "CRS84" in name.upper():
                return WGS84_CRS
            return name
    return None


def _extract_parcel_shapes(geojson: dict[str, Any]) -> list[Polygon | MultiPolygon]:
    if not isinstance(geojson, dict):
        raise GeometryValidationError("GeoJSON payload must be a JSON object.")

    gtype = geojson.get("type")
    if gtype == "FeatureCollection":
        features = geojson.get("features")
        if not isinstance(features, list) or not features:
            raise GeometryValidationError("FeatureCollection contains no features.")
        geoms: list[Polygon | MultiPolygon] = []
        for feat in features:
            if not isinstance(feat, dict) or feat.get("type") != "Feature":
                raise GeometryValidationError("FeatureCollection contains an invalid Feature item.")
            geom_dict = feat.get("geometry")
            if not isinstance(geom_dict, dict):
                raise GeometryValidationError("Feature is missing a valid geometry object.")
            geoms.extend(_extract_parcel_shapes(geom_dict))
        return geoms

    if gtype == "Feature":
        geom_dict = geojson.get("geometry")
        if not isinstance(geom_dict, dict):
            raise GeometryValidationError("GeoJSON Feature has no geometry.")
        return _extract_parcel_shapes(geom_dict)

    if gtype not in {"Polygon", "MultiPolygon"}:
        raise GeometryValidationError(
            f"Unsupported parcel geometry type '{gtype}'. "
            "Parcel boundary must be Polygon or MultiPolygon."
        )

    _check_ring_closures(geojson)
    try:
        geom = shape(geojson)
    except Exception as exc:
        raise GeometryValidationError(f"Malformed GeoJSON geometry: {exc}") from exc

    if geom.is_empty or not isinstance(geom, (Polygon, MultiPolygon)):
        raise GeometryValidationError("Parcel geometry is empty or not polygonal.")

    if not geom.is_valid:
        reason = explain_validity(geom)
        raise GeometryValidationError(
            f"Parcel geometry failed topology check (e.g., self-intersection): {reason}"
        )

    return [geom]


def _select_utm_epsg_from_lon_lat(lon: float, lat: float) -> str:
    zone = int((lon + 180.0) // 6.0) + 1
    zone = max(1, min(60, zone))
    epsg_code = (32600 if lat >= 0 else 32700) + zone
    return f"EPSG:{epsg_code}"


def _validate_geographic_bounds(geom: BaseGeometry) -> None:
    minx, miny, maxx, maxy = geom.bounds
    if minx < -180.0 or maxx > 180.0 or miny < -90.0 or maxy > 90.0:
        raise GeometryValidationError(
            f"Coordinates [{minx:.4f}, {miny:.4f}, {maxx:.4f}, {maxy:.4f}] are out of valid "
            "longitude/latitude range [-180..180, -90..90] for EPSG:4326. "
            "Check axis order or specify the projected CRS (e.g., EPSG:32643 or LOCAL:METRIC)."
        )


def _compute_edge_lengths(geom: Polygon | MultiPolygon) -> list[float]:
    polys = [geom] if isinstance(geom, Polygon) else list(geom.geoms)
    lengths: list[float] = []
    for poly in polys:
        coords = list(poly.exterior.coords)
        for i in range(len(coords) - 1):
            dx = coords[i + 1][0] - coords[i][0]
            dy = coords[i + 1][1] - coords[i][1]
            lengths.append(math.hypot(dx, dy))
    return lengths


def _reproject_geom(geom: BaseGeometry, transformer: Transformer) -> BaseGeometry:
    """Transform geometry coordinates cleanly using Shapely 2.x vectorized transform."""

    def _fn(coords: np.ndarray) -> np.ndarray:
        x_out, y_out = transformer.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([x_out, y_out])

    return shapely_coord_transform(geom, _fn)


def _resolve_projection(
    geom: Polygon | MultiPolygon,
    declared_crs: str,
) -> tuple[str, str, Polygon | MultiPolygon, dict[str, Any] | None, list[dict[str, Any]]]:
    checks: list[dict[str, Any]] = []
    cleaned_crs = declared_crs.strip().upper()
    if cleaned_crs in {"", "UNKNOWN"}:
        raise GeometryValidationError(
            "Coordinate reference system (CRS) must be explicitly specified "
            "(e.g., EPSG:4326, EPSG:32643, or LOCAL:METRIC)."
        )

    if cleaned_crs in {LOCAL_METRIC_CRS, "LOCAL_METRIC"}:
        checks.append(
            {
                "check": "crs_projection",
                "status": "pass",
                "message": "Using synthetic local planar metre coordinates (LOCAL:METRIC).",
            }
        )
        return LOCAL_METRIC_CRS, LOCAL_METRIC_CRS, geom, None, checks

    if cleaned_crs in {"OGC:CRS84", "CRS84"}:
        cleaned_crs = WGS84_CRS

    try:
        src_crs_obj = CRS.from_user_input(cleaned_crs)
    except CRSError as exc:
        raise GeometryValidationError(f"Unrecognized CRS '{declared_crs}': {exc}") from exc

    canonical_src = (
        f"EPSG:{src_crs_obj.to_epsg()}" if src_crs_obj.to_epsg() else src_crs_obj.to_string()
    )

    if src_crs_obj.is_geographic:
        _validate_geographic_bounds(geom)
        centroid = geom.centroid
        target_utm = _select_utm_epsg_from_lon_lat(centroid.x, centroid.y)
        to_utm = Transformer.from_crs(src_crs_obj, CRS.from_user_input(target_utm), always_xy=True)
        proj_geom = _reproject_geom(geom, to_utm)

        to_wgs = Transformer.from_crs(src_crs_obj, CRS.from_user_input(WGS84_CRS), always_xy=True)
        wgs_geom = _reproject_geom(geom, to_wgs)

        checks.append(
            {
                "check": "crs_projection",
                "status": "pass",
                "message": (
                    f"Transformed geographic {canonical_src} to projected {target_utm} "
                    "before calculating square metres and perimeter."
                ),
            }
        )
        return (
            canonical_src,
            target_utm,
            proj_geom,  # type: ignore[return-value]
            {"type": "Feature", "properties": {}, "geometry": mapping(wgs_geom)},
            checks,
        )

    if not src_crs_obj.is_projected:
        raise GeometryValidationError(f"CRS '{canonical_src}' is neither geographic nor projected.")

    # Reject Web Mercator for direct area measurement; reproject to local UTM instead
    if canonical_src == "EPSG:3857":
        to_wgs = Transformer.from_crs(src_crs_obj, CRS.from_user_input(WGS84_CRS), always_xy=True)
        wgs_geom = _reproject_geom(geom, to_wgs)
        _validate_geographic_bounds(wgs_geom)
        centroid = wgs_geom.centroid
        target_utm = _select_utm_epsg_from_lon_lat(centroid.x, centroid.y)
        to_utm = Transformer.from_crs(
            CRS.from_user_input(WGS84_CRS), CRS.from_user_input(target_utm), always_xy=True
        )
        proj_geom = _reproject_geom(wgs_geom, to_utm)
        checks.append(
            {
                "check": "crs_projection",
                "status": "review_required",
                "message": (
                    f"Input EPSG:3857 (Web Mercator) distorts area; reprojected to {target_utm} "
                    "for metric area calculation."
                ),
            }
        )
        return (
            canonical_src,
            target_utm,
            proj_geom,  # type: ignore[return-value]
            {"type": "Feature", "properties": {}, "geometry": mapping(wgs_geom)},
            checks,
        )

    axis_unit = (src_crs_obj.axis_info[0].unit_name or "").lower()
    if "metre" not in axis_unit and "meter" not in axis_unit:
        raise GeometryValidationError(
            f"Projected CRS '{canonical_src}' uses unsupported axis unit '{axis_unit}'. "
            "Use a metre-based projected CRS or WGS84 (EPSG:4326)."
        )

    to_wgs = Transformer.from_crs(src_crs_obj, CRS.from_user_input(WGS84_CRS), always_xy=True)
    wgs_geom = _reproject_geom(geom, to_wgs)
    checks.append(
        {
            "check": "crs_projection",
            "status": "pass",
            "message": f"Measured directly in projected metre-based CRS {canonical_src}.",
        }
    )
    return (
        canonical_src,
        canonical_src,
        geom,
        {"type": "Feature", "properties": {}, "geometry": mapping(wgs_geom)},
        checks,
    )


def process_parcel_geojson(
    raw_geojson: dict[str, Any],
    *,
    crs_override: str | None = None,
) -> ProcessedParcelGeometry:
    """Validate GeoJSON parcel boundary, reproject to metres, and compute exact metrics."""
    shapes = _extract_parcel_shapes(raw_geojson)
    combined = shapes[0] if len(shapes) == 1 else unary_union(shapes)
    if not isinstance(combined, (Polygon, MultiPolygon)) or combined.is_empty:
        raise GeometryValidationError("Combined parcel geometry is empty or invalid.")

    if not combined.is_valid:
        raise GeometryValidationError(f"Parcel boundary is invalid: {explain_validity(combined)}")

    cleaned_override = crs_override.strip() if isinstance(crs_override, str) else ""
    if cleaned_override.upper() == "AUTO":
        cleaned_override = ""
    declared_crs = cleaned_override or _extract_geojson_crs_hint(raw_geojson) or WGS84_CRS
    source_crs, projected_crs, proj_geom, wgs_feature, checks = _resolve_projection(
        combined, declared_crs
    )

    if not proj_geom.is_valid:
        raise GeometryValidationError(
            f"Projected parcel geometry is invalid: {explain_validity(proj_geom)}"
        )

    area_sqm = float(proj_geom.area)
    perimeter_m = float(proj_geom.length)
    if not math.isfinite(area_sqm) or area_sqm < MIN_PARCEL_AREA_SQM:
        raise GeometryValidationError(f"Parcel area ({area_sqm:.4f} m²) is too small or zero.")

    polys = [proj_geom] if isinstance(proj_geom, Polygon) else list(proj_geom.geoms)
    has_holes = any(len(poly.interiors) > 0 for poly in polys)
    edge_lengths = _compute_edge_lengths(proj_geom)
    centroid = proj_geom.centroid
    bounds = [float(v) for v in proj_geom.bounds]

    checks.append(
        {
            "check": "topology_validity",
            "status": "pass",
            "message": (
                f"Valid {proj_geom.geom_type} geometry ({len(polys)} part(s), holes={has_holes})."
            ),
        }
    )
    checks.append(
        {
            "check": "metric_measurements",
            "status": "pass",
            "message": f"Area = {area_sqm:.2f} m², perimeter = {perimeter_m:.2f} m.",
        }
    )

    overall_status = (
        ValidationStatus.REVIEW_REQUIRED
        if any(c["status"] == "review_required" for c in checks)
        else ValidationStatus.VALID
    )

    return ProcessedParcelGeometry(
        source_crs=source_crs,
        projected_crs=projected_crs,
        source_geojson={"type": "Feature", "properties": {}, "geometry": mapping(combined)},
        projected_geojson={
            "type": "Feature",
            "properties": {"crs": projected_crs},
            "geometry": mapping(proj_geom),
        },
        display_wgs84_geojson=wgs_feature,
        area_sqm=area_sqm,
        perimeter_m=perimeter_m,
        edge_lengths_m=edge_lengths,
        bounds_projected=bounds,
        centroid_projected=[float(centroid.x), float(centroid.y)],
        has_holes=has_holes,
        validation_status=overall_status,
        validation_details=checks,
    )


def build_synthetic_rectangle_geojson(length_m: float, width_m: float) -> dict[str, Any]:
    """Build a local-metre rectangular polygon GeoJSON for manual early-planning preview."""
    return {
        "type": "Feature",
        "properties": {"source": "manual_dimensions_preview"},
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [
                    [0.0, 0.0],
                    [float(length_m), 0.0],
                    [float(length_m), float(width_m)],
                    [0.0, float(width_m)],
                    [0.0, 0.0],
                ]
            ],
        },
    }


def validate_and_measure_site_features(
    *,
    parcel_projected_geojson: dict[str, Any],
    parcel_source_crs: str,
    parcel_projected_crs: str,
    features: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate site features (roads, buildings, trees, water, easements) against the parcel."""
    parcel_geom = shape(parcel_projected_geojson["geometry"])
    processed_features: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    for idx, feat in enumerate(features):
        ftype_raw = feat.get("feature_type")
        try:
            ftype = SiteFeatureType(ftype_raw)
        except ValueError as exc:
            raise GeometryValidationError(f"Invalid site feature_type '{ftype_raw}'.") from exc

        label = str(feat.get("label") or f"{ftype.value}_{idx + 1}").strip()
        raw_geom = feat.get("geometry")
        if not isinstance(raw_geom, dict):
            raise GeometryValidationError(f"Site feature '{label}' is missing geometry.")

        if raw_geom.get("type") == "Feature":
            raw_geom = raw_geom.get("geometry")
        if not isinstance(raw_geom, dict) or raw_geom.get("type") not in {
            "Polygon",
            "MultiPolygon",
            "LineString",
            "MultiLineString",
            "Point",
        }:
            raise GeometryValidationError(
                f"Site feature '{label}' must be Polygon, LineString, or Point."
            )

        _assert_finite_coords(raw_geom.get("coordinates"))
        if raw_geom.get("type") in {"Polygon", "MultiPolygon"}:
            _check_ring_closures(raw_geom)

        geom = shape(raw_geom)
        if geom.is_empty or not geom.is_valid:
            raise GeometryValidationError(
                f"Site feature '{label}' geometry is invalid: {explain_validity(geom)}"
            )

        feat_crs = str(feat.get("crs") or parcel_source_crs).strip().upper()
        if feat_crs != parcel_projected_crs:
            if parcel_projected_crs == LOCAL_METRIC_CRS or feat_crs == LOCAL_METRIC_CRS:
                if feat_crs != parcel_projected_crs:
                    raise GeometryValidationError(
                        f"Site feature '{label}' CRS '{feat_crs}' does not match "
                        f"parcel CRS '{parcel_projected_crs}'."
                    )
                proj_feat_geom = geom
            else:
                src_obj = CRS.from_user_input("EPSG:4326" if feat_crs == "CRS84" else feat_crs)
                dst_obj = CRS.from_user_input(parcel_projected_crs)
                transformer = Transformer.from_crs(src_obj, dst_obj, always_xy=True)
                proj_feat_geom = _reproject_geom(geom, transformer)
        else:
            proj_feat_geom = geom

        if parcel_projected_crs == LOCAL_METRIC_CRS:
            wgs_feat_geom = None
        else:
            to_wgs = Transformer.from_crs(
                CRS.from_user_input(parcel_projected_crs),
                CRS.from_user_input(WGS84_CRS),
                always_xy=True,
            )
            wgs_feat_geom = mapping(_reproject_geom(proj_feat_geom, to_wgs))

        area_sqm = float(proj_feat_geom.area) if proj_feat_geom.area > 0 else 0.0
        length_m = float(proj_feat_geom.length) if proj_feat_geom.length > 0 else 0.0
        inside_parcel = bool(parcel_geom.buffer(0.05).contains(proj_feat_geom))
        if not inside_parcel:
            warnings.append(
                {
                    "check": "site_feature_boundary",
                    "status": "review_required",
                    "message": (
                        f"Site feature '{label}' ({ftype.value}) extends outside "
                        "the parcel boundary."
                    ),
                }
            )

        processed_features.append(
            {
                "id": str(feat.get("id") or f"sf-{idx + 1}"),
                "feature_type": ftype.value,
                "label": label,
                "notes": str(feat.get("notes") or "").strip(),
                "projected_geometry": mapping(proj_feat_geom),
                "display_wgs84_geometry": wgs_feat_geom,
                "area_sqm": area_sqm,
                "length_m": length_m,
                "inside_parcel": inside_parcel,
            }
        )

    return processed_features, warnings
