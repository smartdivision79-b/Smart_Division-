"""Parcel intake, CRS projection, geometry validation, provenance, and private storage tests."""

import json

from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def _make_geojson_bytes(obj: dict) -> bytes:
    return json.dumps(obj).encode("utf-8")


def test_import_synthetic_6000sqm_projected_and_wgs84_parcels(client: TestClient) -> None:
    """Verify projected metric parcel, WGS84->UTM reprojection, hole support, and multi-parcel."""
    owner_headers, _ = register_and_login(
        client, email="surveyor@example.com", display_name="Lead Surveyor"
    )
    project_id = client.post(
        "/projects",
        headers=owner_headers,
        json={"name": "Two-Parcel Survey Project", "location": "Pune, India"},
    ).json()["id"]

    # 1. Synthetic 100m x 60m = 6,000 m2 parcel in EPSG:32643 (UTM 43N)
    utm_parcel = client.post(
        f"/projects/{project_id}/parcels",
        headers=owner_headers,
        json={"name": "Synthetic 6000m2 Parcel"},
    ).json()

    utm_geojson = {
        "type": "Feature",
        "properties": {"parcel_code": "P-1"},
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [
                    [378000.0, 2048000.0],
                    [378100.0, 2048000.0],
                    [378100.0, 2048060.0],
                    [378000.0, 2048060.0],
                    [378000.0, 2048000.0],
                ]
            ],
        },
    }
    imp = client.post(
        f"/parcels/{utm_parcel['id']}/imports",
        headers=owner_headers,
        files={
            "file": (
                "synthetic_6000.geojson",
                _make_geojson_bytes(utm_geojson),
                "application/geo+json",
            )
        },
        data={
            "crs": "EPSG:32643",
            "survey_date": "2026-12-01",
            "source_authority": "Synthetic Test Spec",
            "units": "metre",
            "stated_accuracy": "synthetic exact",
        },
    )
    assert imp.status_code == 200, imp.text
    detail = imp.json()
    assert detail["parcel"]["is_verified_geometry"] is True
    assert detail["parcel"]["source_status"] == "surveyed_geojson"
    assert detail["parcel"]["crs"] == "EPSG:32643"
    assert detail["parcel"]["projected_crs"] == "EPSG:32643"
    assert abs(detail["active_geometry"]["area_sqm"] - 6000.0) < 1e-6
    assert abs(detail["active_geometry"]["perimeter_m"] - 320.0) < 1e-6
    assert sorted(round(e, 4) for e in detail["active_geometry"]["edge_lengths_m"]) == [
        60.0,
        60.0,
        100.0,
        100.0,
    ]
    assert detail["active_geometry"]["is_immutable_source"] is True
    assert detail["active_geometry"]["display_wgs84_geojson"] is not None
    assert detail["source_document"]["original_filename"] == "synthetic_6000.geojson"

    # 2. Second parcel in WGS84 (EPSG:4326) near Pune with an inner courtyard hole
    wgs_parcel = client.post(
        f"/projects/{project_id}/parcels",
        headers=owner_headers,
        json={"name": "Pune Courtyard Parcel"},
    ).json()
    wgs_geojson = {
        "type": "Polygon",
        "coordinates": [
            [
                [73.8500, 18.5200],
                [73.8510, 18.5200],
                [73.8510, 18.5210],
                [73.8500, 18.5210],
                [73.8500, 18.5200],
            ],
            [
                [73.8504, 18.5204],
                [73.8506, 18.5204],
                [73.8506, 18.5206],
                [73.8504, 18.5206],
                [73.8504, 18.5204],
            ],
        ],
    }
    wgs_imp = client.post(
        f"/parcels/{wgs_parcel['id']}/imports",
        headers=owner_headers,
        files={
            "file": ("pune_hole.geojson", _make_geojson_bytes(wgs_geojson), "application/geo+json")
        },
        data={"crs": "EPSG:4326"},
    )
    assert wgs_imp.status_code == 200, wgs_imp.text
    wgs_detail = wgs_imp.json()
    # Must reproject from degrees to UTM 43N (EPSG:32643) -> ~11,200 m2 minus ~448 m2 hole
    assert wgs_detail["parcel"]["crs"] == "EPSG:4326"
    assert wgs_detail["parcel"]["projected_crs"] == "EPSG:32643"
    assert 10000.0 < wgs_detail["active_geometry"]["area_sqm"] < 12000.0

    # List confirms multiple parcels exist in the project
    all_parcels = client.get(f"/projects/{project_id}/parcels", headers=owner_headers).json()
    assert len(all_parcels) == 2


