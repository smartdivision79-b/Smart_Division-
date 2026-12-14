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


def test_step1_share_total_validation_unknown_flags_and_verification_safeguards(
    client: TestClient,
) -> None:
    """Verify Step 1: 100% share checks, unknown flags, unverified default, and record checks."""
    admin_headers, _ = register_and_login(
        client, email="step1-admin@example.com", display_name="Lead Co-Owner"
    )
    viewer_headers, _ = register_and_login(
        client, email="step1-viewer@example.com", display_name="Project Viewer"
    )
    project_id = client.post(
        "/projects",
        headers=admin_headers,
        json={"name": "Step 1 Sample Partition", "location": "Guntur"},
    ).json()["id"]

    assert (
        client.post(
            f"/projects/{project_id}/members",
            headers=admin_headers,
            json={
                "email": "step1-viewer@example.com",
                "role": "read_only_viewer",
                "is_required_approver": False,
                "invitation_status": "active",
            },
        ).status_code
        == 201
    )

    # Empty project share summary
    empty_summary = client.get(
        f"/projects/{project_id}/owners/summary", headers=admin_headers
    ).json()
    assert empty_summary["share_validation_status"] == "no_owners"

    # Add 3 sample co-owners: 40%, 35%, and unknown share
    ravi = client.post(
        f"/projects/{project_id}/owners",
        headers=admin_headers,
        json={
            "display_name": "Ravi Kumar",
            "contact_reference": "+91-9000000101",
            "ownership_share": 40.0,
        },
    ).json()
    sita = client.post(
        f"/projects/{project_id}/owners",
        headers=admin_headers,
        json={
            "display_name": "Sita Devi",
            "contact_reference": "+91-9000000102",
            "ownership_share": 35.0,
        },
    ).json()
    kiran = client.post(
        f"/projects/{project_id}/owners",
        headers=admin_headers,
        json={"display_name": "Kiran Rao"},
    ).json()

    # Safeguard: adding names always keeps ownership marked unverified initially
    assert ravi["ownership_verification_status"] == "unverified"
    assert sita["ownership_verification_status"] == "unverified"
    assert kiran["ownership_verification_status"] == "unverified"

    summary_partial = client.get(
        f"/projects/{project_id}/owners/summary", headers=admin_headers
    ).json()
    assert summary_partial["share_validation_status"] == "mixed_incomplete_and_unknown"
    assert summary_partial["entered_share_total_pct"] == 75.0
    assert summary_partial["remaining_share_pct"] == 25.0
    assert summary_partial["unknown_share_owner_names"] == ["Kiran Rao"]
    assert summary_partial["unverified_owner_count"] == 3

    # Exceeding 100% combined share must be rejected
    over_100 = client.patch(
        f"/owners/{kiran['id']}",
        headers=admin_headers,
        json={"ownership_share": 30.0},
    )
    assert over_100.status_code == 422

    # Completing remaining 25% yields valid 100% total
    complete_resp = client.patch(
        f"/owners/{kiran['id']}",
        headers=admin_headers,
        json={"ownership_share": 25.0},
    )
    assert complete_resp.status_code == 200
    summary_100 = client.get(f"/projects/{project_id}/owners/summary", headers=admin_headers).json()
    assert summary_100["share_validation_status"] == "valid_100"
    assert summary_100["entered_share_total_pct"] == 100.0
    assert summary_100["remaining_share_pct"] == 0.0

    # Marking records_checked requires a non-blank supporting_record_reference
    no_ref = client.patch(
        f"/owners/{sita['id']}",
        headers=admin_headers,
        json={"ownership_verification_status": "records_checked"},
    )
    assert no_ref.status_code == 422

    checked = client.patch(
        f"/owners/{sita['id']}",
        headers=admin_headers,
        json={
            "ownership_verification_status": "records_checked",
            "supporting_record_reference": "Pattadar Passbook #AP-2024-8891",
        },
    )
    assert checked.status_code == 200
    assert checked.json()["ownership_verification_status"] == "records_checked"
    assert checked.json()["supporting_record_reference"] == "Pattadar Passbook #AP-2024-8891"

    # Privacy: read-only viewer cannot see supporting_record_reference or contact_reference
    viewer_list = client.get(f"/projects/{project_id}/owners", headers=viewer_headers).json()
    viewer_sita = next(o for o in viewer_list if o["id"] == sita["id"])
    assert viewer_sita["contact_reference"] is None
    assert viewer_sita["supporting_record_reference"] is None
    assert viewer_sita["ownership_verification_status"] == "records_checked"

    # Changing Sita's share resets ownership verification back to unverified
    share_changed = client.patch(
        f"/owners/{sita['id']}",
        headers=admin_headers,
        json={"ownership_share": 34.0},
    )
    assert share_changed.status_code == 200
    assert share_changed.json()["ownership_verification_status"] == "unverified"


