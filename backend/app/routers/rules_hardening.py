"""Phase 8 endpoints: jurisdiction rules, conflict check, privacy export & mobile summary."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlmodel import Session, select

from app.core.security import TECHNICAL_EDITOR_ROLES, get_current_user, require_project_access
from app.db.session import get_session
from app.models.ai import AiAction
from app.models.collaboration import Comment, Vote
from app.models.enums import AiActionStatus, InvitationStatus
from app.models.layout import Layout
from app.models.owner import Owner
from app.models.parcel import Parcel
from app.models.project import Project, ProjectMember
from app.models.rules import ExtractedRule
from app.models.user import User, utc_now
from app.routers.collaboration import _compute_vote_tally
from app.schemas.project import LayoutConstraintRead
from app.schemas.rules_hardening import (
    MobileProjectSummaryResponse,
    PrivacySelfExportResponse,
    RuleSourceCreate,
    RulesOverviewResponse,
)
from app.services.planning_rules import (
    build_rules_overview,
    promote_rule_to_constraint,
    register_and_extract_rule_source,
)

router = APIRouter(tags=["planning_rules_and_hardening"])


@router.post(
    "/projects/{project_id}/rule-sources",
    response_model=RulesOverviewResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_rule_source(
    project_id: str,
    payload: RuleSourceCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> RulesOverviewResponse:
    """Upload a local planning rule source, extract cited rules & check conflicts."""
    require_project_access(
        session,
        project_id,
        current_user,
        allowed_roles=TECHNICAL_EDITOR_ROLES,
    )
    return register_and_extract_rule_source(
        session, project_id=project_id, current_user=current_user, payload=payload
    )


@router.get("/projects/{project_id}/rules", response_model=RulesOverviewResponse)
def get_project_rules(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> RulesOverviewResponse:
    """Return cited regulations, separated interpretations, missing gaps & conflict flags."""
    require_project_access(session, project_id, current_user)
    return build_rules_overview(session, project_id=project_id)


@router.post(
    "/projects/{project_id}/rules/{rule_id}/promote-constraint",
    response_model=LayoutConstraintRead,
    status_code=status.HTTP_201_CREATED,
)
def post_promote_rule_to_constraint(
    project_id: str,
    rule_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> LayoutConstraintRead:
    """Explicitly promote an unambiguous cited numeric rule into LayoutConstraint."""
    require_project_access(
        session,
        project_id,
        current_user,
        allowed_roles=TECHNICAL_EDITOR_ROLES,
    )
    rule = session.get(ExtractedRule, rule_id)
    if rule is None or rule.project_id != project_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Extracted rule not found in project."
        )
    return promote_rule_to_constraint(session, rule=rule, current_user=current_user)


@router.get("/auth/me/export", response_model=PrivacySelfExportResponse)
def export_my_personal_data(
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> PrivacySelfExportResponse:
    """Export only the authenticated user's own account and participation summary."""
    rows = session.exec(
        select(ProjectMember, Project)
        .join(Project, Project.id == ProjectMember.project_id)
        .where(
            ProjectMember.user_id == current_user.id,
            ProjectMember.invitation_status == InvitationStatus.ACTIVE,
        )
    ).all()
    comments_count = int(
        session.exec(
            select(func.count(Comment.id)).where(Comment.author_id == current_user.id)
        ).one()
    )
    votes_count = int(
        session.exec(select(func.count(Vote.id)).where(Vote.voter_user_id == current_user.id)).one()
    )
    return PrivacySelfExportResponse(
        user={
            "id": current_user.id,
            "email": current_user.email,
            "display_name": current_user.display_name,
            "preferred_language": current_user.preferred_language,
            "created_at": current_user.created_at.isoformat(),
        },
        memberships=[
            {
                "project_id": proj.id,
                "project_name": proj.name,
                "role": mem.role.value,
                "is_required_approver": mem.is_required_approver,
            }
            for mem, proj in rows
        ],
        comments_count=comments_count,
        votes_count=votes_count,
        exported_at=utc_now(),
    )


@router.get("/projects/{project_id}/mobile-summary", response_model=MobileProjectSummaryResponse)
def get_mobile_project_summary(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> MobileProjectSummaryResponse:
    """Return a compact single-roundtrip project overview for mobile & low-bandwidth clients."""
    project, member = require_project_access(session, project_id, current_user)
    parcels = session.exec(select(Parcel).where(Parcel.project_id == project.id)).all()
    verified_area = sum(p.area_sqm for p in parcels if p.is_verified_geometry)
    owner_count = int(
        session.exec(select(func.count(Owner.id)).where(Owner.project_id == project.id)).one()
    )
    layout_count = int(
        session.exec(select(func.count(Layout.id)).where(Layout.project_id == project.id)).one()
    )
    pending_actions = int(
        session.exec(
            select(func.count(AiAction.id)).where(
                AiAction.project_id == project.id,
                AiAction.status == AiActionStatus.PENDING_CONFIRMATION,
            )
        ).one()
    )
    rules_overview = build_rules_overview(session, project_id=project.id)
    tally = _compute_vote_tally(session, project)

    return MobileProjectSummaryResponse(
        project={
            "id": project.id,
            "name": project.name,
            "status": project.status.value,
            "current_user_role": member.role.value,
            "default_units": project.default_units.value,
        },
        parcel_count=len(parcels),
        total_verified_area_sqm=round(verified_area, 2),
        owner_count=owner_count,
        layout_count=layout_count,
        consensus_status=tally.consensus_status,
        pending_ai_actions=pending_actions,
        extracted_rules_count=len(rules_overview.rules),
        conflicts_detected=rules_overview.conflicts_detected,
    )
