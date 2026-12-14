"""Subdivision engine, deterministic replay, area policies, and geometry validation tests."""

import json

from fastapi.testclient import TestClient
from shapely.geometry import Polygon

from app.models.enums import LayoutStatus, SharedAreaPolicy, ValidationCheckStatus
from app.services.layout_validator import validate_layout_geometries
from tests.conftest import register_and_login


def _create_6000sqm_project(
    client: TestClient, headers: dict[str, str], *, crs: str = "EPSG:32643"
):
    proj_id = client.post(
        "/projects",
        headers=headers,
        json={
            "name": "Synthetic 6000m2 Benchmark",
            "location": "Pune",
            "allocation_mode": "equal_area",
            "shared_area_policy": "deduct_shared_first",
        },
    ).json()["id"]

    parcel = client.post(
        f"/projects/{proj_id}/parcels",
        headers=headers,
        json={"name": "Rect 100x60"},
    ).json()

    coords = (
        [
            [
                [378000, 2048000],
                [378100, 2048000],
                [378100, 2048060],
                [378000, 2048060],
                [378000, 2048000],
            ]
        ]
        if crs != "LOCAL:METRIC"
        else [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]]
    )
    geojson_bytes = json.dumps({"type": "Polygon", "coordinates": coords}).encode("utf-8")
    imp = client.post(
        f"/parcels/{parcel['id']}/imports",
        headers=headers,
        files={"file": ("rect_6000.geojson", geojson_bytes, "application/geo+json")},
        data={"crs": crs},
    )
    assert imp.status_code == 200, imp.text

    owners = []
    for name in ["Owner A", "Owner B", "Owner C", "Owner D"]:
        o = client.post(
            f"/projects/{proj_id}/owners",
            headers=headers,
            json={"display_name": name},
        ).json()
        owners.append(o)

    # Set blueprint Section 16 preferences
    client.put(
        f"/owners/{owners[0]['id']}/preferences",
        headers=headers,
        json={
            "preferences": [
                {
                    "preference_type": "road_access",
                    "value_json": {"access": "direct"},
                    "priority": "must_have",
                    "weight": 4.0,
                }
            ]
        },
    )
    client.put(
        f"/owners/{owners[2]['id']}/preferences",
        headers=headers,
        json={
            "preferences": [
                {
                    "preference_type": "corner_plot",
                    "value_json": {"preferred": True},
                    "priority": "important",
                    "weight": 3.0,
                }
            ]
        },
    )
    client.put(
        f"/owners/{owners[3]['id']}/preferences",
        headers=headers,
        json={
            "preferences": [
                {
                    "preference_type": "privacy",
                    "value_json": {"level": "high"},
                    "priority": "important",
                    "weight": 2.0,
                }
            ]
        },
    )
    return proj_id, parcel["id"], owners


