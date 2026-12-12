"""Pydantic schemas for fairness scorecards, comments, votes, approvals, and revisions."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.models.enums import VoteStatus


class FairnessCriterionRead(BaseModel):
    criterion: str
    weight: float
    measured_value: float
    unit: str
    score: float
    data_source: str
    uncertainty: str
    explanation: str


class OwnerFairnessCardRead(BaseModel):
    owner_id: str | None
    owner_name: str
    plot_id: str
    plot_label: str
    actual_area_sqm: float
    target_area_sqm: float
    frontage_m: float
    min_width_m: float
    compactness: float
    has_road_access: bool
    is_corner: bool
    weighted_soft_score: float
    constraint_status: str
    criteria: list[FairnessCriterionRead]


class LayoutScorecardRead(BaseModel):
    layout_id: str
    layout_name: str
    layout_version: int
    layout_status: str
    weights: dict[str, float]
    hard_constraint_status: str
    hard_failures: list[dict[str, Any]]
    review_flags: list[dict[str, Any]]
    project_summary: dict[str, Any]
    trade_off_explanations: list[str]
    owners: list[OwnerFairnessCardRead]


class LayoutComparisonRead(BaseModel):
    anchor_layout_id: str
    weights: dict[str, float]
    comparison_explanations: list[str]
    scorecards: list[LayoutScorecardRead]


class CommentCreate(BaseModel):
    layout_id: str | None = None
    plot_id: str | None = None
    map_x: float | None = None
    map_y: float | None = None
    body: str = Field(min_length=1, max_length=2000)

    @field_validator("body")
    @classmethod
    def validate_body(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Comment body cannot be blank.")
        return cleaned


class CommentRead(BaseModel):
    id: str
    project_id: str
    layout_id: str | None
    plot_id: str | None
    author_id: str
    author_display_name: str
    map_x: float | None
    map_y: float | None
    body: str
    created_at: datetime


class VoteCreate(BaseModel):
    layout_id: str
    layout_version: int | None = None
    rationale: str = Field(default="", max_length=1000)


class VoteRecordRead(BaseModel):
    id: str
    project_id: str
    layout_id: str
    layout_name: str
    layout_version: int
    owner_id: str | None
    voter_user_id: str
    voter_display_name: str
    vote_status: VoteStatus
    rationale: str
    created_at: datetime
    updated_at: datetime


class ApproverVoteStatusRead(BaseModel):
    user_id: str
    display_name: str
    current_layout_id: str | None
    current_layout_name: str | None
    current_layout_version: int | None
    has_valid_active_vote: bool


class VoteDistributionRead(BaseModel):
    layout_id: str
    layout_name: str
    layout_version: int
    vote_count: int
    voter_names: list[str]


class VoteTallyRead(BaseModel):
    project_id: str
    project_status: str
    consensus_status: str
    required_approver_count: int
    active_valid_vote_count: int
    unanimous_layout_id: str | None
    unanimous_layout_version: int | None
    approvers: list[ApproverVoteStatusRead]
    distribution: list[VoteDistributionRead]
    history: list[VoteRecordRead]


class ApprovalCreate(BaseModel):
    layout_id: str
    layout_version: int
    acknowledge_notice: bool = True


class ApprovalRead(BaseModel):
    id: str
    project_id: str
    layout_id: str
    approver_id: str
    approver_display_name: str
    decision: str
    layout_version: int
    timestamp: datetime
    notice_version: str
    notice_text: str


class RevisionRead(BaseModel):
    id: str
    project_id: str
    layout_id: str
    revision_number: int
    snapshot_ref: dict[str, Any]
    summary: str
    created_by: str
    created_by_name: str
    created_at: datetime
