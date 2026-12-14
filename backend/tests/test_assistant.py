"""Project-scoped AI assistant, grounding, ambiguity, confirmation, and RBAC tests."""

import json

import httpx
from fastapi.testclient import TestClient

from app.core.config import settings
from tests.conftest import register_and_login


def _setup_project_with_layouts(client: TestClient) -> dict:
    admin_headers, admin_user = register_and_login(
        client, email="lead_ai@example.com", display_name="Lead Planner"
    )
    viewer_headers, _ = register_and_login(
        client, email="viewer_ai@example.com", display_name="Read Viewer"
    )
    outsider_headers, _ = register_and_login(
        client, email="outsider_ai@example.com", display_name="Outsider"
    )

    proj_id = client.post(
        "/projects",
        headers=admin_headers,
        json={"name": "Oakridge Partition"},
    ).json()["id"]

    # Designate Lead Planner as a required approver for voting test coverage
    members = client.get(f"/projects/{proj_id}/members", headers=admin_headers).json()
    admin_member_id = next(m["id"] for m in members if m["user_id"] == admin_user["id"])
    client.patch(
        f"/projects/{proj_id}/members/{admin_member_id}",
        headers=admin_headers,
        json={"is_required_approver": True},
    )

    client.post(
        f"/projects/{proj_id}/members",
        headers=admin_headers,
        json={
            "email": "viewer_ai@example.com",
            "role": "read_only_viewer",
            "is_required_approver": False,
            "invitation_status": "active",
        },
    )

    parcel_id = client.post(
        f"/projects/{proj_id}/parcels",
        headers=admin_headers,
        json={"name": "Main Parcel"},
    ).json()["id"]
    rect = {"type": "Polygon", "coordinates": [[[0, 0], [100, 0], [100, 60], [0, 60], [0, 0]]]}
    client.post(
        f"/parcels/{parcel_id}/imports",
        headers=admin_headers,
        files={"file": ("rect.geojson", json.dumps(rect).encode("utf-8"), "application/json")},
        data={"crs": "LOCAL:METRIC"},
    )

    owner1 = client.post(
        f"/projects/{proj_id}/owners",
        headers=admin_headers,
        json={
            "display_name": "Alice",
            "user_id": admin_user["id"],
            "contact_reference": "PRIVATE-PHONE-111",
        },
    ).json()
    owner2 = client.post(
        f"/projects/{proj_id}/owners",
        headers=admin_headers,
        json={
            "display_name": "Owner 2",
            "contact_reference": "SECRET-CONTACT-222",
        },
    ).json()

    layouts = client.post(
        f"/projects/{proj_id}/layouts/generate",
        headers=admin_headers,
        json={"parcel_id": parcel_id, "shared_road_area_sqm": 600.0, "num_alternatives": 3},
    ).json()

    return {
        "project_id": proj_id,
        "parcel_id": parcel_id,
        "admin_headers": admin_headers,
        "viewer_headers": viewer_headers,
        "outsider_headers": outsider_headers,
        "owner1": owner1,
        "owner2": owner2,
        "layouts": layouts,
    }