def test_synthetic_6000sqm_generates_distinct_valid_layouts_and_deterministic_replay(
    client: TestClient,
) -> None:
    """Verify Section 16: 6,000 m2 minus 600 m2 road = 1,350 m2 x 4 valid distinct geometries."""
    headers, _ = register_and_login(client, email="lead@example.com", display_name="Lead")
    outsider_headers, _ = register_and_login(
        client, email="outsider@example.com", display_name="Outsider"
    )
    proj_id, parcel_id, owners = _create_6000sqm_project(client, headers)

    gen1 = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=headers,
        json={
            "parcel_id": parcel_id,
            "mode": "equal_area",
            "shared_area_policy": "deduct_shared_first",
            "shared_road_area_sqm": 600.0,
            "num_alternatives": 3,
            "seed": 42,
        },
    )
    assert gen1.status_code == 201, gen1.text
    layouts = gen1.json()
    assert len(layouts) == 3

    # Must produce genuinely different geometries (distinct plot shapes/dimensions/frontages)
    geom_signatures = []
    for lay in layouts:
        assert lay["status"] == "valid"
        assert len(lay["plots"]) == 4
        assert abs(lay["total_roads_area_sqm"] - 600.0) < 0.5
        assert abs(lay["total_plots_area_sqm"] - 5400.0) < 0.5
        for plot in lay["plots"]:
            assert plot["owner_id"] in {o["id"] for o in owners}
            assert abs(plot["target_area"] - 1350.0) < 0.1
            assert abs(plot["actual_area"] - 1350.0) < 0.5
            assert plot["has_road_access"] is True
            assert plot["frontage_m"] >= 3.0
        sig = tuple(sorted(round(p["frontage_m"], 2) for p in lay["plots"]))
        geom_signatures.append((lay["parameters_json"]["strategy"], sig))

    assert len({s[0] for s in geom_signatures}) == 3
    assert len({s[1] for s in geom_signatures}) >= 2  # Genuinely different plot geometry dimensions

    # Deterministic replay with identical seed
    gen2 = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=headers,
        json={
            "parcel_id": parcel_id,
            "mode": "equal_area",
            "shared_area_policy": "deduct_shared_first",
            "shared_road_area_sqm": 600.0,
            "num_alternatives": 3,
            "seed": 42,
        },
    )
    assert gen2.status_code == 201
    for l1, l2 in zip(layouts, gen2.json(), strict=True):
        assert l1["parameters_json"]["strategy"] == l2["parameters_json"]["strategy"]
        for p1, p2 in zip(l1["plots"], l2["plots"], strict=True):
            assert p1["geometry_geojson"] == p2["geometry_geojson"]
            assert abs(p1["actual_area"] - p2["actual_area"]) < 1e-6

    # Re-validate endpoint works and cross-project access fails safely
    val_resp = client.post(f"/layouts/{layouts[0]['id']}/validate", headers=headers)
    assert val_resp.status_code == 200
    assert all(c["status"] == "pass" for c in val_resp.json())

    assert client.get(f"/layouts/{layouts[0]['id']}", headers=outsider_headers).status_code == 403
    assert client.get(f"/projects/{proj_id}/layouts", headers=outsider_headers).status_code == 403


def test_ownership_share_mode_and_preserve_targets_infeasibility(client: TestClient) -> None:
    """Verify missing shares fail cleanly, valid shares partition accurately, and overflow fails."""
    headers, _ = register_and_login(client, email="planner@example.com", display_name="Planner")
    proj_id, parcel_id, owners = _create_6000sqm_project(client, headers, crs="LOCAL:METRIC")

    # 1. ownership_share mode blocked when shares are missing
    missing_shares = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=headers,
        json={"parcel_id": parcel_id, "mode": "ownership_share", "shared_road_area_sqm": 600.0},
    )
    assert missing_shares.status_code == 422
    assert "missing_share_owners" in missing_shares.json()["detail"]

    missing_targets_res = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=headers,
        json={
            "parcel_id": parcel_id,
            "shared_area_policy": "preserve_owner_targets",
            "shared_road_area_sqm": 600.0,
        },
    )
    assert missing_targets_res.status_code == 422
    mt_detail = missing_targets_res.json()["detail"]
    assert "Preserve owner targets policy requires a target area" in mt_detail["message"]
    assert len(mt_detail["missing_target_owners"]) == 4
    assert len(mt_detail["owner_targets_summary"]) == 4

    # Assign shares 10, 20, 30, 40 -> 540, 1080, 1620, 2160 m2
    for owner, share in zip(owners, [10.0, 20.0, 30.0, 40.0], strict=True):
        client.patch(
            f"/owners/{owner['id']}",
            headers=headers,
            json={"ownership_share": share, "preferred_plot_area_sqm": 1450.0},
        )

    share_ok = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=headers,
        json={
            "parcel_id": parcel_id,
            "mode": "ownership_share",
            "shared_area_policy": "deduct_shared_first",
            "shared_road_area_sqm": 600.0,
            "num_alternatives": 2,
        },
    )
    assert share_ok.status_code == 201, share_ok.text
    first_layout = share_ok.json()[0]
    areas_by_owner = {p["owner_id"]: p["actual_area"] for p in first_layout["plots"]}
    assert abs(areas_by_owner[owners[0]["id"]] - 540.0) < 1.0
    assert abs(areas_by_owner[owners[1]["id"]] - 1080.0) < 1.0
    assert abs(areas_by_owner[owners[2]["id"]] - 1620.0) < 1.0
    assert abs(areas_by_owner[owners[3]["id"]] - 2160.0) < 1.0

    # 2. preserve_owner_targets with 4 x 1,450 = 5,800 + 600 = 6,400 > 6,000 fails transparently
    overflow = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=headers,
        json={
            "parcel_id": parcel_id,
            "shared_area_policy": "preserve_owner_targets",
            "shared_road_area_sqm": 600.0,
        },
    )
    assert overflow.status_code == 422
    detail = overflow.json()["detail"]
    assert abs(detail["shortfall_sqm"] - 400.0) < 0.5
    assert "preserve_owner_targets_exceeds_parcel" in detail["violated_constraints"]


