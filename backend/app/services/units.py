"""Canonical metric and Indian/imperial land unit conversion helpers."""

import math

from app.models.enums import AreaUnit

SQ_FT_TO_SQ_M = 0.3048 * 0.3048  # Exact international foot squared (0.09290304 m2)
SQ_YD_TO_SQ_M = 0.9144 * 0.9144  # Exact yard squared (0.83612736 m2)
ACRE_TO_SQ_M = 43_560.0 * SQ_FT_TO_SQ_M  # Exact international acre (4046.8564224 m2)
CENT_TO_SQ_M = ACRE_TO_SQ_M / 100.0  # 1 acre = 100 cents (40.468564224 m2)
HECTARE_TO_SQ_M = 10_000.0


def convert_area_to_sqm(value: float, unit: AreaUnit) -> float:
    """Convert a positive finite area value into canonical square metres."""
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Area value must be a finite number greater than zero.")

    if unit == AreaUnit.SQ_M:
        return value
    if unit == AreaUnit.HECTARE:
        return value * HECTARE_TO_SQ_M
    if unit == AreaUnit.SQ_FT:
        return value * SQ_FT_TO_SQ_M
    if unit == AreaUnit.SQ_YD:
        return value * SQ_YD_TO_SQ_M
    if unit == AreaUnit.ACRE:
        return value * ACRE_TO_SQ_M
    if unit == AreaUnit.CENT:
        return value * CENT_TO_SQ_M
    raise ValueError(f"Unsupported area unit: {unit}")


def convert_sqm_to_all_units(area_sqm: float) -> dict[str, float]:
    """Return all supported Indian and international representations for a metric area."""
    if not math.isfinite(area_sqm) or area_sqm < 0:
        raise ValueError("Square-metre area must be finite and non-negative.")

    return {
        "m2": round(area_sqm, 4),
        "hectare": round(area_sqm / HECTARE_TO_SQ_M, 6),
        "sqft": round(area_sqm / SQ_FT_TO_SQ_M, 2),
        "sqyd": round(area_sqm / SQ_YD_TO_SQ_M, 2),
        "acre": round(area_sqm / ACRE_TO_SQ_M, 4),
        "cent": round(area_sqm / CENT_TO_SQ_M, 2),
    }