def test_malformed_self_intersecting_and_bad_crs_rejected(client: TestClient) -> None:
    """Verify invalid GeoJSON, self-intersections, bad CRS, and bad extensions are rejected."""
    owner_headers, _ = register_and_login(client, email="check@example.com", display_name="Checker")
    project_id = client.post(
        "/projects", headers=owner_headers, json={"name": "Validation Check"}
    ).json()["id"]
    parcel_id = client.post(
        f"/projects/{project_id}/parcels",
        headers=owner_headers,
        json={"name": "Test Parcel"},
    ).json()["id"]

    # 1. Self-intersecting bow-tie polygon
    bowtie = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [100, 60], [100, 0], [0, 60], [0, 0]]],
    }
    res_bowtie = client.post(
        f"/parcels/{parcel_id}/imports",
        headers=owner_headers,
        files={"file": ("bowtie.geojson", _make_geojson_bytes(bowtie), "application/json")},
        data={"crs": "LOCAL:METRIC"},
    )
    assert res_bowtie.status_code == 422
    assert "self-intersection" in res_bowtie.json()["detail"].lower()

    # 2. Out-of-bounds coordinates claiming EPSG:4326
    bad_wgs = {
        "type": "Polygon",
        "coordinates": [[[500, 500], [600, 500], [600, 560], [500, 560], [500, 500]]],
    }
    res_bounds = client.post(
        f"/parcels/{parcel_id}/imports",
        headers=owner_headers,
        files={"file": ("bad_wgs.geojson", _make_geojson_bytes(bad_wgs), "application/json")},
        data={"crs": "EPSG:4326"},
    )
    assert res_bounds.status_code == 422
    assert "range" in res_bounds.json()["detail"].lower()

    # 3. Unsupported geometry type (Point)
    point_geojson = {"type": "Point", "coordinates": [73.85, 18.52]}
    res_point = client.post(
        f"/parcels/{parcel_id}/imports",
        headers=owner_headers,
        files={"file": ("pt.geojson", _make_geojson_bytes(point_geojson), "application/json")},
        data={"crs": "EPSG:4326"},
    )
    assert res_point.status_code == 422

    # 4. Malformed JSON bytes
    res_malformed = client.post(
        f"/parcels/{parcel_id}/imports",
        headers=owner_headers,
        files={"file": ("broken.geojson", b"{not valid json", "application/json")},
        data={"crs": "EPSG:4326"},
    )
    assert res_malformed.status_code == 422

    # 5. Unsupported file extension
    res_ext = client.post(
        f"/parcels/{parcel_id}/imports",
        headers=owner_headers,
        files={"file": ("notes.txt", b"{}", "text/plain")},
        data={"crs": "EPSG:4326"},
    )
    assert res_ext.status_code == 422


