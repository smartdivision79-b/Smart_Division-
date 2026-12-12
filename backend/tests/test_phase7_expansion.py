"""Phase 7 tests: 3D digital twin, conceptual buildings, terrain, drainage & costs."""

import json

from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def _setup_phase7_project(client: TestClient) -> dict:
    admin_h, _ = register_and_login(
        client, email="lead_p7@example.com", display_name="Phase7 Planner"
    )
    viewer_h, _ = register_and_login(
        client, email="viewer_p7@example.com", display_name="Phase7 Viewer"
    )
    outsider_h, _ = register_and_login(
        client, email="outsider_p7@example.com", display_name="Outsider"
    )

    proj_id = client.post(
        "/projects", headers=admin_h, json={"name": "Hillside Estate 3D", "currency": "INR"}
    ).json()["id"]
    client.post(
        f"/projects/{proj_id}/members",
        headers=admin_h,
        json={
            "email": "viewer_p7@example.com",
            "role": "read_only_viewer",
            "invitation_status": "active",
        },
    )

    parcel_id = client.post(
        f"/projects/{proj_id}/parcels", headers=admin_h, json={"name": "Sample Slope"}
    ).json()["id"]
    rect = {"type": "Polygon", "coordinates": [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]]}
    client.post(
        f"/parcels/{parcel_id}/imports",
        headers=admin_h,
        files={"file": ("rect.geojson", json.dumps(rect).encode("utf-8"), "application/json")},
        data={"crs": "LOCAL:METRIC"},
    )
    for name in ["Owner Alpha", "Owner Beta"]:
        client.post(f"/projects/{proj_id}/owners", headers=admin_h, json={"display_name": name})

    layouts = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=admin_h,
        json={"parcel_id": parcel_id, "shared_road_area_sqm": 600.0, "num_alternatives": 2},
    ).json()
    return {
        "project_id": proj_id,
        "parcel_id": parcel_id,
        "layout": layouts[0],
        "admin_h": admin_h,
        "viewer_h": viewer_h,
        "outsider_h": outsider_h,
    }