def test_assistant_grounding_privacy_and_ambiguity(client: TestClient) -> None:
    """Assistant quotes real metrics, masks private PII, and clarifies ambiguous input."""
    ctx = _setup_project_with_layouts(client)
    pid = ctx["project_id"]
    lay_a = ctx["layouts"][0]

    # 1. Explain prompt does not mutate state or create pending action, and masks contacts/emails
    res_explain = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Explain the current project status.", "source_layout_id": lay_a["id"]},
    )
    assert res_explain.status_code == 201
    turn_exp = res_explain.json()
    assert turn_exp["assistant_message"]["intent"] == "explain"
    assert turn_exp["pending_action"] is None
    assert "6,000.0" in turn_exp["assistant_message"]["content"]
    assert "PRIVATE-PHONE-111" not in turn_exp["assistant_message"]["content"]
    assert "lead_ai@example.com" not in turn_exp["assistant_message"]["content"]

    # 2. Why-explain quotes computed plot measurements
    res_why = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": f"Why is {lay_a['name']} valid and why are the plot areas this size?"},
    )
    assert res_why.status_code == 201
    why_body = res_why.json()
    assert why_body["assistant_message"]["intent"] == "why_explain"
    assert why_body["pending_action"] is None
    assert "600.0 m²" in why_body["assistant_message"]["content"]
    assert "Plot A (Alice)" in why_body["assistant_message"]["content"]
    assert "Plot B (Owner 2)" in why_body["assistant_message"]["content"]
    assert "5,400.0 m²" in why_body["assistant_message"]["content"]

    # 3. Compare layouts quotes scorecard numbers
    res_cmp = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Compare the available layout options."},
    )
    assert res_cmp.status_code == 201
    assert res_cmp.json()["assistant_message"]["intent"] == "compare"
    assert res_cmp.json()["pending_action"] is None

    # 4. Ambiguous preference ("Owner 2 wants a corner plot") -> Clarification, no DB write
    res_ambig_pref = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Owner 2 wants a corner plot"},
    )
    assert res_ambig_pref.status_code == 201
    ambig_pref = res_ambig_pref.json()
    assert ambig_pref["assistant_message"]["intent"] == "clarification"
    assert ambig_pref["pending_action"] is None

    prefs_after = client.get(
        f"/owners/{ctx['owner2']['id']}/preferences", headers=ctx["admin_headers"]
    ).json()
    assert prefs_after["current_version"] == 0

    # 5. Ambiguous edit ("Move the road") -> Clarification, NO action
    res_ambig_edit = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Move the road"},
    )
    assert res_ambig_edit.status_code == 201
    assert res_ambig_edit.json()["assistant_message"]["intent"] == "clarification"
    assert res_ambig_edit.json()["pending_action"] is None


