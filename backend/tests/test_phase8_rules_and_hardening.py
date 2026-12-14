"""Phase 8 tests: jurisdiction rules citations, conflicts, security headers, mobile & load."""

from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def test_planning_rules_citation_conflict_promotion_security_and_mobile(
    client: TestClient,
) -> None:
    """Verify rule citation extraction, conflict gating, security headers & mobile summary."""
    admin_h, _ = register_and_login(
        client, email="lead_p8@example.com", display_name="Phase8 Planner"
    )
    viewer_h, _ = register_and_login(
        client, email="viewer_p8@example.com", display_name="Phase8 Viewer"
    )
    outsider_h, _ = register_and_login(
        client, email="outsider_p8@example.com", display_name="Outsider P8"
    )

    proj_id = client.post(
        "/projects", headers=admin_h, json={"name": "Regulation Hardening Project"}
    ).json()["id"]
    client.post(
        f"/projects/{proj_id}/members",
        headers=admin_h,
        json={
            "email": "viewer_p8@example.com",
            "role": "read_only_viewer",
            "invitation_status": "active",
        },
    )

    # 1. Viewer blocked from uploading rule sources (403)
    bylaw_a = {
        "jurisdiction": "Example Municipality",
        "title": "Residential Subdivision Bylaw 2025",
        "authority": "Planning Authority",
        "publication_date": "2025-02-01",
        "effective_date": "2025-04-01",
        "raw_text": (
            "Section 4.1: Minimum access road width 6.0 m for four-plot lanes.\n"
            "Section 4.2: Minimum plot area 450 m2 in zone R1.\n"
            "Section 4.3: Zoning requires residential land use and building approval."
        ),
    }
    assert (
        client.post(f"/projects/{proj_id}/rule-sources", headers=viewer_h, json=bylaw_a).status_code
        == 403
    )

    res_a = client.post(f"/projects/{proj_id}/rule-sources", headers=admin_h, json=bylaw_a)
    assert res_a.status_code == 201
    ov_a = res_a.json()
    assert ov_a["conflicts_detected"] == 0
    assert "min_plot_frontage_m" in ov_a["missing_categories"]
    assert "does NOT verify current statutory compliance" in ov_a["statutory_disclaimer"]

    area_rule = next(r for r in ov_a["rules"] if r["rule_category"] == "min_plot_area_sqm")
    assert area_rule["section_citation"] == "Section 4.2"
    assert area_rule["effective_date"] == "2025-04-01"
    assert area_rule["provenance_status"] == "verified_rule_text"

    # Qualitative land-use line separated cleanly as ai_interpretation
    qual_rule = next(
        r
        for r in ov_a["rules"]
        if r["rule_category"] in {"land_use_restriction", "approval_process"}
    )
    assert qual_rule["provenance_status"] == "ai_interpretation"

    # 2. Promote unambiguous rule to LayoutConstraint (source == rule_document)
    promo = client.post(
        f"/projects/{proj_id}/rules/{area_rule['id']}/promote-constraint",
        headers=admin_h,
    )
    assert promo.status_code == 201
    assert promo.json()["source"] == "rule_document"
    assert promo.json()["parameters_json"]["min_area_sqm"] == 450.0

    # 3. Upload second ordinance with conflicting road width (9.0 m vs 6.0 m)
    bylaw_b = {
        "jurisdiction": "State Highway Overlay",
        "title": "Access Overlay 2026",
        "effective_date": "2026-01-15",
        "raw_text": "Clause 9.4: Minimum road width 9.0 m near collector streets.",
    }
    res_b = client.post(f"/projects/{proj_id}/rule-sources", headers=admin_h, json=bylaw_b)
    assert res_b.status_code == 201
    ov_b = res_b.json()
    assert ov_b["conflicts_detected"] >= 2

    road_rule = next(r for r in ov_b["rules"] if r["rule_category"] == "min_road_width_m")
    assert road_rule["provenance_status"] == "conflicting_source"
    # Promoting conflicting rule blocked (409 Conflict)
    assert (
        client.post(
            f"/projects/{proj_id}/rules/{road_rule['id']}/promote-constraint",
            headers=admin_h,
        ).status_code
        == 409
    )

    # 4. Security headers, Privacy self-export, Mobile compact summary & load burst smoke
    health = client.get("/health")
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"
    assert health.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

    privacy = client.get("/auth/me/export", headers=viewer_h)
    assert privacy.status_code == 200
    assert privacy.json()["user"]["email"] == "viewer_p8@example.com"
    assert len(privacy.json()["memberships"]) == 1

    mobile = client.get(f"/projects/{proj_id}/mobile-summary", headers=viewer_h)
    assert mobile.status_code == 200
    mj = mobile.json()
    assert mj["extracted_rules_count"] >= 4
    assert mj["conflicts_detected"] >= 2
    assert client.get(f"/projects/{proj_id}/mobile-summary", headers=outsider_h).status_code == 403

    # Rapid 20-request read burst smoke check completes with 0 errors
    for _ in range(20):
        r = client.get(f"/projects/{proj_id}/mobile-summary", headers=viewer_h)
        assert r.status_code == 200
