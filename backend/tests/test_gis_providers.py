"""Phase B tests: GIS providers, zero key leaks, geocoding, street view & reference search."""

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.routers import gis as gis_router
from app.schemas.gis import GeocodedLocation
from app.services import gis_providers
from app.services.gis_providers import _parse_nominatim_item, build_gis_capabilities
from tests.conftest import register_and_login


def test_gis_capabilities_sanitization_and_key_switching(client: TestClient) -> None:
    """Verify providers never leak secret keys & distinguish configured vs unconfigured."""
    assert client.get("/gis/providers").status_code == 401
    headers, _ = register_and_login(client, email="gis_user@example.com", display_name="GIS User")

    res = client.get("/gis/providers", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert len(body["layers"]) == 12
    layer_ids = {ly["id"] for ly in body["layers"]}
    assert {
        "satellite",
        "hybrid",
        "street",
        "terrain",
        "topographic",
        "forest_vegetation",
        "agriculture_landcover",
        "water_resources",
        "cadastral",
        "administrative",
        "elevation_slope",
        "flood_hazard",
    } == layer_ids

    # When restricted keys are configured, secrets never appear in serialized URLs
    custom = Settings(
        GOOGLE_MAPS_API_KEY="SUPER_SECRET_GOOGLE_KEY_XYZ",
        MAPTILER_API_KEY="SUPER_SECRET_MAPTILER_KEY_XYZ",
        ARCGIS_API_KEY="SUPER_SECRET_ARCGIS_KEY_XYZ",
        BHUVAN_TOKEN="SUPER_SECRET_BHUVAN_TOK",
        BHUVAN_WMS_URL="https://bhuvan-example.gov/tiles/{z}/{x}/{y}.png",
        CADASTRAL_WMS_URL="https://state-cadastral.gov/tiles/{z}/{x}/{y}.png",
        CADASTRAL_PROVIDER_LABEL="State Cadastral Portal",
        HAZARD_WMS_URL="https://hazard.gov/tiles/{z}/{x}/{y}.png",
        HAZARD_SOURCE_LABEL="NDMA Flood Hazard",
        HAZARD_SOURCE_DATE="2026-01-10",
    )
    caps = build_gis_capabilities(custom)
    dumped = caps.model_dump_json()
    for secret in [
        "SUPER_SECRET_GOOGLE_KEY_XYZ",
        "SUPER_SECRET_MAPTILER_KEY_XYZ",
        "SUPER_SECRET_ARCGIS_KEY_XYZ",
        "SUPER_SECRET_BHUVAN_TOK",
        "bhuvan-example.gov",
        "state-cadastral.gov",
    ]:
        assert secret not in dumped

    sat = next(ly for ly in caps.layers if ly.id == "satellite")
    assert sat.tile_url == "/gis/tiles/satellite_google/{z}/{x}/{y}"
    cad = next(ly for ly in caps.layers if ly.id == "cadastral")
    assert cad.status == "available"
    assert caps.cadastral_lookup.connected is True
    assert caps.street_view.available is True


def test_nominatim_precision_levels_and_endpoint_error_handling(
    client: TestClient, monkeypatch
) -> None:
    """Verify honest district vs village precision, outage 503 handling & Method C search."""
    headers, _ = register_and_login(
        client, email="gis_search@example.com", display_name="Village Searcher"
    )

    coarse = _parse_nominatim_item(
        {
            "lat": "17.05",
            "lon": "79.26",
            "display_name": "Nalgonda, Telangana, India",
            "address": {"state_district": "Nalgonda", "state": "Telangana", "country": "India"},
        }
    )
    assert coarse.precision_level == "district_or_state"
    assert "broad district/state" in coarse.confidence_note.lower()

    village = _parse_nominatim_item(
        {
            "lat": "16.87",
            "lon": "79.55",
            "display_name": "Vemulapally, Miryalaguda, Nalgonda, Telangana, 508207, India",
            "address": {
                "village": "Vemulapally",
                "county": "Miryalaguda",
                "state_district": "Nalgonda",
                "state": "Telangana",
                "postcode": "508207",
                "country": "India",
            },
        }
    )
    assert village.precision_level == "village_or_locality"
    assert village.village == "Vemulapally"
    assert village.pin_code == "508207"

    async def _fake_geocode(query: str, *, limit: int = 5, cfg=None):
        return "nominatim", [village]

    async def _fake_reverse(lat: float, lon: float, *, cfg=None):
        return "nominatim", village

    monkeypatch.setattr(gis_router, "geocode_place", _fake_geocode)
    monkeypatch.setattr(gis_router, "reverse_geocode_coords", _fake_reverse)

    g_res = client.get("/gis/geocode?q=Vemulapally", headers=headers)
    assert g_res.status_code == 200
    assert g_res.json()["results"][0]["village"] == "Vemulapally"

    r_res = client.get("/gis/reverse?lat=16.87&lon=79.55", headers=headers)
    assert r_res.status_code == 200
    assert r_res.json()["result"]["pin_code"] == "508207"
    assert client.get("/gis/reverse?lat=200&lon=79", headers=headers).status_code == 422

    # Method C search moves map via place match and never fabricates official parcel shapes
    ref_res = client.post(
        "/gis/search-land-reference",
        headers=headers,
        json={
            "state": "Telangana",
            "district": "Nalgonda",
            "village": "Vemulapally",
            "survey_number": "42",
        },
    )
    assert ref_res.status_code == 200
    rj = ref_res.json()
    assert rj["cadastral_connected"] is False
    assert rj["official_parcel"] is None
    assert "NEVER invented" in rj["cadastral_notice"]
    assert len(rj["location_matches"]) == 1

    # Street view unconfigured vs invalid tile routes
    sv = client.get("/gis/streetview/status?lat=16.87&lon=79.55", headers=headers)
    assert sv.status_code == 200
    assert sv.json()["available"] is False
    assert "does NOT prove land ownership" in sv.json()["legal_disclaimer"]

    assert client.get("/gis/tiles/invalid_layer/1/0/0").status_code == 422
    assert client.get("/gis/tiles/satellite_google/1/0/0").status_code == 503

    # Simulate geocoder network outage -> clean 503 instead of 500 crash
    async def _failing_geocode(query: str, *, limit: int = 5, cfg=None):
        raise httpx.ConnectError("Network down")

    monkeypatch.setattr(gis_router, "geocode_place", _failing_geocode)
    out = client.get("/gis/geocode?q=Miryalaguda", headers=headers)
    assert out.status_code == 503
    assert isinstance(GeocodedLocation.model_fields, dict)


def test_osm_tile_proxy_caching_headers_and_fallback(client: TestClient, monkeypatch) -> None:
    """Verify street/topo proxied URLs, compliant User-Agent, cache hits, and fallback on 429."""
    gis_providers._TILE_CACHE.clear()
    default_caps = build_gis_capabilities(Settings())
    layers_by_id = {ly.id: ly for ly in default_caps.layers}
    assert layers_by_id["street"].tile_url == "/gis/tiles/street_osm/{z}/{x}/{y}"
    assert layers_by_id["topographic"].tile_url == "/gis/tiles/topo_osm/{z}/{x}/{y}"

    calls: list[tuple[str, dict[str, str]]] = []
    png_bytes = b"\x89PNG\r\n\x1a\nfake-tile"

    class _FakeResp:
        def __init__(self, status_code: int, content: bytes = b"") -> None:
            self.status_code = status_code
            self.content = content
            self.headers = {"content-type": "image/png"}

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                req = httpx.Request("GET", "https://tile.openstreetmap.org/5/22/14.png")
                raise httpx.HTTPStatusError("rate limited", request=req, response=self)  # type: ignore[arg-type]

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:
            return None

        async def get(self, url: str, headers: dict[str, str] | None = None):
            calls.append((url, dict(headers or {})))
            if "tile.openstreetmap.org" in url:
                return _FakeResp(429)
            return _FakeResp(200, png_bytes)

    monkeypatch.setattr(gis_providers.httpx, "AsyncClient", _FakeClient)

    r1 = client.get("/gis/tiles/street_osm/5/22/14")
    assert r1.status_code == 200
    assert r1.content == png_bytes
    assert r1.headers.get("cache-control") == "public, max-age=86400"
    assert len(calls) == 2
    assert "SmartDivision" in calls[0][1]["User-Agent"]
    assert "World_Street_Map" in calls[1][0]

    # Second request for same tile should hit server memory cache (0 new HTTP calls)
    r2 = client.get("/gis/tiles/street_osm/5/22/14")
    assert r2.status_code == 200
    assert r2.content == png_bytes
    assert len(calls) == 2
