"""Project-level layout constraint and shared-area rule endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select

from app.core.security import get_current_user, require_project_access
from app.db.session import get_session
from app.models.enums import ProjectRole
from app.models.project import LayoutConstraint
from app.models.user import User, utc_now
from app.schemas.project import (
    LayoutConstraintCreate,
    LayoutConstraintRead,
    LayoutConstraintUpdate,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/projects/{project_id}/constraints", tags=["constraints"])


def _to_constraint_read(constraint: LayoutConstraint) -> LayoutConstraintRead:
    return LayoutConstraintRead(
        id=constraint.id,
        project_id=constraint.project_id,
        type=constraint.type,
        parameters_json=constraint.parameters_json,
        source=constraint.source,
        severity=constraint.severity,
        enabled=constraint.enabled,
        created_by=constraint.created_by,
        created_at=constraint.created_at,
        updated_at=constraint.updated_at,
    )


@router.post("", response_model=LayoutConstraintRead, status_code=status.HTTP_201_CREATED)
def create_constraint(
    project_id: str,
    payload: LayoutConstraintCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> LayoutConstraintRead:
    """Create a project-level constraint (project_owner or professional_editor)."""
    require_project_access(
        session,
        project_id,
        current_user,
        allowed_roles={ProjectRole.PROJECT_OWNER, ProjectRole.PROFESSIONAL_EDITOR},
    )

    constraint = LayoutConstraint(
        project_id=project_id,
        type=payload.type,
        parameters_json=payload.parameters_json,
        source=payload.source,
        severity=payload.severity,
        enabled=payload.enabled,
        created_by=current_user.id,
    )
    session.add(constraint)
    session.flush()

    record_audit_event(
        session,
        project_id=project_id,
        actor_id=current_user.id,
        event_type="constraint.created",
        object_type="layout_constraint",
        object_id=constraint.id,
        after={
            "type": constraint.type,
            "parameters_json": constraint.parameters_json,
            "source": constraint.source.value,
            "severity": constraint.severity.value,
            "enabled": constraint.enabled,
        },
    )

    session.commit()
    session.refresh(constraint)
    return _to_constraint_read(constraint)


@router.get("", response_model=list[LayoutConstraintRead])
def list_constraints(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[LayoutConstraintRead]:
    """List project-level constraints for active project members."""
    require_project_access(session, project_id, current_user)
    rows = session.exec(
        select(LayoutConstraint)
        .where(LayoutConstraint.project_id == project_id)
        .order_by(LayoutConstraint.created_at.asc())
    ).all()
    return [_to_constraint_read(c) for c in rows]


@router.patch("/{constraint_id}", response_model=LayoutConstraintRead)
def update_constraint(
    project_id: str,
    constraint_id: str,
    payload: LayoutConstraintUpdate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> LayoutConstraintRead:
    """Update or toggle a project constraint (project_owner or professional_editor)."""
    require_project_access(
        session,
        project_id,
        current_user,
        allowed_roles={ProjectRole.PROJECT_OWNER, ProjectRole.PROFESSIONAL_EDITOR},
    )

    constraint = session.get(LayoutConstraint, constraint_id)
    if constraint is None or constraint.project_id != project_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Constraint not found.")

    before = {
        "parameters_json": constraint.parameters_json,
        "source": constraint.source.value,
        "severity": constraint.severity.value,
        "enabled": constraint.enabled,
    }

    if payload.parameters_json is not None:
        constraint.parameters_json = payload.parameters_json
    if payload.source is not None:
        constraint.source = payload.source
    if payload.severity is not None:
        constraint.severity = payload.severity
    if payload.enabled is not None:
        constraint.enabled = payload.enabled
    constraint.updated_at = utc_now()
    session.add(constraint)

    record_audit_event(
        session,
        project_id=project_id,
        actor_id=current_user.id,
        event_type="constraint.updated",
        object_type="layout_constraint",
        object_id=constraint.id,
        before=before,
        after={
            "parameters_json": constraint.parameters_json,
            "source": constraint.source.value,
            "severity": constraint.severity.value,
            "enabled": constraint.enabled,
        },
    )

    session.commit()
    session.refresh(constraint)
    return _to_constraint_read(constraint)
