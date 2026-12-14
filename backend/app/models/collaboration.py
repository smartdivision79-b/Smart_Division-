"""Fairness metrics, comments, votes, unanimous approvals, and layout revision models."""

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel

from app.models.enums import ChangeRequestStatus, VoteStatus
from app.models.user import utc_now


class LayoutMetric(SQLModel, table=True):
    """Transparent per-owner and project-level fairness metric."""

    __tablename__ = "layout_metrics"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    layout_id: str = Field(foreign_key="layouts.id", index=True, max_length=36)
    owner_id: str | None = Field(default=None, foreign_key="owners.id", index=True, max_length=36)
    metric: str = Field(index=True, max_length=80)
    value: float = Field(default=0.0)
    unit: str = Field(max_length=32)
    weight: float = Field(default=1.0)
    data_source: str = Field(default="", max_length=240)
    uncertainty: str = Field(default="", max_length=240)
    explanation: str = Field(default="", max_length=1000)
    computed_at: datetime = Field(default_factory=utc_now)


class Comment(SQLModel, table=True):
    """Discussion comment linked to a project, layout, plot, or map location."""

    __tablename__ = "comments"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    layout_id: str | None = Field(default=None, foreign_key="layouts.id", index=True, max_length=36)
    plot_id: str | None = Field(default=None, foreign_key="plots.id", index=True, max_length=36)
    author_id: str = Field(foreign_key="users.id", max_length=36)
    map_x: float | None = Field(default=None)
    map_y: float | None = Field(default=None)
    body: str = Field(max_length=2000)
    created_at: datetime = Field(default_factory=utc_now)


class Vote(SQLModel, table=True):
    """Required-approver vote for an exact layout version (retains history)."""

    __tablename__ = "votes"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    layout_id: str = Field(foreign_key="layouts.id", index=True, max_length=36)
    layout_version: int = Field(default=1)
    owner_id: str | None = Field(default=None, foreign_key="owners.id", max_length=36)
    voter_user_id: str = Field(foreign_key="users.id", index=True, max_length=36)
    vote_status: VoteStatus = Field(default=VoteStatus.ACTIVE, index=True, max_length=32)
    rationale: str = Field(default="", max_length=1000)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class Approval(SQLModel, table=True):
    """Immutable unanimous decision record locking an exact layout version."""

    __tablename__ = "approvals"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    layout_id: str = Field(foreign_key="layouts.id", index=True, max_length=36)
    approver_id: str = Field(foreign_key="users.id", max_length=36)
    decision: str = Field(default="owners_agreed_proposal", max_length=64)
    layout_version: int = Field(default=1)
    timestamp: datetime = Field(default_factory=utc_now)
    notice_version: str = Field(default="v1.0", max_length=32)
    notice_text: str = Field(max_length=1000)


class Revision(SQLModel, table=True):
    """Numbered layout snapshot for design history and revision restore."""

    __tablename__ = "revisions"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    layout_id: str = Field(foreign_key="layouts.id", index=True, max_length=36)
    revision_number: int = Field(index=True)
    snapshot_ref: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    summary: str = Field(default="", max_length=500)
    created_by: str = Field(foreign_key="users.id", max_length=36)
    created_at: datetime = Field(default_factory=utc_now)


class ChangeRequest(SQLModel, table=True):
    """Structured co-owner request for layout/division changes with recorded response."""

    __tablename__ = "change_requests"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, max_length=36)
    project_id: str = Field(foreign_key="projects.id", index=True, max_length=36)
    layout_id: str | None = Field(default=None, foreign_key="layouts.id", index=True, max_length=36)
    plot_id: str | None = Field(default=None, foreign_key="plots.id", max_length=36)
    layout_version: int | None = Field(default=None)
    requester_id: str = Field(foreign_key="users.id", index=True, max_length=36)
    category: str = Field(default="boundary_adjustment", max_length=64)
    title: str = Field(max_length=160)
    description: str = Field(max_length=2000)
    status: ChangeRequestStatus = Field(default=ChangeRequestStatus.OPEN, index=True, max_length=32)
    response_note: str = Field(default="", max_length=2000)
    responded_by: str | None = Field(default=None, foreign_key="users.id", max_length=36)
    responded_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
