"""Project CRUD, search/filtering, lifecycle transitions, and audit trail endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlmodel import Session, select

from app.core.security import get_current_user, require_project_access
from app.db.session import get_session
from app.models.audit import AuditEvent
from app.models.enums import InvitationStatus, ProjectRole, ProjectStatus
from app.models.owner import Owner
from app.models.project import Project, ProjectMember
from app.models.user import User, utc_now
from app.schemas.project import AuditEventRead, ProjectCreate, ProjectRead, ProjectUpdate
from app.services.audit import record_audit_event
from app.services.units import convert_area_to_sqm

router = APIRouter(prefix="/projects", tags=["projects"])


def _compute_next_action(project: Project, owner_count: int) -> str:
    if project.status == ProjectStatus.ARCHIVED:
        return "Reopen project to continue planning"
    if owner_count == 0:
        return "Add landowners and participants"
    if owner_count < 2:
        return "Add at least two owners to prepare division"
    if project.status == ProjectStatus.DRAFT:
        return "Collect owner preferences and import parcel geometry (Phase 2)"
    if project.status == ProjectStatus.COLLECTING_REQUIREMENTS:
        return "Complete owner preferences and configure constraints"
    return "Continue workflow"


def build_project_read(
    session: Session, project: Project, membership: ProjectMember
) -> ProjectRead:
    """Assemble a ProjectRead payload with accurate summary counts."""
    member_count = session.exec(
        select(func.count(ProjectMember.id)).where(
            ProjectMember.project_id == project.id,
            ProjectMember.invitation_status.in_(
                [InvitationStatus.ACTIVE, InvitationStatus.INVITED]
            ),
        )
    ).one()
    required_approver_count = session.exec(
        select(func.count(ProjectMember.id)).where(
            ProjectMember.project_id == project.id,
            ProjectMember.invitation_status == InvitationStatus.ACTIVE,
            ProjectMember.is_required_approver.is_(True),
        )
    ).one()
    owner_count = session.exec(
        select(func.count(Owner.id)).where(
            Owner.project_id == project.id,
            Owner.status == "active",
        )
    ).one()

    return ProjectRead(
        id=project.id,
        name=project.name,
        location=project.location,
        description=project.description,
        status=project.status,
        default_units=project.default_units,
        currency=project.currency,
        allocation_mode=project.allocation_mode,
        shared_area_policy=project.shared_area_policy,
        estimated_area_value=project.estimated_area_value,
        estimated_area_unit=project.estimated_area_unit,
        estimated_area_sqm=project.estimated_area_sqm,
        estimated_area_is_unverified=True,
        created_by=project.created_by,
        created_at=project.created_at,
        updated_at=project.updated_at,
        current_user_role=membership.role,
        current_user_invitation_status=membership.invitation_status,
        member_count=int(member_count),
        owner_count=int(owner_count),
        required_approver_count=int(required_approver_count),
        next_action=_compute_next_action(project, int(owner_count)),
    )


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ProjectRead:
    """Create a project and register the creator as active project_owner."""
    estimated_sqm: float | None = None
    if payload.estimated_area_value is not None and payload.estimated_area_unit is not None:
        estimated_sqm = convert_area_to_sqm(
            payload.estimated_area_value, payload.estimated_area_unit
        )

    project = Project(
        name=payload.name,
        location=payload.location.strip(),
        description=payload.description.strip(),
        status=ProjectStatus.DRAFT,
        default_units=payload.default_units,
        currency=payload.currency,
        allocation_mode=payload.allocation_mode,
        shared_area_policy=payload.shared_area_policy,
        estimated_area_value=payload.estimated_area_value,
        estimated_area_unit=payload.estimated_area_unit,
        estimated_area_sqm=estimated_sqm,
        created_by=current_user.id,
    )
    session.add(project)
    session.flush()

    membership = ProjectMember(
        project_id=project.id,
        user_id=current_user.id,
        role=ProjectRole.PROJECT_OWNER,
        is_required_approver=False,
        invitation_status=InvitationStatus.ACTIVE,
    )
    session.add(membership)

    record_audit_event(
        session,
        project_id=project.id,
        actor_id=current_user.id,
        event_type="project.created",
        object_type="project",
        object_id=project.id,
        after={
            "name": project.name,
            "location": project.location,
            "status": project.status.value,
            "allocation_mode": project.allocation_mode.value,
            "shared_area_policy": project.shared_area_policy.value,
        },
    )

    session.commit()
    session.refresh(project)
    session.refresh(membership)
    return build_project_read(session, project, membership)


@router.get("", response_model=list[ProjectRead])
def list_projects(
    q: str | None = Query(default=None, description="Search by project name or location"),
    status_filter: ProjectStatus | None = Query(default=None, alias="status"),
    role_filter: ProjectRole | None = Query(default=None, alias="role"),
    include_archived: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[ProjectRead]:
    """List only projects accessible to the authenticated user."""
    stmt = (
        select(Project, ProjectMember)
        .join(ProjectMember, ProjectMember.project_id == Project.id)
        .where(
            ProjectMember.user_id == current_user.id,
            ProjectMember.invitation_status.in_(
                [InvitationStatus.ACTIVE, InvitationStatus.INVITED]
            ),
        )
        .order_by(Project.updated_at.desc())
    )

    if status_filter is not None:
        stmt = stmt.where(Project.status == status_filter)
    elif not include_archived:
        stmt = stmt.where(Project.status != ProjectStatus.ARCHIVED)

    if role_filter is not None:
        stmt = stmt.where(ProjectMember.role == role_filter)

    rows = session.exec(stmt).all()
    if q:
        needle = q.strip().lower()
        rows = [
            (proj, mem)
            for proj, mem in rows
            if needle in proj.name.lower() or needle in proj.location.lower()
        ]

    return [build_project_read(session, proj, mem) for proj, mem in rows]


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ProjectRead:
    """Retrieve a single project if the user is an active member."""
    project, membership = require_project_access(session, project_id, current_user)
    return build_project_read(session, project, membership)


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ProjectRead:
    """Update project settings, rename, archive, or reopen (project_owner only)."""
    project, membership = require_project_access(
        session,
        project_id,
        current_user,
        allowed_roles={ProjectRole.PROJECT_OWNER},
    )

    if payload.status == ProjectStatus.OWNERS_AGREED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Cannot manually set status to 'owners_agreed'. "
                "Unanimous selection requires all designated approvers to vote in Phase 4."
            ),
        )

    before = {
        "name": project.name,
        "location": project.location,
        "status": project.status.value,
        "default_units": project.default_units.value,
        "currency": project.currency,
        "allocation_mode": project.allocation_mode.value,
        "shared_area_policy": project.shared_area_policy.value,
        "estimated_area_sqm": project.estimated_area_sqm,
    }

    if payload.name is not None:
        project.name = payload.name
    if payload.location is not None:
        project.location = payload.location.strip()
    if payload.description is not None:
        project.description = payload.description.strip()
    if payload.status is not None:
        project.status = payload.status
    if payload.default_units is not None:
        project.default_units = payload.default_units
    if payload.currency is not None:
        project.currency = payload.currency
    if payload.allocation_mode is not None:
        project.allocation_mode = payload.allocation_mode
    if payload.shared_area_policy is not None:
        project.shared_area_policy = payload.shared_area_policy

    if payload.estimated_area_value is not None:
        unit = payload.estimated_area_unit or project.estimated_area_unit
        if unit is None:
            from app.models.enums import AreaUnit

            unit = AreaUnit.SQ_M
        project.estimated_area_value = payload.estimated_area_value
        project.estimated_area_unit = unit
        project.estimated_area_sqm = convert_area_to_sqm(payload.estimated_area_value, unit)
    elif payload.estimated_area_unit is not None and project.estimated_area_value is not None:
        project.estimated_area_unit = payload.estimated_area_unit
        project.estimated_area_sqm = convert_area_to_sqm(
            project.estimated_area_value, payload.estimated_area_unit
        )

    project.updated_at = utc_now()
    session.add(project)

    after = {
        "name": project.name,
        "location": project.location,
        "status": project.status.value,
        "default_units": project.default_units.value,
        "currency": project.currency,
        "allocation_mode": project.allocation_mode.value,
        "shared_area_policy": project.shared_area_policy.value,
        "estimated_area_sqm": project.estimated_area_sqm,
    }

    record_audit_event(
        session,
        project_id=project.id,
        actor_id=current_user.id,
        event_type="project.updated",
        object_type="project",
        object_id=project.id,
        before=before,
        after=after,
    )

    session.commit()
    session.refresh(project)
    return build_project_read(session, project, membership)


@router.get("/{project_id}/audit-events", response_model=list[AuditEventRead])
def list_project_audit_events(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[AuditEventRead]:
    """List append-only audit trail events for a project."""
    require_project_access(session, project_id, current_user)

    rows = session.exec(
        select(AuditEvent, User)
        .join(User, User.id == AuditEvent.actor_id)
        .where(AuditEvent.project_id == project_id)
        .order_by(AuditEvent.timestamp.desc())
    ).all()

    return [
        AuditEventRead(
            id=event.id,
            project_id=event.project_id,
            actor_id=event.actor_id,
            actor_display_name=actor.display_name,
            event_type=event.event_type,
            object_type=event.object_type,
            object_id=event.object_id,
            before_json=event.before_json,
            after_json=event.after_json,
            timestamp=event.timestamp,
        )
        for event, actor in rows
    ]
