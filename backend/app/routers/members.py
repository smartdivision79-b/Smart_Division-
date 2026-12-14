"""Project membership, role assignment, and required-approver endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlmodel import Session, select

from app.core.security import get_current_user, require_project_access
from app.db.session import get_session
from app.models.enums import InvitationStatus, ProjectRole
from app.models.project import ProjectMember
from app.models.user import User, utc_now
from app.schemas.project import (
    MemberInvitationRespond,
    ProjectMemberCreate,
    ProjectMemberRead,
    ProjectMemberUpdate,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/projects/{project_id}/members", tags=["members"])


def _to_member_read(
    member: ProjectMember,
    user: User,
    *,
    can_view_email: bool,
) -> ProjectMemberRead:
    return ProjectMemberRead(
        id=member.id,
        project_id=member.project_id,
        user_id=member.user_id,
        display_name=user.display_name,
        email=user.email if can_view_email else None,
        role=member.role,
        is_required_approver=member.is_required_approver,
        invitation_status=member.invitation_status,
        created_at=member.created_at,
    )


@router.post("", response_model=ProjectMemberRead, status_code=status.HTTP_201_CREATED)
def invite_or_add_member(
    project_id: str,
    payload: ProjectMemberCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ProjectMemberRead:
    """Invite or add a registered user to a project (project_owner only)."""
    require_project_access(
        session,
        project_id,
        current_user,
        allowed_roles={ProjectRole.PROJECT_OWNER},
    )

    target_user = session.exec(select(User).where(User.email == payload.email)).first()
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "No registered user account exists for that email. "
                "Ask them to register first, or add them as a landowner record without a login."
            ),
        )

    existing = session.exec(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == target_user.id,
        )
    ).first()

    if existing is not None:
        if existing.invitation_status in {InvitationStatus.ACTIVE, InvitationStatus.INVITED}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This user is already a participant or has a pending invitation.",
            )
        before = {
            "role": existing.role.value,
            "is_required_approver": existing.is_required_approver,
            "invitation_status": existing.invitation_status.value,
        }
        existing.role = payload.role
        existing.is_required_approver = payload.is_required_approver
        existing.invitation_status = payload.invitation_status
        existing.updated_at = utc_now()
        member = existing
        event_type = "member.reactivated"
    else:
        before = None
        member = ProjectMember(
            project_id=project_id,
            user_id=target_user.id,
            role=payload.role,
            is_required_approver=payload.is_required_approver,
            invitation_status=payload.invitation_status,
        )
        session.add(member)
        session.flush()
        event_type = "member.added"

    record_audit_event(
        session,
        project_id=project_id,
        actor_id=current_user.id,
        event_type=event_type,
        object_type="project_member",
        object_id=member.id,
        before=before,
        after={
            "user_id": target_user.id,
            "role": member.role.value,
            "is_required_approver": member.is_required_approver,
            "invitation_status": member.invitation_status.value,
        },
    )

    session.commit()
    session.refresh(member)
    return _to_member_read(member, target_user, can_view_email=True)


@router.get("", response_model=list[ProjectMemberRead])
def list_members(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[ProjectMemberRead]:
    """List participants of a project with privacy-aware email filtering."""
    _, caller_membership = require_project_access(session, project_id, current_user)
    is_admin = caller_membership.role == ProjectRole.PROJECT_OWNER

    rows = session.exec(
        select(ProjectMember, User)
        .join(User, User.id == ProjectMember.user_id)
        .where(
            ProjectMember.project_id == project_id,
            ProjectMember.invitation_status != InvitationStatus.REMOVED,
        )
        .order_by(ProjectMember.created_at.asc())
    ).all()

    return [
        _to_member_read(
            member,
            user,
            can_view_email=is_admin or member.user_id == current_user.id,
        )
        for member, user in rows
    ]


@router.patch("/{member_id}", response_model=ProjectMemberRead)
def update_member(
    project_id: str,
    member_id: str,
    payload: ProjectMemberUpdate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ProjectMemberRead:
    """Update a member's role/approver status (owner) or accept/decline an invite (self)."""
    _, caller_membership = require_project_access(
        session, project_id, current_user, allow_invited=True
    )

    target = session.get(ProjectMember, member_id)
    if target is None or target.project_id != project_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Project member not found."
        )

    is_owner = (
        caller_membership.role == ProjectRole.PROJECT_OWNER
        and caller_membership.invitation_status == InvitationStatus.ACTIVE
    )
    is_invited_self = (
        target.user_id == current_user.id
        and caller_membership.invitation_status == InvitationStatus.INVITED
    )

    if not is_owner:
        if not is_invited_self:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only project owners can modify member roles or approver status.",
            )
        if payload.role is not None or payload.is_required_approver is not None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You cannot modify your own role or approver designation.",
            )
        if payload.invitation_status not in {
            InvitationStatus.ACTIVE,
            InvitationStatus.DECLINED,
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invited members may only accept ('active') or decline ('declined').",
            )

    before = {
        "role": target.role.value,
        "is_required_approver": target.is_required_approver,
        "invitation_status": target.invitation_status.value,
    }

    next_role = payload.role if payload.role is not None else target.role
    next_status = (
        payload.invitation_status
        if payload.invitation_status is not None
        else target.invitation_status
    )

    was_active_owner = (
        target.role == ProjectRole.PROJECT_OWNER
        and target.invitation_status == InvitationStatus.ACTIVE
    )
    will_still_be_active_owner = (
        next_role == ProjectRole.PROJECT_OWNER and next_status == InvitationStatus.ACTIVE
    )
    if was_active_owner and not will_still_be_active_owner:
        other_owner_count = session.exec(
            select(func.count(ProjectMember.id)).where(
                ProjectMember.project_id == project_id,
                ProjectMember.id != target.id,
                ProjectMember.role == ProjectRole.PROJECT_OWNER,
                ProjectMember.invitation_status == InvitationStatus.ACTIVE,
            )
        ).one()
        if int(other_owner_count) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot remove or demote the last active project_owner.",
            )

    target.role = next_role
    target.invitation_status = next_status
    if payload.is_required_approver is not None:
        target.is_required_approver = payload.is_required_approver
    target.updated_at = utc_now()
    session.add(target)

    after = {
        "role": target.role.value,
        "is_required_approver": target.is_required_approver,
        "invitation_status": target.invitation_status.value,
    }
    record_audit_event(
        session,
        project_id=project_id,
        actor_id=current_user.id,
        event_type="member.updated",
        object_type="project_member",
        object_id=target.id,
        before=before,
        after=after,
    )

    session.commit()
    session.refresh(target)
    user = session.get(User, target.user_id)
    assert user is not None
    return _to_member_read(
        target,
        user,
        can_view_email=is_owner or target.user_id == current_user.id,
    )


@router.post("/respond", response_model=ProjectMemberRead)
def respond_to_invitation(
    project_id: str,
    payload: MemberInvitationRespond,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ProjectMemberRead:
    """Allow an invited participant/owner to accept or decline a pending project invite."""
    _, member = require_project_access(session, project_id, current_user, allow_invited=True)
    if member.invitation_status != InvitationStatus.INVITED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You do not have a pending invitation for this project.",
        )

    before = {"invitation_status": member.invitation_status.value}
    member.invitation_status = (
        InvitationStatus.ACTIVE if payload.decision == "accept" else InvitationStatus.DECLINED
    )
    member.updated_at = utc_now()
    session.add(member)

    record_audit_event(
        session,
        project_id=project_id,
        actor_id=current_user.id,
        event_type=(
            "member.invitation_accepted"
            if payload.decision == "accept"
            else "member.invitation_declined"
        ),
        object_type="project_member",
        object_id=member.id,
        before=before,
        after={"invitation_status": member.invitation_status.value},
    )
    session.commit()
    session.refresh(member)
    return _to_member_read(member, current_user, can_view_email=True)