def test_immutable_source_versioning_site_features_and_private_download(
    client: TestClient,
) -> None:
    """Verify source boundary immutability, site feature versioning, and RBAC file security."""
    owner_headers, _ = register_and_login(
        client, email="lead2@example.com", display_name="Lead Two"
    )
    outsider_headers, _ = register_and_login(
        client, email="stranger@example.com", display_name="Stranger"
    )

    project_id = client.post(
        "/projects", headers=owner_headers, json={"name": "Provenance Estate"}
    ).json()["id"]

    # Manual dimensions parcel starts unverified
    manual_parcel = client.post(
        f"/projects/{project_id}/parcels",
        headers=owner_headers,
        json={"name": "Manual Early Sketch", "length_m": 100.0, "width_m": 60.0},
    ).json()
    assert manual_parcel["source_status"] == "manual_unverified"
    assert manual_parcel["is_verified_geometry"] is False
    assert manual_parcel["area_sqm"] == 6000.0

    # Import verified GeoJSON on a surveyed parcel
    survey_parcel = client.post(
        f"/projects/{project_id}/parcels",
        headers=owner_headers,
        json={"name": "Surveyed Plot"},
    ).json()
    rect = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]],
    }
    imp = client.post(
        f"/parcels/{survey_parcel['id']}/imports",
        headers=owner_headers,
        files={"file": ("boundary.geojson", _make_geojson_bytes(rect), "application/geo+json")},
        data={"crs": "LOCAL:METRIC"},
    )
    assert imp.status_code == 200
    doc_id = imp.json()["source_document"]["id"]

    # Attempting to overwrite immutable source boundary fails with 409
    reimport = client.post(
        f"/parcels/{survey_parcel['id']}/imports",
        headers=owner_headers,
        files={"file": ("override.geojson", _make_geojson_bytes(rect), "application/geo+json")},
        data={"crs": "LOCAL:METRIC"},
    )
    assert reimport.status_code == 409

    # Annotate site features -> creates version 2 while keeping version 1 immutable
    sf_resp = client.post(
        f"/parcels/{survey_parcel['id']}/site-features",
        headers=owner_headers,
        json={
            "notes": "Marked southern road and protected banyan tree",
            "features": [
                {
                    "feature_type": "existing_road",
                    "label": "South Access Road",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[0, 0], [100, 0], [100, 6], [0, 6], [0, 0]]],
                    },
                },
                {
                    "feature_type": "restricted_zone",
                    "label": "Outside-extending buffer",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[90, 50], [105, 50], [105, 65], [90, 65], [90, 50]]],
                    },
                },
            ],
        },
    )
    assert sf_resp.status_code == 200, sf_resp.text
    sf_data = sf_resp.json()
    assert sf_data["active_geometry"]["version"] == 2
    assert sf_data["active_geometry"]["is_immutable_source"] is False
    assert sf_data["active_geometry"]["validation_status"] == "review_required"
    assert len(sf_data["active_geometry"]["site_features_json"]) == 2
    assert sf_data["active_geometry"]["site_features_json"][0]["area_sqm"] == 600.0

    # Original v1 remains completely untouched
    v1_data = client.get(
        f"/parcels/{survey_parcel['id']}/geometry?version=1", headers=owner_headers
    ).json()
    assert v1_data["active_geometry"]["version"] == 1
    assert v1_data["active_geometry"]["is_immutable_source"] is True
    assert v1_data["active_geometry"]["site_features_json"] == []

    # Private document security: outsider blocked from download & signed link
    assert client.get(f"/survey-documents/{doc_id}", headers=outsider_headers).status_code == 403
    assert (
        client.get(f"/survey-documents/{doc_id}/link", headers=outsider_headers).status_code == 403
    )

    link_resp = client.get(f"/survey-documents/{doc_id}/link", headers=owner_headers)
    assert link_resp.status_code == 200
    dl_url = link_resp.json()["download_url"]

    # Another user cannot use owner's signed download link
    assert client.get(dl_url, headers=outsider_headers).status_code == 403

    # Authorized owner can download exact uploaded bytes
    dl_ok = client.get(dl_url, headers=owner_headers)
    assert dl_ok.status_code == 200
    assert json.loads(dl_ok.content) == rect


