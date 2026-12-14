"""Phase 6 tests: 2D layout editing, validation rejection, revision restore, DXF & PDF exports."""

import io
import json

import ezdxf
from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def _setup_project_for_editing(client: TestClient) -> dict:
    admin_h, admin_u = register_and_login(
        client, email="lead_edit@example.com", display_name="Lead Editor"
    )
    viewer_h, _ = register_and_login(
        client, email="viewer_edit@example.com", display_name="Read Viewer"
    )
    outsider_h, _ = register_and_login(
        client, email="outsider_edit@example.com", display_name="Outsider"
    )

    proj_id = client.post(
        "/projects", headers=admin_h, json={"name": "CAD Edit & Export Estate"}
    ).json()["id"]

    # Designate Lead Editor as required approver so stale-vote invalidation is tested on edit
    members = client.get(f"/projects/{proj_id}/members", headers=admin_h).json()
    admin_member_id = next(m["id"] for m in members if m["user_id"] == admin_u["id"])
    client.patch(
        f"/projects/{proj_id}/members/{admin_member_id}",
        headers=admin_h,
        json={"is_required_approver": True},
    )
    client.post(
        f"/projects/{proj_id}/members",
        headers=admin_h,
        json={
            "email": "viewer_edit@example.com",
            "role": "read_only_viewer",
            "is_required_approver": False,
            "invitation_status": "active",
        },
    )

    parcel_id = client.post(
        f"/projects/{proj_id}/parcels", headers=admin_h, json={"name": "North Field"}
    ).json()["id"]
    rect = {"type": "Polygon", "coordinates": [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]]}
    client.post(
        f"/parcels/{parcel_id}/imports",
        headers=admin_h,
        files={"file": ("rect.geojson", json.dumps(rect).encode("utf-8"), "application/json")},
        data={"crs": "LOCAL:METRIC"},
    )
    for name in ["Owner One", "Owner Two"]:
        client.post(f"/projects/{proj_id}/owners", headers=admin_h, json={"display_name": name})

    layouts = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=admin_h,
        json={"parcel_id": parcel_id, "shared_road_area_sqm": 600.0, "num_alternatives": 2},
    ).json()
    # Find south-road layout: plots occupy y=[6, 60], split vertically at x=50
    south_lay = next(lay for lay in layouts if "South Access Road" in lay["name"])
    return {
        "project_id": proj_id,
        "layout": south_lay,
        "admin_h": admin_h,
        "viewer_h": viewer_h,
        "outsider_h": outsider_h,
    }


def _poly(coords: list[list[float]]) -> dict:
    return {
        "type": "Feature",
        "properties": {},
        "geometry": {"type": "Polygon", "coordinates": [coords]},
    }