def test_step3_structured_owner_requirements_form_validation_and_persistence(
    client: TestClient,
) -> None:
    """Verify Step 3 requirements: location, water, agricultural use, shape, and road distance."""
    admin_headers, _ = register_and_login(
        client, email="step3-admin@example.com", display_name="Agri Planner"
    )
    project_id = client.post(
        "/projects",
        headers=admin_headers,
        json={"name": "Step 3 Farm Requirements", "location": "Khammam"},
    ).json()["id"]

    farmer = client.post(
        f"/projects/{project_id}/owners",
        headers=admin_headers,
        json={"display_name": "Farmer Venkat", "ownership_share": 50.0},
    ).json()

    # Invalid distance_from_road_m (min_m > max_m), empty location, empty agri use rejected
    bad_dist = client.put(
        f"/owners/{farmer['id']}/preferences",
        headers=admin_headers,
        json={
            "preferences": [
                {
                    "preference_type": "distance_from_road_m",
                    "value_json": {"min_m": 40, "max_m": 15},
                    "priority": "important",
                }
            ]
        },
    )
    assert bad_dist.status_code == 422

    bad_zone = client.put(
        f"/owners/{farmer['id']}/preferences",
        headers=admin_headers,
        json={
            "preferences": [
                {
                    "preference_type": "preferred_location",
                    "value_json": {"zone": "   "},
                    "priority": "important",
                }
            ]
        },
    )
    assert bad_zone.status_code == 422

    bad_agri = client.put(
        f"/owners/{farmer['id']}/preferences",
        headers=admin_headers,
        json={
            "preferences": [
                {
                    "preference_type": "agricultural_use",
                    "value_json": {"intended_use": ""},
                    "priority": "nice_to_have",
                }
            ]
        },
    )
    assert bad_agri.status_code == 422

    # Valid complete Step 3 requirement set persists cleanly
    saved = client.put(
        f"/owners/{farmer['id']}/preferences",
        headers=admin_headers,
        json={
            "preferences": [
                {
                    "preference_type": "target_area_sqm",
                    "value_json": {"area_sqm": 2200},
                    "priority": "must_have",
                    "weight": 4.0,
                    "is_hard_constraint": True,
                },
                {
                    "preference_type": "preferred_location",
                    "value_json": {"zone": "north"},
                    "priority": "important",
                    "weight": 3.0,
                },
                {
                    "preference_type": "frontage_min_m",
                    "value_json": {"min_m": 15},
                    "priority": "must_have",
                    "is_hard_constraint": True,
                },
                {
                    "preference_type": "preferred_shape",
                    "value_json": {"shape": "rectangular"},
                    "priority": "important",
                },
                {
                    "preference_type": "water_access",
                    "value_json": {"preferred": True, "source": "canal"},
                    "priority": "must_have",
                },
                {
                    "preference_type": "agricultural_use",
                    "value_json": {"intended_use": "paddy"},
                    "priority": "important",
                },
                {
                    "preference_type": "distance_from_road_m",
                    "value_json": {"min_m": 10, "max_m": 35},
                    "priority": "nice_to_have",
                },
                {
                    "preference_type": "special_notes",
                    "value_json": {"note": "Prefer shade trees along eastern bund"},
                    "priority": "nice_to_have",
                },
            ]
        },
    )
    assert saved.status_code == 200, saved.text
    prefs = saved.json()["current_preferences"]
    assert len(prefs) == 8
    by_type = {p["preference_type"]: p["value_json"] for p in prefs}
    assert by_type["preferred_location"] == {"zone": "north"}
    assert by_type["water_access"] == {"preferred": True, "source": "canal"}
    assert by_type["agricultural_use"] == {"intended_use": "paddy"}
    assert by_type["distance_from_road_m"] == {"min_m": 10, "max_m": 35}


