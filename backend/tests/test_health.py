"""Healthcheck and database connectivity tests."""

from fastapi.testclient import TestClient

from app.db.session import check_database_health, create_db_engine


def test_health_endpoint_returns_ok(client: TestClient) -> None:
    """Verify the /health endpoint responds with expected Phase 1 payload."""
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["app"] == "Smart Division"
    assert payload["database"] == "ok"
    assert payload["phase"] == "phase-8-rules-and-hardening"


def test_isolated_sqlite_engine_enables_foreign_keys(tmp_path) -> None:
    """Verify SQLite connections succeed and enforce foreign keys."""
    db_file = tmp_path / "test_fk.db"
    test_engine = create_db_engine(f"sqlite:///{db_file}")
    try:
        assert check_database_health(test_engine) is True
        with test_engine.connect() as conn:
            result = conn.exec_driver_sql("PRAGMA foreign_keys").scalar_one()
            assert result == 1
    finally:
        test_engine.dispose()
