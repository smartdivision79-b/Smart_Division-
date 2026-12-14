"""Fairness scorecards, alternative comparison, comments, voting, and unanimous approval tests."""

import json

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.models.layout import Layout
from app.services.revisions import invalidate_stale_votes_for_layout
from tests.conftest import register_and_login


def test_fairness_scorecard_comparison_and_comments(client: TestClient) -> None:
    """Verify transparent metrics, weight sensitivity, side-by-side comparison, and comments."""
    admin_headers, _ = register_and_login(
        client, email="lead_f@example.com", display_name="Lead Fairness"
    )
    viewer_headers, _ = register_and_login(
        client, email="viewer_f@example.com", display_name="Read Viewer"
    )

    proj_id = client.post(
        "/projects", headers=admin_headers, json={"name": "Fairness Comparison Project"}
    ).json()["id"]
    client.post(
        f"/projects/{proj_id}/members",
        headers=admin_headers,
        json={
            "email": "viewer_f@example.com",
            "role": "read_only_viewer",
            "invitation_status": "active",
        },
    )

    parcel_id = client.post(
        f"/projects/{proj_id}/parcels", headers=admin_headers, json={"name": "Rect 6000"}
    ).json()["id"]
    rect = {"type": "Polygon", "coordinates": [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]]}
    client.post(
        f"/parcels/{parcel_id}/imports",
        headers=admin_headers,
        files={"file": ("rect.geojson", json.dumps(rect).encode("utf-8"), "application/json")},
        data={"crs": "LOCAL:METRIC"},
    )
    for name in ["Owner A", "Owner B", "Owner C", "Owner D"]:
        client.post(
            f"/projects/{proj_id}/owners", headers=admin_headers, json={"display_name": name}
        )

    layouts = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=admin_headers,
        json={"parcel_id": parcel_id, "shared_road_area_sqm": 600.0, "num_alternatives": 3},
    ).json()
    lay_a, lay_b = layouts[0], layouts[1]

    # Metrics scorecard exposes weights, data sources, uncertainty, and separate hard status
    sc_default = client.get(f"/layouts/{lay_a['id']}/metrics", headers=admin_headers)
    assert sc_default.status_code == 200
    d_json = sc_default.json()
    assert d_json["hard_constraint_status"] == "pass"
    assert abs(sum(d_json["weights"].values()) - 1.0) < 1e-3
    assert len(d_json["owners"]) == 4
    assert len(d_json["owners"][0]["criteria"]) == 5
    assert "data_source" in d_json["owners"][0]["criteria"][0]
    assert "uncertainty" in d_json["owners"][0]["criteria"][0]

    # Configurable weights visibly update normalized weights
    sc_weighted = client.get(
        f"/layouts/{lay_a['id']}/metrics?w_access=8.0&w_area=1.0&w_shape=1.0&w_pref=0.0&w_burden=0.0",
        headers=admin_headers,
    ).json()
    assert abs(sc_weighted["weights"]["access"] - 0.8) < 1e-3

    # Side-by-side comparison returns both alternatives & trade-off explanations
    comp = client.get(
        f"/layouts/{lay_a['id']}/comparison?compare_ids={lay_b['id']}",
        headers=viewer_headers,
    )
    assert comp.status_code == 200
    assert len(comp.json()["scorecards"]) == 2
    assert len(comp.json()["comparison_explanations"]) >= 2

    # Comments on map location (admin allowed, read_only_viewer blocked)
    c_denied = client.post(
        f"/projects/{proj_id}/comments",
        headers=viewer_headers,
        json={"layout_id": lay_a["id"], "body": "Cannot comment"},
    )
    assert c_denied.status_code == 403

    c_ok = client.post(
        f"/projects/{proj_id}/comments",
        headers=admin_headers,
        json={
            "layout_id": lay_a["id"],
            "plot_id": lay_a["plots"][0]["id"],
            "map_x": 25.0,
            "map_y": 30.0,
            "body": "Frontage along south road looks clean.",
        },
    )
    assert c_ok.status_code == 201
    assert c_ok.json()["map_x"] == 25.0

    listed_comments = client.get(
        f"/projects/{proj_id}/comments?layout_id={lay_a['id']}", headers=viewer_headers
    ).json()
    assert len(listed_comments) == 1


