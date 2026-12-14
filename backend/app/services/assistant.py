"""Project-grounded AI assistant orchestrator, intent router, and confirmation executor.

Blueprint contract (Sections 3.7, 10, 12, 13, 18, 20):
- Geometry engine calculates; validation engine verifies; AI explains & proposes.
- Read-only context loading is strictly scoped to the authorized project and strips private
  user emails and landowner contact references.
- Ambiguous requests (owner identity, road side, preference priority, or target layout) return a
  clarification question and never silently create hard constraints or mutate database state.
- Any mutation proposal is stored as an explicit `AiAction` with `requires_confirmation: true`
  and only executes after explicit user confirmation (`POST /ai-actions/{id}/confirm`) with full
  RBAC enforcement and `AuditEvent` logging.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlmodel import Session, select

from app.core.assistant_i18n import format_multilingual_deterministic_reply
from app.core.config import settings
from app.core.i18n import get_language_spec, normalize_language_code
from app.core.security import TECHNICAL_EDITOR_ROLES, require_project_access
from app.models.ai import AiAction, AiConversation, AiMessage
from app.models.enums import (
    AiActionStatus,
    AiIntent,
    AllocationMode,
    LayoutStatus,
    PreferencePriority,
    PreferenceSource,
    PreferenceType,
    ProjectRole,
    SharedAreaPolicy,
)
from app.models.layout import Layout, LayoutValidation, Plot, Road, SharedArea
from app.models.owner import Owner, OwnerPreference
from app.models.parcel import Parcel, ParcelGeometryVersion, ParcelRegistration
from app.models.project import LayoutConstraint, Project
from app.models.user import User, utc_now
from app.routers.collaboration import (
    _build_scorecard_for_layout,
    _compute_vote_tally,
    cast_vote_for_member,
)
from app.routers.layouts import execute_layout_generation
from app.routers.owners import apply_owner_preferences_version
from app.schemas.owner import PreferenceItemInput
from app.services.audit import record_audit_event
from app.services.fairness import FairnessWeights, build_layout_comparison_summary
from app.services.preference_matching import build_preference_matching_report


def _load_sanitized_project_context(
    session: Session,
    *,
    project: Project,
    current_user: User,
    source_layout_id: str | None = None,
) -> dict[str, Any]:
    """Assemble strictly project-scoped, PII-masked read-only project facts."""
    parcels = list(
        session.exec(
            select(Parcel).where(Parcel.project_id == project.id).order_by(Parcel.created_at.asc())
        ).all()
    )
    active_parcel = next(
        (p for p in parcels if p.active_version >= 1), parcels[0] if parcels else None
    )
    parcel_ver = None
    parcel_registration = None
    if active_parcel is not None:
        parcel_registration = session.exec(
            select(ParcelRegistration).where(ParcelRegistration.parcel_id == active_parcel.id)
        ).first()
    if active_parcel and active_parcel.active_version >= 1:
        parcel_ver = session.exec(
            select(ParcelGeometryVersion).where(
                ParcelGeometryVersion.parcel_id == active_parcel.id,
                ParcelGeometryVersion.version == active_parcel.active_version,
            )
        ).first()

    owners = list(
        session.exec(
            select(Owner)
            .where(Owner.project_id == project.id, Owner.status == "active")
            .order_by(Owner.created_at.asc())
        ).all()
    )
    owner_ids = [o.id for o in owners]
    prefs_by_owner: dict[str, list[OwnerPreference]] = {oid: [] for oid in owner_ids}
    if owner_ids:
        pref_rows = session.exec(
            select(OwnerPreference).where(
                OwnerPreference.owner_id.in_(owner_ids),
                OwnerPreference.is_current.is_(True),
            )
        ).all()
        for pref in pref_rows:
            prefs_by_owner[pref.owner_id].append(pref)

    constraints = list(
        session.exec(
            select(LayoutConstraint).where(
                LayoutConstraint.project_id == project.id,
                LayoutConstraint.enabled.is_(True),
            )
        ).all()
    )

    layouts = list(
        session.exec(
            select(Layout)
            .where(Layout.project_id == project.id)
            .order_by(Layout.created_at.desc(), Layout.name.asc())
        ).all()
    )
    scorecards: dict[str, dict[str, Any]] = {}
    validations_by_layout: dict[str, list[LayoutValidation]] = {}
    plots_by_layout: dict[str, list[Plot]] = {}
    roads_by_layout: dict[str, list[Road]] = {}
    shared_by_layout: dict[str, list[SharedArea]] = {}

    default_weights = FairnessWeights()
    for lay in layouts:
        scorecards[lay.id] = _build_scorecard_for_layout(session, lay, default_weights)
        validations_by_layout[lay.id] = list(
            session.exec(select(LayoutValidation).where(LayoutValidation.layout_id == lay.id)).all()
        )
        plots_by_layout[lay.id] = list(
            session.exec(
                select(Plot).where(Plot.layout_id == lay.id).order_by(Plot.plot_label.asc())
            ).all()
        )
        roads_by_layout[lay.id] = list(
            session.exec(select(Road).where(Road.layout_id == lay.id)).all()
        )
        shared_by_layout[lay.id] = list(
            session.exec(select(SharedArea).where(SharedArea.layout_id == lay.id)).all()
        )

    vote_tally = _compute_vote_tally(session, project)

    selected_layout = None
    if source_layout_id:
        selected_layout = next((lay for lay in layouts if lay.id == source_layout_id), None)
    if selected_layout is None and layouts:
        selected_layout = layouts[0]

    # Mask emails & contact_reference strictly: AI context receives display names & IDs only.
    sanitized_owners = [
        {
            "id": o.id,
            "display_name": o.display_name,
            "user_id": o.user_id,
            "ownership_share": o.ownership_share,
            "ownership_verification_status": o.ownership_verification_status.value,
            "preferred_plot_area_sqm": o.preferred_plot_area_sqm,
            "preferences": [
                {
                    "preference_type": p.preference_type.value,
                    "value_json": p.value_json,
                    "priority": p.priority.value,
                    "priority_rank": p.priority_rank,
                    "is_hard_constraint": p.is_hard_constraint,
                    "rationale": p.rationale,
                }
                for p in prefs_by_owner.get(o.id, [])
            ],
        }
        for o in owners
    ]

    self_owner = next((o for o in owners if o.user_id == current_user.id), None)
    matching_report = (
        build_preference_matching_report(
            session,
            project,
            layout_id=selected_layout.id if selected_layout else None,
            use_ai=False,
        )
        if owners
        else None
    )

    return {
        "project": project,
        "active_parcel": active_parcel,
        "parcel_version": parcel_ver,
        "parcel_registration": parcel_registration,
        "owners": owners,
        "sanitized_owners": sanitized_owners,
        "self_owner": self_owner,
        "matching_report": matching_report,
        "constraints": constraints,
        "layouts": layouts,
        "selected_layout": selected_layout,
        "scorecards": scorecards,
        "validations_by_layout": validations_by_layout,
        "plots_by_layout": plots_by_layout,
        "roads_by_layout": roads_by_layout,
        "shared_by_layout": shared_by_layout,
        "vote_tally": vote_tally,
    }


def _classify_intent(text: str) -> AiIntent:
    """Classify the user's message into one of the eight Blueprint AI intents."""
    lower = text.lower().strip()

    # Why / causation / numeric difference questions (multilingual keywords supported)
    if any(
        kw in lower
        for kw in [
            "why",
            "reason",
            "smaller",
            "larger",
            "score lower",
            "score higher",
            "fail",
            "failed",
            "invalid",
            "difference",
            "lost",
            "क्यों",
            "కారణం",
            "ఎందుకు",
            "ஏன்",
            "ಏಕೆ",
            "por qué",
            "pourquoi",
            "warum",
            "لماذا",
            "为什么",
            "なぜ",
            "por que",
            "почему",
            "کیوں",
        ]
    ):
        return AiIntent.WHY_EXPLAIN

    # Comparison across candidates
    if any(
        kw in lower
        for kw in [
            "compare",
            "comparison",
            "versus",
            " vs ",
            "which option",
            "which layout",
            "fairest",
            "best option",
            "trade-off",
            "tradeoff",
            "तुलना",
            "పోల్చు",
            "ஒப்பிடு",
            "மதிப்பிடு",
            "comparar",
            "comparer",
            "vergleichen",
            "قارن",
            "مقارنة",
            "比较",
            "比較",
            "сравнить",
            "موازنہ",
        ]
    ):
        return AiIntent.COMPARE

    # Voting / approval requests
    if any(
        kw in lower
        for kw in [
            "vote ",
            "cast vote",
            "vote for",
            "approve option",
            "approve layout",
            "आमोद",
            "मतदान",
            "ओट",
            "ఓటు",
            "ఆమోద",
            "votar",
            "voter",
            "تصويت",
            "投票",
        ]
    ):
        return AiIntent.APPROVAL

    # Geometry edit requests (moving road, changing road width, altering parcel layout)
    if re.search(r"\b(move|shift|put|relocate)\b.*\broad\b", lower) or any(
        kw in lower
        for kw in [
            "road on the",
            "road to the",
            "road width",
            "make road",
            "change road",
            "regenerate layout",
            "regenerate option",
            "सड़क",
            "రోడ్డు",
            "சாலை",
            "camino",
            "carretera",
            "route",
            "straße",
            "طريق",
            "道路",
            "дорог",
            "سڑک",
        ]
    ):
        return AiIntent.EDIT_REQUEST

    # New candidate generation requests
    if any(
        kw in lower
        for kw in [
            "generate",
            "create layout",
            "create option",
            "new option",
            "subdivide",
            "run subdivision",
            "विभाजन",
            "సృష్టించు",
            "generar",
            "générer",
            "تقسيم",
            "分割",
            "разделить",
        ]
    ):
        return AiIntent.GENERATE

    # Preference capture requests
    if any(
        kw in lower
        for kw in [
            "wants ",
            "want ",
            "prefer ",
            "preference",
            "corner plot",
            "target area",
            "frontage",
            "set my",
            "set owner",
            "must have",
            "hard constraint",
            "nice to have",
            "प्राथमिकता",
            "ప్రాధాన్యత",
            "पसंद",
            "preferencia",
            "préférence",
            "تفضيل",
            "ترجیح",
            "偏好",
            "希望",
        ]
    ):
        return AiIntent.COLLECT

    return AiIntent.EXPLAIN