def test_assistant_proposal_confirmation_rejection_and_rbac(client: TestClient) -> None:
    """Proposed mutations wait for explicit confirmation, respect RBAC, and isolate projects."""
    ctx = _setup_project_with_layouts(client)
    pid = ctx["project_id"]
    initial_count = len(client.get(f"/projects/{pid}/layouts", headers=ctx["admin_headers"]).json())

    # 1. Explicit edit request -> creates pending action with zero geometry mutation yet
    res_edit = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Move the access road to the north side"},
    )
    assert res_edit.status_code == 201
    edit_turn = res_edit.json()
    assert edit_turn["assistant_message"]["intent"] == "edit_request"
    pending_edit = edit_turn["pending_action"]
    assert pending_edit is not None
    assert pending_edit["status"] == "pending_confirmation"
    assert pending_edit["payload_json"]["requested_change"]["move_road_side"] == "north"
    assert pending_edit["payload_json"]["requires_confirmation"] is True

    # Before confirm: no new layouts created
    assert (
        len(client.get(f"/projects/{pid}/layouts", headers=ctx["admin_headers"]).json())
        == initial_count
    )

    # Outsider from another project cannot access assistant history, chat, or confirm action
    assert (
        client.get(
            f"/projects/{pid}/assistant/messages", headers=ctx["outsider_headers"]
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/ai-actions/{pending_edit['id']}/confirm",
            headers=ctx["outsider_headers"],
            json={"decision": "confirm"},
        ).status_code
        == 403
    )

    # Read-only viewer cannot confirm or reject someone else's action
    assert (
        client.post(
            f"/ai-actions/{pending_edit['id']}/confirm",
            headers=ctx["viewer_headers"],
            json={"decision": "confirm"},
        ).status_code
        == 403
    )

    # Read-only viewer requesting their own edit cannot confirm layout generation either (RBAC 403)
    viewer_turn = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["viewer_headers"],
        json={"content": "Move the access road to the north side"},
    ).json()
    assert (
        client.post(
            f"/ai-actions/{viewer_turn['pending_action']['id']}/confirm",
            headers=ctx["viewer_headers"],
            json={"decision": "confirm"},
        ).status_code
        == 403
    )

    # Confirming admin's edit action executes real geometry engine with north access road
    confirm_edit = client.post(
        f"/ai-actions/{pending_edit['id']}/confirm",
        headers=ctx["admin_headers"],
        json={"decision": "confirm", "note": "Proceed with north access option"},
    )
    assert confirm_edit.status_code == 200
    c_body = confirm_edit.json()
    assert c_body["action"]["status"] == "confirmed_executed"
    assert "Option N — North Access Road" in c_body["action"]["result_ref"]["layout_names"][0]
    after_layouts = client.get(f"/projects/{pid}/layouts", headers=ctx["admin_headers"]).json()
    assert len(after_layouts) > initial_count

    # Re-confirming already executed action returns 409 Conflict
    assert (
        client.post(
            f"/ai-actions/{pending_edit['id']}/confirm",
            headers=ctx["admin_headers"],
            json={"decision": "confirm"},
        ).status_code
        == 409
    )

    # 2. Explicit preference capture -> reject preserves v0, confirm saves v1
    pref_reject_turn = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Owner 2 wants a corner plot as nice to have"},
    ).json()
    reject_resp = client.post(
        f"/ai-actions/{pref_reject_turn['pending_action']['id']}/confirm",
        headers=ctx["admin_headers"],
        json={"decision": "reject"},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["action"]["status"] == "rejected"
    assert (
        client.get(
            f"/owners/{ctx['owner2']['id']}/preferences", headers=ctx["admin_headers"]
        ).json()["current_version"]
        == 0
    )

    pref_ok_turn = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Owner 2 wants a corner plot as soft important preference"},
    ).json()
    ok_pref_resp = client.post(
        f"/ai-actions/{pref_ok_turn['pending_action']['id']}/confirm",
        headers=ctx["admin_headers"],
        json={"decision": "confirm"},
    )
    assert ok_pref_resp.status_code == 200
    saved_prefs = client.get(
        f"/owners/{ctx['owner2']['id']}/preferences", headers=ctx["admin_headers"]
    ).json()
    assert saved_prefs["current_version"] == 1
    assert saved_prefs["current_preferences"][0]["preference_type"] == "corner_plot"
    assert saved_prefs["current_preferences"][0]["source"] == "ai_clarified_confirmed"
    assert saved_prefs["current_preferences"][0]["is_hard_constraint"] is False

    # 3. Vote proposal -> confirmed records an official active vote
    vote_turn = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Vote for Option A"},
    ).json()
    assert vote_turn["pending_action"]["action_type"] == "cast_layout_vote"
    vote_confirm = client.post(
        f"/ai-actions/{vote_turn['pending_action']['id']}/confirm",
        headers=ctx["admin_headers"],
        json={"decision": "confirm"},
    )
    assert vote_confirm.status_code == 200
    tally = client.get(f"/projects/{pid}/votes", headers=ctx["admin_headers"]).json()
    assert tally["active_valid_vote_count"] == 1