def test_unanimous_voting_disagreement_stale_invalidation_and_approval_lock(
    client: TestClient, session: Session
) -> None:
    """Verify full Section 11 & 13 unanimous voting lifecycle across 4 required approvers."""
    u1_h, u1 = register_and_login(client, email="a1@example.com", display_name="Approver 1")
    u2_h, _ = register_and_login(client, email="a2@example.com", display_name="Approver 2")
    u3_h, _ = register_and_login(client, email="a3@example.com", display_name="Approver 3")
    u4_h, _ = register_and_login(client, email="a4@example.com", display_name="Approver 4")
    obs_h, _ = register_and_login(client, email="obs@example.com", display_name="Observer")

    proj_id = client.post("/projects", headers=u1_h, json={"name": "Four-Owner Consensus"}).json()[
        "id"
    ]

    # Mark creator as required approver too, plus 3 co-owners + 1 non-approver observer
    members_u1 = client.get(f"/projects/{proj_id}/members", headers=u1_h).json()
    u1_member_id = next(m["id"] for m in members_u1 if m["user_id"] == u1["id"])
    client.patch(
        f"/projects/{proj_id}/members/{u1_member_id}",
        headers=u1_h,
        json={"is_required_approver": True},
    )
    for email in ["a2@example.com", "a3@example.com", "a4@example.com"]:
        client.post(
            f"/projects/{proj_id}/members",
            headers=u1_h,
            json={
                "email": email,
                "role": "participant",
                "is_required_approver": True,
                "invitation_status": "active",
            },
        )
    client.post(
        f"/projects/{proj_id}/members",
        headers=u1_h,
        json={
            "email": "obs@example.com",
            "role": "reviewer",
            "is_required_approver": False,
            "invitation_status": "active",
        },
    )

    parcel_id = client.post(
        f"/projects/{proj_id}/parcels", headers=u1_h, json={"name": "Rect 6000"}
    ).json()["id"]
    rect = {"type": "Polygon", "coordinates": [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]]}
    client.post(
        f"/parcels/{parcel_id}/imports",
        headers=u1_h,
        files={"file": ("rect.geojson", json.dumps(rect).encode("utf-8"), "application/json")},
        data={"crs": "LOCAL:METRIC"},
    )
    for name in ["Owner 1", "Owner 2", "Owner 3", "Owner 4"]:
        client.post(f"/projects/{proj_id}/owners", headers=u1_h, json={"display_name": name})

    layouts = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=u1_h,
        json={"parcel_id": parcel_id, "shared_road_area_sqm": 600.0, "num_alternatives": 2},
    ).json()
    opt_a, opt_b = layouts[0], layouts[1]

    # Non-approver observer cannot vote
    assert (
        client.post(
            f"/projects/{proj_id}/votes", headers=obs_h, json={"layout_id": opt_a["id"]}
        ).status_code
        == 403
    )

    # First vote -> waiting_for_votes
    t1 = client.post(
        f"/projects/{proj_id}/votes",
        headers=u1_h,
        json={"layout_id": opt_a["id"], "rationale": "Prefer vertical strips"},
    )
    assert t1.status_code == 200
    assert t1.json()["consensus_status"] == "waiting_for_votes"
    assert t1.json()["active_valid_vote_count"] == 1

    # Second approver votes for Option B -> disagreement
    t2 = client.post(
        f"/projects/{proj_id}/votes",
        headers=u2_h,
        json={"layout_id": opt_b["id"], "rationale": "Prefer central spine frontage"},
    ).json()
    assert t2["consensus_status"] == "disagreement"
    assert len(t2["distribution"]) == 2

    # Premature approval lock must fail
    premature = client.post(
        f"/projects/{proj_id}/approvals",
        headers=u1_h,
        json={"layout_id": opt_b["id"], "layout_version": 1, "acknowledge_notice": True},
    )
    assert premature.status_code == 409

    # Remaining approvers + Approver 1 change vote to Option B v1 -> unanimous_ready
    client.post(f"/projects/{proj_id}/votes", headers=u3_h, json={"layout_id": opt_b["id"]})
    client.post(f"/projects/{proj_id}/votes", headers=u4_h, json={"layout_id": opt_b["id"]})
    t_unanimous = client.post(
        f"/projects/{proj_id}/votes", headers=u1_h, json={"layout_id": opt_b["id"]}
    ).json()
    assert t_unanimous["consensus_status"] == "unanimous_ready"
    assert t_unanimous["unanimous_layout_id"] == opt_b["id"]
    assert t_unanimous["unanimous_layout_version"] == 1
    # Vote history retained (superseded vote preserved)
    assert any(h["vote_status"] == "superseded" for h in t_unanimous["history"])

    # Simulate layout edit bumping Option B to version 2 -> invalidates stale v1 votes!
    db_lay_b = session.get(Layout, opt_b["id"])
    assert db_lay_b is not None
    db_lay_b.version = 2
    session.add(db_lay_b)
    stale_count = invalidate_stale_votes_for_layout(session, layout=db_lay_b)
    session.commit()
    assert stale_count == 4

    tally_after_edit = client.get(f"/projects/{proj_id}/votes", headers=u1_h).json()
    assert tally_after_edit["consensus_status"] == "waiting_for_votes"
    assert tally_after_edit["active_valid_vote_count"] == 0

    # All 4 approvers vote for Option B v2
    for hdrs in [u1_h, u2_h, u3_h, u4_h]:
        resp = client.post(
            f"/projects/{proj_id}/votes",
            headers=hdrs,
            json={"layout_id": opt_b["id"], "layout_version": 2},
        )
        assert resp.status_code == 200
    assert resp.json()["consensus_status"] == "unanimous_ready"

    # Finalize unanimous approval -> locks layout v2 and sets project status = owners_agreed
    app_resp = client.post(
        f"/projects/{proj_id}/approvals",
        headers=u1_h,
        json={"layout_id": opt_b["id"], "layout_version": 2, "acknowledge_notice": True},
    )
    assert app_resp.status_code == 201, app_resp.text
    approval = app_resp.json()
    assert approval["layout_version"] == 2
    assert "owners agreed to this proposal in smart division" in approval["notice_text"].lower()
    assert "not proof of legal title" in approval["notice_text"].lower()

    # Project status is owners_agreed and Option B is locked
    proj_after = client.get(f"/projects/{proj_id}", headers=u1_h).json()
    assert proj_after["status"] == "owners_agreed"
    lay_after = client.get(f"/layouts/{opt_b['id']}", headers=u1_h).json()
    assert lay_after["is_locked"] is True
    assert lay_after["status"] == "locked"

    # Cannot change vote after unanimous lock
    locked_vote = client.post(
        f"/projects/{proj_id}/votes", headers=u2_h, json={"layout_id": opt_a["id"]}
    )
    assert locked_vote.status_code == 409

    # Revisions snapshot list exists
    revs = client.get(f"/projects/{proj_id}/revisions", headers=u1_h).json()
    assert len(revs) >= 3  # 2 initial generated + 1 unanimous lock snapshot