def _match_layout_in_text(
    text: str, layouts: list[Layout], default_layout: Layout | None
) -> Layout | None:
    lower = text.lower()
    option_match = re.search(r"\boption\s+([a-z0-9])\b", lower)
    if option_match:
        letter = option_match.group(1)
        for lay in layouts:
            if f"option {letter}" in lay.name.lower():
                return lay

    for lay in layouts:
        if lay.id.lower() in lower or lay.name.lower() in lower:
            return lay
    return default_layout


def _extract_road_side(text: str) -> str | None:
    lower = text.lower()
    side_aliases = {
        "north": ["north", "उत्तर", "ఉత్తర", "norte", "nord", "شمال", "север", "شمالی", "北"],
        "south": ["south", "दक्षिण", "దక్షిణ", "sur", "sud", "süd", "جنوب", "юг", "南"],
        "east": ["east", "पूर्व", "తూర్పు", "este", "est", "ost", "شرق", "восток", "东", "東"],
        "west": ["west", "पश्चिम", "పడమర", "oeste", "ouest", "غرب", "запад", "西"],
    }
    for side in ("north", "south", "east", "west"):
        if re.search(rf"\b{side}\b", lower):
            return side
        for alias in side_aliases[side]:
            if alias in lower:
                return side
    return None


def _extract_mode(text: str) -> AllocationMode | None:
    lower = text.lower()
    if "ownership" in lower or "share" in lower:
        return AllocationMode.OWNERSHIP_SHARE
    if "equal" in lower:
        return AllocationMode.EQUAL_AREA
    if "preference" in lower or "weighted" in lower:
        return AllocationMode.PREFERENCE_WEIGHTED
    return None


def _extract_owner_from_text(
    text: str, owners: list[Owner], self_owner: Owner | None
) -> Owner | None:
    lower = text.lower()
    for owner in owners:
        if owner.display_name.lower() in lower:
            return owner
    num_match = re.search(r"\bowner\s+(\d+)\b", lower)
    if num_match:
        idx = int(num_match.group(1)) - 1
        if 0 <= idx < len(owners):
            return owners[idx]
    if any(tok in lower for tok in [" i want", "i'd like", "i prefer", "my plot", "set my "]):
        return self_owner
    return None


