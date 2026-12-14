"""Fairness scorecards, alternative comparison, comments, voting, approvals, and revisions."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from sqlmodel import Session, select

from app.core.security import (
    COLLABORATOR_COMMENT_ROLES,
    TECHNICAL_EDITOR_ROLES,
    get_current_user,
    require_project_access,
)
from app.db.session import get_session
from app.models.collaboration import Approval, ChangeRequest, Comment, LayoutMetric, Revision, Vote
from app.models.enums import (
    ChangeRequestStatus,
    InvitationStatus,
    LayoutStatus,
    ProjectRole,
    ProjectStatus,
    VoteStatus,
)
from app.models.layout import Layout, LayoutValidation, Plot, PlotGeometryVersion, Road, SharedArea
from app.models.owner import Owner, OwnerPreference
from app.models.parcel import Parcel, ParcelGeometryVersion, ParcelRegistration
from app.models.project import Project, ProjectMember
from app.models.user import User, utc_now
from app.schemas.collaboration import (
    ApprovalCreate,
    ApprovalRead,
    ApproverVoteStatusRead,
    ChangeRequestCreate,
    ChangeRequestRead,
    ChangeRequestRespond,
    CommentCreate,
    CommentRead,
    LayoutComparisonRead,
    LayoutScorecardRead,
    RevisionRead,
    VoteCreate,
    VoteDistributionRead,
    VoteRecordRead,
    VoteTallyRead,
)
from app.services.audit import record_audit_event
from app.services.fairness import (
    FairnessWeights,
    build_layout_comparison_summary,
    compute_layout_fairness_scorecard,
)
from app.services.revisions import create_layout_revision

router = APIRouter(tags=["collaboration"])

APPROVAL_NOTICE_VERSION = "v1.0"
APPROVAL_NOTICE_TEXT = (
    "Owners agreed to this proposal in Smart Division. This is an in-app project workflow "
    "decision record, not proof of legal title transfer, cadastral survey certification, or "
    "statutory subdivision approval."
)


def _build_scorecard_for_layout(
    session: Session,
    layout: Layout,
    weights: FairnessWeights,
    *,
    rate_per_sqm: float | None = None,
    valuation_source: str | None = None,
    valuation_date: str | None = None,
) -> dict[str, Any]:
    parcel = session.get(Parcel, layout.parcel_id)
    parcel_ver = session.get(ParcelGeometryVersion, layout.parcel_version_id)
    parcel_reg = session.exec(
        select(ParcelRegistration).where(ParcelRegistration.parcel_id == layout.parcel_id)
    ).first()
    project = session.get(Project, layout.project_id)
    projected_crs = parcel_ver.projected_crs if parcel_ver else "LOCAL:METRIC"

    plots = list(
        session.exec(
            select(Plot).where(Plot.layout_id == layout.id).order_by(Plot.plot_label.asc())
        ).all()
    )
    plot_ids = [p.id for p in plots]
    plot_geoms_by_id: dict[str, BaseGeometry] = {}
    if plot_ids:
        for gv in session.exec(
            select(PlotGeometryVersion).where(PlotGeometryVersion.plot_id.in_(plot_ids))
        ).all():
            plot_obj = next((p for p in plots if p.id == gv.plot_id), None)
            if plot_obj and gv.version == plot_obj.active_version and gv.geometry_geojson:
                plot_geoms_by_id[gv.plot_id] = shape(gv.geometry_geojson["geometry"])

    roads = list(session.exec(select(Road).where(Road.layout_id == layout.id)).all())
    shared_areas = list(
        session.exec(select(SharedArea).where(SharedArea.layout_id == layout.id)).all()
    )
    validations = list(
        session.exec(select(LayoutValidation).where(LayoutValidation.layout_id == layout.id)).all()
    )

    owners = session.exec(select(Owner).where(Owner.project_id == layout.project_id)).all()
    owners_by_id = {o.id: o for o in owners}
    owner_ids = list(owners_by_id.keys())
    prefs_by_owner: dict[str, list[OwnerPreference]] = {oid: [] for oid in owner_ids}
    if owner_ids:
        prefs = session.exec(
            select(OwnerPreference)
            .where(
                OwnerPreference.owner_id.in_(owner_ids),
                OwnerPreference.is_current.is_(True),
            )
            .order_by(OwnerPreference.priority_rank.asc(), OwnerPreference.created_at.asc())
        ).all()
        for p in prefs:
            prefs_by_owner[p.owner_id].append(p)

    return compute_layout_fairness_scorecard(
        layout=layout,
        plots=plots,
        roads=roads,
        shared_areas=shared_areas,
        validations=validations,
        owners_by_id=owners_by_id,
        prefs_by_owner=prefs_by_owner,
        projected_crs=projected_crs,
        weights=weights,
        parcel_ver=parcel_ver,
        parcel_reg=parcel_reg,
        parcel_verified=bool(parcel and parcel.is_verified_geometry),
        plot_geoms_by_id=plot_geoms_by_id,
        valuation_rate_per_sqm=rate_per_sqm,
        valuation_source=valuation_source or "",
        valuation_date=valuation_date,
        currency=project.currency if project else "INR",
    )


def _persist_layout_metrics(session: Session, scorecard: dict[str, Any]) -> None:
    layout_id = scorecard["layout_id"]
    old_metrics = session.exec(
        select(LayoutMetric).where(LayoutMetric.layout_id == layout_id)
    ).all()
    for m in old_metrics:
        session.delete(m)

    for owner_card in scorecard["owners"]:
        for crit in owner_card["criteria"]:
            session.add(
                LayoutMetric(
                    layout_id=layout_id,
                    owner_id=owner_card["owner_id"],
                    metric=crit["criterion"],
                    value=float(crit["measured_value"]),
                    unit=crit["unit"],
                    weight=float(crit["weight"]),
                    data_source=crit["data_source"],
                    uncertainty=crit["uncertainty"],
                    explanation=crit["explanation"],
                )
            )
    session.commit()


def _compute_vote_tally(session: Session, project: Project) -> VoteTallyRead:
    approver_rows = session.exec(
        select(ProjectMember, User)
        .join(User, User.id == ProjectMember.user_id)
        .where(
            ProjectMember.project_id == project.id,
            ProjectMember.invitation_status == InvitationStatus.ACTIVE,
            ProjectMember.is_required_approver.is_(True),
        )
        .order_by(ProjectMember.created_at.asc())
    ).all()

    approver_ids = {m.user_id for m, _ in approver_rows}
    layouts = session.exec(select(Layout).where(Layout.project_id == project.id)).all()
    layouts_by_id = {lay.id: lay for lay in layouts}

    all_votes = session.exec(
        select(Vote, User)
        .join(User, User.id == Vote.voter_user_id)
        .where(Vote.project_id == project.id)
        .order_by(Vote.updated_at.desc(), Vote.created_at.desc())
    ).all()

    # Auto-detect stale active votes if layout version moved ahead
    active_by_user: dict[str, Vote] = {}
    for vote, _ in all_votes:
        if vote.vote_status != VoteStatus.ACTIVE:
            continue
        lay = layouts_by_id.get(vote.layout_id)
        if lay is None or vote.layout_version != lay.version or lay.status == LayoutStatus.INVALID:
            continue
        if vote.voter_user_id in approver_ids and vote.voter_user_id not in active_by_user:
            active_by_user[vote.voter_user_id] = vote

    approvers_out: list[ApproverVoteStatusRead] = []
    grouped: dict[tuple[str, int], list[str]] = {}
    for _, user in approver_rows:
        v = active_by_user.get(user.id)
        lay = layouts_by_id.get(v.layout_id) if v else None
        approvers_out.append(
            ApproverVoteStatusRead(
                user_id=user.id,
                display_name=user.display_name,
                current_layout_id=v.layout_id if v else None,
                current_layout_name=lay.name if lay else None,
                current_layout_version=v.layout_version if v else None,
                has_valid_active_vote=v is not None,
            )
        )
        if v is not None and lay is not None:
            key = (v.layout_id, v.layout_version)
            grouped.setdefault(key, []).append(user.display_name)

    distribution = [
        VoteDistributionRead(
            layout_id=lid,
            layout_name=layouts_by_id[lid].name,
            layout_version=lver,
            vote_count=len(names),
            voter_names=names,
        )
        for (lid, lver), names in grouped.items()
    ]

    required_count = len(approver_rows)
    valid_vote_count = len(active_by_user)
    unanimous_layout_id: str | None = None
    unanimous_layout_version: int | None = None

    existing_approval = session.exec(
        select(Approval).where(Approval.project_id == project.id)
    ).first()

    if project.status == ProjectStatus.OWNERS_AGREED and existing_approval is not None:
        consensus_status = "owners_agreed"
        unanimous_layout_id = existing_approval.layout_id
        unanimous_layout_version = existing_approval.layout_version
    elif required_count == 0:
        consensus_status = "no_approvers_configured"
    elif len(grouped) > 1:
        consensus_status = "disagreement"
    elif valid_vote_count < required_count:
        consensus_status = "waiting_for_votes"
    else:
        (lid, lver) = next(iter(grouped.keys()))
        consensus_status = "unanimous_ready"
        unanimous_layout_id = lid
        unanimous_layout_version = lver

    history = [
        VoteRecordRead(
            id=v.id,
            project_id=v.project_id,
            layout_id=v.layout_id,
            layout_name=layouts_by_id[v.layout_id].name
            if v.layout_id in layouts_by_id
            else "Deleted layout",
            layout_version=v.layout_version,
            owner_id=v.owner_id,
            voter_user_id=v.voter_user_id,
            voter_display_name=u.display_name,
            vote_status=v.vote_status,
            rationale=v.rationale,
            created_at=v.created_at,
            updated_at=v.updated_at,
        )
        for v, u in all_votes
    ]

    return VoteTallyRead(
        project_id=project.id,
        project_status=project.status.value,
        consensus_status=consensus_status,
        required_approver_count=required_count,
        active_valid_vote_count=valid_vote_count,
        unanimous_layout_id=unanimous_layout_id,
        unanimous_layout_version=unanimous_layout_version,
        approvers=approvers_out,
        distribution=distribution,
        history=history,
    )


@router.get("/layouts/{layout_id}/metrics", response_model=LayoutScorecardRead)
def get_layout_metrics(
    layout_id: str,
    w_area: float = Query(default=0.25, ge=0.0, le=10.0),
    w_access: float = Query(default=0.25, ge=0.0, le=10.0),
    w_shape: float = Query(default=0.20, ge=0.0, le=10.0),
    w_pref: float = Query(default=0.20, ge=0.0, le=10.0),
    w_burden: float = Query(default=0.10, ge=0.0, le=10.0),
    rate_per_sqm: float | None = Query(default=None, gt=0.0),
    valuation_source: str | None = Query(default=None, max_length=240),
    valuation_date: str | None = Query(default=None, max_length=40),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> LayoutScorecardRead:
    """Compute and return transparent per-owner & project fairness metrics."""
    layout = session.get(Layout, layout_id)
    if layout is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Layout not found.")
    require_project_access(session, layout.project_id, current_user)
    if rate_per_sqm is not None and not (valuation_source or "").strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="valuation_source is required whenever rate_per_sqm is provided.",
        )

    weights = FairnessWeights(
        area_deviation=w_area,
        access=w_access,
        shape_usability=w_shape,
        preference_match=w_pref,
        shared_area_burden=w_burden,
    )
    scorecard = _build_scorecard_for_layout(
        session,
        layout,
        weights,
        rate_per_sqm=rate_per_sqm,
        valuation_source=valuation_source,
        valuation_date=valuation_date,
    )
    _persist_layout_metrics(session, scorecard)
    return LayoutScorecardRead(**scorecard)


@router.get("/layouts/{layout_id}/comparison", response_model=LayoutComparisonRead)
def get_layout_comparison(
    layout_id: str,
    compare_ids: str | None = Query(
        default=None, description="Comma-separated layout IDs to compare"
    ),
    w_area: float = Query(default=0.25, ge=0.0, le=10.0),
    w_access: float = Query(default=0.25, ge=0.0, le=10.0),
    w_shape: float = Query(default=0.20, ge=0.0, le=10.0),
    w_pref: float = Query(default=0.20, ge=0.0, le=10.0),
    w_burden: float = Query(default=0.10, ge=0.0, le=10.0),
    rate_per_sqm: float | None = Query(default=None, gt=0.0),
    valuation_source: str | None = Query(default=None, max_length=240),
    valuation_date: str | None = Query(default=None, max_length=40),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> LayoutComparisonRead:
    """Compare candidate layouts side-by-side with explicit weights and trade-offs."""
    anchor = session.get(Layout, layout_id)
    if anchor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Layout not found.")
    require_project_access(session, anchor.project_id, current_user)
    if rate_per_sqm is not None and not (valuation_source or "").strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="valuation_source is required whenever rate_per_sqm is provided.",
        )

    weights = FairnessWeights(
        area_deviation=w_area,
        access=w_access,
        shape_usability=w_shape,
        preference_match=w_pref,
        shared_area_burden=w_burden,
    )

    if compare_ids:
        requested = [cid.strip() for cid in compare_ids.split(",") if cid.strip()]
        target_ids = [anchor.id, *[cid for cid in requested if cid != anchor.id]]
        layouts = [
            lay
            for cid in target_ids
            if (lay := session.get(Layout, cid)) is not None and lay.project_id == anchor.project_id
        ]
    else:
        others = session.exec(
            select(Layout)
            .where(Layout.project_id == anchor.project_id, Layout.id != anchor.id)
            .order_by(Layout.created_at.desc())
        ).all()
        layouts = [anchor, *others]

    scorecards = [
        _build_scorecard_for_layout(
            session,
            lay,
            weights,
            rate_per_sqm=rate_per_sqm,
            valuation_source=valuation_source,
            valuation_date=valuation_date,
        )
        for lay in layouts
    ]
    explanations = build_layout_comparison_summary(scorecards)
    return LayoutComparisonRead(
        anchor_layout_id=anchor.id,
        weights=scorecards[0]["weights"],
        comparison_explanations=explanations,
        scorecards=[LayoutScorecardRead(**sc) for sc in scorecards],
    )


@router.post(
    "/projects/{project_id}/comments",
    response_model=CommentRead,
    status_code=status.HTTP_201_CREATED,
)
def create_comment(
    project_id: str,
    payload: CommentCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> CommentRead:
    """Add a comment linked to a project, alternative layout, plot, or map location."""
    require_project_access(
        session,
        project_id,
        current_user,
        allowed_roles=COLLABORATOR_COMMENT_ROLES,
    )

    if payload.layout_id is not None:
        lay = session.get(Layout, payload.layout_id)
        if lay is None or lay.project_id != project_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Layout not found in project."
            )
    if payload.plot_id is not None:
        plot = session.get(Plot, payload.plot_id)
        if plot is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plot not found.")
        plot_lay = session.get(Layout, plot.layout_id)
        if plot_lay is None or plot_lay.project_id != project_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Plot not found in project."
            )

    comment = Comment(
        project_id=project_id,
        layout_id=payload.layout_id,
        plot_id=payload.plot_id,
        author_id=current_user.id,
        map_x=payload.map_x,
        map_y=payload.map_y,
        body=payload.body,
    )
    session.add(comment)
    session.flush()

    record_audit_event(
        session,
        project_id=project_id,
        actor_id=current_user.id,
        event_type="comment.created",
        object_type="comment",
        object_id=comment.id,
        after={"layout_id": comment.layout_id, "plot_id": comment.plot_id},
    )
    session.commit()
    session.refresh(comment)
    return CommentRead(
        id=comment.id,
        project_id=comment.project_id,
        layout_id=comment.layout_id,
        plot_id=comment.plot_id,
        author_id=comment.author_id,
        author_display_name=current_user.display_name,
        map_x=comment.map_x,
        map_y=comment.map_y,
        body=comment.body,
        created_at=comment.created_at,
    )


@router.get("/projects/{project_id}/comments", response_model=list[CommentRead])
def list_comments(
    project_id: str,
    layout_id: str | None = Query(default=None),
    plot_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[CommentRead]:
    """List discussion comments for a project."""
    require_project_access(session, project_id, current_user)
    stmt = (
        select(Comment, User)
        .join(User, User.id == Comment.author_id)
        .where(Comment.project_id == project_id)
        .order_by(Comment.created_at.desc())
    )
    if layout_id is not None:
        stmt = stmt.where(Comment.layout_id == layout_id)
    if plot_id is not None:
        stmt = stmt.where(Comment.plot_id == plot_id)

    rows = session.exec(stmt).all()
    return [
        CommentRead(
            id=c.id,
            project_id=c.project_id,
            layout_id=c.layout_id,
            plot_id=c.plot_id,
            author_id=c.author_id,
            author_display_name=u.display_name,
            map_x=c.map_x,
            map_y=c.map_y,
            body=c.body,
            created_at=c.created_at,
        )
        for c, u in rows
    ]


def cast_vote_for_member(
    session: Session,
    *,
    project: Project,
    member: ProjectMember,
    current_user: User,
    layout_id: str,
    layout_version: int | None = None,
    rationale: str = "",
) -> VoteTallyRead:
    """Shared vote-casting business logic used by API endpoint and confirmed AI actions."""
    if not member.is_required_approver:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only designated required approvers can vote on alternatives.",
        )

    if project.status == ProjectStatus.OWNERS_AGREED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A unanimous proposal is already locked for this project.",
        )

    layout = session.get(Layout, layout_id)
    if layout is None or layout.project_id != project.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Layout not found in project."
        )

    if layout.status == LayoutStatus.INVALID:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot vote for an invalid layout that fails mandatory geometry checks.",
        )

    if layout_version is not None and layout_version != layout.version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Layout version mismatch: requested v{layout_version}, "
                f"current layout version is v{layout.version}."
            ),
        )

    prior_active = session.exec(
        select(Vote).where(
            Vote.project_id == project.id,
            Vote.voter_user_id == current_user.id,
            Vote.vote_status == VoteStatus.ACTIVE,
        )
    ).all()
    now = utc_now()
    for prev in prior_active:
        prev.vote_status = VoteStatus.SUPERSEDED
        prev.updated_at = now
        session.add(prev)

    linked_owner = session.exec(
        select(Owner).where(Owner.project_id == project.id, Owner.user_id == current_user.id)
    ).first()

    vote = Vote(
        project_id=project.id,
        layout_id=layout.id,
        layout_version=layout.version,
        owner_id=linked_owner.id if linked_owner else None,
        voter_user_id=current_user.id,
        vote_status=VoteStatus.ACTIVE,
        rationale=rationale.strip(),
    )
    session.add(vote)
    session.flush()

    record_audit_event(
        session,
        project_id=project.id,
        actor_id=current_user.id,
        event_type="vote.cast",
        object_type="vote",
        object_id=vote.id,
        after={
            "layout_id": layout.id,
            "layout_version": layout.version,
            "replaced_prior_vote": len(prior_active) > 0,
        },
    )

    session.commit()
    return _compute_vote_tally(session, project)


@router.post("/projects/{project_id}/votes", response_model=VoteTallyRead)
def cast_vote(
    project_id: str,
    payload: VoteCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> VoteTallyRead:
    """Cast or change a required approver's vote on an exact layout version."""
    project, member = require_project_access(session, project_id, current_user)
    return cast_vote_for_member(
        session,
        project=project,
        member=member,
        current_user=current_user,
        layout_id=payload.layout_id,
        layout_version=payload.layout_version,
        rationale=payload.rationale,
    )


