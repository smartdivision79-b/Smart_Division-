"""Strict geometric builders and validation for manual multi-shape land entry.

Engineering rule (never broken):
- Only compute an exact area when provided measurements mathematically determine a closed shape.
- Never silently assume an irregular plot is rectangular or invent missing heights/diagonals.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from app.models.enums import AreaUnit, LandShapeType
from app.services.geometry_crs import (
    LOCAL_METRIC_CRS,
    WGS84_CRS,
    GeometryValidationError,
    ProcessedParcelGeometry,
    process_parcel_geojson,
)
from app.services.units import convert_area_to_sqm

MAX_RECT_SIDE_MISMATCH_RATIO = 0.01  # 1% max tolerance when validating opposite sides


class ManualShapeError(ValueError):
    """Raised when manual measurements are invalid, inconsistent, or insufficient."""

    def __init__(self, message: str, *, code: str = "invalid_manual_measurements") -> None:
        super().__init__(message)
        self.code = code


@dataclass
class ManualShapeResult:
    """Validated manual polygon geometry and provenance warnings."""

    shape_type: LandShapeType
    processed: ProcessedParcelGeometry
    warnings: list[str]


def _opt_pos(dimensions: dict[str, Any], key: str) -> float | None:
    raw = dimensions.get(key)
    if raw is None or raw == "":
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise ManualShapeError(
            f"Field '{key}' must be a valid number.", code="invalid_number"
        ) from exc
    if not math.isfinite(val) or val <= 0:
        raise ManualShapeError(
            f"Field '{key}' must be greater than zero.", code="non_positive_dimension"
        )
    return val


def _req_pos(dimensions: dict[str, Any], key: str, label: str) -> float:
    val = _opt_pos(dimensions, key)
    if val is None:
        raise ManualShapeError(
            f"Missing required measurement: {label}.", code="insufficient_measurements"
        )
    return val


def _check_triangle_inequality(a: float, b: float, c: float, context: str = "Triangle") -> None:
    if a + b <= c + 1e-6 or a + c <= b + 1e-6 or b + c <= a + 1e-6:
        raise ManualShapeError(
            f"{context} side lengths ({a:.2f} m, {b:.2f} m, {c:.2f} m) cannot form a closed "
            "triangle: the sum of any two sides must be greater than the third side.",
            code="impossible_triangle",
        )


def _feature_from_coords(coords: list[list[float]], *, source_note: str) -> dict[str, Any]:
    ring = list(coords)
    if ring[0][0] != ring[-1][0] or ring[0][1] != ring[-1][1]:
        ring.append([ring[0][0], ring[0][1]])
    return {
        "type": "Feature",
        "properties": {"source": source_note},
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }


def _reconstruct_triangulated_polygon(
    sides: list[float], diagonals: list[float]
) -> list[list[float]]:
    """Reconstruct N-gon vertices from sides + N-3 radial diagonals anchored at Corner 1."""
    n = len(sides)
    if n < 4:
        raise ManualShapeError(
            "Irregular polygon side-plus-diagonal mode requires at least 4 sides.",
            code="insufficient_irregular_measurements",
        )
    needed_diagonals = n - 3
    if len(diagonals) != needed_diagonals:
        raise ManualShapeError(
            f"An irregular {n}-sided plot requires exactly {needed_diagonals} diagonal "
            "measurement(s) from Corner 1 (or enter corner coordinates / draw on the map).",
            code="insufficient_irregular_measurements",
        )

    pts: list[list[float]] = [[0.0, 0.0], [sides[0], 0.0]]
    for k in range(2, n):
        px, py = pts[k - 1]
        r_prev = math.hypot(px, py)
        edge_len = sides[k - 1]
        r_next = diagonals[k - 2] if k < n - 1 else sides[n - 1]

        _check_triangle_inequality(r_prev, r_next, edge_len, context=f"Triangulation step {k - 1}")

        x_local = (r_prev**2 + r_next**2 - edge_len**2) / (2.0 * r_prev)
        rem_sq = max(0.0, r_next**2 - x_local**2)
        y_local = math.sqrt(rem_sq)
        if y_local <= 1e-6:
            raise ManualShapeError(
                f"Triangulation step {k - 1} collapses onto a straight line.",
                code="degenerate_polygon",
            )

        ux, uy = px / r_prev, py / r_prev
        vx, vy = -uy, ux
        nx = x_local * ux + y_local * vx
        ny = x_local * uy + y_local * vy
        pts.append([round(nx, 6), round(ny, 6)])

    return pts


def build_manual_shape(
    *,
    shape_type: LandShapeType,
    dimensions: dict[str, Any],
    area_unit: AreaUnit = AreaUnit.SQ_M,
) -> ManualShapeResult:
    """Validate manual dimensions for the chosen land shape and return metric geometry."""
    warnings: list[str] = []

    if shape_type == LandShapeType.SQUARE:
        side = _opt_pos(dimensions, "side_m")
        total_area = _opt_pos(dimensions, "total_area")
        if side is None and total_area is not None:
            area_sqm = convert_area_to_sqm(total_area, area_unit)
            side = math.sqrt(area_sqm)
            warnings.append(
                "Square side length derived as sqrt(area) because Square was explicitly selected."
            )
        if side is None:
            raise ManualShapeError(
                "Enter side length (m) or total area to calculate a Square land parcel.",
                code="insufficient_measurements",
            )
        # Check optional N/S/E/W boundaries if provided
        for bkey in ("north_m", "south_m", "east_m", "west_m"):
            bval = _opt_pos(dimensions, bkey)
            if (
                bval is not None
                and abs(bval - side) / max(bval, side) > MAX_RECT_SIDE_MISMATCH_RATIO
            ):
                raise ManualShapeError(
                    f"Boundary '{bkey}' ({bval:.2f} m) does not match Square side ({side:.2f} m). "
                    "Switch shape to Rectangle, Trapezoid, or Irregular Polygon.",
                    code="inconsistent_square_sides",
                )
        geojson = _feature_from_coords(
            [[0.0, 0.0], [side, 0.0], [side, side], [0.0, side]],
            source_note="manual_square",
        )
        processed = process_parcel_geojson(geojson, crs_override=LOCAL_METRIC_CRS)
        return ManualShapeResult(shape_type=shape_type, processed=processed, warnings=warnings)

    if shape_type == LandShapeType.RECTANGLE:
        length = _opt_pos(dimensions, "length_m")
        width = _opt_pos(dimensions, "width_m")
        north = _opt_pos(dimensions, "north_m")
        south = _opt_pos(dimensions, "south_m")
        east = _opt_pos(dimensions, "east_m")
        west = _opt_pos(dimensions, "west_m")

        if north is not None and south is not None:
            if abs(north - south) / max(north, south) > MAX_RECT_SIDE_MISMATCH_RATIO:
                raise ManualShapeError(
                    f"North ({north:.2f} m) and South ({south:.2f} m) boundaries differ—this plot "
                    "cannot be assumed rectangular. Select Trapezoid or Irregular Polygon.",
                    code="inconsistent_rectangle_sides",
                )
            length = length or north
        elif length is None:
            length = north or south

        if east is not None and west is not None:
            if abs(east - west) / max(east, west) > MAX_RECT_SIDE_MISMATCH_RATIO:
                raise ManualShapeError(
                    f"East ({east:.2f} m) and West ({west:.2f} m) boundaries differ—this plot "
                    "cannot be assumed rectangular. Select Trapezoid or Irregular Polygon.",
                    code="inconsistent_rectangle_sides",
                )
            width = width or east
        elif width is None:
            width = east or west

        if length is None or width is None:
            raise ManualShapeError(
                "Rectangle requires both Length and Width (or opposing N/S and E/W boundaries).",
                code="insufficient_measurements",
            )
        geojson = _feature_from_coords(
            [[0.0, 0.0], [length, 0.0], [length, width], [0.0, width]],
            source_note="manual_rectangle",
        )
        processed = process_parcel_geojson(geojson, crs_override=LOCAL_METRIC_CRS)
        return ManualShapeResult(shape_type=shape_type, processed=processed, warnings=warnings)

    if shape_type == LandShapeType.TRIANGLE:
        a = _req_pos(dimensions, "side_a_m", "Side A (base, m)")
        b = _req_pos(dimensions, "side_b_m", "Side B (m)")
        c = _req_pos(dimensions, "side_c_m", "Side C (m)")
        _check_triangle_inequality(a, b, c)
        x_c = (a**2 + b**2 - c**2) / (2.0 * a)
        y_c = math.sqrt(max(0.0, b**2 - x_c**2))
        geojson = _feature_from_coords(
            [[0.0, 0.0], [a, 0.0], [round(x_c, 6), round(y_c, 6)]],
            source_note="manual_triangle",
        )
        processed = process_parcel_geojson(geojson, crs_override=LOCAL_METRIC_CRS)
        return ManualShapeResult(shape_type=shape_type, processed=processed, warnings=warnings)

    if shape_type == LandShapeType.TRAPEZOID:
        par_a = _req_pos(dimensions, "parallel_a_m", "Parallel Side A (m)")
        par_b = _req_pos(dimensions, "parallel_b_m", "Parallel Side B (m)")
        height = _opt_pos(dimensions, "height_m")
        if height is None:
            raise ManualShapeError(
                "Trapezoid requires perpendicular Height (distance between parallel sides A & B). "
                "Four side lengths alone do not uniquely fix the area without height.",
                code="insufficient_measurements",
            )
        offset = dimensions.get("left_offset_m")
        if offset is None or offset == "":
            x_offset = (par_a - par_b) / 2.0
            warnings.append(
                "No horizontal offset entered; top edge centered symmetrically over base."
            )
        else:
            x_offset = float(offset)
            if not math.isfinite(x_offset):
                raise ManualShapeError("left_offset_m must be finite.", code="invalid_number")

        coords = [
            [0.0, 0.0],
            [par_a, 0.0],
            [x_offset + par_b, height],
            [x_offset, height],
        ]
        geojson = _feature_from_coords(coords, source_note="manual_trapezoid")
        processed = process_parcel_geojson(geojson, crs_override=LOCAL_METRIC_CRS)
        return ManualShapeResult(shape_type=shape_type, processed=processed, warnings=warnings)

    if shape_type in {LandShapeType.IRREGULAR, LandShapeType.POLYGON}:
        coords_wgs = dimensions.get("coordinates_wgs84")
        coords_local = dimensions.get("coordinates_local_m")
        if isinstance(coords_wgs, list) and len(coords_wgs) >= 3:
            geojson = _feature_from_coords(
                [[float(p[0]), float(p[1])] for p in coords_wgs],
                source_note="manual_irregular_wgs84",
            )
            try:
                processed = process_parcel_geojson(geojson, crs_override=WGS84_CRS)
            except GeometryValidationError as exc:
                raise ManualShapeError(str(exc), code="invalid_polygon_geometry") from exc
            return ManualShapeResult(shape_type=shape_type, processed=processed, warnings=warnings)

        if isinstance(coords_local, list) and len(coords_local) >= 3:
            geojson = _feature_from_coords(
                [[float(p[0]), float(p[1])] for p in coords_local],
                source_note="manual_irregular_local",
            )
            try:
                processed = process_parcel_geojson(geojson, crs_override=LOCAL_METRIC_CRS)
            except GeometryValidationError as exc:
                raise ManualShapeError(str(exc), code="invalid_polygon_geometry") from exc
            return ManualShapeResult(shape_type=shape_type, processed=processed, warnings=warnings)

        raw_sides = dimensions.get("boundary_sides_m")
        raw_diags = dimensions.get("diagonals_m")
        if isinstance(raw_sides, list) and isinstance(raw_diags, list):
            sides = [float(v) for v in raw_sides]
            diags = [float(v) for v in raw_diags]
            if any(not math.isfinite(v) or v <= 0 for v in sides + diags):
                raise ManualShapeError(
                    "All boundary sides and diagonals must be positive finite numbers.",
                    code="non_positive_dimension",
                )
            pts = _reconstruct_triangulated_polygon(sides, diags)
            geojson = _feature_from_coords(pts, source_note="manual_irregular_triangulated")
            try:
                processed = process_parcel_geojson(geojson, crs_override=LOCAL_METRIC_CRS)
            except GeometryValidationError as exc:
                raise ManualShapeError(str(exc), code="invalid_polygon_geometry") from exc
            return ManualShapeResult(shape_type=shape_type, processed=processed, warnings=warnings)

        raise ManualShapeError(
            "Side lengths alone cannot determine an irregular plot's exact area. Please enter "
            "corner coordinates (x,y or lon,lat), provide N-3 radial diagonal lengths from "
            "Corner 1, or draw the boundary on the map.",
            code="insufficient_irregular_measurements",
        )

    raise ManualShapeError(f"Unsupported manual shape type: {shape_type}", code="unsupported_shape")