def _build_project_readiness_checks(ctx: dict[str, Any]) -> dict[str, Any]:
    """Compute factual ownership-share, missing-info, and survey-verification readiness items."""
    project: Project = ctx["project"]
    active_parcel: Parcel | None = ctx.get("active_parcel")
    parcel_ver: ParcelGeometryVersion | None = ctx.get("parcel_version")
    parcel_reg: ParcelRegistration | None = ctx.get("parcel_registration")
    owners: list[Owner] = ctx["owners"]
    prefs_by_owner: dict[str, list[dict[str, Any]]] = {
        o["id"]: o.get("preferences", []) for o in ctx["sanitized_owners"]
    }

    entered_share_total = round(
        sum(float(o.ownership_share) for o in owners if o.ownership_share is not None), 2
    )
    unknown_share_owners = [o.display_name for o in owners if o.ownership_share is None]
    unverified_owners = [
        o.display_name for o in owners if o.ownership_verification_status.value != "records_checked"
    ]
    missing_target_owners: list[str] = []
    for o in owners:
        has_pref_target = any(
            p.get("preference_type") == "target_area_sqm"
            and isinstance((p.get("value_json") or {}).get("area_sqm"), (int, float))
            and float(p["value_json"]["area_sqm"]) > 0
            for p in prefs_by_owner.get(o.id, [])
        )
        if not ((o.preferred_plot_area_sqm and o.preferred_plot_area_sqm > 0) or has_pref_target):
            missing_target_owners.append(o.display_name)

    missing_items: list[str] = []
    survey_checks: list[str] = []

    if active_parcel is None:
        missing_items.append("No parcel created yet.")
        survey_checks.append("Register parcel boundary or import a GeoJSON survey boundary.")
    else:
        if parcel_ver is None:
            missing_items.append("Parcel has no boundary geometry (draw on map or import GeoJSON).")
        sv_status = active_parcel.survey_verification_status.value
        if sv_status != "verified":
            survey_checks.append(
                f"Parcel survey workflow is `{sv_status}` — submit/review survey documents with "
                "an authorized surveyor or project owner."
            )
        if not active_parcel.is_verified_geometry:
            survey_checks.append(
                "Geometry is currently map-derived or manual provisional — verify boundary points "
                "with licensed surveyor survey/FMB."
            )
        if not (active_parcel.source_authority or "").strip():
            missing_items.append("Survey source authority / licensed surveyor name not recorded.")
        if not (active_parcel.survey_date or "").strip():
            missing_items.append("Survey / measurement date not recorded.")
        if parcel_reg is None or (
            not parcel_reg.village.strip()
            and not parcel_reg.city.strip()
            and not parcel_reg.district.strip()
        ):
            missing_items.append("Location hierarchy (village/city, district, state) incomplete.")
        if parcel_reg is None or not parcel_reg.survey_number.strip():
            missing_items.append(
                "Official survey number reference not recorded (optional for draft)."
            )

    if not owners:
        missing_items.append("No active co-owners added.")
    else:
        if unknown_share_owners:
            missing_items.append(
                f"Ownership share % missing for: {', '.join(unknown_share_owners)}."
            )
        elif abs(entered_share_total - 100.0) > 0.01:
            missing_items.append(
                f"Entered ownership shares total {entered_share_total:.1f}% instead of 100.0%."
            )
        if unverified_owners:
            survey_checks.append(
                f"Ownership record reference still unverified for {len(unverified_owners)} "
                f"owner(s) ({', '.join(unverified_owners)})."
            )
        if (
            project.shared_area_policy == SharedAreaPolicy.PRESERVE_OWNER_TARGETS
            and missing_target_owners
        ):
            missing_items.append(
                "`preserve_owner_targets` requires target area (m²) for: "
                f"{', '.join(missing_target_owners)}."
            )

    return {
        "entered_share_total_pct": entered_share_total,
        "unknown_share_owners": unknown_share_owners,
        "unverified_owner_count": len(unverified_owners),
        "missing_target_area_owners": missing_target_owners,
        "survey_verification_status": (
            active_parcel.survey_verification_status.value if active_parcel else "none"
        ),
        "missing_project_info": missing_items,
        "planning_survey_checks": survey_checks,
        "planning_disclaimer": (
            "Planning readiness checks only: AI & Smart Division do NOT certify legal ownership, "
            "title validity, or statutory compliance."
        ),
    }