def test_2d_edit_preview_validation_rejection_commit_and_revision_restore(
    client: TestClient,
) -> None:
    """Verify preview metrics, invalid-edit rejection, optimistic locking, votes & restore."""
    ctx = _setup_project_for_editing(client)
    pid = ctx["project_id"]
    lay = ctx["layout"]
    lid = lay["id"]
    plots_sorted = sorted(
        lay["plots"], key=lambda p: p["geometry_geojson"]["geometry"]["coordinates"][0][0][0]
    )
    p_left, p_right = plots_sorted[0], plots_sorted[1]

    # Vote on v1 first to prove manual geometry edit marks v1 votes as stale
    client.post(
        f"/projects/{pid}/votes",
        headers=ctx["admin_h"],
        json={"layout_id": lid, "layout_version": 1, "rationale": "Approve v1 baseline"},
    )

    # Read-only viewer blocked from edit-preview & commit
    assert (
        client.post(
            f"/layouts/{lid}/edit-preview",
            headers=ctx["viewer_h"],
            json={
                "expected_version": 1,
                "plots": [
                    {
                        "plot_id": p_left["id"],
                        "owner_id": p_left["owner_id"],
                        "plot_label": p_left["plot_label"],
                        "geometry_geojson": p_left["geometry_geojson"],
                    }
                ],
            },
        ).status_code
        == 403
    )

    # 1. Invalid self-intersecting bowtie plot -> preview reports invalid, commit returns 422
    bowtie = _poly([[0, 6], [50, 60], [0, 60], [50, 6], [0, 6]])
    bad_payload = {
        "expected_version": 1,
        "plots": [
            {
                "plot_id": p_left["id"],
                "owner_id": p_left["owner_id"],
                "plot_label": "Plot A",
                "geometry_geojson": bowtie,
            },
            {
                "plot_id": p_right["id"],
                "owner_id": p_right["owner_id"],
                "plot_label": "Plot B",
                "geometry_geojson": p_right["geometry_geojson"],
            },
        ],
    }
    prev_bowtie = client.post(
        f"/layouts/{lid}/edit-preview", headers=ctx["admin_h"], json=bad_payload
    )
    assert prev_bowtie.status_code == 200
    assert prev_bowtie.json()["overall_status"] == "invalid"
    assert prev_bowtie.json()["can_commit"] is False
    assert (
        client.post(
            f"/layouts/{lid}/commit-edit", headers=ctx["admin_h"], json=bad_payload
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/layouts/{lid}/geometry", headers=ctx["admin_h"], json=bad_payload
        ).status_code
        == 422
    )

    # 2. Invalid out-of-bounds & overlap edits also fail commit (422)
    oob_left = _poly([[-10, 6], [50, 6], [50, 60], [-10, 60], [-10, 6]])
    assert (
        client.post(
            f"/layouts/{lid}/commit-edit",
            headers=ctx["admin_h"],
            json={
                "expected_version": 1,
                "plots": [
                    {
                        "plot_id": p_left["id"],
                        "owner_id": p_left["owner_id"],
                        "plot_label": "Plot A",
                        "geometry_geojson": oob_left,
                    },
                    {
                        "plot_id": p_right["id"],
                        "owner_id": p_right["owner_id"],
                        "plot_label": "Plot B",
                        "geometry_geojson": p_right["geometry_geojson"],
                    },
                ],
            },
        ).status_code
        == 422
    )

    # 3. Previewing valid sloped divider updates perimeter/frontage cleanly without writing DB
    # Bottom x=55, Top x=45 preserves exact 2,700 m2 per plot while changing edge lengths!
    sloped_left = _poly([[0, 6], [55, 6], [45, 60], [0, 60], [0, 6]])
    sloped_right = _poly([[55, 6], [100, 6], [100, 60], [45, 60], [55, 6]])
    valid_edit_payload = {
        "expected_version": 1,
        "summary": "Tilt boundary for wider left frontage",
        "plots": [
            {
                "plot_id": p_left["id"],
                "owner_id": p_left["owner_id"],
                "plot_label": "Plot A Adjusted",
                "geometry_geojson": sloped_left,
            },
            {
                "plot_id": p_right["id"],
                "owner_id": p_right["owner_id"],
                "plot_label": "Plot B Adjusted",
                "geometry_geojson": sloped_right,
            },
        ],
    }
    prev_ok = client.post(
        f"/layouts/{lid}/edit-preview", headers=ctx["admin_h"], json=valid_edit_payload
    )
    assert prev_ok.status_code == 200
    pj = prev_ok.json()
    assert pj["overall_status"] == "valid"
    assert pj["can_commit"] is True
    assert abs(pj["plots"][0]["actual_area"] - 2700.0) < 0.1
    assert pj["plots"][0]["frontage_m"] > 54.5
    # Baseline stored layout still untouched at v1
    assert client.get(f"/layouts/{lid}", headers=ctx["admin_h"]).json()["version"] == 1

    # Optimistic lock: stale expected_version=99 rejected with 409 Conflict
    assert (
        client.post(
            f"/layouts/{lid}/commit-edit",
            headers=ctx["admin_h"],
            json={**valid_edit_payload, "expected_version": 99},
        ).status_code
        == 409
    )

    # Commit valid edit -> bumps layout.version to 2 and marks v1 vote stale
    commit_res = client.post(
        f"/layouts/{lid}/commit-edit", headers=ctx["admin_h"], json=valid_edit_payload
    )
    assert commit_res.status_code == 200
    committed = commit_res.json()
    assert committed["version"] == 2
    assert committed["status"] == "valid"
    revs = [
        r
        for r in client.get(f"/projects/{pid}/revisions", headers=ctx["admin_h"]).json()
        if r["layout_id"] == lid
    ]
    assert len(revs) == 2

    tally_after = client.get(f"/projects/{pid}/votes", headers=ctx["admin_h"]).json()
    assert tally_after["active_valid_vote_count"] == 0
    assert any(v["vote_status"] == "stale" for v in tally_after["history"])

    # Restore Revision #1 -> increments version to v3 and reverts Plot A label & x=50 coordinates
    rev1 = min(revs, key=lambda r: r["revision_number"])
    restored_res = client.post(
        f"/layouts/{lid}/restore-revision/{rev1['id']}", headers=ctx["admin_h"]
    )
    assert restored_res.status_code == 200
    restored = restored_res.json()
    assert restored["version"] == 3
    restored_left = sorted(
        restored["plots"], key=lambda p: p["geometry_geojson"]["geometry"]["coordinates"][0][0][0]
    )[0]
    assert restored_left["plot_label"] == p_left["plot_label"]
    assert abs(restored_left["frontage_m"] - 50.0) < 0.2


