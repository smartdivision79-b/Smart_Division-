"""Landowner and versioned preference endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.core.security import TECHNICAL_EDITOR_ROLES, get_current_user, require_project_access
from app.db.session import get_session
from app.models.enums import (
    InvitationStatus,
    OwnershipVerificationStatus,
    PreferenceType,
    ProjectRole,
)
from app.models.owner import Owner, OwnerPreference
from app.models.project import ProjectMember
from app.models.user import User, utc_now
from app.schemas.owner import (
    OwnerBulkCreate,
    OwnerCreate,
    OwnerPreferenceHistoryResponse,
    OwnerPreferenceRead,
    OwnerPreferencesPut,
    OwnerRead,
    OwnerShareSummaryRead,
    OwnerUpdate,
    PreferenceItemInput,
    PreferenceMatchingReportRead,
    RequirementAnalysisRead,
)
from app.services.audit import record_audit_event
from app.services.preference_matching import build_preference_matching_report
from app.services.requirement_analysis import build_project_requirement_analysis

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
        priority_rank=pref.priority_rank,
        weight=pref.weight,
        is_hard_constraint=pref.is_hard_constraint,
        rationale=pref.rationale,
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
        ownership_verification_status=owner.ownership_verification_status,
        supporting_record_reference=(
            owner.supporting_record_reference if can_view_contact else None
        ),
        status=owner.status,
        created_at=owner.created_at,
        updated_at=owner.updated_at,
        current_preferences=[_pref_to_read(p) for p in prefs],
    )


def _compute_owner_share_summary(project_id: str, owners: list[Owner]) -> OwnerShareSummaryRead:
    """Compute share-total validation and verification status across active project owners."""
    active = [o for o in owners if o.status == "active"]
    known_shares = [float(o.ownership_share) for o in active if o.ownership_share is not None]
    unknown_owners = [o.display_name for o in active if o.ownership_share is None]
    entered_total = round(sum(known_shares), 4)
    remaining_pct = round(max(0.0, 100.0 - entered_total), 4)
    unverified_count = sum(
        1
        for o in active
        if o.ownership_verification_status != OwnershipVerificationStatus.RECORDS_CHECKED
    )
    checked_count = len(active) - unverified_count

    if not active:
        status_code = "no_owners"
        message = "No active landowners recorded yet. Add owners and shares totaling 100%."
    elif entered_total > 100.0 + 0.01:
        status_code = "over_100_invalid"
        message = (
            f"Entered ownership shares total {entered_total:.2f}%, which exceeds 100%. "
            "Adjust shares so the combined total is 100% or less."
        )
    elif len(known_shares) == 0:
        status_code = "unknown_shares"
        message = (
            f"Ownership shares are unknown/not recorded for all {len(active)} active owner(s)."
        )
    elif unknown_owners:
        status_code = "mixed_incomplete_and_unknown"
        message = (
            f"Entered shares total {entered_total:.2f}% ({remaining_pct:.2f}% remaining), "
            f"while {len(unknown_owners)} owner(s) still have unknown shares."
        )
    elif abs(entered_total - 100.0) <= 0.01:
        status_code = "valid_100"
        message = f"Entered ownership shares total {entered_total:.2f}% across all active owners."
    else:
        status_code = "incomplete_under_100"
        message = (
            f"Entered ownership shares total {entered_total:.2f}% "
            f"({remaining_pct:.2f}% unallocated out of 100%)."
        )

    return OwnerShareSummaryRead(
        project_id=project_id,
        total_owners=len(owners),
        active_owners=len(active),
        known_share_owners=len(known_shares),
        unknown_share_owners=len(unknown_owners),
        unknown_share_owner_names=unknown_owners,
        entered_share_total_pct=round(entered_total, 2),
        remaining_share_pct=round(remaining_pct, 2),
        share_validation_status=status_code,
        share_validation_message=message,
        unverified_owner_count=unverified_count,
        records_checked_owner_count=checked_count,
        safeguard_notice=(
            "Ownership records remain marked Unverified until supporting land/title records "
            "are checked. Entering an owner name on this site does not establish legal title."
        ),
    )


def _validate_share_total_within_100(
    session: Session,
    project_id: str,
    *,
    extra_active_shares: list[float | None] | None = None,
    replace_owner_id: str | None = None,
    replacement_share: float | None = None,
    replacement_status: str | None = None,
) -> None:
    """Reject mutations that push combined active ownership shares above 100%."""
    owners = list(session.exec(select(Owner).where(Owner.project_id == project_id)).all())
    active_shares: list[float] = []
    for owner in owners:
        if replace_owner_id is not None and owner.id == replace_owner_id:
            eff_status = replacement_status or owner.status
            eff_share = replacement_share
        else:
            eff_status = owner.status
            eff_share = owner.ownership_share
        if eff_status == "active" and eff_share is not None:
            active_shares.append(float(eff_share))

    for extra in extra_active_shares or []:
        if extra is not None:
            active_shares.append(float(extra))

    total = round(sum(active_shares), 4)
    if total > 100.0 + 0.01:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Entered ownership shares would total {total:.2f}%, exceeding 100%. "
                "Adjust shares so the combined active total does not exceed 100%."
            ),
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
        allowed_roles=TECHNICAL_EDITOR_ROLES,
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

    _validate_share_total_within_100(
        session, project_id, extra_active_shares=[payload.ownership_share]
    )

    supporting_ref = (
        payload.supporting_record_reference.strip() if payload.supporting_record_reference else None
    )
    _validate_share_total_within_100(
        session, project_id, extra_active_shares=[payload.ownership_share]
    )

    supporting_ref = (
        payload.supporting_record_reference.strip() if payload.supporting_record_reference else None
    )
    owner = Owner(
        project_id=project_id,
        user_id=payload.user_id,
        display_name=payload.display_name,
        contact_reference=payload.contact_reference.strip() if payload.contact_reference else None,
        ownership_share=payload.ownership_share,
        preferred_plot_area_sqm=payload.preferred_plot_area_sqm,
        ownership_verification_status=OwnershipVerificationStatus.UNVERIFIED,
        supporting_record_reference=supporting_ref,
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
            "ownership_verification_status": owner.ownership_verification_status.value,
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
        allowed_roles=TECHNICAL_EDITOR_ROLES,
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

    _validate_share_total_within_100(
        session,
        project_id,
        extra_active_shares=[owner.ownership_share for owner in payload.owners],
    )

    new_owners = [
        Owner(
            project_id=project_id,
            user_id=owner.user_id,
            display_name=owner.display_name,
            contact_reference=(
                owner.contact_reference.strip() if owner.contact_reference else None
            ),
            ownership_share=owner.ownership_share,
            preferred_plot_area_sqm=owner.preferred_plot_area_sqm,
            ownership_verification_status=OwnershipVerificationStatus.UNVERIFIED,
            supporting_record_reference=(
                owner.supporting_record_reference.strip()
                if owner.supporting_record_reference
                else None
            ),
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
            .order_by(OwnerPreference.priority_rank.asc(), OwnerPreference.created_at.asc())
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


@router.get("/projects/{project_id}/owners/summary", response_model=OwnerShareSummaryRead)
def get_owners_summary(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> OwnerShareSummaryRead:
    """Summarize entered ownership shares (100% validation) and verification status."""
    require_project_access(session, project_id, current_user)
    owners = list(
        session.exec(
            select(Owner).where(Owner.project_id == project_id).order_by(Owner.created_at.asc())
        ).all()
    )
    return _compute_owner_share_summary(project_id, owners)


@router.get(
    "/projects/{project_id}/owners/requirement-analysis",
    response_model=RequirementAnalysisRead,
)
def get_owners_requirement_analysis(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> RequirementAnalysisRead:
    """Compare co-owner requirements for compatibility, conflicts, and unclear gaps."""
    project, _ = require_project_access(session, project_id, current_user)
    return build_project_requirement_analysis(session, project)


@router.get(
    "/projects/{project_id}/preference-matching",
    response_model=PreferenceMatchingReportRead,
)
def get_preference_matching_report(
    project_id: str,
    layout_id: str | None = Query(default=None),
    use_ai: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> PreferenceMatchingReportRead:
    """Run Step 8 Hungarian owner-to-plot matching & trade-off analysis for a project."""
    project, _ = require_project_access(session, project_id, current_user)
    return build_preference_matching_report(session, project, layout_id=layout_id, use_ai=use_ai)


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
    is_tech_editor = caller_membership.role in TECHNICAL_EDITOR_ROLES
    is_self_owner = owner.user_id == current_user.id

    if not (is_tech_editor or is_self_owner):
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
        if payload.status is not None and not is_tech_editor:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Only project_owner, surveyor, or professional_editor can change owner status."
                ),
            )
        if (
            "ownership_verification_status" in payload.model_fields_set
            or "supporting_record_reference" in payload.model_fields_set
        ) and not is_tech_editor:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Only project_owner, surveyor, or professional_editor can "
                    "verify ownership records."
                ),
            )

    next_share = (
        payload.ownership_share
        if "ownership_share" in payload.model_fields_set
        else owner.ownership_share
    )
    next_status = payload.status if payload.status is not None else owner.status
    _validate_share_total_within_100(
        session,
        owner.project_id,
        replace_owner_id=owner.id,
        replacement_share=next_share,
        replacement_status=next_status,
    )

    next_supporting_ref = (
        (
            payload.supporting_record_reference.strip()
            if payload.supporting_record_reference
            else None
        )
        if "supporting_record_reference" in payload.model_fields_set
        else owner.supporting_record_reference
    )
    next_verif = (
        payload.ownership_verification_status
        if "ownership_verification_status" in payload.model_fields_set
        and payload.ownership_verification_status is not None
        else owner.ownership_verification_status
    )
    if (
        "ownership_share" in payload.model_fields_set
        and payload.ownership_share != owner.ownership_share
        and "ownership_verification_status" not in payload.model_fields_set
    ):
        # Changing ownership share resets verification unless reaffirmed with checked records.
        next_verif = OwnershipVerificationStatus.UNVERIFIED

    if next_verif == OwnershipVerificationStatus.RECORDS_CHECKED and not next_supporting_ref:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "A supporting_record_reference (e.g. deed, patta, or registry record note) "
                "is required before marking ownership records checked."
            ),
        )

    before = {
        "display_name": owner.display_name,
        "user_id": owner.user_id,
        "ownership_share": owner.ownership_share,
        "preferred_plot_area_sqm": owner.preferred_plot_area_sqm,
        "ownership_verification_status": owner.ownership_verification_status.value,
        "supporting_record_reference": owner.supporting_record_reference,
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
    if "supporting_record_reference" in payload.model_fields_set:
        owner.supporting_record_reference = next_supporting_ref
    owner.ownership_verification_status = next_verif
    if payload.status is not None:
        owner.status = payload.status

    owner.updated_at = utc_now()
    session.add(owner)

    after = {
        "display_name": owner.display_name,
        "user_id": owner.user_id,
        "ownership_share": owner.ownership_share,
        "preferred_plot_area_sqm": owner.preferred_plot_area_sqm,
        "ownership_verification_status": owner.ownership_verification_status.value,
        "supporting_record_reference": owner.supporting_record_reference,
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

    used_ranks = {item.priority_rank for item in preferences if item.priority_rank is not None}
    next_auto_rank = 1
    new_rows: list[OwnerPreference] = []
    for item in preferences:
        if item.priority_rank is not None:
            rank = item.priority_rank
        else:
            while next_auto_rank in used_ranks:
                next_auto_rank += 1
            rank = next_auto_rank
            used_ranks.add(rank)
            next_auto_rank += 1

        row = OwnerPreference(
            owner_id=owner.id,
            version=next_version,
            is_current=True,
            preference_type=item.preference_type,
            value_json=item.value_json,
            priority=item.priority,
            priority_rank=rank,
            weight=item.weight,
            is_hard_constraint=item.is_hard_constraint,
            rationale=item.rationale,
            source=item.source,
            created_by=actor_id,
        )
        session.add(row)
        new_rows.append(row)

        if item.preference_type == PreferenceType.TARGET_AREA_SQM:
            owner.preferred_plot_area_sqm = float(item.value_json["area_sqm"])

    new_rows.sort(key=lambda r: r.priority_rank)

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
                    "priority_rank": r.priority_rank,
                    "is_hard_constraint": r.is_hard_constraint,
                    "rationale": r.rationale,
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
        .order_by(
            OwnerPreference.version.desc(),
            OwnerPreference.priority_rank.asc(),
            OwnerPreference.created_at.asc(),
        )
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
            .order_by(OwnerPreference.priority_rank.asc(), OwnerPreference.created_at.asc())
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
                .order_by(
                    OwnerPreference.version.desc(),
                    OwnerPreference.priority_rank.asc(),
                    OwnerPreference.created_at.asc(),
                )
            ).all()
        )

    return OwnerPreferenceHistoryResponse(
        owner_id=owner.id,
        current_version=int(max_version),
        current_preferences=[_pref_to_read(r) for r in current_rows],
        history=[_pref_to_read(r) for r in history_rows],
    )