def _build_explain_reply(ctx: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    project: Project = ctx["project"]
    active_parcel: Parcel | None = ctx.get("active_parcel")
    parcel_ver: ParcelGeometryVersion | None = ctx["parcel_version"]
    owners: list[Owner] = ctx["owners"]
    constraints: list[LayoutConstraint] = ctx["constraints"]
    layouts: list[Layout] = ctx["layouts"]
    selected: Layout | None = ctx["selected_layout"]
    scorecards: dict[str, dict[str, Any]] = ctx["scorecards"]
    tally = ctx["vote_tally"]
    readiness = _build_project_readiness_checks(ctx)

    parcel_desc = (
        f"projected parcel in `{parcel_ver.projected_crs}` measuring "
        f"`{parcel_ver.area_sqm:,.1f} m²` (survey status: "
        f"`{active_parcel.survey_verification_status.value if active_parcel else 'pending'}`)"
        if parcel_ver is not None
        else "no boundary geometry imported yet"
    )

    lines = [
        f"Project **{project.name}** is currently in status `{project.status.value}` "
        f"using `{project.allocation_mode.value}` allocation and "
        f"`{project.shared_area_policy.value}` shared-area policy.",
        f"- **Site & owners**: {parcel_desc}; {len(owners)} active owner(s) "
        f"(recorded shares total `{readiness['entered_share_total_pct']:.1f}%`, "
        f"records unverified for {readiness['unverified_owner_count']}/{len(owners)}) and "
        f"{len(constraints)} active constraint(s).",
    ]

    if layouts and selected is not None:
        sc = scorecards[selected.id]
        summary = sc["project_summary"]
        lines.append(
            f"- **Selected / latest layout (`{selected.name}` v{selected.version})**: "
            f"status `{selected.status.value}`, weighted soft mean "
            f"`{summary['weighted_soft_score_mean']:.1f}/100`, mean frontage "
            f"`{summary['mean_frontage_m']:.1f} m`, shared burden "
            f"`{summary['shared_area_burden_pct']:.1f}%`."
        )
    else:
        lines.append("- **Layouts**: No candidate subdivision layouts generated yet.")

    lines.append(
        f"- **Voting status**: `{tally.consensus_status}` "
        f"({tally.active_valid_vote_count}/{tally.required_approver_count} "
        f"required approver votes recorded)."
    )
    if readiness["missing_project_info"]:
        lines.append(
            "- **Missing project info checklist**: " + " | ".join(readiness["missing_project_info"])
        )
    else:
        lines.append("- **Missing project info checklist**: Core project fields recorded.")

    if readiness["planning_survey_checks"]:
        lines.append(
            "- **Planning survey checks**: " + " | ".join(readiness["planning_survey_checks"])
        )

    lines.append(
        "_Note: All calculations come from the geometry & fairness engines. "
        "Smart Division provides planning readiness support only—not legal title ownership "
        "certification or statutory survey compliance._"
    )

    trace = {
        "ai_provider": settings.ai_provider if settings.ai_api_key else "deterministic_offline",
        "read_only_tools_called": [
            "get_project_context",
            "get_parcel_geometry",
            "get_owner_share_summary",
            "get_survey_verification_status",
            "get_vote_tally",
        ],
        "grounding_sources": [
            f"project:{project.id}",
            f"parcel_version:{parcel_ver.id}" if parcel_ver else "parcel:none",
            f"layouts:{len(layouts)}",
        ],
        "assumptions": [],
    }
    return "\n".join(lines), trace


def _build_why_reply(text: str, ctx: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    layouts: list[Layout] = ctx["layouts"]
    if not layouts:
        return (
            "There are no generated layouts in this project yet, so I cannot inspect plot "
            "metrics or validation results. Import parcel geometry and generate candidates first.",
            {
                "ai_provider": "deterministic_offline",
                "read_only_tools_called": ["list_layouts"],
                "grounding_sources": [],
                "assumptions": [],
            },
        )

    target = _match_layout_in_text(text, layouts, ctx["selected_layout"])
    assert target is not None
    sc = ctx["scorecards"][target.id]
    plots: list[Plot] = ctx["plots_by_layout"][target.id]
    roads: list[Road] = ctx["roads_by_layout"][target.id]
    validations: list[LayoutValidation] = ctx["validations_by_layout"][target.id]
    owner_names = {o["id"]: o["display_name"] for o in ctx["sanitized_owners"]}

    road_area = sum(r.area for r in roads)
    total_plot_area = sum(p.actual_area for p in plots)
    lines = [
        f"Here are the measured facts for **{target.name}** "
        f"(`v{target.version}`, status `{target.status.value}`):",
        f"- **Area reconciliation**: Plots total `{total_plot_area:,.1f} m²` "
        f"plus `{road_area:,.1f} m²` road reserve.",
    ]

    for p in plots:
        oname = owner_names.get(p.owner_id, "Unassigned") if p.owner_id else "Unassigned"
        diff = p.actual_area - p.target_area
        lines.append(
            f"- **{p.plot_label} ({oname})**: actual `{p.actual_area:,.1f} m²` vs target "
            f"`{p.target_area:,.1f} m²` ({diff:+.1f} m²), frontage `{p.frontage_m:.1f} m`, "
            f"min width `{p.min_width_m:.1f} m`, compactness `{p.compactness:.2f}`."
        )

    if sc["hard_failures"]:
        failed_types = ", ".join(f["check_type"] for f in sc["hard_failures"])
        lines.append(f"- **Hard check failures**: `{failed_types}`.")
    else:
        pass_count = sum(1 for v in validations if v.status.value == "pass")
        lines.append(
            f"- **Validation checks**: {pass_count}/{len(validations)} mandatory checks passed "
            f"(weighted soft mean `{sc['project_summary']['weighted_soft_score_mean']:.1f}/100`)."
        )

    if sc["trade_off_explanations"]:
        lines.append(f"- **Measured trade-off**: {sc['trade_off_explanations'][0]}")

    trace = {
        "ai_provider": "deterministic_offline",
        "read_only_tools_called": ["get_layout_detail", "get_layout_metrics", "get_validations"],
        "grounding_sources": [f"layout:{target.id}"],
        "assumptions": [],
    }
    return "\n".join(lines), trace


def _build_compare_reply(ctx: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    layouts: list[Layout] = ctx["layouts"]
    if len(layouts) < 2:
        return (
            "At least two generated layouts are needed for side-by-side comparison. "
            "Ask me to generate alternatives or generate them in the Layouts tab.",
            {
                "ai_provider": "deterministic_offline",
                "read_only_tools_called": ["list_layouts"],
                "grounding_sources": [f"layout:{lay.id}" for lay in layouts],
                "assumptions": [],
            },
        )

    cards = [ctx["scorecards"][lay.id] for lay in layouts]
    explanations = build_layout_comparison_summary(cards)
    lines = ["Side-by-side comparison computed from current geometry and fairness metrics:"]
    for sc in cards:
        s = sc["project_summary"]
        owner_scores = [float(o["weighted_soft_score"]) for o in sc["owners"]]
        min_owner = min(owner_scores) if owner_scores else 0.0
        lines.append(
            f"- **{sc['layout_name']}** (`{sc['layout_status']}`): weighted mean "
            f"`{s['weighted_soft_score_mean']:.1f}/100`, min plot score "
            f"`{min_owner:.1f}/100`, mean frontage `{s['mean_frontage_m']:.1f} m`, "
            f"shared burden `{s['shared_area_burden_pct']:.1f}%`."
        )
    for exp in explanations:
        lines.append(f"- **Comparison insight**: {exp}")

    trace = {
        "ai_provider": "deterministic_offline",
        "read_only_tools_called": ["get_layout_comparison"],
        "grounding_sources": [f"layout:{lay.id}" for lay in layouts],
        "assumptions": [
            "Using default fairness weights (area=0.25, access=0.25, shape=0.20, "
            "preference=0.20, burden=0.10)."
        ],
    }
    return "\n".join(lines), trace


def _build_collect_proposal(
    text: str, ctx: dict[str, Any]
) -> tuple[AiIntent, str, dict[str, Any], dict[str, Any] | None]:
    owners: list[Owner] = ctx["owners"]
    if not owners:
        return (
            AiIntent.CLARIFICATION,
            "No landowners exist in this project yet. "
            "Add owners in the Owners & Preferences tab first.",
            {
                "ai_provider": "deterministic_offline",
                "read_only_tools_called": ["list_owners"],
                "grounding_sources": [],
                "assumptions": [],
            },
            None,
        )

    target_owner = _extract_owner_from_text(text, owners, ctx["self_owner"])
    if target_owner is None:
        names = ", ".join(o.display_name for o in owners)
        return (
            AiIntent.CLARIFICATION,
            f"Which landowner should I record this preference for? Active owners: {names}.",
            {
                "ai_provider": "deterministic_offline",
                "read_only_tools_called": ["list_owners"],
                "grounding_sources": [f"owner:{o.id}" for o in owners],
                "assumptions": [],
            },
            None,
        )

    lower = text.lower()
    # Explicit priority & hard/soft ambiguity check (Blueprint Section 10 / 13 rule)
    has_hard_marker = any(
        k in lower for k in ["hard constraint", "must have", "must-have", "binding"]
    )
    # Phrasing like "Owner 2 wants a corner plot" has no explicit hard-vs-soft commitment.
    explicit_priority_chosen = has_hard_marker or any(
        k in lower for k in ["soft", "nice to have", "nice-to-have", "important"]
    )

    if not explicit_priority_chosen:
        return (
            AiIntent.CLARIFICATION,
            f"Should **{target_owner.display_name}**'s request be stored as a strict binding "
            f"**hard constraint** (which invalidates layouts that fail it) or as a weighted "
            f"**soft preference** (`important` / `nice_to_have`)? No preference has been saved.",
            {
                "ai_provider": "deterministic_offline",
                "read_only_tools_called": ["list_owners"],
                "grounding_sources": [f"owner:{target_owner.id}"],
                "assumptions": [],
            },
            None,
        )

    is_hard = has_hard_marker and not ("soft" in lower or "not hard" in lower)
    if is_hard:
        priority = PreferencePriority.MUST_HAVE
    elif "nice" in lower:
        priority = PreferencePriority.NICE_TO_HAVE
    else:
        priority = PreferencePriority.IMPORTANT

    # Determine preference type + structured value_json
    area_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:m2|sqm|sq\s*m|square meters?)\b", lower)
    frontage_match = re.search(r"frontage[^\d]*(\d+(?:\.\d+)?)\s*(?:m|meters?)?\b", lower)

    new_pref_item: dict[str, Any]
    if "corner" in lower:
        new_pref_item = {
            "preference_type": PreferenceType.CORNER_PLOT.value,
            "value_json": {"preferred": True},
            "priority": priority.value,
            "weight": 2.0 if priority != PreferencePriority.NICE_TO_HAVE else 1.0,
            "is_hard_constraint": is_hard,
            "source": PreferenceSource.AI_CLARIFIED_CONFIRMED.value,
        }
        human_desc = "Corner plot preference"
    elif area_match:
        area_val = float(area_match.group(1))
        new_pref_item = {
            "preference_type": PreferenceType.TARGET_AREA_SQM.value,
            "value_json": {"area_sqm": area_val},
            "priority": priority.value,
            "weight": 2.0 if priority != PreferencePriority.NICE_TO_HAVE else 1.0,
            "is_hard_constraint": is_hard,
            "source": PreferenceSource.AI_CLARIFIED_CONFIRMED.value,
        }
        human_desc = f"Target area {area_val:,.1f} m²"
    elif frontage_match:
        front_val = float(frontage_match.group(1))
        new_pref_item = {
            "preference_type": PreferenceType.FRONTAGE_MIN_M.value,
            "value_json": {"min_frontage_m": front_val},
            "priority": priority.value,
            "weight": 2.0 if priority != PreferencePriority.NICE_TO_HAVE else 1.0,
            "is_hard_constraint": is_hard,
            "source": PreferenceSource.AI_CLARIFIED_CONFIRMED.value,
        }
        human_desc = f"Minimum frontage {front_val:.1f} m"
    else:
        return (
            AiIntent.CLARIFICATION,
            "I recognized the priority level, but please specify which measurable preference "
            "to save (for example: `corner plot`, `target area 450 m2`, or `frontage 14 m`).",
            {
                "ai_provider": "deterministic_offline",
                "read_only_tools_called": ["list_owners"],
                "grounding_sources": [f"owner:{target_owner.id}"],
                "assumptions": [],
            },
            None,
        )

    payload = {
        "action_type": "save_owner_preference",
        "project_id": ctx["project"].id,
        "owner_id": target_owner.id,
        "owner_name": target_owner.display_name,
        "requested_change": new_pref_item,
        "constraints_to_preserve": [c.type for c in ctx["constraints"]],
        "requires_confirmation": True,
    }
    msg = (
        f"I prepared a pending preference update for **{target_owner.display_name}**: "
        f"`{human_desc}` (`priority={priority.value}`, `is_hard_constraint={is_hard}`). "
        "Nothing has been saved yet—click **Confirm & Execute** below to create "
        "a new versioned preference entry."
    )
    trace = {
        "ai_provider": "deterministic_offline",
        "read_only_tools_called": ["list_owners", "get_constraints"],
        "grounding_sources": [f"owner:{target_owner.id}"],
        "assumptions": [],
    }
    return AiIntent.COLLECT, msg, trace, payload


def _build_generation_or_edit_proposal(
    intent: AiIntent, text: str, ctx: dict[str, Any]
) -> tuple[AiIntent, str, dict[str, Any], dict[str, Any] | None]:
    project: Project = ctx["project"]
    parcel_ver: ParcelGeometryVersion | None = ctx["parcel_version"]
    owners: list[Owner] = ctx["owners"]
    if parcel_ver is None or not owners:
        return (
            AiIntent.CLARIFICATION,
            "To generate or edit subdivision layouts, the project needs imported parcel "
            "geometry and at least one active landowner.",
            {
                "ai_provider": "deterministic_offline",
                "read_only_tools_called": ["get_parcel_geometry", "list_owners"],
                "grounding_sources": [f"project:{project.id}"],
                "assumptions": [],
            },
            None,
        )

    lower = text.lower()
    side = _extract_road_side(lower)
    width_match = re.search(r"road(?:\s+width)?[^\d]*(\d+(?:\.\d+)?)\s*(?:m|meters?)\b", lower)
    road_width_m = float(width_match.group(1)) if width_match else 6.0
    if not (2.0 <= road_width_m <= 30.0):
        return (
            AiIntent.CLARIFICATION,
            f"Requested road width `{road_width_m} m` is outside supported bounds "
            "(`2 m` to `30 m`). Please specify a valid width.",
            {
                "ai_provider": "deterministic_offline",
                "read_only_tools_called": ["get_constraints"],
                "grounding_sources": [],
                "assumptions": [],
            },
            None,
        )

    # Ambiguity check for vague road movement without side/direction
    if intent == AiIntent.EDIT_REQUEST and "road" in lower and side is None and width_match is None:
        return (
            AiIntent.CLARIFICATION,
            "Where should the access road be placed (`north`, `south`, `east`, or `west`), "
            "or what road width in meters should I propose?",
            {
                "ai_provider": "deterministic_offline",
                "read_only_tools_called": ["get_layout_detail"],
                "grounding_sources": [
                    f"layout:{ctx['selected_layout'].id}"
                    if ctx["selected_layout"]
                    else "layout:none"
                ],
                "assumptions": [],
            },
            None,
        )

    mode = _extract_mode(lower) or project.allocation_mode
    num_match = re.search(r"\b([234])\s+(?:candidate|alternative|layout|option)", lower)
    num_alternatives = int(num_match.group(1)) if num_match else 3
    source_layout: Layout | None = _match_layout_in_text(
        text, ctx["layouts"], ctx["selected_layout"]
    )
    next_seed = (source_layout.seed + 1) if source_layout else 42

    payload = {
        "action_type": "request_layout_regeneration",
        "project_id": project.id,
        "source_layout_id": source_layout.id if source_layout else None,
        "requested_change": {
            "move_road_side": side,
            "road_width_m": road_width_m,
            "mode": mode.value,
            "shared_area_policy": project.shared_area_policy.value,
            "num_alternatives": num_alternatives,
            "seed": next_seed,
        },
        "constraints_to_preserve": [c.type for c in ctx["constraints"]],
        "requires_confirmation": True,
    }

    change_parts = [f"mode `{mode.value}`", f"road width `{road_width_m} m`"]
    if side:
        change_parts.append(f"priority road side `{side}`")
    msg = (
        f"I prepared a deterministic layout generation proposal ({', '.join(change_parts)}, "
        f"preserving {len(ctx['constraints'])} active constraint(s)). "
        f"No geometry has changed yet—confirm below to run the subdivision and validation engines."
    )
    trace = {
        "ai_provider": "deterministic_offline",
        "read_only_tools_called": ["get_parcel_geometry", "list_owners", "get_constraints"],
        "grounding_sources": [
            f"parcel_version:{parcel_ver.id}",
            *([f"layout:{source_layout.id}"] if source_layout else []),
        ],
        "assumptions": [f"Deterministic seed `{next_seed}` selected."],
    }
    return intent, msg, trace, payload


def _build_vote_proposal(
    text: str, ctx: dict[str, Any]
) -> tuple[AiIntent, str, dict[str, Any], dict[str, Any] | None]:
    layouts: list[Layout] = ctx["layouts"]
    if not layouts:
        return (
            AiIntent.CLARIFICATION,
            "There are no candidate layouts to vote on yet. Generate layouts first.",
            {
                "ai_provider": "deterministic_offline",
                "read_only_tools_called": ["list_layouts"],
                "grounding_sources": [],
                "assumptions": [],
            },
            None,
        )

    target = _match_layout_in_text(text, layouts, None)
    if target is None:
        names = ", ".join(f"{lay.name} (v{lay.version})" for lay in layouts[:5])
        return (
            AiIntent.CLARIFICATION,
            f"Which exact layout should I prepare a vote for? Available layouts: {names}.",
            {
                "ai_provider": "deterministic_offline",
                "read_only_tools_called": ["list_layouts"],
                "grounding_sources": [f"layout:{lay.id}" for lay in layouts[:5]],
                "assumptions": [],
            },
            None,
        )

    if target.status == LayoutStatus.INVALID:
        return (
            AiIntent.CLARIFICATION,
            f"**{target.name}** currently has status `invalid` because it fails mandatory "
            "geometry checks, so it cannot receive a vote.",
            {
                "ai_provider": "deterministic_offline",
                "read_only_tools_called": ["get_validations"],
                "grounding_sources": [f"layout:{target.id}"],
                "assumptions": [],
            },
            None,
        )

    payload = {
        "action_type": "cast_layout_vote",
        "project_id": ctx["project"].id,
        "source_layout_id": target.id,
        "requested_change": {
            "layout_id": target.id,
            "layout_name": target.name,
            "layout_version": target.version,
            "rationale": f"Confirmed via AI Assistant for {target.name} v{target.version}",
        },
        "constraints_to_preserve": [c.type for c in ctx["constraints"]],
        "requires_confirmation": True,
    }
    msg = (
        f"I prepared a vote proposal for **{target.name}** (`v{target.version}`, "
        f"status `{target.status.value}`). Confirm below to record your official vote."
    )
    trace = {
        "ai_provider": "deterministic_offline",
        "read_only_tools_called": ["get_layout_detail", "get_vote_tally"],
        "grounding_sources": [f"layout:{target.id}"],
        "assumptions": [],
    }
    return AiIntent.APPROVAL, msg, trace, payload


def _is_openai_configured() -> bool:
    """Return True when OpenAI Chat Completions integration is enabled and keyed."""
    return settings.ai_provider.strip().lower() == "openai" and bool(settings.ai_api_key.strip())


def _build_sanitized_llm_context(ctx: dict[str, Any]) -> dict[str, Any]:
    """Serialize project, GIS/parcel, fairness, layout, and voting metrics without PII."""
    project: Project = ctx["project"]
    active_parcel: Parcel | None = ctx.get("active_parcel")
    parcel_ver: ParcelGeometryVersion | None = ctx.get("parcel_version")
    parcel_reg: ParcelRegistration | None = ctx.get("parcel_registration")
    owners: list[Owner] = ctx["owners"]
    owners_by_id = {o.id: o.display_name for o in owners}
    tally = ctx["vote_tally"]

    parcel_info: dict[str, Any] | None = None
    if active_parcel is not None or parcel_ver is not None:
        parcel_info = {
            "name": active_parcel.name if active_parcel else None,
            "source_status": active_parcel.source_status.value if active_parcel else None,
            "is_verified_geometry": active_parcel.is_verified_geometry if active_parcel else False,
            "survey_verification_status": (
                active_parcel.survey_verification_status.value if active_parcel else "pending"
            ),
            "source_authority": active_parcel.source_authority if active_parcel else None,
            "survey_date": active_parcel.survey_date if active_parcel else None,
            "area_sqm": parcel_ver.area_sqm
            if parcel_ver is not None
            else (active_parcel.area_sqm if active_parcel else None),
            "perimeter_m": parcel_ver.perimeter_m
            if parcel_ver is not None
            else (active_parcel.perimeter_m if active_parcel else None),
            "crs": (
                parcel_ver.crs
                if parcel_ver is not None
                else (active_parcel.crs if active_parcel else None)
            ),
            "projected_crs": parcel_ver.projected_crs if parcel_ver is not None else None,
            "validation_status": parcel_ver.validation_status.value if parcel_ver else None,
        }

    registration_info: dict[str, Any] | None = None
    if parcel_reg is not None:
        registration_info = {
            "registration_status": parcel_reg.registration_status,
            "identification_method": parcel_reg.identification_method,
            "country": parcel_reg.country,
            "state": parcel_reg.state,
            "district": parcel_reg.district,
            "mandal_taluk": parcel_reg.mandal_taluk,
            "village": parcel_reg.village,
            "survey_number": parcel_reg.survey_number,
            "subdivision_number": parcel_reg.subdivision_number,
            "preferred_area_unit": parcel_reg.preferred_area_unit,
            "land_category": parcel_reg.land_category,
            "road_access": parcel_reg.road_access,
            "water_availability": parcel_reg.water_availability,
            "irrigation_source": parcel_reg.irrigation_source,
            "soil_type": parcel_reg.soil_type,
            "current_land_use": parcel_reg.current_land_use,
            "location_confidence": parcel_reg.location_confidence,
        }

    layout_summaries: list[dict[str, Any]] = []
    for lay in ctx["layouts"][:5]:
        sc = ctx["scorecards"].get(lay.id, {})
        plots = ctx["plots_by_layout"].get(lay.id, [])
        roads = ctx["roads_by_layout"].get(lay.id, [])
        shared = ctx["shared_by_layout"].get(lay.id, [])
        vals = ctx["validations_by_layout"].get(lay.id, [])
        layout_summaries.append(
            {
                "id": lay.id,
                "name": lay.name,
                "version": lay.version,
                "status": lay.status.value,
                "mode": lay.mode.value,
                "shared_area_policy": lay.shared_area_policy.value,
                "seed": lay.seed,
                "summary": sc.get("project_summary", {}),
                "owner_fairness": sc.get("owners", []),
                "trade_off_explanations": sc.get("trade_off_explanations", []),
                "plots": [
                    {
                        "plot_label": p.plot_label,
                        "owner_name": owners_by_id.get(p.owner_id or "", "Unassigned"),
                        "target_area_sqm": p.target_area,
                        "actual_area_sqm": p.actual_area,
                        "frontage_m": p.frontage_m,
                        "min_width_m": p.min_width_m,
                        "compactness": p.compactness,
                        "has_road_access": p.has_road_access,
                    }
                    for p in plots[:24]
                ],
                "roads_count": len(roads),
                "total_roads_area_sqm": round(sum(r.area for r in roads), 2),
                "shared_areas_count": len(shared),
                "total_shared_area_sqm": round(sum(s.area for s in shared), 2),
                "validations": [
                    {
                        "check_type": v.check_type,
                        "status": v.status.value,
                        "severity": v.severity.value,
                        "details": v.details_json,
                    }
                    for v in vals
                ],
            }
        )

    return {
        "project": {
            "id": project.id,
            "name": project.name,
            "location": project.location,
            "status": project.status.value,
            "allocation_mode": project.allocation_mode.value,
            "shared_area_policy": project.shared_area_policy.value,
            "default_units": project.default_units.value,
            "currency": project.currency,
            "estimated_area_sqm": project.estimated_area_sqm,
        },
        "parcel": parcel_info,
        "land_registration": registration_info,
        "readiness_and_survey_checks": _build_project_readiness_checks(ctx),
        "owners": ctx["sanitized_owners"],
        "constraints": [
            {
                "type": c.type,
                "severity": c.severity.value,
                "params": c.parameters_json,
            }
            for c in ctx["constraints"]
        ],
        "selected_layout_id": ctx["selected_layout"].id if ctx["selected_layout"] else None,
        "layouts": layout_summaries,
        "voting": {
            "consensus_status": tally.consensus_status,
            "active_valid_vote_count": tally.active_valid_vote_count,
            "required_approver_count": tally.required_approver_count,
            "total_approver_count": len(tally.approvers),
            "unanimous_layout_id": tally.unanimous_layout_id,
        },
        "preference_matching": (
            {
                "mode": ctx["matching_report"].mode,
                "solver_name": ctx["matching_report"].solver_name,
                "layout_rankings": [
                    r.model_dump() for r in ctx["matching_report"].layout_rankings[:3]
                ],
                "trade_offs": [t.model_dump() for t in ctx["matching_report"].trade_offs[:4]],
                "uncertainty_flags": ctx["matching_report"].uncertainty_flags,
            }
            if ctx.get("matching_report") is not None
            else None
        ),
    }


def _load_recent_chat_history(
    session: Session, *, conversation_id: str, exclude_message_id: str, limit: int = 6
) -> list[dict[str, str]]:
    """Fetch chronological prior conversation messages without private trace payloads."""
    recent_desc = list(
        session.exec(
            select(AiMessage)
            .where(
                AiMessage.conversation_id == conversation_id,
                AiMessage.id != exclude_message_id,
            )
            .order_by(AiMessage.created_at.desc())
            .limit(limit)
        ).all()
    )
    history: list[dict[str, str]] = []
    for msg in reversed(recent_desc):
        if msg.role in {"user", "assistant"} and msg.content.strip():
            history.append({"role": msg.role, "content": msg.content})
    return history


def _call_openai_chat(
    *,
    content: str,
    reply_intent: AiIntent,
    deterministic_reply: str,
    has_pending_action: bool,
    ctx: dict[str, Any],
    history_messages: list[dict[str, str]],
    target_language: str = "en",
) -> tuple[str, dict[str, Any]]:
    """Invoke OpenAI Chat Completions grounded strictly on sanitized project telemetry."""
    sanitized_context = _build_sanitized_llm_context(ctx)
    lang_spec = get_language_spec(target_language)
    system_prompt = (
        "You are the Smart Division AI Planning Assistant helping landowners and engineers "
        "understand land subdivision options, fairness scorecards, parcel geometry, GIS location "
        "metadata, and engineering constraints.\n"
        "Strict rules:\n"
        "1. Rely ONLY on the verified measurements, fairness numbers, constraints, and proposal "
        "status inside PROJECT_CONTEXT_JSON and DETERMINISTIC_BASELINE_REPLY. Never invent areas, "
        "frontage, coordinates, plot labels, or legal verification statuses.\n"
        "2. Geometry & fairness engines calculate all numbers; never alter or contradict numeric "
        "values from DETERMINISTIC_BASELINE_REPLY.\n"
        "3. Smart Division provides planning support only, not statutory government survey\n"
        "verification or legal title transfer. Keep legal disclaimers accurate and unaltered.\n"
        "4. Never claim you already saved preferences, changed geometry, generated layouts, "
        "or cast votes directly. If HAS_PENDING_ACTION is true, clearly tell the user to click "
        "Confirm & Execute below to apply the pending action.\n"
        "5. Respond clearly in concise beginner-friendly markdown in the user's requested "
        f"language: {lang_spec.english_name} ({lang_spec.native_name}) [code={lang_spec.code}]. "
        "Do NOT translate away exact numeric land measurements (m², sq ft, acres, cents, %), "
        "CRS codes, or plot identifiers."
    )
    grounding_message = (
        f"TARGET_RESPONSE_LANGUAGE: {lang_spec.english_name} ({lang_spec.native_name}) "
        f"[{lang_spec.code}]\n"
        f"INTENT: {reply_intent.value}\n"
        f"HAS_PENDING_ACTION: {str(has_pending_action).lower()}\n"
        f"DETERMINISTIC_BASELINE_REPLY:\n{deterministic_reply}\n\n"
        f"PROJECT_CONTEXT_JSON:\n{json.dumps(sanitized_context, ensure_ascii=False)}"
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "system", "content": grounding_message},
        *history_messages,
        {"role": "user", "content": content},
    ]

    endpoint = f"{settings.ai_base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.ai_api_key.strip()}",
        "Content-Type": "application/json",
    }
    request_body = {
        "model": settings.ai_model,
        "temperature": 0.2,
        "max_tokens": 700,
        "messages": messages,
    }
    with httpx.Client(timeout=18.0) as client:
        response = client.post(endpoint, headers=headers, json=request_body)
        response.raise_for_status()
        data = response.json()

    choices = data.get("choices") or []
    if not choices:
        raise ValueError("OpenAI response returned no choices")
    message_obj = choices[0].get("message") or {}
    reply_text = str(message_obj.get("content") or "").strip()
    if not reply_text:
        raise ValueError("OpenAI response returned empty message content")

    usage = data.get("usage")
    meta: dict[str, Any] = {"model": str(data.get("model") or settings.ai_model)}
    if isinstance(usage, dict):
        meta["usage"] = {
            k: int(usage[k])
            for k in ("prompt_tokens", "completion_tokens", "total_tokens")
            if isinstance(usage.get(k), int | float)
        }
    return reply_text, meta


