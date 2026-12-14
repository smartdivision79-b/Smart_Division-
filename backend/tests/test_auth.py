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


def test_user_language_preference_persistence_and_per_account_isolation(
    client: TestClient,
) -> None:
    """Verify default 'en', 22-language catalog with RTL metadata, and isolated accounts."""
    langs_res = client.get("/auth/languages")
    assert langs_res.status_code == 200
    langs = langs_res.json()
    by_code = {item["code"]: item for item in langs}
    assert len(langs) == 22
    assert by_code["te"]["native_name"] == "తెలుగు"
    assert by_code["hi"]["native_name"] == "हिन्दी"
    assert by_code["ar"]["dir"] == "rtl"
    assert by_code["ur"]["dir"] == "rtl"

    reg_a = client.post(
        "/auth/register",
        json={
            "email": "owner_a_lang@example.com",
            "display_name": "Owner A",
            "password": "StrongPassword123!",
        },
    )
    assert reg_a.status_code == 201
    assert reg_a.json()["user"]["preferred_language"] == "en"
    tok_a = reg_a.json()["access_token"]

    # Reject unknown language codes cleanly
    bad_patch = client.patch(
        "/auth/me",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"preferred_language": "xx-invalid"},
    )
    assert bad_patch.status_code == 422

    # Owner A switches to Telugu -> persisted across fresh login
    patch_a = client.patch(
        "/auth/me",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"preferred_language": "te"},
    )
    assert patch_a.status_code == 200
    assert patch_a.json()["preferred_language"] == "te"

    relogin_a = client.post(
        "/auth/login",
        json={"email": "owner_a_lang@example.com", "password": "StrongPassword123!"},
    )
    assert relogin_a.status_code == 200
    assert relogin_a.json()["user"]["preferred_language"] == "te"

    # Owner B uses Hindi independently on the same system
    reg_b = client.post(
        "/auth/register",
        json={
            "email": "owner_b_lang@example.com",
            "display_name": "Owner B",
            "password": "StrongPassword123!",
            "preferred_language": "hi",
        },
    )
    assert reg_b.status_code == 201
    assert reg_b.json()["user"]["preferred_language"] == "hi"
    tok_b = reg_b.json()["access_token"]

    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {tok_a}"}).json()[
            "preferred_language"
        ]
        == "te"
    )
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {tok_b}"}).json()[
            "preferred_language"
        ]
        == "hi"
    )
