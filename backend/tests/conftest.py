"""Shared pytest fixtures with isolated SQLite test databases."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel

import app.models  # noqa: F401
from app.core.config import settings
from app.db.session import create_db_engine, get_session
from app.main import create_app


@pytest.fixture(autouse=True)
def isolated_storage_dir(tmp_path, monkeypatch) -> None:
    """Isolate file storage per test and disable live AI calls by default."""
    storage_path = tmp_path / "storage"
    storage_path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "storage_dir", str(storage_path))
    monkeypatch.setattr(settings, "ai_provider", "none")
    monkeypatch.setattr(settings, "ai_api_key", "")


@pytest.fixture
def db_engine(tmp_path):
    """Create a fresh temporary SQLite engine with all schema tables."""
    db_file = tmp_path / "test_smart_division.db"
    test_engine = create_db_engine(f"sqlite:///{db_file}")
    SQLModel.metadata.create_all(test_engine)
    try:
        yield test_engine
    finally:
        test_engine.dispose()


@pytest.fixture
def session(db_engine) -> Generator[Session]:
    """Yield a database session bound to the temporary test engine."""
    with Session(db_engine) as db_session:
        yield db_session


@pytest.fixture
def client(db_engine) -> Generator[TestClient]:
    """Yield a FastAPI TestClient wired to the isolated test database."""

    def override_get_session() -> Generator[Session]:
        with Session(db_engine) as db_session:
            yield db_session

    app = create_app()
    app.dependency_overrides[get_session] = override_get_session
    with TestClient(app) as test_client:
        yield test_client


def register_and_login(
    client: TestClient,
    *,
    email: str,
    display_name: str,
    password: str = "StrongPass123!",
) -> tuple[dict[str, str], dict[str, str]]:
    """Helper to register a user and return (auth_headers, user_dict)."""
    resp = client.post(
        "/auth/register",
        json={
            "email": email,
            "display_name": display_name,
            "password": password,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return headers, data["user"]
