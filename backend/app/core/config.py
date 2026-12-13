"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Runtime settings for the Smart Division backend."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Smart Division"
    app_env: str = "development"
    debug: bool = True

    database_url: str = "sqlite:///./smart_division.db"
    storage_dir: str = "./storage"

    secret_key: str = "replace-with-a-long-random-secret-key"
    access_token_expire_minutes: int = 60

    cors_origins_raw: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        alias="CORS_ORIGINS",
    )

    ai_provider: str = "none"
    ai_model: str = "gpt-4o-mini"
    ai_base_url: str = "https://api.openai.com/v1"
    ai_api_key: str = ""
    rate_limit_per_minute: int = 300

    # Modular GIS / Map / Geocoding / Cadastral Providers (server-side only; never sent to UI)
    google_maps_api_key: str = ""
    maptiler_api_key: str = ""
    arcgis_api_key: str = ""
    bhuvan_token: str = ""
    bhuvan_wms_url: str = ""
    cadastral_wms_url: str = ""
    cadastral_provider_label: str = ""
    hazard_wms_url: str = ""
    hazard_source_label: str = ""
    hazard_source_date: str = ""
    osm_tile_url: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    opentopomap_tile_url: str = "https://tile.opentopomap.org/{z}/{x}/{y}.png"
    geocoding_provider: str = "nominatim"
    geocoding_user_agent: str = "SmartDivision/1.0 (preliminary-land-planning)"

    @property
    def cors_origins(self) -> list[str]:
        """Parse comma-separated CORS origins cleanly."""
        return [origin.strip() for origin in self.cors_origins_raw.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


settings = get_settings()
