"""Modular GIS provider catalog, geocoding, street view & reference search endpoints."""

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.core.config import settings
from app.core.security import get_current_user
from app.models.user import User
from app.schemas.gis import (
    GeocodeSearchResponse,
    GisProvidersResponse,
    LandReferenceSearchRequest,
    LandReferenceSearchResponse,
    ReverseGeocodeResponse,
    StreetViewStatusResponse,
)
from app.services.gis_providers import (
    build_gis_capabilities,
    check_street_view_availability,
    fetch_proxied_tile_bytes,
    geocode_place,
    reverse_geocode_coords,
)

router = APIRouter(tags=["gis"])


@router.get("/gis/providers", response_model=GisProvidersResponse)
def get_gis_providers(
    _current_user: User = Depends(get_current_user),
) -> GisProvidersResponse:
    """Return configured map layers, attribution, and availability without secrets."""
    return build_gis_capabilities(settings)


@router.get("/gis/geocode", response_model=GeocodeSearchResponse)
async def search_location_geocode(
    q: str = Query(min_length=2, max_length=240),
    limit: int = Query(default=5, ge=1, le=10),
    _current_user: User = Depends(get_current_user),
) -> GeocodeSearchResponse:
    """Geocode country/state/district/mandal/village/city/PIN queries safely via server proxy."""
    try:
        provider, results = await geocode_place(q, limit=limit, cfg=settings)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Location search service could not be reached right now. "
                "Enter location details manually or try again shortly."
            ),
        ) from exc

    return GeocodeSearchResponse(query=q, provider_source=provider, results=results)


@router.get("/gis/reverse", response_model=ReverseGeocodeResponse)
async def reverse_geocode_location(
    lat: float = Query(ge=-90.0, le=90.0),
    lon: float = Query(ge=-180.0, le=180.0),
    _current_user: User = Depends(get_current_user),
) -> ReverseGeocodeResponse:
    """Suggest location hierarchy details for GPS or map-clicked coordinates."""
    try:
        provider, result = await reverse_geocode_coords(lat, lon, cfg=settings)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Reverse geocoding provider unavailable; enter location hierarchy manually.",
        ) from exc

    notice = (
        result.confidence_note
        if result
        else "No place match returned at these coordinates; fill village/district manually."
    )
    return ReverseGeocodeResponse(result=result, provider_source=provider, notice=notice)


@router.get("/gis/streetview/status", response_model=StreetViewStatusResponse)
async def get_streetview_status(
    lat: float = Query(ge=-90.0, le=90.0),
    lon: float = Query(ge=-180.0, le=180.0),
    _current_user: User = Depends(get_current_user),
) -> StreetViewStatusResponse:
    """Check whether authorized street-level coverage exists at coordinates."""
    try:
        return await check_street_view_availability(lat, lon, cfg=settings)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Street-level metadata provider could not be reached.",
        ) from exc


@router.get("/gis/streetview/image")
async def get_streetview_image_proxy(
    lat: float = Query(ge=-90.0, le=90.0),
    lon: float = Query(ge=-180.0, le=180.0),
    heading: float = Query(default=0.0, ge=0.0, le=360.0),
    _current_user: User = Depends(get_current_user),
) -> Response:
    """Proxy Street View static panorama cleanly so API key stays hidden on backend."""
    key = settings.google_maps_api_key.strip()
    if not key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Street-level imagery provider is not configured on this server.",
        )
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                "https://maps.googleapis.com/maps/api/streetview",
                params={
                    "size": "640x360",
                    "location": f"{lat},{lon}",
                    "heading": str(heading),
                    "key": key,
                },
            )
            resp.raise_for_status()
            return Response(
                content=resp.content,
                media_type=resp.headers.get("content-type", "image/jpeg"),
                headers={"X-Content-Type-Options": "nosniff"},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not fetch street-level image from provider.",
        ) from exc


@router.get("/gis/tiles/{layer_id}/{z}/{x}/{y}")
async def proxy_gis_tile(
    layer_id: str,
    z: int,
    x: int,
    y: int,
) -> Response:
    """Server-side raster tile proxy keeping API keys and tokens strictly off the frontend."""
    try:
        content, ctype = await fetch_proxied_tile_bytes(
            layer_id=layer_id, z=z, x=x, y=y, cfg=settings
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Upstream GIS tile provider returned an error.",
        ) from exc

    return Response(
        content=content,
        media_type=ctype,
        headers={
            "Cache-Control": "public, max-age=86400",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/gis/search-land-reference", response_model=LandReferenceSearchResponse)
async def search_land_reference(
    payload: LandReferenceSearchRequest,
    _current_user: User = Depends(get_current_user),
) -> LandReferenceSearchResponse:
    """Method C search: move map to matched place while honestly reporting cadastral status."""
    place_parts = [
        payload.village.strip(),
        payload.mandal_taluk.strip(),
        payload.city.strip(),
        payload.district.strip(),
        payload.state.strip(),
        payload.pin_code.strip(),
        payload.country.strip(),
    ]
    place_query = ", ".join(p for p in place_parts if p)
    if not place_query:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Enter at least a village, city, mandal, district, or PIN code to search.",
        )

    caps = build_gis_capabilities(settings)
    matches = []
    if len(place_query) >= 2:
        try:
            _, matches = await geocode_place(place_query, limit=5, cfg=settings)
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Place geocoding service unavailable right now; check connection.",
            ) from exc

    survey_tag = (
        f" (Sy. No. {payload.survey_number}"
        + (f" / Subdiv. {payload.subdivision_number}" if payload.subdivision_number else "")
        + ")"
        if payload.survey_number.strip()
        else ""
    )

    cadastral_msg = (
        f"Authorized cadastral overlay ({caps.cadastral_lookup.provider_name}) is active "
        "on the map; confirm exact survey corners before saving."
        if caps.cadastral_lookup.connected
        else "Located area by place search, but no authorized government cadastral parcel dataset "
        "is configured. Survey numbers and legal parcel polygons are NEVER invented—draw your "
        "boundary on satellite imagery or upload an official FMB / GeoJSON survey."
    )

    return LandReferenceSearchResponse(
        query_summary=f"{place_query}{survey_tag}",
        cadastral_connected=caps.cadastral_lookup.connected,
        cadastral_notice=cadastral_msg,
        official_parcel=None,
        location_matches=matches,
    )