def test_irregular_parcel_with_exclusion_and_validator_failure_detection(
    client: TestClient,
) -> None:
    """Verify irregular L-parcel subdivision with exclusion and direct validator checks."""
    headers, _ = register_and_login(client, email="eng@example.com", display_name="Engineer")
    proj_id = client.post("/projects", headers=headers, json={"name": "Irregular L-Shape"}).json()[
        "id"
    ]
    parcel_id = client.post(
        f"/projects/{proj_id}/parcels", headers=headers, json={"name": "L-Parcel"}
    ).json()["id"]

    # L-shaped polygon: (0,0)-(100,0)-(100,40)-(60,40)-(60,80)-(0,80)-(0,0) = 6,400 m2
    l_poly = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [100, 0], [100, 40], [60, 40], [60, 80], [0, 80], [0, 0]]],
    }
    client.post(
        f"/parcels/{parcel_id}/imports",
        headers=headers,
        files={"file": ("lshape.geojson", json.dumps(l_poly).encode("utf-8"), "application/json")},
        data={"crs": "LOCAL:METRIC"},
    )
    # Mark a 400 m2 restricted zone in the top-left corner
    client.post(
        f"/parcels/{parcel_id}/site-features",
        headers=headers,
        json={
            "notes": "Protected zone",
            "features": [
                {
                    "feature_type": "restricted_zone",
                    "label": "Well Buffer",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[0, 60], [20, 60], [20, 80], [0, 80], [0, 60]]],
                    },
                }
            ],
        },
    )
    for name in ["A", "B", "C"]:
        client.post(f"/projects/{proj_id}/owners", headers=headers, json={"display_name": name})

    gen = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=headers,
        json={
            "parcel_id": parcel_id,
            "mode": "equal_area",
            "shared_area_policy": "deduct_shared_first",
            "shared_road_area_sqm": 600.0,
            "num_alternatives": 2,
        },
    )
    assert gen.status_code == 201, gen.text
    lay = gen.json()[0]
    # 6,400 - 400 exclusion - 600 road = 5,400 -> 1,800 m2 each for 3 owners
    assert abs(lay["total_plots_area_sqm"] - 5400.0) < 1.0
    assert len(lay["shared_areas"]) == 1

    # Direct validator checks catch self-intersection, overlap, out-of-bound, gap, bad CRS
    parcel = Polygon([(0, 0), (100, 0), (100, 60), (0, 60)])
    road = Polygon([(0, 0), (100, 0), (100, 6), (0, 6)])
    bad_summary = validate_layout_geometries(
        parcel_geom=parcel,
        projected_crs="EPSG:4326",  # invalid CRS for area check
        shared_area_policy=SharedAreaPolicy.DEDUCT_SHARED_FIRST,
        plots_data=[
            {
                "key": "p1",
                "owner_id": "o1",
                "plot_label": "Plot A (Bowtie + OutOfBound)",
                "target_area": 1350.0,
                "geom": Polygon(
                    [(0, 10), (60, 70), (60, 10), (0, 70)]
                ),  # bowtie + out of bound + landlocked
            },
            {
                "key": "p2",
                "owner_id": "o2",
                "plot_label": "Plot B (Overlaps A)",
                "target_area": 1350.0,
                "geom": Polygon(
                    [(10, 10), (50, 10), (50, 50), (10, 50)]
                ),  # overlaps Plot A + landlocked
            },
        ],
        roads_geoms=[road],
        shared_geoms=[],
        constraints=[],
        owner_preferences_by_owner={},
    )
    assert bad_summary.overall_status == LayoutStatus.INVALID
    by_type = {c.check_type: c.status for c in bad_summary.checks}
    assert by_type["crs_and_units"] == ValidationCheckStatus.FAIL
    assert by_type["geometry_validity"] == ValidationCheckStatus.FAIL
    assert by_type["inside_parcel"] == ValidationCheckStatus.FAIL
    assert by_type["no_overlaps"] == ValidationCheckStatus.FAIL
    assert by_type["gaps_and_slivers"] == ValidationCheckStatus.FAIL
    assert by_type["area_reconciliation"] == ValidationCheckStatus.FAIL
    assert by_type["road_access"] == ValidationCheckStatus.FAIL