@router.get("/projects/{project_id}/votes", response_model=VoteTallyRead)
def get_project_votes(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> VoteTallyRead:
    """Return current vote distribution, consensus state, and full vote history."""
    project, _ = require_project_access(session, project_id, current_user)
    return _compute_vote_tally(session, project)


@router.post(
    "/projects/{project_id}/approvals",
    response_model=ApprovalRead,
    status_code=status.HTTP_201_CREATED,
)
def finalize_unanimous_approval(
    project_id: str,
    payload: ApprovalCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ApprovalRead:
    """Lock the unanimously selected exact layout version and record the decision notice."""
    project, member = require_project_access(session, project_id, current_user)
    if member.role != ProjectRole.PROJECT_OWNER and not member.is_required_approver:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only project_owner or a required approver can finalize unanimous approval.",
        )

    if not payload.acknowledge_notice:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="You must acknowledge the Smart Division planning-record notice before locking.",
        )

    tally = _compute_vote_tally(session, project)
    if tally.consensus_status == "owners_agreed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Unanimous approval has already been finalized for this project.",
        )
    if tally.consensus_status != "unanimous_ready":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot finalize approval while consensus status is '{tally.consensus_status}'. "
                "Every required approver must vote for the exact same layout version first."
            ),
        )

    if (
        payload.layout_id != tally.unanimous_layout_id
        or payload.layout_version != tally.unanimous_layout_version
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Requested layout/version does not match the unanimously voted layout version.",
        )

    layout = session.get(Layout, payload.layout_id)
    assert layout is not None

    layout.is_locked = True
    layout.status = LayoutStatus.LOCKED
    layout.updated_at = utc_now()
    session.add(layout)

    project.status = ProjectStatus.OWNERS_AGREED
    project.updated_at = utc_now()
    session.add(project)

    approval = Approval(
        project_id=project_id,
        layout_id=layout.id,
        approver_id=current_user.id,
        decision="owners_agreed_proposal",
        layout_version=layout.version,
        notice_version=APPROVAL_NOTICE_VERSION,
        notice_text=APPROVAL_NOTICE_TEXT,
    )
    session.add(approval)
    session.flush()

    create_layout_revision(
        session,
        layout=layout,
        actor_id=current_user.id,
        summary=(
            f"Unanimous owner agreement locked at v{layout.version} "
            f"({tally.required_approver_count} required approver(s))"
        ),
    )

    record_audit_event(
        session,
        project_id=project_id,
        actor_id=current_user.id,
        event_type="approval.owners_agreed",
        object_type="approval",
        object_id=approval.id,
        after={
            "layout_id": layout.id,
            "layout_version": layout.version,
            "notice_version": APPROVAL_NOTICE_VERSION,
            "required_approver_count": tally.required_approver_count,
        },
    )

    session.commit()
    session.refresh(approval)
    return ApprovalRead(
        id=approval.id,
        project_id=approval.project_id,
        layout_id=approval.layout_id,
        approver_id=approval.approver_id,
        approver_display_name=current_user.display_name,
        decision=approval.decision,
        layout_version=approval.layout_version,
        timestamp=approval.timestamp,
        notice_version=approval.notice_version,
        notice_text=approval.notice_text,
    )