def test_step4_priority_ranking_essential_vs_flexible_and_rationale(
    client: TestClient,
) -> None:
    """Verify Step 4: explicit rank ordering, distinct rank check, essential/soft, rationale."""
    admin_headers, _ = register_and_login(
        client, email="step4-admin@example.com", display_name="Lead Planner"
    )
    project_id = client.post(
        "/projects",
        headers=admin_headers,
        json={"name": "Step 4 Priority Order", "location": "Warangal"},
    ).json()["id"]

    owner = client.post(
        f"/projects/{project_id}/owners",
        headers=admin_headers,
        json={"display_name": "Meena Reddy", "ownership_share": 50.0},
    ).json()

    # Duplicate priority_rank values must be rejected with 422
    dup_ranks = client.put(
        f"/owners/{owner['id']}/preferences",
        headers=admin_headers,
        json={
            "preferences": [
                {
                    "preference_type": "road_access",
                    "value_json": {"access": "direct_road"},
                    "priority": "must_have",
                    "priority_rank": 1,
                    "is_hard_constraint": True,
                },
                {
                    "preference_type": "corner_plot",
                    "value_json": {"preferred": True},
                    "priority": "nice_to_have",
                    "priority_rank": 1,
                    "is_hard_constraint": False,
                },
            ]
        },
    )
    assert dup_ranks.status_code == 422

    # Out-of-order submission with explicit ranks & rationales must sort #1 -> #2 -> #3
    saved = client.put(
        f"/owners/{owner['id']}/preferences",
        headers=admin_headers,
        json={
            "preferences": [
                {
                    "preference_type": "corner_plot",
                    "value_json": {"preferred": True},
                    "priority": "nice_to_have",
                    "priority_rank": 3,
                    "weight": 1.5,
                    "is_hard_constraint": False,
                    "rationale": "Helpful for side gate, but flexible.",
                },
                {
                    "preference_type": "road_access",
                    "value_json": {"access": "direct_road"},
                    "priority": "must_have",
                    "priority_rank": 1,
                    "weight": 5.0,
                    "is_hard_constraint": True,
                    "rationale": "  Requires direct tractor entry for harvest  ",
                },
                {
                    "preference_type": "water_access",
                    "value_json": {"preferred": True, "source": "canal"},
                    "priority": "important",
                    "priority_rank": 2,
                    "weight": 3.0,
                    "is_hard_constraint": False,
                    "rationale": "Secondary irrigation channel preferred.",
                },
            ]
        },
    )
    assert saved.status_code == 200, saved.text
    prefs = saved.json()["current_preferences"]
    assert [(p["priority_rank"], p["preference_type"], p["is_hard_constraint"]) for p in prefs] == [
        (1, "road_access", True),
        (2, "water_access", False),
        (3, "corner_plot", False),
    ]
    assert prefs[0]["rationale"] == "Requires direct tractor entry for harvest"

    # GET /projects/{project_id}/owners also preserves rank order and rationale
    owners_list = client.get(f"/projects/{project_id}/owners", headers=admin_headers).json()
    meena_prefs = owners_list[0]["current_preferences"]
    assert [p["priority_rank"] for p in meena_prefs] == [1, 2, 3]
    assert meena_prefs[1]["rationale"] == "Secondary irrigation channel preferred."