def test_3d_twin_flat_honesty_building_setbacks_terrain_drainage_and_costs(
    client: TestClient,
) -> None:
    """Verify flat conceptual 3D honesty, setbacks, DEM slope/flow & user-rate costs."""
    ctx = _setup_phase7_project(client)
    lid = ctx["layout"]["id"]
    parcel_id = ctx["parcel_id"]
    plot_a = ctx["layout"]["plots"][0]

    # 1. Model-3D before terrain upload must honestly mark surface flat_conceptual (no fake heights)
    m_flat = client.get(f"/layouts/{lid}/model-3d", headers=ctx["viewer_h"])
    assert m_flat.status_code == 200
    m_flat_j = m_flat.json()
    assert m_flat_j["has_terrain_elevation"] is False
    assert m_flat_j["surface_mode"] == "flat_conceptual"
    assert "flat / conceptual" in m_flat_j["surface_label"].lower()
    assert len(m_flat_j["plots"]) == len(ctx["layout"]["plots"])

    # Outsider isolated (403)
    assert client.get(f"/layouts/{lid}/model-3d", headers=ctx["outsider_h"]).status_code == 403

    # Drainage screening without DEM must report flat_conceptual_no_elevation
    dr_flat = client.post(f"/layouts/{lid}/drainage-screening", headers=ctx["admin_h"]).json()
    assert dr_flat["has_elevation_data"] is False
    assert dr_flat["screening_basis"] == "flat_conceptual_no_elevation"
    assert dr_flat["flow_paths"] == []

    # 2. Building concept advisor checks real Shapely setbacks
    # Viewer blocked (403)
    assert (
        client.post(
            f"/plots/{plot_a['id']}/building-concepts",
            headers=ctx["viewer_h"],
            json={"footprint_width_m": 10.0, "footprint_depth_m": 12.0},
        ).status_code
        == 403
    )

    # Oversized footprint flagged outside_envelope
    b_big = client.post(
        f"/plots/{plot_a['id']}/building-concepts",
        headers=ctx["admin_h"],
        json={
            "concept_type": "residential_home",
            "stories": 2,
            "footprint_width_m": 60.0,
            "footprint_depth_m": 55.0,
            "setback_front_m": 3.0,
            "setback_side_m": 2.0,
            "setback_rear_m": 3.0,
        },
    )
    assert b_big.status_code == 201
    assert b_big.json()["status"] == "outside_envelope"

    # Properly sized home passes inside envelope & calculates GFA
    b_ok = client.post(
        f"/plots/{plot_a['id']}/building-concepts",
        headers=ctx["admin_h"],
        json={
            "concept_type": "courtyard_villa",
            "stories": 2,
            "floor_height_m": 3.2,
            "footprint_width_m": 12.0,
            "footprint_depth_m": 15.0,
            "setback_front_m": 3.0,
            "setback_side_m": 2.0,
            "setback_rear_m": 3.0,
            "setback_source": "Preliminary sample rule v1",
            "parking_spaces": 2,
        },
    )
    assert b_ok.status_code == 201
    bj = b_ok.json()
    assert bj["status"] == "conceptual"
    assert abs(bj["parameters_json"]["footprint_area_sqm"] - 180.0) < 0.1
    assert abs(bj["parameters_json"]["gross_floor_area_sqm"] - 360.0) < 0.1
    assert "NOT construction-ready" in bj["disclaimer"]

    # 3. Upload real terrain elevation grid (4x5 matrix sloping downhill toward east/south)
    bad_terrain = client.post(
        f"/parcels/{parcel_id}/terrain-analysis",
        headers=ctx["admin_h"],
        json={"x_min": 0, "y_min": 0, "resolution_m": 25.0, "grid": [[10.0]]},
    )
    assert bad_terrain.status_code == 422

    grid_rows = [
        [106.0, 104.0, 102.0, 100.5, 100.0],
        [107.0, 105.0, 103.0, 101.0, 100.2],
        [108.5, 106.5, 104.5, 102.0, 101.0],
        [110.0, 108.0, 106.0, 103.5, 102.0],
    ]
    t_res = client.post(
        f"/parcels/{parcel_id}/terrain-analysis",
        headers=ctx["admin_h"],
        json={
            "x_min": 0.0,
            "y_min": 0.0,
            "resolution_m": 25.0,
            "vertical_datum": "EGM96",
            "source": "Synthetic Topo Survey v1",
            "date": "2026-12-01",
            "grid": grid_rows,
        },
    )
    assert t_res.status_code == 201
    tj = t_res.json()
    assert tj["metadata_json"]["mean_slope_pct"] > 1.0
    assert len(tj["metadata_json"]["flow_paths"]) >= 1

    # Model-3D now upgrades cleanly to DEM elevation with attached building + flow paths
    m_dem = client.get(f"/layouts/{lid}/model-3d", headers=ctx["admin_h"]).json()
    assert m_dem["has_terrain_elevation"] is True
    assert m_dem["surface_mode"] == "dem_elevation"
    assert len(m_dem["buildings"]) == 1
    assert len(m_dem["flow_paths"]) >= 1

    # Drainage screening now computes real flow-path intersections
    dr_dem = client.post(f"/layouts/{lid}/drainage-screening", headers=ctx["admin_h"]).json()
    assert dr_dem["has_elevation_data"] is True
    assert len(dr_dem["flow_paths"]) >= 1
    assert "NOT a certified hydrological" in dr_dem["disclaimer"]

    # 4. Development cost estimates: measured quantities, no fabricated value unless comps supplied
    cost_base = client.post(
        f"/layouts/{lid}/cost-estimates",
        headers=ctx["admin_h"],
        json={"scenario_name": "Base Cost Only", "currency": "INR"},
    )
    assert cost_base.status_code == 201
    cb = cost_base.json()
    assert cb["preliminary_estimated_gross_value"] is None
    assert cb["total_development_cost"] > 0

    cost_ovr = client.post(
        f"/layouts/{lid}/cost-estimates",
        headers=ctx["admin_h"],
        json={
            "scenario_name": "Custom Contractor + Comps",
            "currency": "USD",
            "comparable_value_per_sqm": 200.0,
            "comparable_source": "Nearby Auction Q4",
            "overrides": [
                {
                    "category": "roads",
                    "unit_rate": 150.0,
                    "source": "Civil Quote #12",
                    "assumptions": "Asphalt 6m road",
                }
            ],
        },
    )
    assert cost_ovr.status_code == 201
    co = cost_ovr.json()
    assert co["currency"] == "USD"
    road_item = next(i for i in co["items"] if i["category"] == "roads")
    assert road_item["unit_rate"] == 150.0
    assert road_item["total_amount"] == round(road_item["quantity"] * 150.0, 2)
    assert co["preliminary_estimated_gross_value"] == round(5400.0 * 200.0, 2)
    assert "NOT a formal quantity" in co["disclaimer"]
