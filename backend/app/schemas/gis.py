"""Pydantic schemas for modular GIS map layers, geocoding, street view & reference search."""

from pydantic import BaseModel, Field


class GisLayerSpec(BaseModel):
    """Descriptor for an individual map layer with attribution and availability state."""

    id: str
    name: str
    category: str  # "base" | "overlay" | "data"
    status: str  # "available" | "available_dev_tier" | "requires_api_key" | "requires_authorized_dataset"  # noqa: E501
    provider_name: str
    tile_url: str | None = None
    overlay_url: str | None = None
    wms_layers: str | None = None
    attribution: str
    max_zoom: int = 19
    dataset_source: str | None = None
    dataset_date: str | None = None
    limitations: str
    is_official_legal_layer: bool = False


class StreetViewCapabilities(BaseModel):
    """Street-level imagery integration status (no secret keys included)."""

    available: bool
    provider_name: str
    requires_api_key: bool
    reason: str
    legal_disclaimer: str


class CadastralCapabilities(BaseModel):
    """Official government survey / parcel boundary lookup availability."""

    connected: bool
    provider_name: str
    notice: str


class GisProvidersResponse(BaseModel):
    """Complete catalog of map layers, geocoding provider, street view, and disclaimers."""

    active_geocoding_provider: str
    layers: list[GisLayerSpec]
    street_view: StreetViewCapabilities
    cadastral_lookup: CadastralCapabilities
    general_disclaimer: str


class GeocodedLocation(BaseModel):
    """Normalized location hierarchy suggestion with source and confidence honesty."""

    display_name: str
    country: str = ""
    state: str = ""
    district: str = ""
    mandal_taluk: str = ""
    village: str = ""
    city: str = ""
    pin_code: str = ""
    lat: float
    lon: float
    bbox: list[float] | None = None  # [south, north, west, east]
    provider_source: str
    precision_level: (
        str  # "point_or_address" | "village_or_locality" | "town_or_mandal" | "district_or_state"
    )
    confidence_note: str


class GeocodeSearchResponse(BaseModel):
    """Geocoded location search matches."""

    query: str
    provider_source: str
    results: list[GeocodedLocation]


class ReverseGeocodeResponse(BaseModel):
    """Reverse-geocoded hierarchy from map click or browser GPS coordinates."""

    result: GeocodedLocation | None
    provider_source: str
    notice: str


class StreetViewStatusResponse(BaseModel):
    """Real street-level coverage check at coordinates."""

    available: bool
    lat: float
    lon: float
    provider_name: str
    image_proxy_url: str | None = None
    capture_date: str | None = None
    reason: str
    legal_disclaimer: str


class LandReferenceSearchRequest(BaseModel):
    """Method C search by location hierarchy and optional survey/subdivision reference."""

    country: str = Field(default="India", max_length=120)
    state: str = Field(default="", max_length=120)
    district: str = Field(default="", max_length=120)
    mandal_taluk: str = Field(default="", max_length=120)
    village: str = Field(default="", max_length=160)
    city: str = Field(default="", max_length=120)
    pin_code: str = Field(default="", max_length=20)
    survey_number: str = Field(default="", max_length=120)
    subdivision_number: str = Field(default="", max_length=120)


class LandReferenceSearchResponse(BaseModel):
    """Method C search result: place matches plus honest cadastral dataset status."""

    query_summary: str
    cadastral_connected: bool
    cadastral_notice: str
    official_parcel: dict | None = None
    location_matches: list[GeocodedLocation]
