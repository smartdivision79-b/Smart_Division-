"""Landowner and versioned preference endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.core.security import get_current_user, require_project_access
from app.db.session import get_session
from app.models.enums import InvitationStatus, PreferenceType, ProjectRole
from app.models.owner import Owner, OwnerPreference
from app.models.project import ProjectMember
from app.models.user import User, utc_now
from app.schemas.owner import (
    OwnerCreate,
    OwnerBulkCreate,
    OwnerPreferenceHistoryResponse,
    OwnerPreferenceRead,
    OwnerPreferencesPut,
    OwnerRead,
    OwnerUpdate,
    PreferenceItemInput,
)
from app.services.audit import record_audit_event

router = APIRouter(tags=["owners"])

MAX_OWNERS_PER_PROJECT = 200


def _pref_to_read(pref: OwnerPreference) -> OwnerPreferenceRead:
    return OwnerPreferenceRead(
        id=pref.id,
        owner_id=pref.owner_id,
        version=pref.version,
        is_current=pref.is_current,
        preference_type=pref.preference_type,
        value_json=pref.value_json,
        priority=pref.priority,
        weight=pref.weight,
        is_hard_constraint=pref.is_hard_constraint,
        source=pref.source,
        created_by=pref.created_by,
        created_at=pref.created_at,
    )


def _owner_to_read(
    owner: Owner,
    prefs: list[OwnerPreference],
    *,
    can_view_contact: bool,
) -> OwnerRead:
    return OwnerRead(
        id=owner.id,
        project_id=owner.project_id,
        user_id=owner.user_id,
        display_name=owner.display_name,
        contact_reference=owner.contact_reference if can_view_contact else None,
        ownership_share=owner.ownership_share,
        preferred_plot_area_sqm=owner.preferred_plot_area_sqm,
        status=owner.status,
        created_at=owner.created_at,
        updated_at=owner.updated_at,
        current_preferences=[_pref_to_read(p) for p in prefs],
    )


def _validate_owner_user_link(
    session: Session, project_id: str, user_id: str, exclude_owner_id: str | None = None
) -> None:
    member = session.exec(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
            ProjectMember.invitation_status.in_(
                [InvitationStatus.ACTIVE, InvitationStatus.INVITED]
            ),
        )
    ).first()
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Linked user_id must be a participant or invited member of this project.",
        )

    existing_stmt = select(Owner).where(
        Owner.project_id == project_id,
        Owner.user_id == user_id,
    )
    if exclude_owner_id is not None:
        existing_stmt = existing_stmt.where(Owner.id != exclude_owner_id)
    if session.exec(existing_stmt).first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This user is already linked to another landowner record in this project.",
        )


@router.post(
    "/projects/{project_id}/owners",
    response_model=OwnerRead,
    status_code=status.HTTP_201_CREATED,
)
def add_owner(
    project_id: str,
    payload: OwnerCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> OwnerRead:
    """Add a landowner record to a project (project_owner or professional_editor)."""
    require_project_access(
        session,
        project_id,
        current_user,
        allowed_roles={ProjectRole.PROJECT_OWNER, ProjectRole.PROFESSIONAL_EDITOR},
    )

    owner_count = session.exec(
        select(func.count(Owner.id)).where(Owner.project_id == project_id)
    ).one()
    if int(owner_count) >= MAX_OWNERS_PER_PROJECT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum practical limit of {MAX_OWNERS_PER_PROJECT} owners reached.",
        )

    if payload.user_id is not None:
        _validate_owner_user_link(session, project_id, payload.user_id)

    owner = Owner(
        project_id=project_id,
        user_id=payload.user_id,
        display_name=payload.display_name,
        contact_reference=payload.contact_reference.strip() if payload.contact_reference else None,
        ownership_share=payload.ownership_share,
        preferred_plot_area_sqm=payload.preferred_plot_area_sqm,
    )
    session.add(owner)
    session.flush()

    record_audit_event(
        session,
        project_id=project_id,
        actor_id=current_user.id,
        event_type="owner.added",
        object_type="owner",
        object_id=owner.id,
        after={
            "display_name": owner.display_name,
            "user_id": owner.user_id,
            "ownership_share": owner.ownership_share,
            "preferred_plot_area_sqm": owner.preferred_plot_area_sqm,
        },
    )

    session.commit()
    session.refresh(owner)
    return _owner_to_read(owner, [], can_view_contact=True)


@router.post(
    "/projects/{project_id}/owners/bulk",
    response_model=list[OwnerRead],
    status_code=status.HTTP_201_CREATED,
)
def add_owners_bulk(
    project_id: str,
    payload: OwnerBulkCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[OwnerRead]:
    """Add multiple owners atomically after validating permissions and links."""
    require_project_access(
        session,
        project_id,
        current_user,
        allowed_roles={ProjectRole.PROJECT_OWNER, ProjectRole.PROFESSIONAL_EDITOR},
    )

    owner_count = session.exec(
        select(func.count(Owner.id)).where(Owner.project_id == project_id)
    ).one()
    if int(owner_count) + len(payload.owners) > MAX_OWNERS_PER_PROJECT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum practical limit of {MAX_OWNERS_PER_PROJECT} owners reached.",
        )

    linked_user_ids = [owner.user_id for owner in payload.owners if owner.user_id is not None]
    if len(linked_user_ids) != len(set(linked_user_ids)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Each linked account can only be assigned to one owner in a project.",
        )
    for user_id in linked_user_ids:
        _validate_owner_user_link(session, project_id, user_id)

    new_owners = [
        Owner(
            project_id=project_id,
            user_id=owner.user_id,
            display_name=owner.display_name,
            contact_reference=(owner.contact_reference.strip() if owner.contact_reference else None),
            ownership_share=owner.ownership_share,
            preferred_plot_area_sqm=owner.preferred_plot_area_sqm,
        )
        for owner in payload.owners
    ]
    session.add_all(new_owners)
    try:
        session.flush()
        for owner in new_owners:
            record_audit_event(
                session,
                project_id=project_id,
                actor_id=current_user.id,
                event_type="owner.added",
                object_type="owner",
                object_id=owner.id,
                after={
                    "display_name": owner.display_name,
                    "user_id": owner.user_id,
                    "ownership_share": owner.ownership_share,
                    "preferred_plot_area_sqm": owner.preferred_plot_area_sqm,
                },
            )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="One or more linked accounts are already assigned to an owner in this project.",
        ) from exc

    for owner in new_owners:
        session.refresh(owner)
    return [_owner_to_read(owner, [], can_view_contact=True) for owner in new_owners]


@router.get("/projects/{project_id}/owners", response_model=list[OwnerRead])
def list_owners(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[OwnerRead]:
    """List all landowners and their current preference versions for a project."""
    _, caller_membership = require_project_access(session, project_id, current_user)
    is_admin = caller_membership.role == ProjectRole.PROJECT_OWNER

    owners = session.exec(
        select(Owner).where(Owner.project_id == project_id).order_by(Owner.created_at.asc())
    ).all()

    owner_ids = [o.id for o in owners]
    prefs_by_owner: dict[str, list[OwnerPreference]] = {oid: [] for oid in owner_ids}
    if owner_ids:
        current_prefs = session.exec(
            select(OwnerPreference)
            .where(
                OwnerPreference.owner_id.in_(owner_ids),
                OwnerPreference.is_current.is_(True),
            )
            .order_by(OwnerPreference.created_at.asc())
        ).all()
        for pref in current_prefs:
            prefs_by_owner[pref.owner_id].append(pref)

    return [
        _owner_to_read(
            owner,
            prefs_by_owner.get(owner.id, []),
            can_view_contact=is_admin or owner.user_id == current_user.id,
        )
        for owner in owners
    ]


@router.patch("/owners/{owner_id}", response_model=OwnerRead)
def update_owner(
    owner_id: str,
    payload: OwnerUpdate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> OwnerRead:
    """Update landowner details with backend role and share-change controls."""
    owner = session.get(Owner, owner_id)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Owner not found.")

    _, caller_membership = require_project_access(session, owner.project_id, current_user)
    is_owner_admin = caller_membership.role == ProjectRole.PROJECT_OWNER
    is_prof_editor = caller_membership.role == ProjectRole.PROFESSIONAL_EDITOR
    is_self_owner = owner.user_id == current_user.id

    if not (is_owner_admin or is_prof_editor or is_self_owner):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not permitted to update this landowner record.",
        )

    if not is_owner_admin:
        if payload.ownership_share is not None or "user_id" in payload.model_fields_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only project_owner can update ownership_share or linked user account.",
            )
        if payload.status is not None and not is_prof_editor:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only project_owner or professional_editor can change owner status.",
            )

    before = {
        "display_name": owner.display_name,
        "user_id": owner.user_id,
        "ownership_share": owner.ownership_share,
        "preferred_plot_area_sqm": owner.preferred_plot_area_sqm,
        "status": owner.status,
    }

    if "user_id" in payload.model_fields_set:
        if payload.user_id is not None:
            _validate_owner_user_link(
                session, owner.project_id, payload.user_id, exclude_owner_id=owner.id
            )
        owner.user_id = payload.user_id

    if payload.display_name is not None:
        owner.display_name = payload.display_name
    if "contact_reference" in payload.model_fields_set:
        owner.contact_reference = (
            payload.contact_reference.strip() if payload.contact_reference else None
        )
    if "ownership_share" in payload.model_fields_set:
        owner.ownership_share = payload.ownership_share
    if "preferred_plot_area_sqm" in payload.model_fields_set:
        owner.preferred_plot_area_sqm = payload.preferred_plot_area_sqm
    if payload.status is not None:
        owner.status = payload.status

    owner.updated_at = utc_now()
    session.add(owner)

    after = {
        "display_name": owner.display_name,
        "user_id": owner.user_id,
        "ownership_share": owner.ownership_share,
        "preferred_plot_area_sqm": owner.preferred_plot_area_sqm,
        "status": owner.status,
    }

    record_audit_event(
        session,
        project_id=owner.project_id,
        actor_id=current_user.id,
        event_type="owner.updated",
        object_type="owner",
        object_id=owner.id,
        before=before,
        after=after,
    )

    session.commit()
    session.refresh(owner)
    current_prefs = session.exec(
        select(OwnerPreference).where(
            OwnerPreference.owner_id == owner.id,
            OwnerPreference.is_current.is_(True),
        )
    ).all()
    return _owner_to_read(
        owner,
        list(current_prefs),
        can_view_contact=is_owner_admin or owner.user_id == current_user.id,
    )


def apply_owner_preferences_version(
    session: Session,
    *,
    owner: Owner,
    actor_id: str,
    preferences: list[PreferenceItemInput],
) -> OwnerPreferenceHistoryResponse:
    """Create a new auditable version of an owner's preferences and hard constraints."""
    existing_current = session.exec(
        select(OwnerPreference).where(
            OwnerPreference.owner_id == owner.id,
            OwnerPreference.is_current.is_(True),
        )
    ).all()
    max_version = session.exec(
        select(func.coalesce(func.max(OwnerPreference.version), 0)).where(
            OwnerPreference.owner_id == owner.id
        )
    ).one()
    next_version = int(max_version) + 1

    before_summary = [
        {
            "preference_type": p.preference_type.value,
            "priority": p.priority.value,
            "is_hard_constraint": p.is_hard_constraint,
            "version": p.version,
        }
        for p in existing_current
    ]

    for old_pref in existing_current:
        old_pref.is_current = False
        session.add(old_pref)

    new_rows: list[OwnerPreference] = []
    for item in preferences:
        row = OwnerPreference(
            owner_id=owner.id,
            version=next_version,
            is_current=True,
            preference_type=item.preference_type,
            value_json=item.value_json,
            priority=item.priority,
            weight=item.weight,
            is_hard_constraint=item.is_hard_constraint,
            source=item.source,
            created_by=actor_id,
        )
        session.add(row)
        new_rows.append(row)

        if item.preference_type == PreferenceType.TARGET_AREA_SQM:
            owner.preferred_plot_area_sqm = float(item.value_json["area_sqm"])

    owner.updated_at = utc_now()
    session.add(owner)
    session.flush()

    record_audit_event(
        session,
        project_id=owner.project_id,
        actor_id=actor_id,
        event_type="owner.preferences_updated",
        object_type="owner_preferences",
        object_id=owner.id,
        before={"version": int(max_version), "items": before_summary},
        after={
            "version": next_version,
            "items": [
                {
                    "preference_type": r.preference_type.value,
                    "priority": r.priority.value,
                    "is_hard_constraint": r.is_hard_constraint,
                    "source": r.source.value,
                }
                for r in new_rows
            ],
        },
    )

    session.commit()
    all_history = session.exec(
        select(OwnerPreference)
        .where(OwnerPreference.owner_id == owner.id)
        .order_by(OwnerPreference.version.desc(), OwnerPreference.created_at.asc())
    ).all()

    return OwnerPreferenceHistoryResponse(
        owner_id=owner.id,
        current_version=next_version,
        current_preferences=[_pref_to_read(r) for r in new_rows],
        history=[_pref_to_read(r) for r in all_history],
    )


