"""Pydantic schemas for Phase 8 jurisdiction planning rules, privacy export & mobile summary."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class RuleSourceCreate(BaseModel):
    """Upload/register a jurisdiction regulation text with authority and effective dates."""

    jurisdiction: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=240)
    authority: str = Field(default="", max_length=240)
    publication_date: str | None = Field(default=None, max_length=40)
    effective_date: str | None = Field(default=None, max_length=40)
    source_reference: str = Field(default="", max_length=300)
    raw_text: str = Field(min_length=5, max_length=50000)


class ExtractedRuleRead(BaseModel):
    """Sourced rule provision separating verbatim regulation text from parser interpretation."""

    id: str
    project_id: str
    rule_source_id: str
    source_title: str
    jurisdiction: str
    effective_date: str | None
    section_citation: str
    rule_category: str
    extracted_value_json: dict[str, Any]
    extracted_text: str
    interpretation_note: str
    provenance_status: str
    conflict_details: str | None
    applied_constraint_id: str | None
    created_at: datetime


class RuleSourceRead(BaseModel):
    """Registered jurisdiction regulation source metadata."""

    id: str
    project_id: str
    jurisdiction: str
    title: str
    authority: str
    publication_date: str | None
    effective_date: str | None
    source_reference: str
    checksum: str
    created_at: datetime


class RulesOverviewResponse(BaseModel):
    """Full sourced regulations view with conflict warnings, missing gaps, and disclaimers."""

    project_id: str
    sources: list[RuleSourceRead]
    rules: list[ExtractedRuleRead]
    missing_categories: list[str]
    conflicts_detected: int
    statutory_disclaimer: str


class PrivacySelfExportResponse(BaseModel):
    """User-initiated personal data export excluding unrelated project/participant PII."""

    user: dict[str, Any]
    memberships: list[dict[str, Any]]
    comments_count: int
    votes_count: int
    exported_at: datetime


class MobileProjectSummaryResponse(BaseModel):
    """Compact low-bandwidth project bundle for mobile clients."""

    project: dict[str, Any]
    parcel_count: int
    total_verified_area_sqm: float
    owner_count: int
    layout_count: int
    consensus_status: str
    pending_ai_actions: int
    extracted_rules_count: int
    conflicts_detected: int
