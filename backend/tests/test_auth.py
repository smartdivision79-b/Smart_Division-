"""Authentication and password security tests."""

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.models.user import User


def test_register_login_and_me(client: TestClient, session: Session) -> None:
    """Register hashes password safely, login issues valid JWT, and /auth/me works."""
    reg = client.post(
        "/auth/register",
        json={
            "email": "Alice@Example.com",
            "display_name": "Alice Owner",
            "password": "SecurePassword123!",
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    assert data["user"]["email"] == "alice@example.com"
    assert "password_hash" not in data["user"]

    db_user = session.exec(select(User).where(User.email == "alice@example.com")).one()
    assert db_user.password_hash != "SecurePassword123!"
    assert db_user.password_hash.startswith("pbkdf2_sha256$")

    dup = client.post(
        "/auth/register",
        json={
            "email": "alice@example.com",
            "display_name": "Duplicate",
            "password": "SecurePassword123!",
        },
    )
    assert dup.status_code == 409

    bad_login = client.post(
        "/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/auth/login",
        json={"email": "alice@example.com", "password": "SecurePassword123!"},
    )
    assert good_login.status_code == 200
    token = good_login.json()["access_token"]

    me_ok = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_ok.status_code == 200
    assert me_ok.json()["display_name"] == "Alice Owner"

    me_bad = client.get("/auth/me", headers={"Authorization": f"Bearer {token}tampered"})
    assert me_bad.status_code == 401

    me_missing = client.get("/auth/me")
    assert me_missing.status_code == 401