@router.get("/projects/{project_id}/approvals", response_model=list[ApprovalRead])
def list_approvals(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[ApprovalRead]:
    """Retrieve recorded unanimous approval records for a project."""
    require_project_access(session, project_id, current_user)
    rows = session.exec(
        select(Approval, User)
        .join(User, User.id == Approval.approver_id)
        .where(Approval.project_id == project_id)
        .order_by(Approval.timestamp.desc())
    ).all()
    return [
        ApprovalRead(
            id=a.id,
            project_id=a.project_id,
            layout_id=a.layout_id,
            approver_id=a.approver_id,
            approver_display_name=u.display_name,
            decision=a.decision,
            layout_version=a.layout_version,
            timestamp=a.timestamp,
            notice_version=a.notice_version,
            notice_text=a.notice_text,
        )
        for a, u in rows
    ]


@router.get("/projects/{project_id}/revisions", response_model=list[RevisionRead])
def list_revisions(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[RevisionRead]:
    """List design and decision snapshot revisions for a project."""
    require_project_access(session, project_id, current_user)
    rows = session.exec(
        select(Revision, User)
        .join(User, User.id == Revision.created_by)
        .where(Revision.project_id == project_id)
        .order_by(Revision.created_at.desc(), Revision.revision_number.desc())
    ).all()
    return [
        RevisionRead(
            id=r.id,
            project_id=r.project_id,
            layout_id=r.layout_id,
            revision_number=r.revision_number,
            snapshot_ref=r.snapshot_ref,
            summary=r.summary,
            created_by=r.created_by,
            created_by_name=u.display_name,
            created_at=r.created_at,
        )
        for r, u in rows
    ]


def _change_request_to_read(
    session: Session,
    cr: ChangeRequest,
    *,
    users_by_id: dict[str, User] | None = None,
    layouts_by_id: dict[str, Layout] | None = None,
) -> ChangeRequestRead:
    req_user = (
        users_by_id.get(cr.requester_id)
        if users_by_id is not None
        else session.get(User, cr.requester_id)
    )
    resp_user = (
        (
            users_by_id.get(cr.responded_by)
            if users_by_id is not None
            else session.get(User, cr.responded_by)
        )
        if cr.responded_by
        else None
    )
    lay = (
        (
            layouts_by_id.get(cr.layout_id)
            if layouts_by_id is not None
            else session.get(Layout, cr.layout_id)
        )
        if cr.layout_id
        else None
    )
    return ChangeRequestRead(
        id=cr.id,
        project_id=cr.project_id,
        layout_id=cr.layout_id,
        layout_name=lay.name if lay else None,
        plot_id=cr.plot_id,
        layout_version=cr.layout_version,
        requester_id=cr.requester_id,
        requester_display_name=req_user.display_name if req_user else "Member",
        category=cr.category,
        title=cr.title,
        description=cr.description,
        status=cr.status,
        response_note=cr.response_note,
        responded_by=cr.responded_by,
        responded_by_display_name=resp_user.display_name if resp_user else None,
        responded_at=cr.responded_at,
        created_at=cr.created_at,
        updated_at=cr.updated_at,
    )


@router.post(
    "/projects/{project_id}/change-requests",
    response_model=ChangeRequestRead,
    status_code=status.HTTP_201_CREATED,
)
def create_change_request(
    project_id: str,
    payload: ChangeRequestCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ChangeRequestRead:
    """Allow co-owners and reviewers to submit structured requests for division changes."""
    project, _ = require_project_access(
        session,
        project_id,
        current_user,
        allowed_roles=COLLABORATOR_COMMENT_ROLES,
    )
    if project.status == ProjectStatus.OWNERS_AGREED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A unanimous proposal is already locked for this project.",
        )

    lay: Layout | None = None
    if payload.layout_id is not None:
        lay = session.get(Layout, payload.layout_id)
        if lay is None or lay.project_id != project_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Layout not found in project."
            )
    if payload.plot_id is not None:
        plot = session.get(Plot, payload.plot_id)
        if plot is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plot not found.")
        plot_lay = session.get(Layout, plot.layout_id)
        if plot_lay is None or plot_lay.project_id != project_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Plot not found in project."
            )

    cr = ChangeRequest(
        project_id=project_id,
        layout_id=payload.layout_id,
        plot_id=payload.plot_id,
        layout_version=lay.version if lay is not None else None,
        requester_id=current_user.id,
        category=payload.category.strip() or "boundary_adjustment",
        title=payload.title,
        description=payload.description,
        status=ChangeRequestStatus.OPEN,
    )
    session.add(cr)
    session.flush()

    record_audit_event(
        session,
        project_id=project_id,
        actor_id=current_user.id,
        event_type="change_request.created",
        object_type="change_request",
        object_id=cr.id,
        after={
            "layout_id": cr.layout_id,
            "layout_version": cr.layout_version,
            "category": cr.category,
            "title": cr.title,
        },
    )
    session.commit()
    session.refresh(cr)
    return _change_request_to_read(session, cr)