def test_step10_preference_scoring_optional_valuation_and_legal_safeguards(
    client: TestClient,
) -> None:
    """Verify Step 10 preference breakdown, non-fabricated optional valuation, and disclaimers."""
    headers, _ = register_and_login(client, email="step10@example.com", display_name="Step10 Lead")
    proj_id = client.post(
        "/projects",
        headers=headers,
        json={"name": "Step 10 Valuation & Fairness", "currency": "INR"},
    ).json()["id"]

    parcel_id = client.post(
        f"/projects/{proj_id}/parcels", headers=headers, json={"name": "Survey 108"}
    ).json()["id"]
    rect = {"type": "Polygon", "coordinates": [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]]}
    client.post(
        f"/parcels/{parcel_id}/imports",
        headers=headers,
        files={"file": ("rect.geojson", json.dumps(rect).encode("utf-8"), "application/json")},
        data={"crs": "LOCAL:METRIC"},
    )
    client.post(
        f"/parcels/{parcel_id}/site-features",
        headers=headers,
        json={
            "notes": "East irrigation channel",
            "features": [
                {
                    "feature_type": "water_body",
                    "label": "East Canal",
                    "geometry": {"type": "LineString", "coordinates": [[99, 5], [99, 55]]},
                }
            ],
        },
    )

    o_west = client.post(
        f"/projects/{proj_id}/owners",
        headers=headers,
        json={"display_name": "Raju", "ownership_share": 50.0},
    ).json()
    o_east = client.post(
        f"/projects/{proj_id}/owners",
        headers=headers,
        json={"display_name": "Sita", "ownership_share": 50.0},
    ).json()
    client.put(
        f"/owners/{o_west['id']}/preferences",
        headers=headers,
        json={
            "preferences": [
                {
                    "preference_type": "preferred_location",
                    "value_json": {"zone": "west"},
                    "priority": "must_have",
                    "priority_rank": 1,
                }
            ]
        },
    )
    client.put(
        f"/owners/{o_east['id']}/preferences",
        headers=headers,
        json={
            "preferences": [
                {
                    "preference_type": "water_access",
                    "value_json": {"preferred": True},
                    "priority": "must_have",
                    "priority_rank": 1,
                }
            ]
        },
    )

    layouts = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=headers,
        json={"parcel_id": parcel_id, "shared_road_area_sqm": 600.0, "num_alternatives": 2},
    ).json()
    lay_a = layouts[0]

    # 1. Without reliable rate entered, valuation stays empty (never fabricated)
    comp_no_val = client.get(f"/layouts/{lay_a['id']}/comparison", headers=headers)
    assert comp_no_val.status_code == 200
    sc0 = comp_no_val.json()["scorecards"][0]
    assert sc0["project_summary"]["valuation_status"] == "unavailable_no_reliable_rate"
    assert all(c["estimated_value"] is None for c in sc0["owners"])
    assert "not proof of legal fairness" in sc0["legal_fairness_disclaimer"].lower()
    assert len(sc0["scoring_methodology"]) >= 4
    # Preference details include Step 3-8 preferences for each owner
    assert any(
        d["preference_type"] == "water_access"
        for card in sc0["owners"]
        for d in card["preference_details"]
    )

    # 2. Providing query rate without valuation_source is rejected (422)
    bad_val = client.get(f"/layouts/{lay_a['id']}/metrics?rate_per_sqm=2500", headers=headers)
    assert bad_val.status_code == 422

    # 3. Persisting sourced rate on parcel registration flows into fairness comparison
    reg_upd = client.patch(
        f"/parcels/{parcel_id}/registration",
        headers=headers,
        json={
            "estimated_rate_per_sqm": 2500.0,
            "valuation_source": "Sub-Registrar Circle Rate 2026",
            "valuation_date": "2026-12-01",
        },
    )
    assert reg_upd.status_code == 200, reg_upd.text
    assert reg_upd.json()["registration"]["estimated_rate_per_sqm"] == 2500.0

    comp_with_val = client.get(f"/layouts/{lay_a['id']}/comparison", headers=headers)
    assert comp_with_val.status_code == 200
    sc_val = comp_with_val.json()["scorecards"][0]
    assert sc_val["project_summary"]["valuation_status"] == "provisional_rate_applied"
    assert sc_val["project_summary"]["valuation_is_provisional"] is True
    assert sc_val["project_summary"]["valuation_source"] == "Sub-Registrar Circle Rate 2026"
    # 5,400 m2 * 2,500 INR = 13,500,000 INR total provisional value
    assert abs(sc_val["project_summary"]["total_estimated_value"] - 13500000.0) < 100.0
    for card in sc_val["owners"]:
        assert card["estimated_value"] is not None
        assert abs(card["value_share_pct"] - 50.0) < 1.0