def test_assistant_openai_integration_grounds_context_redacts_pii_and_keeps_gates(
    client: TestClient, monkeypatch
) -> None:
    ctx = _setup_project_with_layouts(client)
    pid = ctx["project_id"]

    monkeypatch.setattr(settings, "ai_provider", "openai")
    monkeypatch.setattr(settings, "ai_model", "gpt-4o-mini")
    monkeypatch.setattr(settings, "ai_base_url", "https://api.openai.com/v1")
    monkeypatch.setattr(settings, "ai_api_key", "sk-test-fake-key-for-unit-test")

    captured_requests: list[dict] = []
    orig_post = httpx.Client.post

    def fake_post(self, url, *args, **kwargs):
        if "api.openai.com" not in str(url):
            return orig_post(self, url, *args, **kwargs)
        captured_requests.append(
            {
                "url": str(url),
                "headers": dict(kwargs.get("headers") or {}),
                "json": kwargs.get("json"),
            }
        )
        return httpx.Response(
            200,
            request=httpx.Request("POST", str(url)),
            json={
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": (
                                "Oakridge Partition covers 6,000.0 m² across Alice and Owner 2 "
                                "with verified fairness metrics."
                            ),
                        }
                    }
                ],
                "usage": {"prompt_tokens": 120, "completion_tokens": 25, "total_tokens": 145},
            },
        )

    monkeypatch.setattr(httpx.Client, "post", fake_post)

    explain_resp = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Summarize the project and explain fairness"},
    )
    assert explain_resp.status_code == 201
    explain_data = explain_resp.json()
    assert len(captured_requests) == 1
    assert captured_requests[0]["url"] == "https://api.openai.com/v1/chat/completions"
    assert (
        captured_requests[0]["headers"]["Authorization"] == "Bearer sk-test-fake-key-for-unit-test"
    )
    outbound_blob = json.dumps(captured_requests[0]["json"])
    assert "Oakridge Partition" in outbound_blob
    assert "Alice" in outbound_blob
    assert "6000.0" in outbound_blob
    assert "PRIVATE-PHONE-111" not in outbound_blob
    assert "SECRET-CONTACT-222" not in outbound_blob
    assert "lead_ai@example.com" not in outbound_blob
    assert "viewer_ai@example.com" not in outbound_blob

    msg = explain_data["assistant_message"]
    assert "6,000.0 m²" in msg["content"]
    assert msg["tool_trace"]["ai_provider"] == "openai"
    assert msg["tool_trace"]["ai_model"] == "gpt-4o-mini"
    assert msg["tool_trace"]["token_usage"]["total_tokens"] == 145

    # Ambiguity clarification gate must short-circuit without calling OpenAI or mutating DB
    ambig_resp = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Move the road"},
    )
    assert ambig_resp.status_code == 201
    ambig_data = ambig_resp.json()
    assert ambig_data["pending_action"] is None
    assert ambig_data["assistant_message"]["intent"] == "clarification"
    assert (
        ambig_data["assistant_message"]["tool_trace"]["ai_provider"]
        == "deterministic_clarification_gate"
    )
    assert len(captured_requests) == 1

    # Preference capture still creates a pending_confirmation action instead of mutating state
    pref_resp = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Owner 2 wants a corner plot as soft important preference"},
    )
    assert pref_resp.status_code == 201
    pref_data = pref_resp.json()
    assert pref_data["pending_action"]["action_type"] == "save_owner_preference"
    assert pref_data["pending_action"]["status"] == "pending_confirmation"
    assert (
        client.get(
            f"/owners/{ctx['owner2']['id']}/preferences", headers=ctx["admin_headers"]
        ).json()["current_version"]
        == 0
    )


def test_assistant_openai_http_error_falls_back_gracefully(client: TestClient, monkeypatch) -> None:
    ctx = _setup_project_with_layouts(client)
    pid = ctx["project_id"]

    monkeypatch.setattr(settings, "ai_provider", "openai")
    monkeypatch.setattr(settings, "ai_model", "gpt-4o-mini")
    monkeypatch.setattr(settings, "ai_base_url", "https://api.openai.com/v1")
    monkeypatch.setattr(settings, "ai_api_key", "sk-test-fake-key-for-unit-test")

    orig_post = httpx.Client.post

    def fake_error_post(self, url, *args, **kwargs):
        if "api.openai.com" not in str(url):
            return orig_post(self, url, *args, **kwargs)
        return httpx.Response(
            429,
            request=httpx.Request("POST", str(url)),
            json={"error": {"message": "Rate limit exceeded"}},
        )

    monkeypatch.setattr(httpx.Client, "post", fake_error_post)

    resp = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Summarize this project"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assistant_msg = data["assistant_message"]
    assert "6,000.0" in assistant_msg["content"]
    assert assistant_msg["tool_trace"]["ai_provider"] == "openai_fallback_deterministic"
    assert assistant_msg["tool_trace"]["llm_fallback_reason"] == "HTTP 429"
    assert "sk-test-fake-key-for-unit-test" not in json.dumps(data)


