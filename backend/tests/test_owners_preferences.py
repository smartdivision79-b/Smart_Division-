"""Owner management, preference versioning, hard/soft rules, and audit trail tests."""

from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def test_bulk_add_owners_is_atomic_and_returns_created_owners(client: TestClient) -> None:
    admin_headers, _ = register_and_login(
        client, email="bulk-admin@example.com", display_name="Bulk Admin"
    )
    project_id = client.post(
        "/projects",
        headers=admin_headers,
        json={"name": "Bulk Owners", "location": "Kochi"},
    ).json()["id"]

    response = client.post(
        f"/projects/{project_id}/owners/bulk",
        headers=admin_headers,
        json={
            "owners": [
                {"display_name": "Owner One", "ownership_share": 60},
                {"display_name": "Owner Two", "ownership_share": 40},
            ]
        },
    )

    assert response.status_code == 201
    created = response.json()
    assert [owner["display_name"] for owner in created] == ["Owner One", "Owner Two"]
    assert [owner["ownership_share"] for owner in created] == [60, 40]
    assert len(client.get(f"/projects/{project_id}/owners", headers=admin_headers).json()) == 2


def test_bulk_add_owners_rejects_invalid_batch_without_partial_rows(client: TestClient) -> None:
    admin_headers, _ = register_and_login(
        client, email="bulk-invalid@example.com", display_name="Bulk Admin"
    )
    project_id = client.post(
        "/projects",
        headers=admin_headers,
        json={"name": "Invalid Bulk Owners", "location": "Kochi"},
    ).json()["id"]

    response = client.post(
        f"/projects/{project_id}/owners/bulk",
        headers=admin_headers,
        json={
            "owners": [
                {"display_name": "Valid Owner", "ownership_share": 50},
                {"display_name": "Invalid Owner", "ownership_share": 0},
            ]
        },
    )

    assert response.status_code == 422
    assert client.get(f"/projects/{project_id}/owners", headers=admin_headers).json() == []


def test_dynamic_owners_preference_versioning_and_permissions(client: TestClient) -> None:
    """Verify >4 owners, separate shares/areas, versioned prefs, and edit permissions."""
    admin_headers, _ = register_and_login(
        client, email="admin@example.com", display_name="Project Admin"
    )
    p2_headers, p2_user = register_and_login(
        client, email="p2@example.com", display_name="Owner Two"
    )
    p3_headers, p3_user = register_and_login(
        client, email="p3@example.com", display_name="Owner Three"
    )

    project_id = client.post(
        "/projects",
        headers=admin_headers,
        json={"name": "Six-Owner Parcel", "location": "Kochi"},
    ).json()["id"]

    # Add p2 and p3 as active participants
    for email, approver in [("p2@example.com", True), ("p3@example.com", True)]:
        res = client.post(
            f"/projects/{project_id}/members",
            headers=admin_headers,
            json={
                "email": email,
                "role": "participant",
                "is_required_approver": approver,
                "invitation_status": "active",
            },
        )
        assert res.status_code == 201

    # Add 6 owners (verifies no small fixed owner limit)
    owner_two = client.post(
        f"/projects/{project_id}/owners",
        headers=admin_headers,
        json={
            "display_name": "Owner Two",
            "user_id": p2_user["id"],
            "contact_reference": "+91-9800000002",
            "ownership_share": 25.0,
            "preferred_plot_area_sqm": 1350.0,
        },
    ).json()
    owner_three = client.post(
        f"/projects/{project_id}/owners",
        headers=admin_headers,
        json={
            "display_name": "Owner Three",
            "user_id": p3_user["id"],
            "contact_reference": "+91-9800000003",
            "ownership_share": 15.0,
        },
    ).json()
    for idx in range(4, 8):
        extra = client.post(
            f"/projects/{project_id}/owners",
            headers=admin_headers,
            json={"display_name": f"Family Member {idx}", "ownership_share": 15.0},
        )
        assert extra.status_code == 201

    owners_as_p2 = client.get(f"/projects/{project_id}/owners", headers=p2_headers).json()
    assert len(owners_as_p2) == 6
    # Privacy: p2 sees own contact_reference, not p3's
    o2_view = next(o for o in owners_as_p2 if o["id"] == owner_two["id"])
    o3_view = next(o for o in owners_as_p2 if o["id"] == owner_three["id"])
    assert o2_view["contact_reference"] == "+91-9800000002"
    assert o3_view["contact_reference"] is None

    # Invalid ownership share rejected
    bad_share = client.post(
        f"/projects/{project_id}/owners",
        headers=admin_headers,
        json={"display_name": "Invalid", "ownership_share": 0},
    )
    assert bad_share.status_code == 422

    # Participant cannot unilaterally change their own ownership_share
    self_share_edit = client.patch(
        f"/owners/{owner_two['id']}",
        headers=p2_headers,
        json={"ownership_share": 80.0},
    )
    assert self_share_edit.status_code == 403

    # Participant cannot edit another owner's preferences
    cross_pref = client.put(
        f"/owners/{owner_three['id']}/preferences",
        headers=p2_headers,
        json={"preferences": []},
    )
    assert cross_pref.status_code == 403

    # Free-text special_notes cannot be a hard constraint
    vague_hard = client.put(
        f"/owners/{owner_two['id']}/preferences",
        headers=p2_headers,
        json={
            "preferences": [
                {
                    "preference_type": "special_notes",
                    "value_json": {"note": "near the big mango tree"},
                    "priority": "must_have",
                    "is_hard_constraint": True,
                }
            ]
        },
    )
    assert vague_hard.status_code == 422

    # Submit preference v1 by owner_two
    v1 = client.put(
        f"/owners/{owner_two['id']}/preferences",
        headers=p2_headers,
        json={
            "preferences": [
                {
                    "preference_type": "road_access",
                    "value_json": {"access": "direct_road"},
                    "priority": "must_have",
                    "weight": 5.0,
                    "is_hard_constraint": True,
                },
                {
                    "preference_type": "corner_plot",
                    "value_json": {"preferred": True},
                    "priority": "nice_to_have",
                    "weight": 2.0,
                    "is_hard_constraint": False,
                },
            ]
        },
    )
    assert v1.status_code == 200
    assert v1.json()["current_version"] == 1
    assert len(v1.json()["current_preferences"]) == 2

    # Update preference to v2 and verify v1 is preserved in history
    v2 = client.put(
        f"/owners/{owner_two['id']}/preferences",
        headers=p2_headers,
        json={
            "preferences": [
                {
                    "preference_type": "target_area_sqm",
                    "value_json": {"area_sqm": 1400.0},
                    "priority": "important",
                    "weight": 4.0,
                    "is_hard_constraint": False,
                }
            ]
        },
    )
    assert v2.status_code == 200
    assert v2.json()["current_version"] == 2
    assert len(v2.json()["current_preferences"]) == 1

    history = client.get(
        f"/owners/{owner_two['id']}/preferences?include_history=true",
        headers=p3_headers,
    ).json()
    assert history["current_version"] == 2
    assert len(history["history"]) == 3  # 2 from v1 + 1 from v2
    assert any(item["version"] == 1 and item["is_current"] is False for item in history["history"])

    # Audit log recorded all updates
    events = client.get(f"/projects/{project_id}/audit-events", headers=admin_headers).json()
    event_types = {e["event_type"] for e in events}
    assert "project.created" in event_types
    assert "member.added" in event_types
    assert "owner.added" in event_types
    assert "owner.preferences_updated" in event_types
