"""Jurisdiction planning rule extractor, citation tracker & conflict checker.

Blueprint Section 3.12 guardrails:
- Extract and summarize rules ONLY from user-provided / sourced documents with publication &
  effective dates.
- Clearly separate verbatim source text (`verified_rule_text`) from parser/AI summary notes
  (`ai_interpretation`).
- Explicitly highlight missing rules (`missing_source`) and conflicting numbers across sources
  (`conflicting_source`).
- Never claim statutory compliance or municipal approval.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException, status
from sqlmodel import Session, select

from app.models.enums import ConstraintSeverity, ConstraintSource
from app.models.project import LayoutConstraint
from app.models.rules import ExtractedRule, RuleSource
from app.models.user import User
from app.schemas.project import LayoutConstraintRead
from app.schemas.rules_hardening import (
    ExtractedRuleRead,
    RuleSourceCreate,
    RuleSourceRead,
    RulesOverviewResponse,
)
from app.services.audit import record_audit_event
from app.services.storage import save_private_bytes

STATUTORY_DISCLAIMER = (
    "Extracted provisions reflect only the text uploaded to Smart Division with their cited "
    "sections and dates. Smart Division does NOT verify current statutory compliance or "
    "grant government subdivision approval—consult the local planning authority."
)

CORE_RULE_CATEGORIES = [
    "min_plot_area_sqm",
    "min_plot_frontage_m",
    "min_road_width_m",
    "setback_front_m",
    "setback_side_m",
    "setback_rear_m",
]

# Declarative extraction specs: (rule_category, regex pattern, value key, unit note)
_EXTRACTION_PATTERNS: list[tuple[str, re.Pattern[str], str, str]] = [
    (
        "min_plot_area_sqm",
        re.compile(
            r"(?:minimum|min\.?)\s+plot\s+area[^\d]{0,30}(\d+(?:\.\d+)?)\s*(?:m2|sqm|sq\.?\s*m)",
            re.IGNORECASE,
        ),
        "min_area_sqm",
        "Minimum plot area in square meters",
    ),
    (
        "min_plot_frontage_m",
        re.compile(
            r"(?:minimum|min\.?)\s+(?:plot\s+)?frontage[^\d]{0,25}(\d+(?:\.\d+)?)\s*(?:m|metres?|meters?)\b",
            re.IGNORECASE,
        ),
        "min_frontage_m",
        "Minimum street frontage length in meters",
    ),
    (
        "min_road_width_m",
        re.compile(
            r"(?:minimum|min\.?)\s+(?:access\s+)?road\s+width[^\d]{0,25}(\d+(?:\.\d+)?)\s*(?:m|metres?|meters?)\b",
            re.IGNORECASE,
        ),
        "min_road_width_m",
        "Minimum internal road width in meters",
    ),
    (
        "setback_front_m",
        re.compile(
            r"front\s+setback[^\d]{0,20}(\d+(?:\.\d+)?)\s*(?:m|metres?|meters?)\b",
            re.IGNORECASE,
        ),
        "min_m",
        "Front building setback in meters",
    ),
    (
        "setback_side_m",
        re.compile(
            r"side\s+setback[^\d]{0,20}(\d+(?:\.\d+)?)\s*(?:m|metres?|meters?)\b",
            re.IGNORECASE,
        ),
        "min_m",
        "Side building setback in meters",
    ),
    (
        "setback_rear_m",
        re.compile(
            r"rear\s+setback[^\d]{0,20}(\d+(?:\.\d+)?)\s*(?:m|metres?|meters?)\b",
            re.IGNORECASE,
        ),
        "min_m",
        "Rear building setback in meters",
    ),
]


def _extract_clauses_from_text(raw_text: str) -> list[dict[str, Any]]:
    """Split regulation text into section-cited statements and extract deterministic numbers."""
    # Split lines or numbered sections (preserve exact section headers seen before match)
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    current_section = "General / Unnumbered"
    findings: list[dict[str, Any]] = []

    sec_header_re = re.compile(
        r"^((?:Section|Clause|Rule|Reg\.?|Regulation|Article)\s+[0-9A-Za-z.\-()]+)",
        re.IGNORECASE,
    )

    for ln in lines:
        hdr = sec_header_re.match(ln)
        if hdr:
            current_section = hdr.group(1)

        matched_line = False
        for category, pat, val_key, desc in _EXTRACTION_PATTERNS:
            m = pat.search(ln)
            if m:
                matched_line = True
                val = float(m.group(1))
                findings.append(
                    {
                        "section_citation": current_section,
                        "rule_category": category,
                        "extracted_value_json": {val_key: val},
                        "extracted_text": ln[:1800],
                        "interpretation_note": (
                            f"Parser summary: {desc} = {val}. Confirm against official bylaw."
                        ),
                        "provenance_status": "verified_rule_text",
                    }
                )

        if not matched_line and (
            "zoning" in ln.lower()
            or "land use" in ln.lower()
            or "approval" in ln.lower()
            or "wetland" in ln.lower()
        ):
            cat = "approval_process" if "approval" in ln.lower() else "land_use_restriction"
            findings.append(
                {
                    "section_citation": current_section,
                    "rule_category": cat,
                    "extracted_value_json": {"qualitative": True},
                    "extracted_text": ln[:1800],
                    "interpretation_note": (
                        "Qualitative provision flagged for human planner/legal review."
                    ),
                    "provenance_status": "ai_interpretation",
                }
            )

    return findings


def _recompute_rule_conflicts(session: Session, project_id: str) -> None:
    """Detect conflicting numeric rule extractions across uploaded sources in a project."""
    all_rules = list(
        session.exec(select(ExtractedRule).where(ExtractedRule.project_id == project_id)).all()
    )
    by_cat: dict[str, list[ExtractedRule]] = {}
    for r in all_rules:
        if r.provenance_status == "conflicting_source":
            # Restore pre-conflict baseline status before checking
            r.provenance_status = (
                "ai_interpretation"
                if r.rule_category in {"land_use_restriction", "approval_process"}
                else "verified_rule_text"
            )
            r.conflict_details = None
        by_cat.setdefault(r.rule_category, []).append(r)

    for cat, group in by_cat.items():
        if cat in {"land_use_restriction", "approval_process"} or len(group) < 2:
            continue
        distinct_vals: list[tuple[ExtractedRule, float]] = []
        for r in group:
            nums = [v for v in r.extracted_value_json.values() if isinstance(v, (int, float))]
            if nums:
                distinct_vals.append((r, float(nums[0])))
        unique_nums = {round(v, 3) for _, v in distinct_vals}
        if len(unique_nums) > 1:
            summary = f"Conflicting values extracted for {cat}: {sorted(unique_nums)}"
            for r, _ in distinct_vals:
                r.provenance_status = "conflicting_source"
                r.conflict_details = summary
                session.add(r)


def register_and_extract_rule_source(
    session: Session,
    *,
    project_id: str,
    current_user: User,
    payload: RuleSourceCreate,
) -> RulesOverviewResponse:
    """Store regulation source text privately, cite sections & detect conflicts."""
    storage_key, checksum, _ = save_private_bytes(
        project_id=project_id,
        subdir="rules",
        original_filename="regulation_source.txt",
        content=payload.raw_text.encode("utf-8"),
        allowed_extensions={".txt"},
        max_bytes=5 * 1024 * 1024,
    )

    source = RuleSource(
        project_id=project_id,
        jurisdiction=payload.jurisdiction.strip(),
        title=payload.title.strip(),
        authority=payload.authority.strip(),
        publication_date=payload.publication_date,
        effective_date=payload.effective_date,
        source_reference=payload.source_reference.strip(),
        raw_text=payload.raw_text,
        storage_key=storage_key,
        checksum=checksum,
        created_by=current_user.id,
    )
    session.add(source)
    session.flush()

    clauses = _extract_clauses_from_text(payload.raw_text)
    if not clauses:
        session.add(
            ExtractedRule(
                project_id=project_id,
                rule_source_id=source.id,
                section_citation="Document Full Text",
                rule_category="unparsed_source",
                extracted_value_json={},
                extracted_text=payload.raw_text[:500],
                interpretation_note=(
                    "No explicit numeric plot/road/setback limits found in uploaded text."
                ),
                provenance_status="missing_source",
            )
        )
    else:
        for cl in clauses:
            session.add(
                ExtractedRule(
                    project_id=project_id,
                    rule_source_id=source.id,
                    section_citation=cl["section_citation"],
                    rule_category=cl["rule_category"],
                    extracted_value_json=cl["extracted_value_json"],
                    extracted_text=cl["extracted_text"],
                    interpretation_note=cl["interpretation_note"],
                    provenance_status=cl["provenance_status"],
                )
            )
    session.flush()

    _recompute_rule_conflicts(session, project_id)
    record_audit_event(
        session,
        project_id=project_id,
        actor_id=current_user.id,
        event_type="rule_source.uploaded",
        object_type="rule_source",
        object_id=source.id,
        after={
            "jurisdiction": source.jurisdiction,
            "title": source.title,
            "extracted_count": len(clauses),
        },
    )
    session.commit()
    return build_rules_overview(session, project_id=project_id)


def build_rules_overview(session: Session, *, project_id: str) -> RulesOverviewResponse:
    """Assemble sourced regulations, cited clauses, conflicts, and missing categories."""
    sources = list(
        session.exec(
            select(RuleSource)
            .where(RuleSource.project_id == project_id)
            .order_by(RuleSource.created_at.desc())
        ).all()
    )
    source_map = {s.id: s for s in sources}
    rules = list(
        session.exec(
            select(ExtractedRule)
            .where(ExtractedRule.project_id == project_id)
            .order_by(ExtractedRule.created_at.asc())
        ).all()
    )
    present_cats = {r.rule_category for r in rules}
    missing = [cat for cat in CORE_RULE_CATEGORIES if cat not in present_cats]
    conflicts_count = sum(1 for r in rules if r.provenance_status == "conflicting_source")

    return RulesOverviewResponse(
        project_id=project_id,
        sources=[
            RuleSourceRead(
                id=s.id,
                project_id=s.project_id,
                jurisdiction=s.jurisdiction,
                title=s.title,
                authority=s.authority,
                publication_date=s.publication_date,
                effective_date=s.effective_date,
                source_reference=s.source_reference,
                checksum=s.checksum,
                created_at=s.created_at,
            )
            for s in sources
        ],
        rules=[
            ExtractedRuleRead(
                id=r.id,
                project_id=r.project_id,
                rule_source_id=r.rule_source_id,
                source_title=source_map[r.rule_source_id].title
                if r.rule_source_id in source_map
                else "Unknown source",
                jurisdiction=source_map[r.rule_source_id].jurisdiction
                if r.rule_source_id in source_map
                else "",
                effective_date=source_map[r.rule_source_id].effective_date
                if r.rule_source_id in source_map
                else None,
                section_citation=r.section_citation,
                rule_category=r.rule_category,
                extracted_value_json=r.extracted_value_json,
                extracted_text=r.extracted_text,
                interpretation_note=r.interpretation_note,
                provenance_status=r.provenance_status,
                conflict_details=r.conflict_details,
                applied_constraint_id=r.applied_constraint_id,
                created_at=r.created_at,
            )
            for r in rules
        ],
        missing_categories=missing,
        conflicts_detected=conflicts_count,
        statutory_disclaimer=STATUTORY_DISCLAIMER,
    )


def promote_rule_to_constraint(
    session: Session,
    *,
    rule: ExtractedRule,
    current_user: User,
) -> LayoutConstraintRead:
    """Explicitly promote an extracted numeric rule into a project LayoutConstraint."""
    if rule.provenance_status == "conflicting_source":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Rule has conflicting sources ({rule.conflict_details}). "
                "Resolve the conflict or add a manual constraint explicitly."
            ),
        )
    cat_map = {
        "min_plot_area_sqm": "min_plot_area_sqm",
        "min_plot_frontage_m": "min_plot_frontage_m",
        "min_road_width_m": "shared_road_reserve",
    }
    constraint_type = cat_map.get(rule.rule_category)
    if constraint_type is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Category '{rule.rule_category}' requires human interpretation and cannot be "
                "auto-applied as a strict geometry constraint."
            ),
        )

    params = dict(rule.extracted_value_json)
    if constraint_type == "shared_road_reserve" and "min_road_width_m" in params:
        params["width_m"] = params["min_road_width_m"]

    src = session.get(RuleSource, rule.rule_source_id)
    params["cited_source"] = f"{src.title if src else 'Rule'} — {rule.section_citation}"
    params["effective_date"] = src.effective_date if src else None

    constraint = LayoutConstraint(
        project_id=rule.project_id,
        type=constraint_type,
        parameters_json=params,
        source=ConstraintSource.RULE_DOCUMENT,
        severity=ConstraintSeverity.HARD,
        enabled=True,
        created_by=current_user.id,
    )
    session.add(constraint)
    session.flush()

    rule.applied_constraint_id = constraint.id
    session.add(rule)

    record_audit_event(
        session,
        project_id=rule.project_id,
        actor_id=current_user.id,
        event_type="rule.promoted_to_constraint",
        object_type="layout_constraint",
        object_id=constraint.id,
        after={
            "rule_id": rule.id,
            "section_citation": rule.section_citation,
            "type": constraint.type,
        },
    )
    session.commit()
    session.refresh(constraint)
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