def test_pdf_and_dxf_exports_provenance_coordinates_and_rbac(client: TestClient) -> None:
    """Verify DXF geometry accuracy, PDF provenance/disclaimers, and private export downloads."""
    ctx = _setup_project_for_editing(client)
    pid = ctx["project_id"]
    lay = ctx["layout"]
    lid = lay["id"]

    # Generate DXF CAD export
    dxf_resp = client.post(
        f"/layouts/{lid}/exports", headers=ctx["admin_h"], json={"format": "dxf"}
    )
    assert dxf_resp.status_code == 201
    dxf_meta = dxf_resp.json()
    assert dxf_meta["type"] == "dxf"
    assert dxf_meta["filename"].endswith(".dxf")

    # Download DXF via short-lived token (signed to admin_h)
    dxf_file = client.get(dxf_meta["download_url"], headers=ctx["admin_h"])
    assert dxf_file.status_code == 200
    dxf_doc = ezdxf.read(io.StringIO(dxf_file.content.decode("utf-8")))
    layer_names = {layer.dxf.name for layer in dxf_doc.layers}
    assert {"PARCEL_BOUNDARY", "PLOTS", "ROADS", "LABELS"}.issubset(layer_names)

    # Verify exported plot LWPOLYLINE points match layout coordinates within 0.01m
    msp = dxf_doc.modelspace()
    plot_polylines = [e for e in msp.query("LWPOLYLINE") if e.dxf.layer == "PLOTS"]
    assert len(plot_polylines) == len(lay["plots"])
    exported_xs = sorted({round(pt[0], 3) for poly in plot_polylines for pt in poly.get_points()})
    expected_xs = sorted(
        {
            round(coord[0], 3)
            for p in lay["plots"]
            for coord in p["geometry_geojson"]["geometry"]["coordinates"][0]
        }
    )
    assert all(abs(a - b) <= 0.01 for a, b in zip(exported_xs, expected_xs, strict=True))

    # Verify MTEXT labels include disclaimer & projected CRS
    mtexts = "\n".join(e.text for e in msp.query("MTEXT"))
    assert "NOT A CADASTRAL OR CONSTRUCTION DRAWING" in mtexts
    assert lay["projected_crs"] in mtexts

    # Generate PDF Planning Report export
    pdf_resp = client.post(
        f"/layouts/{lid}/exports", headers=ctx["admin_h"], json={"format": "pdf"}
    )
    assert pdf_resp.status_code == 201
    pdf_meta = pdf_resp.json()
    assert pdf_meta["type"] == "pdf"
    pdf_file = client.get(f"/documents/{pdf_meta['id']}", headers=ctx["viewer_h"])
    assert pdf_file.status_code == 200
    assert pdf_file.content.startswith(b"%PDF-")
    assert len(pdf_file.content) > 1500

    # List documents scoped to project
    docs = client.get(f"/projects/{pid}/documents", headers=ctx["viewer_h"]).json()
    assert len(docs) == 2

    # Security: outsider blocked (403) and viewer cannot reuse admin's signed download token (403)
    assert client.get(f"/projects/{pid}/documents", headers=ctx["outsider_h"]).status_code == 403
    assert client.get(f"/documents/{pdf_meta['id']}", headers=ctx["outsider_h"]).status_code == 403
    assert client.get(dxf_meta["download_url"], headers=ctx["viewer_h"]).status_code == 403
    assert client.get(f"/documents/{pdf_meta['id']}").status_code == 401