def test_step12_change_requests_responses_rbac_and_audit(client: TestClient) -> None:
    """Verify co-owner change request submission, responder RBAC, timestamps, and lock gate."""
    admin_h, _ = register_and_login(client, email="cr_admin@example.com", display_name="Admin")
    part_h, _ = register_and_login(client, email="cr_part@example.com", display_name="CoOwner B")
    viewer_h, _ = register_and_login(
        client, email="cr_viewer@example.com", display_name="Read Viewer"
    )

    proj_id = client.post(
        "/projects", headers=admin_h, json={"name": "Step 12 Review Workflow"}
    ).json()["id"]
    for email, role, app in [
        ("cr_part@example.com", "participant", True),
        ("cr_viewer@example.com", "read_only_viewer", False),
    ]:
        client.post(
            f"/projects/{proj_id}/members",
            headers=admin_h,
            json={
                "email": email,
                "role": role,
                "is_required_approver": app,
                "invitation_status": "active",
            },
        )

    parcel_id = client.post(
        f"/projects/{proj_id}/parcels", headers=admin_h, json={"name": "Parcel"}
    ).json()["id"]
    rect = {"type": "Polygon", "coordinates": [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]]}
    client.post(
        f"/parcels/{parcel_id}/imports",
        headers=admin_h,
        files={"file": ("rect.geojson", json.dumps(rect).encode("utf-8"), "application/json")},
        data={"crs": "LOCAL:METRIC"},
    )
    for nm in ["Owner 1", "Owner 2"]:
        client.post(f"/projects/{proj_id}/owners", headers=admin_h, json={"display_name": nm})
    layouts = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=admin_h,
        json={"parcel_id": parcel_id, "shared_road_area_sqm": 600.0, "num_alternatives": 2},
    ).json()
    lay = layouts[0]

    # Read-only viewer cannot submit a change request (403)
    assert (
        client.post(
            f"/projects/{proj_id}/change-requests",
            headers=viewer_h,
            json={
                "layout_id": lay["id"],
                "title": "Blocked viewer request",
                "description": "Viewer cannot request changes.",
            },
        ).status_code
        == 403
    )

    # Co-owner participant submits a structured change request -> status=open, version captured
    cr_res = client.post(
        f"/projects/{proj_id}/change-requests",
        headers=part_h,
        json={
            "layout_id": lay["id"],
            "category": "boundary_adjustment",
            "title": "Shift Plot B shared fence 2 m east",
            "description": "Improves turning clearance near the southern access road.",
        },
    )
    assert cr_res.status_code == 201, cr_res.text
    cr = cr_res.json()
    assert cr["status"] == "open"
    assert cr["layout_version"] == 1
    assert cr["requester_display_name"] == "CoOwner B"

    # Participant cannot self-accept their own change request (403)
    assert (
        client.post(
            f"/change-requests/{cr['id']}/respond",
            headers=part_h,
            json={"status": "accepted", "response_note": "Self approve"},
        ).status_code
        == 403
    )

    # Project owner records an official response with timestamp
    resp = client.post(
        f"/change-requests/{cr['id']}/respond",
        headers=admin_h,
        json={
            "status": "accepted",
            "response_note": "Agreed; surveyor will shift the shared fence 2 m east in v2.",
        },
    )
    assert resp.status_code == 200, resp.text
    updated = resp.json()
    assert updated["status"] == "accepted"
    assert updated["responded_by_display_name"] == "Admin"
    assert updated["responded_at"] is not None

    listed = client.get(f"/projects/{proj_id}/change-requests", headers=viewer_h).json()
    assert len(listed) == 1
    assert listed[0]["status"] == "accepted"
