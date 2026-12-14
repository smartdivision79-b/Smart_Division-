"""Pydantic schemas for grounded AI assistant conversations and action confirmation."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.models.enums import AiActionStatus, AiIntent


class AssistantMessageCreate(BaseModel):
    """Send a user message to the project-scoped AI assistant."""

    content: str = Field(min_length=1, max_length=2000)
    source_layout_id: str | None = Field(default=None, max_length=36)
    language: str | None = Field(default=None, max_length=16)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Assistant prompt cannot be blank.")
        return cleaned


class AiMessageRead(BaseModel):
    """Single conversation turn stored with intent and provenance tool trace."""

    id: str
    conversation_id: str
    role: str
    intent: AiIntent
    content: str
    tool_trace: dict[str, Any]
    created_at: datetime


class AiActionRead(BaseModel):
    """Structured AI action proposal with confirmation and execution status."""

    id: str
    project_id: str
    conversation_id: str | None
    requester_id: str
    action_type: str
    payload_json: dict[str, Any]
    status: AiActionStatus
    confirmation: dict[str, Any] | None
    result_ref: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class AssistantTurnResponse(BaseModel):
    """Assistant response returned for one user prompt."""

    conversation_id: str
    user_message: AiMessageRead
    assistant_message: AiMessageRead
    pending_action: AiActionRead | None = None


class AssistantHistoryResponse(BaseModel):
    """Project- and user-scoped assistant conversation history plus action proposals."""

    conversation_id: str | None
    messages: list[AiMessageRead]
    actions: list[AiActionRead]


class AiActionConfirmRequest(BaseModel):
    """Explicit confirm/reject decision for a pending structured AI action."""

    decision: Literal["confirm", "reject"]
    note: str = Field(default="", max_length=500)


class AiActionConfirmResponse(BaseModel):
    """Result returned after confirming or rejecting an AI action proposal."""

    action: AiActionRead
    message: str
