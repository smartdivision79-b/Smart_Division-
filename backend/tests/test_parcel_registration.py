"""Phase A tests: map boundary drafts, manual shapes, verification guard, docs, and exports."""

import math

from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def test_manual_shapes_validation_and_strict_sufficiency(client: TestClient) -> None:
    """Verify Square/Rect/Triangle/Trapezoid/Irregular math and insufficient-data rejection."""
    owner_h, _ = register_and_login(
        client, email="farmer_shapes@example.com", display_name="Farmer Rao"
    )
    proj_id = client.post("/projects", headers=owner_h, json={"name": "Shape Math Project"}).json()[
        "id"
    ]

    # 1. Square from side length
    sq = client.post(
        f"/projects/{proj_id}/parcels/manual-shape-preview",
        headers=owner_h,
        json={"shape_type": "square", "dimensions": {"side_m": 20}},
    )
    assert sq.status_code == 200
    assert abs(sq.json()["area_sqm"] - 400.0) < 1e-4
    assert abs(sq.json()["perimeter_m"] - 80.0) < 1e-4

    # 2. Rectangle rejects mismatched N vs S edges cleanly
    bad_rect = client.post(
        f"/projects/{proj_id}/parcels/manual-shape-preview",
        headers=owner_h,
        json={
            "shape_type": "rectangle",
            "dimensions": {"north_m": 100, "south_m": 90, "east_m": 60, "west_m": 60},
        },
    )
    assert bad_rect.status_code == 422
    assert bad_rect.json()["detail"]["code"] == "inconsistent_rectangle_sides"

    # 3. Triangle 3-4-5 => 6.0 m2; impossible 2-3-10 rejected
    tri = client.post(
        f"/projects/{proj_id}/parcels/manual-shape-preview",
        headers=owner_h,
        json={
            "shape_type": "triangle",
            "dimensions": {"side_a_m": 3, "side_b_m": 4, "side_c_m": 5},
        },
    )
    assert tri.status_code == 200
    assert abs(tri.json()["area_sqm"] - 6.0) < 1e-4

    bad_tri = client.post(
        f"/projects/{proj_id}/parcels/manual-shape-preview",
        headers=owner_h,
        json={
            "shape_type": "triangle",
            "dimensions": {"side_a_m": 2, "side_b_m": 3, "side_c_m": 10},
        },
    )
    assert bad_tri.status_code == 422
    assert bad_tri.json()["detail"]["code"] == "impossible_triangle"

    # 4. Trapezoid requires height; computes exact 0.5*(a+b)*h when supplied
    no_h_trap = client.post(
        f"/projects/{proj_id}/parcels/manual-shape-preview",
        headers=owner_h,
        json={"shape_type": "trapezoid", "dimensions": {"parallel_a_m": 20, "parallel_b_m": 10}},
    )
    assert no_h_trap.status_code == 422
    trap = client.post(
        f"/projects/{proj_id}/parcels/manual-shape-preview",
        headers=owner_h,
        json={
            "shape_type": "trapezoid",
            "dimensions": {"parallel_a_m": 20, "parallel_b_m": 10, "height_m": 8},
        },
    )
    assert trap.status_code == 200
    assert abs(trap.json()["area_sqm"] - 120.0) < 1e-4

    # 5. Irregular polygon: side lengths only rejected; radial diagonal triangulation succeeds
    bad_irreg = client.post(
        f"/projects/{proj_id}/parcels/manual-shape-preview",
        headers=owner_h,
        json={"shape_type": "irregular", "dimensions": {"boundary_sides_m": [10, 6, 10, 6]}},
    )
    assert bad_irreg.status_code == 422
    assert bad_irreg.json()["detail"]["code"] == "insufficient_irregular_measurements"

    diag = math.hypot(10.0, 6.0)
    ok_irreg = client.post(
        f"/projects/{proj_id}/parcels/manual-shape-preview",
        headers=owner_h,
        json={
            "shape_type": "irregular",
            "dimensions": {"boundary_sides_m": [10, 6, 10, 6], "diagonals_m": [diag]},
        },
    )
    assert ok_irreg.status_code == 200
    assert abs(ok_irreg.json()["area_sqm"] - 60.0) < 1e-3

    # Self-intersecting coordinates rejected cleanly
    bowtie = client.post(
        f"/projects/{proj_id}/parcels/manual-shape-preview",
        headers=owner_h,
        json={
            "shape_type": "irregular",
            "dimensions": {"coordinates_local_m": [[0, 0], [10, 10], [10, 0], [0, 10]]},
        },
    )
    assert bowtie.status_code == 422