def handle_assistant_message(
    session: Session,
    *,
    project: Project,
    current_user: User,
    content: str,
    source_layout_id: str | None = None,
    preferred_language: str | None = None,
) -> tuple[AiConversation, AiMessage, AiMessage, AiAction | None]:
    """Process one user prompt without performing unconfirmed state mutations."""
    target_lang = normalize_language_code(
        preferred_language or current_user.preferred_language, strict=False
    )
    conversation = session.exec(
        select(AiConversation).where(
            AiConversation.project_id == project.id,
            AiConversation.user_id == current_user.id,
        )
    ).first()
    if conversation is None:
        conversation = AiConversation(project_id=project.id, user_id=current_user.id)
        session.add(conversation)
        session.flush()

    ctx = _load_sanitized_project_context(
        session, project=project, current_user=current_user, source_layout_id=source_layout_id
    )
    classified_intent = _classify_intent(content)

    user_msg = AiMessage(
        conversation_id=conversation.id,
        role="user",
        intent=classified_intent,
        content=content,
        tool_trace={},
    )
    session.add(user_msg)
    session.flush()

    action_payload: dict[str, Any] | None = None
    if classified_intent == AiIntent.WHY_EXPLAIN:
        reply_intent = AiIntent.WHY_EXPLAIN
        reply_text, trace = _build_why_reply(content, ctx)
    elif classified_intent == AiIntent.COMPARE:
        reply_intent = AiIntent.COMPARE
        reply_text, trace = _build_compare_reply(ctx)
    elif classified_intent == AiIntent.COLLECT:
        reply_intent, reply_text, trace, action_payload = _build_collect_proposal(content, ctx)
    elif classified_intent in {AiIntent.EDIT_REQUEST, AiIntent.GENERATE}:
        reply_intent, reply_text, trace, action_payload = _build_generation_or_edit_proposal(
            classified_intent, content, ctx
        )
    elif classified_intent == AiIntent.APPROVAL:
        reply_intent, reply_text, trace, action_payload = _build_vote_proposal(content, ctx)
    else:
        reply_intent = AiIntent.EXPLAIN
        reply_text, trace = _build_explain_reply(ctx)

    pending_action: AiAction | None = None
    if action_payload is not None:
        pending_action = AiAction(
            project_id=project.id,
            conversation_id=conversation.id,
            requester_id=current_user.id,
            action_type=action_payload["action_type"],
            payload_json=action_payload,
            status=AiActionStatus.PENDING_CONFIRMATION,
        )
        session.add(pending_action)
        session.flush()
        trace["proposed_action_id"] = pending_action.id

    trace["response_language"] = target_lang
    readiness_info = _build_project_readiness_checks(ctx)
    baseline_reply_localized = format_multilingual_deterministic_reply(
        target_lang=target_lang,
        english_reply=reply_text,
        ctx=ctx,
        readiness=readiness_info,
        has_pending_action=pending_action is not None,
    )

    if _is_openai_configured():
        if reply_intent == AiIntent.CLARIFICATION:
            trace["ai_provider"] = "deterministic_clarification_gate"
            reply_text = baseline_reply_localized
        else:
            history_messages = _load_recent_chat_history(
                session,
                conversation_id=conversation.id,
                exclude_message_id=user_msg.id,
            )
            try:
                llm_reply, llm_meta = _call_openai_chat(
                    content=content,
                    reply_intent=reply_intent,
                    deterministic_reply=reply_text,
                    has_pending_action=pending_action is not None,
                    ctx=ctx,
                    history_messages=history_messages,
                    target_language=target_lang,
                )
                reply_text = llm_reply
                trace["ai_provider"] = "openai"
                trace["ai_model"] = llm_meta["model"]
                if "usage" in llm_meta:
                    trace["token_usage"] = llm_meta["usage"]
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                fallback_reason = (
                    f"HTTP {exc.response.status_code}"
                    if isinstance(exc, httpx.HTTPStatusError)
                    else type(exc).__name__
                )
                trace["ai_provider"] = "openai_fallback_deterministic"
                trace["ai_model"] = settings.ai_model
                trace["llm_fallback_reason"] = fallback_reason
                reply_text = baseline_reply_localized
    else:
        reply_text = baseline_reply_localized

    assistant_msg = AiMessage(
        conversation_id=conversation.id,
        role="assistant",
        intent=reply_intent,
        content=reply_text,
        tool_trace=trace,
    )
    session.add(assistant_msg)
    session.commit()
    session.refresh(user_msg)
    session.refresh(assistant_msg)
    if pending_action is not None:
        session.refresh(pending_action)

    return conversation, user_msg, assistant_msg, pending_action