@router.get("/projects/{project_id}/change-requests", response_model=list[ChangeRequestRead])
def list_change_requests(
    project_id: str,
    layout_id: str | None = Query(default=None),
    cr_status: ChangeRequestStatus | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[ChangeRequestRead]:
    """List co-owner change requests and recorded responses for a project."""
    require_project_access(session, project_id, current_user)
    stmt = (
        select(ChangeRequest)
        .where(ChangeRequest.project_id == project_id)
        .order_by(ChangeRequest.created_at.desc())
    )
    if layout_id is not None:
        stmt = stmt.where(ChangeRequest.layout_id == layout_id)
    if cr_status is not None:
        stmt = stmt.where(ChangeRequest.status == cr_status)

    rows = list(session.exec(stmt).all())
    user_ids = {
        uid for row in rows for uid in (row.requester_id, row.responded_by) if uid is not None
    }
    users_by_id = (
        {u.id: u for u in session.exec(select(User).where(User.id.in_(user_ids))).all()}
        if user_ids
        else {}
    )
    lay_ids = {row.layout_id for row in rows if row.layout_id is not None}
    layouts_by_id = (
        {lay.id: lay for lay in session.exec(select(Layout).where(Layout.id.in_(lay_ids))).all()}
        if lay_ids
        else {}
    )
    return [
        _change_request_to_read(session, r, users_by_id=users_by_id, layouts_by_id=layouts_by_id)
        for r in rows
    ]


@router.post("/change-requests/{request_id}/respond", response_model=ChangeRequestRead)
def respond_to_change_request(
    request_id: str,
    payload: ChangeRequestRespond,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ChangeRequestRead:
    """Record an authorized decision & timestamped response to a co-owner change request."""
    cr = session.get(ChangeRequest, request_id)
    if cr is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Change request not found."
        )

    project, _ = require_project_access(
        session,
        cr.project_id,
        current_user,
        allowed_roles=TECHNICAL_EDITOR_ROLES,
    )
    if project.status == ProjectStatus.OWNERS_AGREED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A unanimous proposal is already locked for this project.",
        )

    before_status = cr.status.value
    now = utc_now()
    cr.status = payload.status
    cr.response_note = payload.response_note
    cr.responded_by = current_user.id
    cr.responded_at = now
    cr.updated_at = now
    session.add(cr)

    record_audit_event(
        session,
        project_id=cr.project_id,
        actor_id=current_user.id,
        event_type="change_request.responded",
        object_type="change_request",
        object_id=cr.id,
        before={"status": before_status},
        after={
            "status": cr.status.value,
            "responded_by": current_user.id,
            "responded_at": now.isoformat(),
        },
    )
    session.commit()
    session.refresh(cr)
    return _change_request_to_read(session, cr)