def test_assistant_missing_info_ownership_shares_and_planning_survey_checks(
    client: TestClient,
) -> None:
    """Verify AI explain mode summarizes shares, missing info checklist & survey status safely."""
    ctx = _setup_project_with_layouts(client)
    pid = ctx["project_id"]

    resp = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Check missing project info & survey status"},
    )
    assert resp.status_code == 201, resp.text
    content = resp.json()["assistant_message"]["content"]
    assert "recorded shares total" in content.lower()
    assert "under_review" in content
    assert "missing project info checklist" in content.lower()
    assert "planning survey checks" in content.lower()
    assert "not legal title ownership" in content.lower()


def test_assistant_multilingual_per_account_preferences_and_rtl_preservation(
    client: TestClient, monkeypatch
) -> None:
    """Owners with distinct preferred languages receive grounded replies safely."""
    ctx = _setup_project_with_layouts(client)
    pid = ctx["project_id"]

    # Owner A (admin) sets Telugu, Owner B (viewer) sets Hindi
    assert (
        client.patch(
            "/auth/me", headers=ctx["admin_headers"], json={"preferred_language": "te"}
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/auth/me", headers=ctx["viewer_headers"], json={"preferred_language": "hi"}
        ).status_code
        == 200
    )

    resp_te = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Explain current project status"},
    )
    assert resp_te.status_code == 201, resp_te.text
    msg_te = resp_te.json()["assistant_message"]
    assert msg_te["tool_trace"]["response_language"] == "te"
    assert "తెలుగు" in msg_te["content"]
    assert "6,000.0 m²" in msg_te["content"]

    resp_hi = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["viewer_headers"],
        json={"content": "क्यों?"},
    )
    assert resp_hi.status_code == 201, resp_hi.text
    msg_hi = resp_hi.json()["assistant_message"]
    assert msg_hi["intent"] == "why_explain"
    assert msg_hi["tool_trace"]["response_language"] == "hi"
    assert "हिन्दी" in msg_hi["content"]

    # Explicit Arabic / Urdu RTL requests work & preserve measurements
    for code, native_tok in [("ar", "العربية"), ("ur", "اردو")]:
        rtl = client.post(
            f"/projects/{pid}/assistant/messages",
            headers=ctx["admin_headers"],
            json={"content": "Project status", "language": code},
        )
        assert rtl.status_code == 201
        rtl_msg = rtl.json()["assistant_message"]
        assert rtl_msg["tool_trace"]["response_language"] == code
        assert native_tok in rtl_msg["content"]
        assert "6,000.0 m²" in rtl_msg["content"]

    # Multilingual road move prompt routes cleanly to edit proposal
    es_edit = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "Mover camino al norte", "language": "es"},
    )
    assert es_edit.status_code == 201
    assert es_edit.json()["assistant_message"]["intent"] == "edit_request"
    req_change = es_edit.json()["pending_action"]["payload_json"]["requested_change"]
    assert req_change["move_road_side"] == "north"

    # OpenAI integration carries TARGET_RESPONSE_LANGUAGE in grounding prompt
    monkeypatch.setattr(settings, "ai_provider", "openai")
    monkeypatch.setattr(settings, "ai_model", "gpt-4o-mini")
    monkeypatch.setattr(settings, "ai_base_url", "https://api.openai.com/v1")
    monkeypatch.setattr(settings, "ai_api_key", "sk-test-fake-key-for-unit-test")

    captured: list[dict] = []
    orig_post = httpx.Client.post

    def fake_post(self, url, *args, **kwargs):
        if "api.openai.com" not in str(url):
            return orig_post(self, url, *args, **kwargs)
        captured.append(kwargs.get("json", {}))
        return httpx.Response(
            200,
            request=httpx.Request("POST", str(url)),
            json={
                "model": "gpt-4o-mini",
                "choices": [{"message": {"content": "ప్రాజెక్ట్ 6,000.0 m² సిద్ధంగా ఉంది."}}],
                "usage": {"total_tokens": 90},
            },
        )

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    ai_te = client.post(
        f"/projects/{pid}/assistant/messages",
        headers=ctx["admin_headers"],
        json={"content": "స్థితి వివరించండి"},
    )
    assert ai_te.status_code == 201
    assert "TARGET_RESPONSE_LANGUAGE: Telugu (తెలుగు) [te]" in json.dumps(
        captured[0], ensure_ascii=False
    )
