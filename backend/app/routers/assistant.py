"""Project-scoped grounded AI assistant endpoints and explicit action confirmation."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select

from app.core.security import get_current_user, require_project_access
from app.db.session import get_session
from app.models.ai import AiAction, AiConversation, AiMessage
from app.models.user import User
from app.schemas.ai import (
    AiActionConfirmRequest,
    AiActionConfirmResponse,
    AiActionRead,
    AiMessageRead,
    AssistantHistoryResponse,
    AssistantMessageCreate,
    AssistantTurnResponse,
)
from app.services.assistant import confirm_or_reject_ai_action, handle_assistant_message

router = APIRouter(tags=["assistant"])


def _to_message_read(msg: AiMessage) -> AiMessageRead:
    return AiMessageRead(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,
        intent=msg.intent,
        content=msg.content,
        tool_trace=msg.tool_trace,
        created_at=msg.created_at,
    )


def _to_action_read(action: AiAction) -> AiActionRead:
    return AiActionRead(
        id=action.id,
        project_id=action.project_id,
        conversation_id=action.conversation_id,
        requester_id=action.requester_id,
        action_type=action.action_type,
        payload_json=action.payload_json,
        status=action.status,
        confirmation=action.confirmation,
        result_ref=action.result_ref,
        created_at=action.created_at,
        updated_at=action.updated_at,
    )


@router.post(
    "/projects/{project_id}/assistant/messages",
    response_model=AssistantTurnResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_assistant_message(
    project_id: str,
    payload: AssistantMessageCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> AssistantTurnResponse:
    """Send a prompt to the project-scoped AI assistant and receive grounded output."""
    project, _ = require_project_access(session, project_id, current_user)
    conversation, user_msg, assistant_msg, pending_action = handle_assistant_message(
        session,
        project=project,
        current_user=current_user,
        content=payload.content,
        source_layout_id=payload.source_layout_id,
        preferred_language=payload.language,
    )
    return AssistantTurnResponse(
        conversation_id=conversation.id,
        user_message=_to_message_read(user_msg),
        assistant_message=_to_message_read(assistant_msg),
        pending_action=_to_action_read(pending_action) if pending_action else None,
    )


@router.get(
    "/projects/{project_id}/assistant/messages",
    response_model=AssistantHistoryResponse,
)
def get_assistant_history(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> AssistantHistoryResponse:
    """List the caller's project-scoped AI conversation history and proposed actions."""
    require_project_access(session, project_id, current_user)
    conversation = session.exec(
        select(AiConversation).where(
            AiConversation.project_id == project_id,
            AiConversation.user_id == current_user.id,
        )
    ).first()
    if conversation is None:
        return AssistantHistoryResponse(conversation_id=None, messages=[], actions=[])

    messages = session.exec(
        select(AiMessage)
        .where(AiMessage.conversation_id == conversation.id)
        .order_by(AiMessage.created_at.asc())
    ).all()
    actions = session.exec(
        select(AiAction)
        .where(AiAction.conversation_id == conversation.id)
        .order_by(AiAction.created_at.desc())
    ).all()
    return AssistantHistoryResponse(
        conversation_id=conversation.id,
        messages=[_to_message_read(m) for m in messages],
        actions=[_to_action_read(a) for a in actions],
    )


@router.post("/ai-actions/{action_id}/confirm", response_model=AiActionConfirmResponse)
def confirm_ai_action(
    action_id: str,
    payload: AiActionConfirmRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> AiActionConfirmResponse:
    """Explicitly confirm (execute) or reject a structured AI action proposal."""
    action = session.get(AiAction, action_id)
    if action is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI action not found.")

    updated_action, message = confirm_or_reject_ai_action(
        session,
        action=action,
        current_user=current_user,
        decision=payload.decision,
        note=payload.note,
    )
    return AiActionConfirmResponse(
        action=_to_action_read(updated_action),
        message=message,
    )
