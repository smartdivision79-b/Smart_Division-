"""Project CRUD, cross-project isolation, membership, and RBAC enforcement tests."""

from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def test_project_lifecycle_filters_and_invalid_area_rejection(client: TestClient) -> None:
    """Verify project creation, invalid area rejection, search/filter, archive/reopen."""
    owner_headers, _ = register_and_login(
        client, email="owner1@example.com", display_name="Owner One"
    )

    invalid_area = client.post(
        "/projects",
        headers=owner_headers,
        json={
            "name": "Bad Parcel Project",
            "estimated_area_value": -500,
            "estimated_area_unit": "m2",
        },
    )
    assert invalid_area.status_code == 422

    zero_area = client.post(
        "/projects",
        headers=owner_headers,
        json={
            "name": "Zero Area Project",
            "estimated_area_value": 0,
            "estimated_area_unit": "acre",
        },
    )
    assert zero_area.status_code == 422

    created = client.post(
        "/projects",
        headers=owner_headers,
        json={
            "name": "Green Valley Family Land",
            "location": "Pune, India",
            "estimated_area_value": 1.5,
            "estimated_area_unit": "acre",
            "allocation_mode": "equal_area",
            "shared_area_policy": "deduct_shared_first",
        },
    )
    assert created.status_code == 201, created.text
    proj = created.json()
    assert proj["status"] == "draft"
    assert proj["current_user_role"] == "project_owner"
    assert abs(proj["estimated_area_sqm"] - 6070.2846336) < 0.001
    assert proj["estimated_area_is_unverified"] is True

    # Cannot manually mark owners_agreed without voting
    manual_agreed = client.patch(
        f"/projects/{proj['id']}",
        headers=owner_headers,
        json={"status": "owners_agreed"},
    )
    assert manual_agreed.status_code == 400

    # Rename & transition to collecting_requirements
    renamed = client.patch(
        f"/projects/{proj['id']}",
        headers=owner_headers,
        json={
            "name": "Green Valley Subdivision",
            "status": "collecting_requirements",
        },
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Green Valley Subdivision"
    assert renamed.json()["status"] == "collecting_requirements"

    # Search by location and filter by role
    found = client.get(
        "/projects?q=pune&role=project_owner",
        headers=owner_headers,
    )
    assert found.status_code == 200
    assert len(found.json()) == 1

    # Archive hides from default list unless include_archived=true or status=archived
    archived = client.patch(
        f"/projects/{proj['id']}",
        headers=owner_headers,
        json={"status": "archived"},
    )
    assert archived.status_code == 200
    default_list = client.get("/projects", headers=owner_headers)
    assert default_list.json() == []

    archived_list = client.get("/projects?status=archived", headers=owner_headers)
    assert len(archived_list.json()) == 1

    reopened = client.patch(
        f"/projects/{proj['id']}",
        headers=owner_headers,
        json={"status": "draft"},
    )
    assert reopened.status_code == 200
    assert len(client.get("/projects", headers=owner_headers).json()) == 1


def test_cross_project_isolation_and_member_rbac(client: TestClient) -> None:
    """Verify non-members are blocked and roles/invitations/privacy are enforced."""
    owner_headers, _ = register_and_login(
        client, email="lead@example.com", display_name="Lead Owner"
    )
    viewer_headers, viewer_user = register_and_login(
        client, email="viewer@example.com", display_name="Viewer User"
    )
    outsider_headers, _ = register_and_login(
        client, email="outsider@example.com", display_name="Outsider"
    )

    proj_resp = client.post(
        "/projects",
        headers=owner_headers,
        json={"name": "Private Estate", "location": "Bengaluru"},
    )
    project_id = proj_resp.json()["id"]

    # Cross-project access fails safely
    assert client.get(f"/projects/{project_id}", headers=outsider_headers).status_code == 403
    assert (
        client.patch(
            f"/projects/{project_id}", headers=outsider_headers, json={"name": "Hijack"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/projects/{project_id}/owners",
            headers=outsider_headers,
            json={"display_name": "Fake"},
        ).status_code
        == 403
    )
    assert client.get("/projects", headers=outsider_headers).json() == []

    # Invite viewer as INVITED read_only_viewer
    inv_resp = client.post(
        f"/projects/{project_id}/members",
        headers=owner_headers,
        json={
            "email": "viewer@example.com",
            "role": "read_only_viewer",
            "is_required_approver": False,
            "invitation_status": "invited",
        },
    )
    assert inv_resp.status_code == 201
    member_id = inv_resp.json()["id"]

    # Viewer cannot self-elevate role when accepting invite
    elevate_attempt = client.patch(
        f"/projects/{project_id}/members/{member_id}",
        headers=viewer_headers,
        json={"role": "project_owner", "invitation_status": "active"},
    )
    assert elevate_attempt.status_code == 403

    # Viewer accepts invite cleanly
    accept_resp = client.patch(
        f"/projects/{project_id}/members/{member_id}",
        headers=viewer_headers,
        json={"invitation_status": "active"},
    )
    assert accept_resp.status_code == 200
    assert accept_resp.json()["invitation_status"] == "active"

    # Viewer can read project & members, but cannot see lead owner's private email
    members_as_viewer = client.get(f"/projects/{project_id}/members", headers=viewer_headers).json()
    lead_entry = next(m for m in members_as_viewer if m["user_id"] != viewer_user["id"])
    self_entry = next(m for m in members_as_viewer if m["user_id"] == viewer_user["id"])
    assert lead_entry["email"] is None
    assert self_entry["email"] == "viewer@example.com"

    # Viewer cannot mutate project, invite others, or add owners
    assert (
        client.patch(
            f"/projects/{project_id}", headers=viewer_headers, json={"name": "Renamed"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/projects/{project_id}/owners",
            headers=viewer_headers,
            json={"display_name": "Unauthorized Owner"},
        ).status_code
        == 403
    )

    # Cannot demote last active project_owner
    all_members = client.get(f"/projects/{project_id}/members", headers=owner_headers).json()
    lead_member_id = next(m["id"] for m in all_members if m["role"] == "project_owner")
    demote_last = client.patch(
        f"/projects/{project_id}/members/{lead_member_id}",
        headers=owner_headers,
        json={"role": "participant"},
    )
    assert demote_last.status_code == 400


def test_step2_roles_aliases_surveyor_permissions_and_invitation_respond(
    client: TestClient,
) -> None:
    """Verify Step 2: invites, owner/surveyor/viewer roles, accept flow, and strict RBAC."""
    admin_headers, _ = register_and_login(
        client, email="step2-admin@example.com", display_name="Project Admin"
    )
    coowner_headers, _ = register_and_login(
        client, email="step2-coowner@example.com", display_name="Co-Owner Priya"
    )
    surveyor_headers, _ = register_and_login(
        client, email="step2-surveyor@example.com", display_name="Surveyor Arjun"
    )
    viewer_headers, _ = register_and_login(
        client, email="step2-viewer@example.com", display_name="Observer Rao"
    )
    outsider_headers, _ = register_and_login(
        client, email="step2-outsider@example.com", display_name="Non-Member"
    )

    project_id = client.post(
        "/projects",
        headers=admin_headers,
        json={"name": "Step 2 Membership Test", "location": "Vijayawada"},
    ).json()["id"]

    # Invite co-owner via alias 'owner' (pending), surveyor directly, and viewer via alias 'viewer'
    inv_coowner = client.post(
        f"/projects/{project_id}/members",
        headers=admin_headers,
        json={
            "email": "step2-coowner@example.com",
            "role": "owner",
            "is_required_approver": True,
            "invitation_status": "invited",
        },
    )
    assert inv_coowner.status_code == 201
    assert inv_coowner.json()["role"] == "participant"
    assert inv_coowner.json()["invitation_status"] == "invited"

    inv_surveyor = client.post(
        f"/projects/{project_id}/members",
        headers=admin_headers,
        json={
            "email": "step2-surveyor@example.com",
            "role": "surveyor",
            "is_required_approver": False,
            "invitation_status": "active",
        },
    )
    assert inv_surveyor.status_code == 201
    assert inv_surveyor.json()["role"] == "surveyor"

    inv_viewer = client.post(
        f"/projects/{project_id}/members",
        headers=admin_headers,
        json={
            "email": "step2-viewer@example.com",
            "role": "viewer",
            "is_required_approver": False,
            "invitation_status": "active",
        },
    )
    assert inv_viewer.status_code == 201
    assert inv_viewer.json()["role"] == "read_only_viewer"

    # Invited user sees pending invite on /projects, cannot read project workspace until accepting
    pending_list = client.get("/projects", headers=coowner_headers).json()
    assert len(pending_list) == 1
    assert pending_list[0]["current_user_invitation_status"] == "invited"
    assert client.get(f"/projects/{project_id}", headers=coowner_headers).status_code == 403
    assert client.get(f"/projects/{project_id}/owners", headers=coowner_headers).status_code == 403

    # Accept via /members/respond -> gains access cleanly
    respond_ok = client.post(
        f"/projects/{project_id}/members/respond",
        headers=coowner_headers,
        json={"decision": "accept"},
    )
    assert respond_ok.status_code == 200
    assert respond_ok.json()["invitation_status"] == "active"
    assert client.get(f"/projects/{project_id}", headers=coowner_headers).status_code == 200

    # Surveyor can create an owner record & check supporting records, but cannot edit admin settings
    owner_rec = client.post(
        f"/projects/{project_id}/owners",
        headers=surveyor_headers,
        json={"display_name": "Priya Landowner", "ownership_share": 50.0},
    )
    assert owner_rec.status_code == 201
    owner_rec_id = owner_rec.json()["id"]

    checked = client.patch(
        f"/owners/{owner_rec_id}",
        headers=surveyor_headers,
        json={
            "ownership_verification_status": "records_checked",
            "supporting_record_reference": "Survey Register #AP-772",
        },
    )
    assert checked.status_code == 200
    assert checked.json()["ownership_verification_status"] == "records_checked"

    # Surveyor restricted from admin-only actions (invite members, rename project, edit shares)
    assert (
        client.post(
            f"/projects/{project_id}/members",
            headers=surveyor_headers,
            json={"email": "step2-outsider@example.com", "role": "viewer"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/projects/{project_id}", headers=surveyor_headers, json={"name": "Hijacked"}
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/owners/{owner_rec_id}",
            headers=surveyor_headers,
            json={"ownership_share": 80.0},
        ).status_code
        == 403
    )

    # Viewer and outsider restrictions
    assert (
        client.patch(
            f"/owners/{owner_rec_id}",
            headers=viewer_headers,
            json={"ownership_verification_status": "records_checked"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/projects/{project_id}/members/respond",
            headers=outsider_headers,
            json={"decision": "accept"},
        ).status_code
        == 403
    )