def test_step11_division_impact_simulator_tracks_owners_and_preferences(
    client: TestClient,
) -> None:
    """Verify edit-preview reports per-owner area/frontage/valuation & preference deltas."""
    ctx = _setup_project_for_editing(client)
    pid = ctx["project_id"]
    lay = ctx["layout"]
    lid = lay["id"]

    # Add sourced valuation rate on the parcel so edit-preview also shows provisional value delta
    parcels = client.get(f"/projects/{pid}/parcels", headers=ctx["admin_h"]).json()
    client.patch(
        f"/parcels/{parcels[0]['id']}/registration",
        headers=ctx["admin_h"],
        json={
            "estimated_rate_per_sqm": 2000.0,
            "valuation_source": "District Registry Reference",
        },
    )

    plots_sorted = sorted(
        lay["plots"], key=lambda p: p["geometry_geojson"]["geometry"]["coordinates"][0][0][0]
    )
    p_left, p_right = plots_sorted[0], plots_sorted[1]

    # Left owner wants at least 54 m road frontage; right owner prefers at least 48 m frontage
    client.put(
        f"/owners/{p_left['owner_id']}/preferences",
        headers=ctx["admin_h"],
        json={
            "preferences": [
                {
                    "preference_type": "frontage_min_m",
                    "value_json": {"min_m": 54.0},
                    "priority": "important",
                    "priority_rank": 1,
                }
            ]
        },
    )
    client.put(
        f"/owners/{p_right['owner_id']}/preferences",
        headers=ctx["admin_h"],
        json={
            "preferences": [
                {
                    "preference_type": "frontage_min_m",
                    "value_json": {"min_m": 48.0},
                    "priority": "important",
                    "priority_rank": 1,
                }
            ]
        },
    )

    # Vertical divider at x=55 gives left plot +270 m2 and +5 m frontage (satisfies 54 m)
    shifted_left = _poly([[0, 6], [55, 6], [55, 60], [0, 60], [0, 6]])
    shifted_right = _poly([[55, 6], [100, 6], [100, 60], [55, 60], [55, 6]])
    prev = client.post(
        f"/layouts/{lid}/edit-preview",
        headers=ctx["admin_h"],
        json={
            "expected_version": 1,
            "plots": [
                {
                    "plot_id": p_left["id"],
                    "owner_id": p_left["owner_id"],
                    "plot_label": p_left["plot_label"],
                    "geometry_geojson": shifted_left,
                },
                {
                    "plot_id": p_right["id"],
                    "owner_id": p_right["owner_id"],
                    "plot_label": p_right["plot_label"],
                    "geometry_geojson": shifted_right,
                },
            ],
        },
    )
    assert prev.status_code == 200, prev.text
    pj = prev.json()
    assert len(pj["owner_impacts"]) == 2
    assert len(pj["impact_summary"]) >= 2

    imp_left = next(i for i in pj["owner_impacts"] if i["owner_id"] == p_left["owner_id"])
    imp_right = next(i for i in pj["owner_impacts"] if i["owner_id"] == p_right["owner_id"])

    assert abs(imp_left["area_delta_sqm"] - 270.0) < 0.5
    assert abs(imp_left["frontage_delta_m"] - 5.0) < 0.2
    assert abs(imp_left["estimated_value_delta"] - 540000.0) < 500.0
    assert imp_left["preference_score_delta"] > 0.5
    assert imp_left["affected_preferences"][0]["impact_status"] == "improved"

    assert abs(imp_right["area_delta_sqm"] + 270.0) < 0.5
    assert imp_right["preference_score_delta"] < -0.5
    assert imp_right["affected_preferences"][0]["impact_status"] == "worsened"