def confirm_or_reject_ai_action(
    session: Session,
    *,
    action: AiAction,
    current_user: User,
    decision: str,
    note: str = "",
) -> tuple[AiAction, str]:
    """Execute or reject a pending AI action with strict RBAC and audit logging."""
    project, member = require_project_access(session, action.project_id, current_user)

    if action.requester_id != current_user.id and member.role != ProjectRole.PROJECT_OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Only the action requester or project_owner can confirm or reject this proposal."
            ),
        )

    if action.status != AiActionStatus.PENDING_CONFIRMATION:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Action is already in status '{action.status.value}' and cannot be re-confirmed."
            ),
        )

    now = utc_now()
    if decision == "reject":
        action.status = AiActionStatus.REJECTED
        action.confirmation = {
            "decision": "reject",
            "confirmed_by": current_user.id,
            "confirmed_at": now.isoformat(),
            "note": note.strip(),
        }
        action.updated_at = now
        session.add(action)
        record_audit_event(
            session,
            project_id=project.id,
            actor_id=current_user.id,
            event_type="ai_action.rejected",
            object_type="ai_action",
            object_id=action.id,
            after={"action_type": action.action_type, "note": note.strip()},
        )
        session.commit()
        session.refresh(action)
        return action, "AI action proposal rejected. No project data was modified."

    # Enforce strict RBAC per action_type BEFORE any state mutation
    payload = action.payload_json or {}
    requested = payload.get("requested_change", {})
    result_ref: dict[str, Any]
    message: str

    if action.action_type == "request_layout_regeneration":
        if member.role not in TECHNICAL_EDITOR_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Only project_owner, surveyor, or professional_editor can confirm "
                    "layout generation actions."
                ),
            )
        try:
            mode = AllocationMode(requested["mode"]) if requested.get("mode") else None
            shared_policy = (
                SharedAreaPolicy(requested["shared_area_policy"])
                if requested.get("shared_area_policy")
                else None
            )
            created_layouts = execute_layout_generation(
                session,
                project=project,
                current_user=current_user,
                mode=mode,
                shared_area_policy=shared_policy,
                road_width_m=float(requested.get("road_width_m", 6.0)),
                seed=int(requested.get("seed", 42)),
                num_alternatives=int(requested.get("num_alternatives", 3)),
                preferred_road_side=requested.get("move_road_side"),
            )
        except HTTPException as exc:
            action.status = AiActionStatus.FAILED
            action.confirmation = {
                "decision": "confirm",
                "confirmed_by": current_user.id,
                "confirmed_at": now.isoformat(),
                "error": exc.detail,
            }
            action.updated_at = now
            session.add(action)
            session.commit()
            raise

        result_ref = {
            "object_type": "layout_batch",
            "layout_ids": [lay.id for lay in created_layouts],
            "primary_layout_id": created_layouts[0].id,
            "layout_names": [lay.name for lay in created_layouts],
        }
        message = (
            f"Confirmed and generated {len(created_layouts)} validated layout option(s) "
            f"(primary: {created_layouts[0].name})."
        )

    elif action.action_type == "save_owner_preference":
        owner_id = payload.get("owner_id")
        owner = session.get(Owner, owner_id) if owner_id else None
        if owner is None or owner.project_id != project.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Target owner not found."
            )

        is_admin = member.role == ProjectRole.PROJECT_OWNER
        is_self = owner.user_id == current_user.id
        if not (is_admin or is_self):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only project_owner or the linked landowner can confirm preference updates.",
            )

        existing_current = list(
            session.exec(
                select(OwnerPreference).where(
                    OwnerPreference.owner_id == owner.id,
                    OwnerPreference.is_current.is_(True),
                )
            ).all()
        )
        new_item = PreferenceItemInput(**requested)
        merged_items = [
            PreferenceItemInput(
                preference_type=p.preference_type,
                value_json=p.value_json,
                priority=p.priority,
                weight=p.weight,
                is_hard_constraint=p.is_hard_constraint,
                source=p.source,
            )
            for p in existing_current
            if p.preference_type != new_item.preference_type
        ]
        merged_items.append(new_item)
        pref_resp = apply_owner_preferences_version(
            session,
            owner=owner,
            actor_id=current_user.id,
            preferences=merged_items,
        )
        result_ref = {
            "object_type": "owner_preferences",
            "owner_id": owner.id,
            "version": pref_resp.current_version,
        }
        message = (
            f"Confirmed and saved preference v{pref_resp.current_version} for {owner.display_name}."
        )

    elif action.action_type == "cast_layout_vote":
        tally = cast_vote_for_member(
            session,
            project=project,
            member=member,
            current_user=current_user,
            layout_id=str(requested["layout_id"]),
            layout_version=requested.get("layout_version"),
            rationale=str(requested.get("rationale", "")),
        )
        result_ref = {
            "object_type": "vote_tally",
            "layout_id": str(requested["layout_id"]),
            "consensus_status": tally.consensus_status,
            "active_valid_vote_count": tally.active_valid_vote_count,
        }
        message = (
            f"Confirmed vote on {requested.get('layout_name', 'selected layout')}. "
            f"Project consensus is now '{tally.consensus_status}'."
        )

    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported AI action type: {action.action_type}",
        )

    action.status = AiActionStatus.CONFIRMED_EXECUTED
    action.confirmation = {
        "decision": "confirm",
        "confirmed_by": current_user.id,
        "confirmed_at": now.isoformat(),
        "note": note.strip(),
    }
    action.result_ref = result_ref
    action.updated_at = now
    session.add(action)
    record_audit_event(
        session,
        project_id=project.id,
        actor_id=current_user.id,
        event_type="ai_action.confirmed",
        object_type="ai_action",
        object_id=action.id,
        after={"action_type": action.action_type, "result_ref": result_ref},
    )
    session.commit()
    session.refresh(action)
    return action, message