@router.put("/owners/{owner_id}/preferences", response_model=OwnerPreferenceHistoryResponse)
def put_owner_preferences(
    owner_id: str,
    payload: OwnerPreferencesPut,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> OwnerPreferenceHistoryResponse:
    """Create a new auditable version of an owner's preferences and hard constraints."""
    owner = session.get(Owner, owner_id)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Owner not found.")

    _, caller_membership = require_project_access(session, owner.project_id, current_user)
    is_owner_admin = caller_membership.role == ProjectRole.PROJECT_OWNER
    is_self_owner = owner.user_id == current_user.id

    if not (is_owner_admin or is_self_owner):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only project_owner or the linked landowner can edit these preferences.",
        )

    return apply_owner_preferences_version(
        session,
        owner=owner,
        actor_id=current_user.id,
        preferences=payload.preferences,
    )


@router.get("/owners/{owner_id}/preferences", response_model=OwnerPreferenceHistoryResponse)
def get_owner_preferences(
    owner_id: str,
    include_history: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> OwnerPreferenceHistoryResponse:
    """Read an owner's current preferences and optional version history."""
    owner = session.get(Owner, owner_id)
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Owner not found.")

    require_project_access(session, owner.project_id, current_user)

    current_rows = list(
        session.exec(
            select(OwnerPreference)
            .where(
                OwnerPreference.owner_id == owner.id,
                OwnerPreference.is_current.is_(True),
            )
            .order_by(OwnerPreference.created_at.asc())
        ).all()
    )
    max_version = session.exec(
        select(func.coalesce(func.max(OwnerPreference.version), 0)).where(
            OwnerPreference.owner_id == owner.id
        )
    ).one()

    history_rows = current_rows
    if include_history:
        history_rows = list(
            session.exec(
                select(OwnerPreference)
                .where(OwnerPreference.owner_id == owner.id)
                .order_by(OwnerPreference.version.desc(), OwnerPreference.created_at.asc())
            ).all()
        )

    return OwnerPreferenceHistoryResponse(
        owner_id=owner.id,
        current_version=int(max_version),
        current_preferences=[_pref_to_read(r) for r in current_rows],
        history=[_pref_to_read(r) for r in history_rows],
    )