def test_step6_and_step7_provenance_and_layout_site_feature_layers(
    client: TestClient,
) -> None:
    """Verify Step 6 provenance metadata and Step 7 parcel water/road layers on layout details."""
    headers, _ = register_and_login(
        client, email="phase3@example.com", display_name="Phase 3 Planner"
    )
    proj_id = client.post(
        "/projects", headers=headers, json={"name": "GIS Canal Estate", "location": "Guntur"}
    ).json()["id"]

    parcel_id = client.post(
        f"/projects/{proj_id}/parcels",
        headers=headers,
        json={"name": "Irrigated Block A"},
    ).json()["id"]

    rect = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]],
    }
    imp = client.post(
        f"/parcels/{parcel_id}/imports",
        headers=headers,
        files={"file": ("survey.geojson", _make_geojson_bytes(rect), "application/geo+json")},
        data={
            "crs": "LOCAL:METRIC",
            "source_authority": "AP Revenue Survey",
            "survey_date": "2026-10-15",
            "stated_accuracy": "+/- 0.1m",
        },
    )
    assert imp.status_code == 200, imp.text
    parcel_meta = imp.json()["parcel"]
    assert parcel_meta["source_authority"] == "AP Revenue Survey"
    assert parcel_meta["survey_date"] == "2026-10-15"
    assert parcel_meta["stated_accuracy"] == "+/- 0.1m"

    sf = client.post(
        f"/parcels/{parcel_id}/site-features",
        headers=headers,
        json={
            "notes": "Added northern road and eastern canal",
            "features": [
                {
                    "feature_type": "water_body",
                    "label": "Irrigation Canal",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[92, 2], [92, 58]],
                    },
                },
                {
                    "feature_type": "existing_road",
                    "label": "North Village Road",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[0, 56], [100, 56], [100, 60], [0, 60], [0, 56]]],
                    },
                },
            ],
        },
    )
    assert sf.status_code == 200, sf.text

    for name in ("Owner One", "Owner Two"):
        assert (
            client.post(
                f"/projects/{proj_id}/owners",
                headers=headers,
                json={"display_name": name, "ownership_share": 50.0},
            ).status_code
            == 201
        )

    gen = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=headers,
        json={"parcel_id": parcel_id, "shared_road_area_sqm": 600.0, "num_alternatives": 2},
    )
    assert gen.status_code == 201, gen.text
    detail = gen.json()[0]
    layer_labels = {f["label"] for f in detail["parcel_site_features"]}
    assert "Irrigation Canal" in layer_labels
    assert "North Village Road" in layer_labels