def test_step9_preference_aware_placement_and_surveyor_review_flags(client: TestClient) -> None:
    """Verify Step 9 places Step 3-8 preferences spatially and flags surveyor/regulatory review."""
    headers, _ = register_and_login(client, email="step9_lead@example.com", display_name="Step9")
    proj_id = client.post(
        "/projects",
        headers=headers,
        json={
            "name": "Step 9 Spatial Division",
            "location": "Survey 42",
            "allocation_mode": "equal_area",
            "shared_area_policy": "deduct_shared_first",
        },
    ).json()["id"]

    # Unverified manual rectangle (60m x 100m -> triggers unverified boundary review) + east canal
    parcel_res = client.post(
        f"/projects/{proj_id}/parcels",
        headers=headers,
        json={"name": "Manual 100x60 Block", "length_m": 100.0, "width_m": 60.0},
    )
    assert parcel_res.status_code == 201, parcel_res.text
    parcel_id = parcel_res.json()["id"]

    feat_res = client.post(
        f"/parcels/{parcel_id}/site-features",
        headers=headers,
        json={
            "notes": "East irrigation canal & boundary track",
            "features": [
                {
                    "feature_type": "water_body",
                    "label": "East Canal",
                    "geometry": {"type": "LineString", "coordinates": [[99, 5], [99, 55]]},
                }
            ],
        },
    )
    assert feat_res.status_code == 200, feat_res.text

    # Add an active regulatory constraint with review_required severity
    assert (
        client.post(
            f"/projects/{proj_id}/constraints",
            headers=headers,
            json={
                "type": "min_plot_width_m",
                "parameters_json": {"min_m": 8.0},
                "severity": "review_required",
                "enabled": True,
            },
        ).status_code
        == 201
    )

    owner_west = client.post(
        f"/projects/{proj_id}/owners", headers=headers, json={"display_name": "WestOwner"}
    ).json()
    owner_east = client.post(
        f"/projects/{proj_id}/owners", headers=headers, json={"display_name": "EastCanalOwner"}
    ).json()

    assert (
        client.put(
            f"/owners/{owner_west['id']}/preferences",
            headers=headers,
            json={
                "preferences": [
                    {
                        "preference_type": "preferred_location",
                        "value_json": {"zone": "west"},
                        "priority": "must_have",
                        "priority_rank": 1,
                        "weight": 5.0,
                    }
                ]
            },
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/owners/{owner_east['id']}/preferences",
            headers=headers,
            json={
                "preferences": [
                    {
                        "preference_type": "water_access",
                        "value_json": {"preferred": True},
                        "priority": "must_have",
                        "priority_rank": 1,
                        "weight": 5.0,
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

    gen = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=headers,
        json={
            "parcel_id": parcel_id,
            "shared_road_area_sqm": 600.0,
            "num_alternatives": 3,
            "preferred_road_side": "south",
            "seed": 42,
        },
    )
    assert gen.status_code == 201, gen.text
    cands = gen.json()
    assert len(cands) >= 2

    # edge_road_south_vertical places WestOwner west and EastCanalOwner east
    south_lay = cands[0]
    assert south_lay["status"] == "review_required"
    assert south_lay["parameters_json"]["preference_aware_assignment"] is True
    assert south_lay["parameters_json"]["parcel_is_verified"] is False

    review_check = next(
        c for c in south_lay["validations"] if c["check_type"] == "surveyor_regulatory_review"
    )
    assert review_check["status"] == "review_required"
    assert "unverified" in review_check["details_json"]["message"].lower()
    assert "water" in review_check["details_json"]["message"].lower()

    # Verify spatial placement: EastCanalOwner centroid x > WestOwner centroid x
    xs_by_owner = {}
    for plot in south_lay["plots"]:
        ring = plot["geometry_geojson"]["geometry"]["coordinates"][0]
        xs_by_owner[plot["owner_id"]] = sum(pt[0] for pt in ring) / len(ring)
    assert xs_by_owner[owner_east["id"]] > xs_by_owner[owner_west["id"]]


def test_configurable_road_width_and_setback_validation_and_leftover_tracking(
    client: TestClient,
) -> None:
    """Verify configurable road/setback rules emit plot_issues and leftover_area_sqm is tracked."""
    parcel_poly = Polygon([(0, 0), (100, 0), (100, 60), (0, 60), (0, 0)])
    plots = [
        {
            "key": "p1",
            "owner_id": None,
            "plot_label": "Narrow Side Plot",
            "target_area": 5400.0,
            "geom": Polygon([(0, 4), (100, 4), (100, 8), (0, 8), (0, 4)]),
        }
    ]
    road_poly = Polygon([(0, 0), (100, 0), (100, 4), (0, 4), (0, 0)])  # 4 m road
    summary = validate_layout_geometries(
        parcel_geom=parcel_poly,
        projected_crs="LOCAL:METRIC",
        shared_area_policy=SharedAreaPolicy.DEDUCT_SHARED_FIRST,
        plots_data=plots,
        roads_geoms=[road_poly],
        shared_geoms=[],
        constraints=[
            {
                "type": "min_road_width_m",
                "parameters_json": {"min_m": 6.0},
                "enabled": True,
                "severity": "hard",
            },
            {
                "type": "side_setback_m",
                "parameters_json": {"min_m": 1.5},
                "enabled": True,
                "severity": "hard",
            },
        ],
        owner_preferences_by_owner={},
    )
    assert summary.overall_status == LayoutStatus.INVALID
    hc = next(c for c in summary.checks if c.check_type == "hard_constraints")
    assert hc.status == ValidationCheckStatus.FAIL
    codes = {issue["code"] for issue in hc.details["plot_issues"]}
    assert "min_road_width_m" in codes
    assert "side_setback_m" in codes

    # Candidate layouts also record leftover_area_sqm and support full 4 alternatives
    headers, _ = register_and_login(client, email="all6@example.com", display_name="All Six")
    proj_id, parcel_id, _ = _create_6000sqm_project(client, headers, crs="LOCAL:METRIC")
    gen = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=headers,
        json={"parcel_id": parcel_id, "shared_road_area_sqm": 600.0, "num_alternatives": 4},
    )
    assert gen.status_code == 201
    cands = gen.json()
    assert len(cands) == 4
    assert "leftover_area_sqm" in cands[0]["parameters_json"]
    assert cands[0]["parameters_json"]["leftover_area_sqm"] < 0.5
