"""Unit conversions and project constraint tests."""

import math

import pytest
from fastapi.testclient import TestClient

from app.models.enums import AreaUnit
from app.services.units import convert_area_to_sqm, convert_sqm_to_all_units
from tests.conftest import register_and_login


def test_convert_area_to_sqm() -> None:
    """Verify exact metric/imperial/Indian conversions and invalid input rejection."""
    assert convert_area_to_sqm(6000.0, AreaUnit.SQ_M) == 6000.0
    assert convert_area_to_sqm(1.5, AreaUnit.HECTARE) == 15000.0
    assert abs(convert_area_to_sqm(1000.0, AreaUnit.SQ_FT) - 92.90304) < 1e-6
    assert abs(convert_area_to_sqm(1.0, AreaUnit.ACRE) - 4046.8564224) < 1e-6
    assert abs(convert_area_to_sqm(100.0, AreaUnit.CENT) - 4046.8564224) < 1e-6
    assert abs(convert_area_to_sqm(1.0, AreaUnit.CENT) - 40.468564224) < 1e-9
    assert abs(convert_area_to_sqm(4840.0, AreaUnit.SQ_YD) - 4046.8564224) < 1e-6

    conv = convert_sqm_to_all_units(4046.8564224)
    assert abs(conv["acre"] - 1.0) < 1e-4
    assert abs(conv["cent"] - 100.0) < 1e-2
    assert abs(conv["sqyd"] - 4840.0) < 1e-2

    for bad in [0.0, -10.0, math.nan, math.inf]:
        with pytest.raises(ValueError):
            convert_area_to_sqm(bad, AreaUnit.SQ_M)


def test_project_constraints_permissions_and_updates(client: TestClient) -> None:
    """Verify professional_editor can manage constraints while participant cannot."""
    owner_headers, _ = register_and_login(
        client, email="creator@example.com", display_name="Creator"
    )
    eng_headers, _ = register_and_login(
        client, email="engineer@example.com", display_name="Civil Engineer"
    )
    part_headers, _ = register_and_login(
        client, email="member@example.com", display_name="Participant"
    )

    project_id = client.post(
        "/projects",
        headers=owner_headers,
        json={"name": "Constraint Project", "location": "Chennai"},
    ).json()["id"]

    client.post(
        f"/projects/{project_id}/members",
        headers=owner_headers,
        json={
            "email": "engineer@example.com",
            "role": "professional_editor",
            "invitation_status": "active",
        },
    )
    client.post(
        f"/projects/{project_id}/members",
        headers=owner_headers,
        json={
            "email": "member@example.com",
            "role": "participant",
            "invitation_status": "active",
        },
    )

    denied = client.post(
        f"/projects/{project_id}/constraints",
        headers=part_headers,
        json={"type": "min_frontage_m", "parameters_json": {"min_m": 6.0}},
    )
    assert denied.status_code == 403

    created = client.post(
        f"/projects/{project_id}/constraints",
        headers=eng_headers,
        json={
            "type": "shared_road_reserve",
            "parameters_json": {"area_sqm": 600.0, "width_m": 6.0},
            "source": "professionally_verified",
            "severity": "hard",
        },
    )
    assert created.status_code == 201
    constraint_id = created.json()["id"]

    toggled = client.patch(
        f"/projects/{project_id}/constraints/{constraint_id}",
        headers=owner_headers,
        json={"enabled": False},
    )
    assert toggled.status_code == 200
    assert toggled.json()["enabled"] is False

    listed = client.get(f"/projects/{project_id}/constraints", headers=part_headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