def test_survey_verification_workflow_states_rbac_and_history(client: TestClient) -> None:
    """Verify survey workflow transitions, evidence gate, RBAC, and title disclaimer."""
    owner_h, _ = register_and_login(client, email="sv_owner@example.com", display_name="SV Owner")
    surveyor_h, _ = register_and_login(
        client, email="sv_surveyor@example.com", display_name="SV Surveyor"
    )
    part_h, _ = register_and_login(
        client, email="sv_part@example.com", display_name="SV Participant"
    )

    proj_id = client.post(
        "/projects", headers=owner_h, json={"name": "Verification Estate"}
    ).json()["id"]
    for email, role in [
        ("sv_surveyor@example.com", "surveyor"),
        ("sv_part@example.com", "participant"),
    ]:
        assert (
            client.post(
                f"/projects/{proj_id}/members",
                headers=owner_h,
                json={"email": email, "role": role, "invitation_status": "active"},
            ).status_code
            == 201
        )

    # Manual/map boundary draft cannot be marked verified without survey evidence
    draft_parcel_id = client.post(
        f"/projects/{proj_id}/parcels",
        headers=owner_h,
        json={"name": "Draft Polygon", "length_m": 50.0, "width_m": 40.0},
    ).json()["id"]
    client.post(
        f"/parcels/{draft_parcel_id}/boundary-draft",
        headers=owner_h,
        json={
            "geojson": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [79.55, 16.87],
                        [79.551, 16.87],
                        [79.551, 16.871],
                        [79.55, 16.871],
                        [79.55, 16.87],
                    ]
                ],
            },
            "crs": "EPSG:4326",
        },
    )
    no_ev = client.post(
        f"/parcels/{draft_parcel_id}/survey-verification",
        headers=surveyor_h,
        json={
            "status": "verified",
            "source_authority": "Licensed Surveyor",
            "survey_date": "2026-12-10",
            "notes": "No evidence uploaded",
        },
    )
    assert no_ev.status_code == 422

    # GeoJSON survey upload starts in under_review with an audit entry
    surveyed_id = client.post(
        f"/projects/{proj_id}/parcels",
        headers=owner_h,
        json={"name": "Surveyed Parcel"},
    ).json()["id"]
    rect = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]],
    }
    imp = client.post(
        f"/parcels/{surveyed_id}/imports",
        headers=surveyor_h,
        files={"file": ("fmb.geojson", _make_geojson_bytes(rect), "application/geo+json")},
        data={"crs": "LOCAL:METRIC"},
    )
    assert imp.status_code == 200
    assert imp.json()["parcel"]["survey_verification_status"] == "under_review"
    assert len(imp.json()["verification_history"]) == 1

    # Non-surveyor participant cannot verify or reject
    forbidden = client.post(
        f"/parcels/{surveyed_id}/survey-verification",
        headers=part_h,
        json={"status": "verified", "source_authority": "Self", "survey_date": "2026-12-10"},
    )
    assert forbidden.status_code == 403

    # Reject requires reason note
    bad_reject = client.post(
        f"/parcels/{surveyed_id}/survey-verification",
        headers=surveyor_h,
        json={"status": "rejected", "notes": "   "},
    )
    assert bad_reject.status_code == 422

    rej = client.post(
        f"/parcels/{surveyed_id}/survey-verification",
        headers=surveyor_h,
        json={"status": "rejected", "notes": "Missing surveyor stamp on FMB scan."},
    )
    assert rej.status_code == 200
    assert rej.json()["parcel"]["survey_verification_status"] == "rejected"
    assert rej.json()["parcel"]["is_verified_geometry"] is False

    # Authorized surveyor verifies with authority & date; record states it does not certify title
    ver = client.post(
        f"/parcels/{surveyed_id}/survey-verification",
        headers=surveyor_h,
        json={
            "status": "verified",
            "source_authority": "Mandal Revenue Surveyor #42",
            "survey_date": "2026-12-12",
            "notes": "Verified against FMB field measurements.",
        },
    )
    assert ver.status_code == 200, ver.text
    vdata = ver.json()
    assert vdata["parcel"]["survey_verification_status"] == "verified"
    assert vdata["parcel"]["is_verified_geometry"] is True
    assert len(vdata["verification_history"]) == 3
    latest = vdata["verification_history"][0]
    assert latest["to_status"] == "verified"
    assert "does NOT establish or certify legal land title" in latest["review_scope_note"]


def test_geojson_auto_crs_detection_respects_embedded_utm_crs(client: TestClient) -> None:
    """Verify default AUTO CRS reads embedded GeoJSON CRS without overriding to EPSG:4326."""
    headers, _ = register_and_login(
        client, email="autocrs@example.com", display_name="Auto CRS User"
    )
    proj_id = client.post("/projects", headers=headers, json={"name": "Auto CRS Test"}).json()["id"]
    parcel_id = client.post(
        f"/projects/{proj_id}/parcels", headers=headers, json={"name": "Embedded UTM"}
    ).json()["id"]

    utm_embedded = {
        "type": "Feature",
        "crs": {"type": "name", "properties": {"name": "EPSG:32643"}},
        "properties": {"source": "Survey"},
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [
                    [378000.0, 2048000.0],
                    [378100.0, 2048000.0],
                    [378100.0, 2048060.0],
                    [378000.0, 2048060.0],
                    [378000.0, 2048000.0],
                ]
            ],
        },
    }
    res = client.post(
        f"/parcels/{parcel_id}/imports",
        headers=headers,
        files={
            "file": (
                "embedded_utm.geojson",
                json.dumps(utm_embedded).encode("utf-8"),
                "application/geo+json",
            )
        },
        data={"crs": "AUTO"},
    )
    assert res.status_code == 200, res.text
    parcel = res.json()["parcel"]
    assert parcel["crs"] == "EPSG:32643"
    assert parcel["projected_crs"] == "EPSG:32643"
    assert abs(parcel["area_sqm"] - 6000.0) < 0.01