def test_step5_cross_owner_requirement_analysis_compatible_conflicts_and_gaps(
    client: TestClient,
) -> None:
    """Verify Step 5 analysis detects compatibility, conflicts, missing info & priority summary."""
    admin_headers, _ = register_and_login(
        client, email="step5-admin@example.com", display_name="Analysis Lead"
    )
    project_id = client.post(
        "/projects",
        headers=admin_headers,
        json={
            "name": "Step 5 Analysis Parcel",
            "location": "Nizamabad",
            "estimated_area_value": 4000,
            "estimated_area_unit": "m2",
        },
    ).json()["id"]

    # Add a 400 m2 shared road reserve constraint (net available = 3600 m2)
    assert (
        client.post(
            f"/projects/{project_id}/constraints",
            headers=admin_headers,
            json={
                "type": "shared_road_reserve",
                "parameters_json": {"area_sqm": 400, "width_m": 6},
                "severity": "hard",
                "enabled": True,
            },
        ).status_code
        == 201
    )

    lakshmi = client.post(
        f"/projects/{project_id}/owners",
        headers=admin_headers,
        json={"display_name": "Lakshmi", "ownership_share": 50.0},
    ).json()
    ramesh = client.post(
        f"/projects/{project_id}/owners",
        headers=admin_headers,
        json={"display_name": "Ramesh", "ownership_share": 30.0},
    ).json()
    suresh = client.post(
        f"/projects/{project_id}/owners",
        headers=admin_headers,
        json={"display_name": "Suresh"},
    ).json()

    assert (
        client.put(
            f"/owners/{lakshmi['id']}/preferences",
            headers=admin_headers,
            json={
                "preferences": [
                    {
                        "preference_type": "preferred_location",
                        "value_json": {"zone": "north"},
                        "priority": "must_have",
                        "priority_rank": 1,
                        "is_hard_constraint": True,
                        "rationale": "Facing highway entry",
                    },
                    {
                        "preference_type": "target_area_sqm",
                        "value_json": {"area_sqm": 2500},
                        "priority": "must_have",
                        "priority_rank": 2,
                        "is_hard_constraint": True,
                    },
                    {
                        "preference_type": "road_access",
                        "value_json": {"access": "direct_road"},
                        "priority": "important",
                        "priority_rank": 3,
                    },
                    {
                        "preference_type": "water_access",
                        "value_json": {"preferred": True, "source": "canal"},
                        "priority": "important",
                        "priority_rank": 4,
                    },
                ]
            },
        ).status_code
        == 200
    )

    assert (
        client.put(
            f"/owners/{ramesh['id']}/preferences",
            headers=admin_headers,
            json={
                "preferences": [
                    {
                        "preference_type": "preferred_location",
                        "value_json": {"zone": "north"},
                        "priority": "important",
                        "priority_rank": 1,
                    },
                    {
                        "preference_type": "target_area_sqm",
                        "value_json": {"area_sqm": 1800},
                        "priority": "must_have",
                        "priority_rank": 2,
                        "is_hard_constraint": True,
                    },
                    {
                        "preference_type": "road_access",
                        "value_json": {"access": "direct_road"},
                        "priority": "important",
                        "priority_rank": 3,
                    },
                    {
                        "preference_type": "special_notes",
                        "value_json": {"note": "Preserve shade near gate"},
                        "priority": "nice_to_have",
                        "priority_rank": 4,
                    },
                ]
            },
        ).status_code
        == 200
    )

    resp = client.get(
        f"/projects/{project_id}/owners/requirement-analysis",
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    analysis = resp.json()

    assert analysis["readiness_status"] == "conflicts_detected"
    assert analysis["active_owner_count"] == 3
    assert analysis["owners_with_preferences_count"] == 2
    assert analysis["available_area_sqm"] == 4000.0
    assert analysis["reserved_area_sqm"] == 400.0

    conflict_types = {c["conflict_type"] for c in analysis["conflicts"]}
    assert "target_area_exceeds_available" in conflict_types
    assert "competing_location_zone" in conflict_types
    assert "unverified_water_source" in conflict_types

    compat_titles = {c["title"] for c in analysis["compatible_items"]}
    assert "Aligned internal road-access needs" in compat_titles

    gaps_blob = " ".join(
        f"{g['owner_name'] or ''}:{g['issue']}" for g in analysis["missing_or_unclear"]
    )
    assert "Suresh" in gaps_blob
    assert "80.0%" in gaps_blob
    assert "special note" in gaps_blob.lower()

    summaries_by_name = {s["display_name"]: s for s in analysis["owner_summaries"]}
    assert summaries_by_name["Lakshmi"]["essential_count"] == 2
    assert summaries_by_name["Lakshmi"]["flexible_count"] == 2
    assert summaries_by_name["Lakshmi"]["priorities"][0]["summary"] == "Preferred zone: north"
    assert summaries_by_name["Suresh"]["priorities"] == []
    assert "Ownership share % not yet entered" in summaries_by_name["Suresh"]["missing_notes"]

    # Resolving area overflow + zone contention + missing owner inputs transitions cleanly
    assert (
        client.patch(
            f"/owners/{suresh['id']}",
            headers=admin_headers,
            json={"ownership_share": 20.0},
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/owners/{lakshmi['id']}/preferences",
            headers=admin_headers,
            json={
                "preferences": [
                    {
                        "preference_type": "preferred_location",
                        "value_json": {"zone": "north"},
                        "priority": "must_have",
                        "priority_rank": 1,
                    },
                    {
                        "preference_type": "target_area_sqm",
                        "value_json": {"area_sqm": 1800},
                        "priority": "must_have",
                        "priority_rank": 2,
                    },
                ]
            },
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/owners/{ramesh['id']}/preferences",
            headers=admin_headers,
            json={
                "preferences": [
                    {
                        "preference_type": "preferred_location",
                        "value_json": {"zone": "south"},
                        "priority": "important",
                        "priority_rank": 1,
                    },
                    {
                        "preference_type": "target_area_sqm",
                        "value_json": {"area_sqm": 1100},
                        "priority": "important",
                        "priority_rank": 2,
                    },
                ]
            },
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/owners/{suresh['id']}/preferences",
            headers=admin_headers,
            json={
                "preferences": [
                    {
                        "preference_type": "target_area_sqm",
                        "value_json": {"area_sqm": 600},
                        "priority": "important",
                        "priority_rank": 1,
                    }
                ]
            },
        ).status_code
        == 200
    )

    clean_analysis = client.get(
        f"/projects/{project_id}/owners/requirement-analysis",
        headers=admin_headers,
    ).json()
    assert clean_analysis["readiness_status"] == "ready_for_matching"
    assert clean_analysis["conflicts"] == []
    clean_compat = {c["title"] for c in clean_analysis["compatible_items"]}
    assert "Complete 100% ownership shares" in clean_compat
    assert "Target plot areas fit within parcel capacity" in clean_compat
    assert "Non-overlapping preferred zones" in clean_compat


def test_step8_preference_matching_solver_tradeoffs_and_uncertainty(client: TestClient) -> None:
    """Verify Step 8 SciPy matching across land features, conflicts, trade-offs & uncertainty."""
    import json

    headers, _ = register_and_login(
        client, email="step8-admin@example.com", display_name="Matching Planner"
    )
    project_id = client.post(
        "/projects",
        headers=headers,
        json={"name": "Step 8 Matching Valley", "location": "Guntur"},
    ).json()["id"]

    # Manual provisional parcel first (pre-layout zone suitability mode)
    manual_parcel_id = client.post(
        f"/projects/{project_id}/parcels",
        headers=headers,
        json={"name": "Draft Block", "length_m": 100.0, "width_m": 60.0},
    ).json()["id"]
    assert manual_parcel_id

    arjun = client.post(
        f"/projects/{project_id}/owners",
        headers=headers,
        json={"display_name": "Arjun", "ownership_share": 50.0},
    ).json()
    bhavna = client.post(
        f"/projects/{project_id}/owners",
        headers=headers,
        json={"display_name": "Bhavna", "ownership_share": 50.0},
    ).json()

    assert (
        client.put(
            f"/owners/{arjun['id']}/preferences",
            headers=headers,
            json={
                "preferences": [
                    {
                        "preference_type": "water_access",
                        "value_json": {"preferred": True, "source": "canal"},
                        "priority": "must_have",
                        "priority_rank": 1,
                        "weight": 5.0,
                        "is_hard_constraint": True,
                    },
                    {
                        "preference_type": "preferred_location",
                        "value_json": {"zone": "east"},
                        "priority": "important",
                        "priority_rank": 2,
                        "weight": 4.0,
                    },
                ]
            },
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/owners/{bhavna['id']}/preferences",
            headers=headers,
            json={
                "preferences": [
                    {
                        "preference_type": "preferred_location",
                        "value_json": {"zone": "east"},
                        "priority": "important",
                        "priority_rank": 1,
                        "weight": 4.0,
                    },
                    {
                        "preference_type": "agricultural_use",
                        "value_json": {"intended_use": "orchard"},
                        "priority": "nice_to_have",
                        "priority_rank": 2,
                        "weight": 2.0,
                    },
                ]
            },
        ).status_code
        == 200
    )

    pre_match = client.get(f"/projects/{project_id}/preference-matching", headers=headers)
    assert pre_match.status_code == 200, pre_match.text
    pre_data = pre_match.json()
    assert pre_data["mode"] == "pre_layout_zone_suitability"
    assert pre_data["solver_name"] == "hungarian_optimal_assignment"
    assert pre_data["parcel_is_verified_geometry"] is False
    assert len(pre_data["owner_matches"]) == 2
    assert any("unverified" in flag.lower() for flag in pre_data["uncertainty_flags"])

    # Now import a surveyed parcel + map eastern water body + generate subdivision options
    surveyed_id = client.post(
        f"/projects/{project_id}/parcels",
        headers=headers,
        json={"name": "Surveyed Canal Block"},
    ).json()["id"]
    rect = {"type": "Polygon", "coordinates": [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]]}
    assert (
        client.post(
            f"/parcels/{surveyed_id}/imports",
            headers=headers,
            files={"file": ("canal.geojson", json.dumps(rect).encode("utf-8"), "application/json")},
            data={"crs": "LOCAL:METRIC"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/parcels/{surveyed_id}/site-features",
            headers=headers,
            json={
                "notes": "Eastern irrigation channel",
                "features": [
                    {
                        "feature_type": "water_body",
                        "label": "East Canal",
                        "geometry": {"type": "LineString", "coordinates": [[98, 5], [98, 55]]},
                    }
                ],
            },
        ).status_code
        == 200
    )

    gen = client.post(
        f"/projects/{project_id}/layouts/generate",
        headers=headers,
        json={"parcel_id": surveyed_id, "shared_road_area_sqm": 600.0, "num_alternatives": 2},
    )
    assert gen.status_code == 201, gen.text

    post_match = client.get(f"/projects/{project_id}/preference-matching", headers=headers)
    assert post_match.status_code == 200, post_match.text
    post_data = post_match.json()
    assert post_data["mode"] == "layout_optimization"
    assert post_data["solver_name"] == "hungarian_optimal_assignment"
    assert len(post_data["layout_rankings"]) == 2
    assert len(post_data["owner_matches"]) == 2
    # Competing east-zone claim should surface explicit trade-offs & water distance reasons
    all_reasons = " ".join(r for m in post_data["owner_matches"] for r in m["primary_reasons"])
    assert "mapped water feature" in all_reasons or "East" in all_reasons or "east" in all_reasons
    assert len(post_data["trade_offs"]) >= 1
    assert "provisional" in post_data["disclaimer"].lower()
