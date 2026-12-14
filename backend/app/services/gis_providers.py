"""Modular GIS tile providers, geocoding, street-view checks & cadastral boundary status.

Security & honesty guarantees:
- API keys remain strictly on the server (settings); frontend only receives safe public endpoints
  or backend proxy routes (`/gis/tiles/...`, `/gis/streetview/image`).
- Never claims paid/government/street-view layers are active unless configured and responsive.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import Settings, settings
from app.schemas.gis import (
    CadastralCapabilities,
    GeocodedLocation,
    GisLayerSpec,
    GisProvidersResponse,
    StreetViewCapabilities,
    StreetViewStatusResponse,
)

STREET_VIEW_DISCLAIMER = (
    "Street-level imagery is for visual context only and does NOT prove land ownership, "
    "legal boundaries, right of access, or current ground conditions."
)

GENERAL_GIS_DISCLAIMER = (
    "Map tiles, terrain, and geocoded names provide spatial reference only. "
    "They are not official cadastral surveys, legal land-use zones, or statutory approvals."
)

# Simple in-memory throttle + TTL cache for respectful Nominatim & geocoder usage
_LAST_NOMINATIM_CALL = 0.0
_NOMINATIM_LOCK = asyncio.Lock()
_GEOCODE_CACHE: dict[str, tuple[float, list[GeocodedLocation]]] = {}
_GOOGLE_TILE_SESSIONS: dict[str, tuple[float, str]] = {}
_TILE_CACHE: dict[str, tuple[float, bytes, str]] = {}
CACHE_TTL_SECONDS = 600.0
TILE_CACHE_TTL_SECONDS = 86400.0
MAX_TILE_CACHE_ENTRIES = 512


def _active_geocoder_name(cfg: Settings = settings) -> str:
    pref = cfg.geocoding_provider.strip().lower()
    if pref == "google" and cfg.google_maps_api_key.strip():
        return "google"
    if pref == "maptiler" and cfg.maptiler_api_key.strip():
        return "maptiler"
    return "nominatim"


def build_gis_capabilities(cfg: Settings = settings) -> GisProvidersResponse:
    """Assemble live map layer specs and integration statuses without leaking API keys."""
    has_google = bool(cfg.google_maps_api_key.strip())
    has_maptiler = bool(cfg.maptiler_api_key.strip())
    has_arcgis = bool(cfg.arcgis_api_key.strip())
    has_bhuvan = bool(cfg.bhuvan_wms_url.strip())
    has_cadastral = bool(cfg.cadastral_wms_url.strip() or (has_bhuvan and cfg.bhuvan_token.strip()))
    has_hazard = bool(cfg.hazard_wms_url.strip())

    # Satellite base layer selection (proxy route hides server keys)
    if has_google:
        sat_layer = GisLayerSpec(
            id="satellite",
            name="Satellite Imagery (Google)",
            category="base",
            status="available",
            provider_name="Google Map Tiles API",
            tile_url="/gis/tiles/satellite_google/{z}/{x}/{y}",
            attribution="Map data © Google",
            max_zoom=21,
            dataset_source="Google Maps Platform",
            limitations="Imagery capture dates vary; use only as visual drafting aid.",
        )
    elif has_maptiler:
        sat_layer = GisLayerSpec(
            id="satellite",
            name="Satellite Imagery (MapTiler)",
            category="base",
            status="available",
            provider_name="MapTiler Satellite",
            tile_url="/gis/tiles/satellite_maptiler/{z}/{x}/{y}",
            attribution="© MapTiler © OpenStreetMap contributors",
            max_zoom=20,
            dataset_source="MapTiler Satellite Cloud",
            limitations="Resolution varies in remote rural tracts.",
        )
    else:
        sat_layer = GisLayerSpec(
            id="satellite",
            name="Satellite Imagery (Esri World Imagery)",
            category="base",
            status="available" if has_arcgis else "available_dev_tier",
            provider_name="ArcGIS / Esri World Imagery",
            tile_url="/gis/tiles/satellite_esri/{z}/{x}/{y}"
            if has_arcgis
            else "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            attribution="Tiles © Esri — Maxar, Earthstar Geographics, GIS User Community",
            max_zoom=19,
            dataset_source="Esri World Imagery",
            limitations=(
                "Esri ArcGIS key active."
                if has_arcgis
                else "Dev/low-volume attribution only; commercial use requires ARCGIS_API_KEY "
                "or GOOGLE_MAPS_API_KEY."
            ),
        )

    # Hybrid satellite (satellite + reference roads/places)
    hybrid_overlay = (
        "/gis/tiles/esri_reference_labels/{z}/{x}/{y}"
        if has_arcgis
        else "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"
    )
    hybrid_layer = GisLayerSpec(
        id="hybrid",
        name="Hybrid Satellite (Imagery + Place Labels)",
        category="base",
        status="available" if (has_google or has_maptiler or has_arcgis) else "available_dev_tier",
        provider_name=f"{sat_layer.provider_name} + Reference Labels",
        tile_url="/gis/tiles/hybrid_google/{z}/{x}/{y}" if has_google else sat_layer.tile_url,
        overlay_url=None if has_google else hybrid_overlay,
        attribution=f"{sat_layer.attribution} | Labels © Esri",
        max_zoom=19,
        dataset_source=sat_layer.dataset_source,
        limitations="Reference place labels may omit narrow rural tracks or local field names.",
    )

    # Street map (proxy public OSM/Topo requests so compliant User-Agent & cache headers apply)
    is_default_osm = "tile.openstreetmap.org" in cfg.osm_tile_url
    street_layer = GisLayerSpec(
        id="street",
        name="Street Map",
        category="base",
        status="available" if has_maptiler or not is_default_osm else "available_dev_tier",
        provider_name="MapTiler Streets" if has_maptiler else "OpenStreetMap (Cached Proxy)",
        tile_url=(
            "/gis/tiles/street_maptiler/{z}/{x}/{y}"
            if has_maptiler
            else "/gis/tiles/street_osm/{z}/{x}/{y}"
        ),
        attribution="© OpenStreetMap contributors" + (" © MapTiler" if has_maptiler else ""),
        max_zoom=19,
        dataset_source="OpenStreetMap",
        limitations=(
            "Proxied & cached OpenStreetMap tiles for light dev/planning use per OSM usage policy; "
            "set MAPTILER_API_KEY or commercial OSM_TILE_URL for high production traffic."
            if is_default_osm and not has_maptiler
            else "Crowd-mapped street coverage; minor farm tracks may be absent."
        ),
    )

    terrain_layer = GisLayerSpec(
        id="terrain",
        name="Terrain & Hillshade",
        category="base",
        status="available" if (has_arcgis or has_maptiler) else "available_dev_tier",
        provider_name="MapTiler Outdoor" if has_maptiler else "Esri World Hillshade",
        tile_url="/gis/tiles/terrain_maptiler/{z}/{x}/{y}"
        if has_maptiler
        else "https://server.arcgisonline.com/ArcGIS/rest/services/Elevation/World_Hillshade/MapServer/tile/{z}/{y}/{x}",
        attribution="© MapTiler © OSM" if has_maptiler else "Tiles © Esri Elevation",
        max_zoom=16,
        dataset_source="Global Terrain Relief",
        limitations="Regional relief only; not suitable for farm grading or storm-drain design.",
    )

    topo_layer = GisLayerSpec(
        id="topographic",
        name="Topographic (Contours & Drainage)",
        category="base",
        status="available_dev_tier",
        provider_name="OpenTopoMap (Cached Proxy)",
        tile_url="/gis/tiles/topo_osm/{z}/{x}/{y}",
        attribution="Map data: © OpenStreetMap contributors, SRTM | © OpenTopoMap (CC-BY-SA)",
        max_zoom=17,
        dataset_source="OpenTopoMap SRTM Contours",
        limitations="Subject to OpenTopoMap tile usage limits; contours do not replace surveys.",
    )

    # Specialized overlays (Section 2 & 9 honesty)
    forest_layer = GisLayerSpec(
        id="forest_vegetation",
        name="Forest & Vegetation Cover",
        category="overlay",
        status="available" if has_bhuvan else "requires_authorized_dataset",
        provider_name="ISRO Bhuvan LULC / Forest Cover"
        if has_bhuvan
        else "Authorized Forest / LULC Dataset Required",
        tile_url="/gis/tiles/bhuvan_forest/{z}/{x}/{y}" if has_bhuvan else None,
        attribution="© NRSC / ISRO Bhuvan" if has_bhuvan else "Not connected",
        dataset_source="Bhuvan Thematic WMS" if has_bhuvan else None,
        limitations=(
            "Remotely sensed vegetation cover is NOT equivalent to statutory Forest boundaries."
        ),
    )

    agri_layer = GisLayerSpec(
        id="agriculture_landcover",
        name="Agriculture & Land Cover",
        category="overlay",
        status="available" if has_bhuvan else "requires_authorized_dataset",
        provider_name="ISRO Bhuvan LULC / Cropland"
        if has_bhuvan
        else "Authorized Cropland / LULC Dataset Required",
        tile_url="/gis/tiles/bhuvan_agri/{z}/{x}/{y}" if has_bhuvan else None,
        attribution="© NRSC / ISRO Bhuvan" if has_bhuvan else "Not connected",
        dataset_source="Bhuvan Cropland WMS" if has_bhuvan else None,
        limitations="Dated land-cover snapshots do not establish legal agricultural zoning.",
    )

    water_layer = GisLayerSpec(
        id="water_resources",
        name="Water Resources & Drainage Context",
        category="overlay",
        status="available" if has_bhuvan else "available_dev_tier",
        provider_name="Bhuvan Water Bodies"
        if has_bhuvan
        else "Esri / OSM Water Reference + Parcel Site Features",
        tile_url="/gis/tiles/bhuvan_water/{z}/{x}/{y}"
        if has_bhuvan
        else "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Reference_Overlay/MapServer/tile/{z}/{y}/{x}",
        attribution="© NRSC / Bhuvan" if has_bhuvan else "Tiles © Esri / OSM Water Reference",
        dataset_source="Bhuvan Water WMS" if has_bhuvan else "Esri Reference Hydro",
        limitations=(
            "Mark small farm ponds, field bunds, or borewells directly on the map as site features."
        ),
    )

    cadastral_layer = GisLayerSpec(
        id="cadastral",
        name="Official Cadastral / Survey Boundaries",
        category="overlay",
        status="available" if has_cadastral else "requires_authorized_dataset",
        provider_name=cfg.cadastral_provider_label or "Authorized State Cadastral WMS"
        if has_cadastral
        else "Government Cadastral Dataset Not Configured",
        tile_url="/gis/tiles/cadastral/{z}/{x}/{y}" if has_cadastral else None,
        attribution="Official Revenue / Survey Department" if has_cadastral else "Not connected",
        dataset_source=cfg.cadastral_provider_label or "Configured Cadastral WMS"
        if has_cadastral
        else None,
        limitations=(
            "Display overlay only; confirm plot boundaries with a certified FMB / surveyor."
            if has_cadastral
            else "Requires CADASTRAL_WMS_URL or BHUVAN_WMS_URL + BHUVAN_TOKEN from agency."
        ),
        is_official_legal_layer=has_cadastral,
    )

    admin_layer = GisLayerSpec(
        id="administrative",
        name="Administrative Boundaries & Villages",
        category="overlay",
        status="available" if has_arcgis else "available_dev_tier",
        provider_name="Esri Administrative Boundaries & Places",
        tile_url="/gis/tiles/esri_reference_labels/{z}/{x}/{y}"
        if has_arcgis
        else "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
        attribution="Tiles © Esri Boundaries & Places",
        dataset_source="Esri Boundaries & Places",
        limitations="Village/mandal boundary precision varies by region; confirm manually.",
    )

    elevation_layer = GisLayerSpec(
        id="elevation_slope",
        name="Elevation & Slope (DEM Screening)",
        category="data",
        status="available",
        provider_name="Smart Division DEM Screening + Relief Tiles",
        tile_url=terrain_layer.tile_url,
        attribution="User-uploaded DEM / Esri Elevation Relief",
        dataset_source="Project terrain_datasets + Relief",
        limitations="Exact slope requires uploading a surveyed DEM grid in 3D Twin & Concepts.",
    )

    flood_layer = GisLayerSpec(
        id="flood_hazard",
        name="Flood & Hazard Zones",
        category="overlay",
        status="available" if has_hazard else "requires_authorized_dataset",
        provider_name=cfg.hazard_source_label or "Authoritative Flood Hazard WMS"
        if has_hazard
        else "Authorized Flood / Hazard Dataset Not Configured",
        tile_url="/gis/tiles/flood_hazard/{z}/{x}/{y}" if has_hazard else None,
        attribution=cfg.hazard_source_label or "Not connected",
        dataset_source=cfg.hazard_source_label or None,
        dataset_date=cfg.hazard_source_date or None,
        limitations=(
            f"Source: {cfg.hazard_source_label} ({cfg.hazard_source_date or 'date unspecified'}). "
            "Engineering check required."
            if has_hazard
            else "Configure HAZARD_WMS_URL, HAZARD_SOURCE_LABEL, and HAZARD_SOURCE_DATE."
        ),
    )

    street_view = StreetViewCapabilities(
        available=has_google,
        provider_name="Google Street View" if has_google else "Unconfigured",
        requires_api_key=True,
        reason=(
            "Google Street View Metadata API ready (coverage varies at each parcel coordinate)."
            if has_google
            else "Requires GOOGLE_MAPS_API_KEY with Street View API billing enabled."
        ),
        legal_disclaimer=STREET_VIEW_DISCLAIMER,
    )

    cadastral_lookup = CadastralCapabilities(
        connected=has_cadastral,
        provider_name=(
            cfg.cadastral_provider_label or "Configured Cadastral Endpoint"
            if has_cadastral
            else "None configured"
        ),
        notice=(
            "Authorized cadastral overlay configured—verify survey metadata on plot lines."
            if has_cadastral
            else "No authorized government cadastral dataset is connected. "
            "Survey numbers and official parcel boundaries are never invented."
        ),
    )

    return GisProvidersResponse(
        active_geocoding_provider=_active_geocoder_name(cfg),
        layers=[
            sat_layer,
            hybrid_layer,
            street_layer,
            terrain_layer,
            topo_layer,
            forest_layer,
            agri_layer,
            water_layer,
            cadastral_layer,
            admin_layer,
            elevation_layer,
            flood_layer,
        ],
        street_view=street_view,
        cadastral_lookup=cadastral_lookup,
        general_disclaimer=GENERAL_GIS_DISCLAIMER,
    )


def _infer_nominatim_precision(addr: dict[str, Any]) -> tuple[str, str]:
    if addr.get("house_number") or addr.get("road"):
        return (
            "point_or_address",
            "Matched street/road address via Nominatim; confirm exact plot corners visually.",
        )
    if addr.get("village") or addr.get("hamlet") or addr.get("suburb") or addr.get("postcode"):
        return (
            "village_or_locality",
            "Matched village/locality via Nominatim; exact survey boundaries must be drawn.",
        )
    if addr.get("town") or addr.get("city") or addr.get("county"):
        return (
            "town_or_mandal",
            "Matched town/mandal level only — zoom in on satellite view to locate your plot.",
        )
    return (
        "district_or_state",
        "Matched broad district/state center only — search a nearby town or village.",
    )


def _parse_nominatim_item(item: dict[str, Any]) -> GeocodedLocation:
    addr = item.get("address") or {}
    precision, conf_note = _infer_nominatim_precision(addr)
    raw_bbox = item.get("boundingbox")
    bbox: list[float] | None = None
    if isinstance(raw_bbox, list) and len(raw_bbox) == 4:
        try:
            bbox = [float(x) for x in raw_bbox]
        except (TypeError, ValueError):
            bbox = None

    mandal = (
        addr.get("county")
        or addr.get("subdistrict")
        or addr.get("state_district")
        or addr.get("municipality")
        or ""
    )
    village = (
        addr.get("village")
        or addr.get("hamlet")
        or addr.get("suburb")
        or addr.get("neighbourhood")
        or ""
    )
    city = addr.get("city") or addr.get("town") or ""
    district = addr.get("state_district") or addr.get("county") or ""

    return GeocodedLocation(
        display_name=str(item.get("display_name") or ""),
        country=str(addr.get("country") or ""),
        state=str(addr.get("state") or ""),
        district=str(district),
        mandal_taluk=str(mandal),
        village=str(village),
        city=str(city),
        pin_code=str(addr.get("postcode") or ""),
        lat=float(item["lat"]),
        lon=float(item["lon"]),
        bbox=bbox,
        provider_source="OpenStreetMap Nominatim",
        precision_level=precision,
        confidence_note=conf_note,
    )


def _parse_google_item(item: dict[str, Any]) -> GeocodedLocation:
    comps = item.get("address_components") or []
    by_type: dict[str, str] = {}
    for c in comps:
        for t in c.get("types", []):
            by_type.setdefault(t, str(c.get("long_name") or ""))

    loc = (item.get("geometry") or {}).get("location") or {}
    vp = (item.get("geometry") or {}).get("viewport") or {}
    loc_type = (item.get("geometry") or {}).get("location_type") or "APPROXIMATE"
    bbox = None
    if "southwest" in vp and "northeast" in vp:
        bbox = [
            float(vp["southwest"]["lat"]),
            float(vp["northeast"]["lat"]),
            float(vp["southwest"]["lng"]),
            float(vp["northeast"]["lng"]),
        ]

    precision = (
        "point_or_address"
        if loc_type in {"ROOFTOP", "RANGE_INTERPOLATED"}
        else "village_or_locality"
    )
    if (
        not by_type.get("sublocality_level_1")
        and not by_type.get("locality")
        and not by_type.get("postal_code")
    ):
        precision = "district_or_state"

    return GeocodedLocation(
        display_name=str(item.get("formatted_address") or ""),
        country=by_type.get("country", ""),
        state=by_type.get("administrative_area_level_1", ""),
        district=by_type.get("administrative_area_level_2", ""),
        mandal_taluk=by_type.get("administrative_area_level_3", ""),
        village=by_type.get("sublocality_level_1", "") or by_type.get("sublocality", ""),
        city=by_type.get("locality", ""),
        pin_code=by_type.get("postal_code", ""),
        lat=float(loc["lat"]),
        lon=float(loc["lng"]),
        bbox=bbox,
        provider_source="Google Geocoding API",
        precision_level=precision,
        confidence_note=(
            f"Google Geocoding precision ({loc_type}); confirm exact parcel corners on map."
        ),
    )


def _parse_maptiler_item(feat: dict[str, Any]) -> GeocodedLocation:
    center = feat.get("center") or [0.0, 0.0]
    ctx = {
        str(c.get("id", "")).split(".")[0]: str(c.get("text", ""))
        for c in (feat.get("context") or [])
    }
    return GeocodedLocation(
        display_name=str(feat.get("place_name") or feat.get("text") or ""),
        country=ctx.get("country", ""),
        state=ctx.get("region", ""),
        district=ctx.get("subregion", "") or ctx.get("county", ""),
        mandal_taluk=ctx.get("municipality", ""),
        village=ctx.get("village", "") or str(feat.get("text") or ""),
        city=ctx.get("place", ""),
        pin_code=ctx.get("postal_code", ""),
        lat=float(center[1]),
        lon=float(center[0]),
        bbox=feat.get("bbox"),
        provider_source="MapTiler Geocoding API",
        precision_level="village_or_locality",
        confidence_note="Matched via MapTiler Geocoding; verify village and exact corners on map.",
    )


async def geocode_place(
    query: str, *, limit: int = 5, cfg: Settings = settings
) -> tuple[str, list[GeocodedLocation]]:
    """Query configured geocoder with server throttling and TTL cache."""
    cleaned = query.strip()
    if not cleaned:
        return _active_geocoder_name(cfg), []

    provider = _active_geocoder_name(cfg)
    cache_key = f"{provider}:{cleaned.lower()}:{limit}"
    now = time.monotonic()
    cached = _GEOCODE_CACHE.get(cache_key)
    if cached and now - cached[0] < CACHE_TTL_SECONDS:
        return provider, cached[1]

    async with httpx.AsyncClient(timeout=8.0) as client:
        if provider == "google":
            resp = await client.get(
                "https://maps.googleapis.com/maps/api/geocode/json",
                params={"address": cleaned, "key": cfg.google_maps_api_key.strip()},
            )
            resp.raise_for_status()
            payload = resp.json()
            results = [_parse_google_item(item) for item in payload.get("results", [])[:limit]]
        elif provider == "maptiler":
            resp = await client.get(
                f"https://api.maptiler.com/geocoding/{quote(cleaned)}.json",
                params={"key": cfg.maptiler_api_key.strip(), "limit": limit},
            )
            resp.raise_for_status()
            payload = resp.json()
            results = [_parse_maptiler_item(feat) for feat in payload.get("features", [])[:limit]]
        else:
            global _LAST_NOMINATIM_CALL
            async with _NOMINATIM_LOCK:
                wait_for = 1.05 - (time.monotonic() - _LAST_NOMINATIM_CALL)
                if wait_for > 0:
                    await asyncio.sleep(wait_for)
                resp = await client.get(
                    "https://nominatim.openstreetmap.org/search",
                    params={
                        "q": cleaned,
                        "format": "jsonv2",
                        "addressdetails": 1,
                        "limit": limit,
                    },
                    headers={"User-Agent": cfg.geocoding_user_agent},
                )
                _LAST_NOMINATIM_CALL = time.monotonic()
            resp.raise_for_status()
            items = resp.json()
            results = [_parse_nominatim_item(item) for item in items[:limit]]

    _GEOCODE_CACHE[cache_key] = (now, results)
    return provider, results


async def reverse_geocode_coords(
    lat: float, lon: float, *, cfg: Settings = settings
) -> tuple[str, GeocodedLocation | None]:
    """Reverse-geocode map click or browser GPS coordinates into hierarchical location fields."""
    provider = _active_geocoder_name(cfg)
    async with httpx.AsyncClient(timeout=8.0) as client:
        if provider == "google":
            resp = await client.get(
                "https://maps.googleapis.com/maps/api/geocode/json",
                params={"latlng": f"{lat},{lon}", "key": cfg.google_maps_api_key.strip()},
            )
            resp.raise_for_status()
            items = resp.json().get("results", [])
            return provider, (_parse_google_item(items[0]) if items else None)

        if provider == "maptiler":
            resp = await client.get(
                f"https://api.maptiler.com/geocoding/{lon},{lat}.json",
                params={"key": cfg.maptiler_api_key.strip(), "limit": 1},
            )
            resp.raise_for_status()
            feats = resp.json().get("features", [])
            return provider, (_parse_maptiler_item(feats[0]) if feats else None)

        global _LAST_NOMINATIM_CALL
        async with _NOMINATIM_LOCK:
            wait_for = 1.05 - (time.monotonic() - _LAST_NOMINATIM_CALL)
            if wait_for > 0:
                await asyncio.sleep(wait_for)
            resp = await client.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={
                    "lat": lat,
                    "lon": lon,
                    "format": "jsonv2",
                    "addressdetails": 1,
                },
                headers={"User-Agent": cfg.geocoding_user_agent},
            )
            _LAST_NOMINATIM_CALL = time.monotonic()
        resp.raise_for_status()
        item = resp.json()
        if not item or "lat" not in item:
            return provider, None
        return provider, _parse_nominatim_item(item)


async def check_street_view_availability(
    lat: float, lon: float, *, cfg: Settings = settings
) -> StreetViewStatusResponse:
    """Check whether authorized Street View coverage exists at coordinates."""
    key = cfg.google_maps_api_key.strip()
    if not key:
        return StreetViewStatusResponse(
            available=False,
            lat=lat,
            lon=lon,
            provider_name="Unconfigured",
            image_proxy_url=None,
            capture_date=None,
            reason=(
                "Street-level imagery provider not configured (set GOOGLE_MAPS_API_KEY on server)."
            ),
            legal_disclaimer=STREET_VIEW_DISCLAIMER,
        )

    async with httpx.AsyncClient(timeout=6.0) as client:
        resp = await client.get(
            "https://maps.googleapis.com/maps/api/streetview/metadata",
            params={"location": f"{lat},{lon}", "key": key},
        )
        resp.raise_for_status()
        meta = resp.json()

    sv_status = meta.get("status")
    if sv_status != "OK":
        return StreetViewStatusResponse(
            available=False,
            lat=lat,
            lon=lon,
            provider_name="Google Street View",
            image_proxy_url=None,
            capture_date=None,
            reason=f"No street-level panoramic coverage found near this location ({sv_status}).",
            legal_disclaimer=STREET_VIEW_DISCLAIMER,
        )

    return StreetViewStatusResponse(
        available=True,
        lat=float((meta.get("location") or {}).get("lat", lat)),
        lon=float((meta.get("location") or {}).get("lng", lon)),
        provider_name="Google Street View",
        image_proxy_url=f"/gis/streetview/image?lat={lat:.6f}&lon={lon:.6f}",
        capture_date=meta.get("date"),
        reason="Street-level panorama available near road corridor.",
        legal_disclaimer=STREET_VIEW_DISCLAIMER,
    )


async def fetch_proxied_tile_bytes(
    *, layer_id: str, z: int, x: int, y: int, cfg: Settings = settings
) -> tuple[bytes, str]:
    """Fetch raster map tile server-side with caching and compliant User-Agent headers."""
    if not (0 <= z <= 22) or x < 0 or y < 0:
        raise ValueError("Invalid tile z/x/y indices.")

    cache_key = f"{layer_id}:{z}:{x}:{y}"
    now = time.monotonic()
    cached_tile = _TILE_CACHE.get(cache_key)
    if cached_tile and cached_tile[0] > now:
        return cached_tile[1], cached_tile[2]

    upstream_url: str | None = None
    fallback_url: str | None = None
    headers: dict[str, str] = {
        "User-Agent": cfg.geocoding_user_agent,
        "Accept": "image/png,image/webp,image/jpeg,image/*,*/*;q=0.8",
    }

    if layer_id == "street_osm":
        upstream_url = cfg.osm_tile_url.format(z=z, x=x, y=y)
        fallback_url = (
            "https://server.arcgisonline.com/ArcGIS/rest/services/"
            f"World_Street_Map/MapServer/tile/{z}/{y}/{x}"
        )
    elif layer_id == "topo_osm":
        upstream_url = cfg.opentopomap_tile_url.format(z=z, x=x, y=y)
        fallback_url = (
            "https://server.arcgisonline.com/ArcGIS/rest/services/"
            f"World_Topo_Map/MapServer/tile/{z}/{y}/{x}"
        )
    elif layer_id in {"satellite_google", "hybrid_google"}:
        gkey = cfg.google_maps_api_key.strip()
        if not gkey:
            raise PermissionError("GOOGLE_MAPS_API_KEY is not configured.")
        map_type = "hybrid" if layer_id == "hybrid_google" else "satellite"
        session_tok = await _get_google_tile_session(map_type=map_type, api_key=gkey)
        upstream_url = (
            f"https://tile.googleapis.com/v1/2dtiles/{z}/{x}/{y}?session={session_tok}&key={gkey}"
        )
    elif layer_id == "satellite_maptiler":
        mkey = cfg.maptiler_api_key.strip()
        if not mkey:
            raise PermissionError("MAPTILER_API_KEY is not configured.")
        upstream_url = f"https://api.maptiler.com/tiles/satellite-v2/{z}/{x}/{y}.jpg?key={mkey}"
    elif layer_id == "street_maptiler":
        mkey = cfg.maptiler_api_key.strip()
        if not mkey:
            raise PermissionError("MAPTILER_API_KEY is not configured.")
        upstream_url = f"https://api.maptiler.com/maps/streets-v2/256/{z}/{x}/{y}.png?key={mkey}"
    elif layer_id == "terrain_maptiler":
        mkey = cfg.maptiler_api_key.strip()
        if not mkey:
            raise PermissionError("MAPTILER_API_KEY is not configured.")
        upstream_url = f"https://api.maptiler.com/maps/outdoor-v2/256/{z}/{x}/{y}.png?key={mkey}"
    elif layer_id == "satellite_esri":
        akey = cfg.arcgis_api_key.strip()
        if not akey:
            raise PermissionError("ARCGIS_API_KEY is not configured.")
        upstream_url = (
            f"https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer"
            f"/tile/{z}/{y}/{x}?token={akey}"
        )
    elif layer_id == "esri_reference_labels":
        akey = cfg.arcgis_api_key.strip()
        if not akey:
            raise PermissionError("ARCGIS_API_KEY is not configured.")
        upstream_url = (
            "https://ibasemaps-api.arcgis.com/arcgis/rest/services/"
            f"Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}?token={akey}"
        )
    elif layer_id in {"bhuvan_forest", "bhuvan_agri", "bhuvan_water"}:
        if not cfg.bhuvan_wms_url.strip():
            raise PermissionError("BHUVAN_WMS_URL is not configured.")
        # Supports XYZ template {z}/{x}/{y} cleanly if provided by operator
        upstream_url = cfg.bhuvan_wms_url.strip().format(z=z, x=x, y=y)
        if cfg.bhuvan_token.strip():
            headers["Authorization"] = f"Bearer {cfg.bhuvan_token.strip()}"
    elif layer_id == "cadastral":
        if not cfg.cadastral_wms_url.strip():
            raise PermissionError("CADASTRAL_WMS_URL is not configured.")
        upstream_url = cfg.cadastral_wms_url.strip().format(z=z, x=x, y=y)
    elif layer_id == "flood_hazard":
        if not cfg.hazard_wms_url.strip():
            raise PermissionError("HAZARD_WMS_URL is not configured.")
        upstream_url = cfg.hazard_wms_url.strip().format(z=z, x=x, y=y)
    else:
        raise ValueError(f"Unknown or non-proxied GIS layer '{layer_id}'.")

    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        try:
            resp = await client.get(upstream_url, headers=headers)
            resp.raise_for_status()
        except httpx.HTTPError:
            if not fallback_url:
                raise
            resp = await client.get(fallback_url, headers=headers)
            resp.raise_for_status()
        ctype = resp.headers.get("content-type", "image/png")
        content = resp.content
        if len(_TILE_CACHE) >= MAX_TILE_CACHE_ENTRIES:
            oldest_key = next(iter(_TILE_CACHE))
            _TILE_CACHE.pop(oldest_key, None)
        _TILE_CACHE[cache_key] = (now + TILE_CACHE_TTL_SECONDS, content, ctype)
        return content, ctype


async def _get_google_tile_session(*, map_type: str, api_key: str) -> str:
    now = time.monotonic()
    cached = _GOOGLE_TILE_SESSIONS.get(map_type)
    if cached and cached[0] > now:
        return cached[1]
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.post(
            f"https://tile.googleapis.com/v1/createSession?key={api_key}",
            json={
                "mapType": map_type,
                "language": "en-US",
                "region": "IN",
                **({"layerTypes": ["layerRoadmap"]} if map_type == "hybrid" else {}),
            },
        )
        resp.raise_for_status()
        data = resp.json()
    session_tok = str(data["session"])
    _GOOGLE_TILE_SESSIONS[map_type] = (now + 3600.0, session_tok)
    return session_tok