def test_map_boundary_draft_features_attachments_exports_and_subdivision(
    client: TestClient,
) -> None:
    """Verify WGS84 map draft, site features, verification gate, attachments, exports & layout."""
    owner_h, _ = register_and_login(
        client, email="farmer_map@example.com", display_name="Farmer Lakshmi"
    )
    outsider_h, _ = register_and_login(
        client, email="outsider_map@example.com", display_name="Outsider"
    )

    proj_id = client.post(
        "/projects", headers=owner_h, json={"name": "Village Sy 42 Registration"}
    ).json()["id"]

    # Create draft parcel with bilingual farmer metadata
    created = client.post(
        f"/projects/{proj_id}/parcels",
        headers=owner_h,
        json={
            "name": "East Paddy Field",
            "area_unit": "cent",
            "registration": {
                "identification_method": "map_polygon",
                "country": "India",
                "state": "Telangana",
                "district": "Nalgonda",
                "mandal_taluk": "Miryalaguda",
                "village": "Vemulapally",
                "pin_code": "508207",
                "survey_number": "42",
                "subdivision_number": "42/A",
                "land_category": "agricultural",
                "irrigation_source": "Canal + Borewell",
            },
        },
    )
    assert created.status_code == 201
    parcel_id = created.json()["id"]
    assert created.json()["registration"]["village"] == "Vemulapally"
    assert created.json()["registration"]["is_draft"] is True

    # Draw ~1.2 acre field in WGS84 + mark borewell & access path
    # Near Nalgonda (lon ~79.55, lat ~16.87), roughly 0.0009 deg x 0.0006 deg (~96m x 66m)
    wgs_polygon = {
        "type": "Feature",
        "properties": {"drawn_by": "farmer"},
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [
                    [79.5500, 16.8700],
                    [79.5509, 16.8700],
                    [79.5509, 16.8706],
                    [79.5500, 16.8706],
                    [79.5500, 16.8700],
                ]
            ],
        },
    }
    draft_res = client.post(
        f"/parcels/{parcel_id}/boundary-draft",
        headers=owner_h,
        json={
            "geojson": wgs_polygon,
            "crs": "EPSG:4326",
            "submit_registration": False,
            "site_features": [
                {
                    "feature_type": "water_body",
                    "label": "Borewell #1",
                    "crs": "EPSG:4326",
                    "geometry": {"type": "Point", "coordinates": [79.5502, 16.8702]},
                },
                {
                    "feature_type": "existing_road",
                    "label": "Cart Track South",
                    "crs": "EPSG:4326",
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[79.5500, 16.8700], [79.5509, 16.8700]],
                    },
                },
            ],
        },
    )
    assert draft_res.status_code == 200, draft_res.text
    det = draft_res.json()
    assert det["parcel"]["is_verified_geometry"] is False
    assert det["parcel"]["area_sqm"] > 5500.0
    assert det["parcel"]["unit_conversions"]["cent"] > 100.0
    assert det["registration"]["registration_status"] == "boundary_selected"
    assert det["registration"]["submitted_coordinates_json"] is not None
    assert len(det["active_geometry"]["site_features_json"]) == 2

    # Attempting to self-promote map-drawn polygon to officially_verified is strictly blocked
    fake_verify = client.patch(
        f"/parcels/{parcel_id}/registration",
        headers=owner_h,
        json={
            "registration_status": "officially_verified",
            "verification_source": "Self",
            "verification_date": "2026-12-12",
        },
    )
    assert fake_verify.status_code == 422

    # Upload supporting land photo & check RBAC isolation
    att_res = client.post(
        f"/parcels/{parcel_id}/attachments",
        headers=owner_h,
        files={"file": ("field_photo.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
        data={"category": "photo", "notes": "North corner boundary stone"},
    )
    assert att_res.status_code == 201
    att_id = att_res.json()["id"]
    assert client.get(f"/parcel-attachments/{att_id}", headers=outsider_h).status_code == 403
    assert client.get(f"/parcel-attachments/{att_id}", headers=owner_h).status_code == 200

    # Export GeoJSON & Land Summary PDF
    g_exp = client.get(f"/parcels/{parcel_id}/export/geojson", headers=owner_h)
    assert g_exp.status_code == 200
    assert len(g_exp.json()["features"]) == 3  # 1 parcel + 2 location features

    p_exp = client.get(f"/parcels/{parcel_id}/export/summary-pdf", headers=owner_h)
    assert p_exp.status_code == 200
    assert p_exp.content.startswith(b"%PDF")

    # Downstream compatibility: add 2 owners and run subdivision on the map-drawn parcel!
    for nm in ["Owner 1", "Owner 2"]:
        client.post(f"/projects/{proj_id}/owners", headers=owner_h, json={"display_name": nm})
    gen = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=owner_h,
        json={"parcel_id": parcel_id, "shared_road_area_sqm": 500.0, "num_alternatives": 2},
    )
    assert gen.status_code == 201, gen.text
    assert len(gen.json()[0]["plots"]) == 2
