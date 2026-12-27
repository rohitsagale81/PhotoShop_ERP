"""Public landing page RAG chatbot routes & Super Admin curation routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status

from app.core.config import get_settings
from app.core.deps import (
    SuperAdminPrincipal,
    get_client_ip,
    get_current_super_admin,
    get_user_agent,
)
from app.core.exceptions import RateLimitError, build_success_envelope
from app.modules.chatbot import service
from app.modules.chatbot.safety import chat_rate_limiter
from app.modules.chatbot.schemas import (
    AdminDocCreateRequest,
    AdminLearningApproveRequest,
    AdminLearningRejectRequest,
    ChatAskRequest,
    ChatFeedbackRequest,
    ChatSessionCreateRequest,
)

public_chat_router = APIRouter(prefix="/public/chat", tags=["Public RAG Chatbot"])
admin_chatbot_router = APIRouter(prefix="/admin/chatbot", tags=["Chatbot Curation (Super Admin)"])


def _enforce_rate_limit(request: Request, *, bucket: str, limit: int) -> None:
    ip = get_client_ip(request) or "unknown"
    settings = get_settings()
    if not chat_rate_limiter.allow(
        f"{bucket}:{ip}",
        limit=limit,
        window_seconds=60,
        redis_url=settings.REDIS_URL,
    ):
        raise RateLimitError(retry_after=60)


@public_chat_router.post("/session", status_code=status.HTTP_201_CREATED)
def create_chat_session(
    payload: ChatSessionCreateRequest,
    request: Request,
) -> dict:
    """Create or resume an anonymous public visitor session (hashed token stored only)."""
    settings = get_settings()
    _enforce_rate_limit(
        request,
        bucket="chat_session",
        limit=settings.CHATBOT_SESSION_RATE_LIMIT_PER_MIN,
    )
    data = service.create_or_resume_session(payload)
    return build_success_envelope(data, request)


@public_chat_router.post("/ask")
def ask_chatbot(
    payload: ChatAskRequest,
    request: Request,
) -> dict:
    """Run grounded RAG retrieval (+ optional configured LLM) and return cited answer."""
    settings = get_settings()
    _enforce_rate_limit(
        request,
        bucket="chat_ask",
        limit=settings.CHATBOT_RATE_LIMIT_PER_MIN,
    )
    data = service.ask_public_chatbot(payload)
    return build_success_envelope(data, request)


@public_chat_router.post("/feedback")
def chat_feedback(
    payload: ChatFeedbackRequest,
    request: Request,
) -> dict:
    """Record thumbs up/down feedback on an assistant reply."""
    settings = get_settings()
    _enforce_rate_limit(
        request,
        bucket="chat_feedback",
        limit=settings.CHATBOT_RATE_LIMIT_PER_MIN,
    )
    data = service.submit_feedback(payload)
    return build_success_envelope(data, request)


# ------------------------------------------------------------------------------
# Super Admin Curation Queue (`SUPER_ADMIN` JWT + `photostudio-admin` audience)
# ------------------------------------------------------------------------------


@admin_chatbot_router.get("/learning-queue")
def admin_list_learning_queue(
    request: Request,
    _admin: SuperAdminPrincipal = Depends(get_current_super_admin),
    status_filter: str = Query(
        default="all",
        alias="status",
        pattern=r"^(pending_review|approved|rejected|all)$",
    ),
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    data = service.admin_list_learning_queue(
        status_filter=status_filter, q=q, limit=limit, offset=offset
    )
    return build_success_envelope(data, request)


@admin_chatbot_router.post("/learning-queue/{item_id}/approve")
def admin_approve_learning_item(
    item_id: str,
    payload: AdminLearningApproveRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    """Approve & promote a Q&A item into chatbot_knowledge_docs + indexed chatbot_chunks."""
    data = service.admin_approve_learning_item(
        admin_id=admin.admin_id,
        item_id=item_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@admin_chatbot_router.post("/learning-queue/{item_id}/reject")
def admin_reject_learning_item(
    item_id: str,
    payload: AdminLearningRejectRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    data = service.admin_reject_learning_item(
        admin_id=admin.admin_id,
        item_id=item_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@admin_chatbot_router.get("/docs")
def admin_list_docs(
    request: Request,
    _admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    return build_success_envelope(service.admin_list_docs(), request)


@admin_chatbot_router.post("/docs", status_code=status.HTTP_201_CREATED)
def admin_create_doc(
    payload: AdminDocCreateRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    data = service.admin_create_doc(
        admin_id=admin.admin_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@admin_chatbot_router.post("/reindex")
def admin_reindex_docs(
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    """Seed any missing MVP docs and rebuild embeddings/chunks for all active knowledge docs."""
    data = service.admin_reindex_all_docs(
        admin_id=admin.admin_id,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)
