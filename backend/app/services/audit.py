"""Append-only audit trail recording service."""

from typing import Any

from sqlmodel import Session

from app.models.audit import AuditEvent


def record_audit_event(
    session: Session,
    *,
    actor_id: str,
    event_type: str,
    object_type: str,
    object_id: str,
    project_id: str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> AuditEvent:
    """Append an immutable audit event to the current database transaction."""
    event = AuditEvent(
        project_id=project_id,
        actor_id=actor_id,
        event_type=event_type,
        object_type=object_type,
        object_id=object_id,
        before_json=before,
        after_json=after,
    )
    session.add(event)
    return event
