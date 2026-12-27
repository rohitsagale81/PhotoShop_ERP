"""Service layer for public RAG chatbot sessions, Q&A, feedback & Super Admin curation."""

from __future__ import annotations

import hmac
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    UnauthenticatedError,
)
from app.core.security import generate_opaque_token
from app.db.base import new_uuid, utcnow
from app.db.models import (
    ChatbotChunk,
    ChatbotKnowledgeDoc,
    ChatbotLearningQueue,
    ChatbotMessage,
    ChatbotSession,
)
from app.db.session import control_plane_session
from app.modules.chatbot import rag
from app.modules.chatbot.knowledge_seed import SEED_KNOWLEDGE_DOCS
from app.modules.chatbot.safety import (
    hash_normalized_question,
    is_prompt_injection,
    redact_pii,
    sanitize_text,
    scrub_assistant_output,
    sha256_hex,
)
from app.modules.chatbot.schemas import (
    AdminDocCreateRequest,
    AdminLearningApproveRequest,
    AdminLearningRejectRequest,
    ChatAskRequest,
    ChatFeedbackRequest,
    ChatSessionCreateRequest,
)


def _index_doc_chunks(session: Session, doc: ChatbotKnowledgeDoc, settings: Settings) -> int:
    """Replace all chunks & embeddings for a knowledge document atomically."""
    session.query(ChatbotChunk).filter(ChatbotChunk.doc_id == doc.id).delete()
    pieces = rag.chunk_text(doc.content_text.strip(), max_chars=520, overlap_chars=80)
    for idx, piece in enumerate(pieces):
        vec = rag.embed_text(f"{doc.title}. {piece}", settings)
        session.add(
            ChatbotChunk(
                id=new_uuid(),
                doc_id=doc.id,
                chunk_index=idx,
                chunk_text=piece,
                token_count=rag.estimate_token_count(piece),
                embedding_json=vec,
            )
        )
    session.flush()
    return len(pieces)


def ensure_knowledge_seeded(session: Session, settings: Settings | None = None) -> int:
    """Idempotently seed MVP docs & chunks from `SEED_KNOWLEDGE_DOCS` if absent."""
    cfg = settings or get_settings()
    inserted = 0
    for item in SEED_KNOWLEDGE_DOCS:
        c_hash = sha256_hex(f"{item['title']}\n{item['category']}\n{item['content_text']}")
        existing = session.execute(
            select(ChatbotKnowledgeDoc).where(ChatbotKnowledgeDoc.content_hash == c_hash)
        ).scalar_one_or_none()
        if existing is not None:
            continue
        doc = ChatbotKnowledgeDoc(
            id=new_uuid(),
            title=item["title"],
            category=item["category"],
            source_type=item["source_type"],
            content_text=item["content_text"],
            content_hash=c_hash,
            is_active=True,
            version=1,
        )
        session.add(doc)
        session.flush()
        _index_doc_chunks(session, doc, cfg)
        inserted += 1
    return inserted


def seed_default_knowledge() -> dict[str, int]:
    """Standalone helper callable from CLI / ops scripts to populate `Studio_Erp`."""
    settings = get_settings()
    with control_plane_session(reason="chatbot_seed_knowledge", auto_commit=True) as session:
        added = ensure_knowledge_seeded(session, settings)
        total_docs = int(session.execute(select(func.count(ChatbotKnowledgeDoc.id))).scalar_one())
        total_chunks = int(session.execute(select(func.count(ChatbotChunk.id))).scalar_one())
        return {"docsAdded": added, "totalDocs": total_docs, "totalChunks": total_chunks}


def _verify_session(session: Session, session_id: str, visitor_token: str) -> ChatbotSession:
    row = session.get(ChatbotSession, session_id)
    if row is None:
        raise UnauthenticatedError("Chat session not found or expired.")
    expected_hash = sha256_hex(visitor_token)
    if not hmac.compare_digest(row.visitor_token_hash, expected_hash):
        raise UnauthenticatedError("Invalid chat session token.")
    return row


def _record_learning_candidate(
    session: Session,
    *,
    raw_question: str,
    draft_answer: str | None,
) -> None:
    """Safely deduplicate & enqueue novel/low-confidence/verified questions (no PII/injections)."""
    if is_prompt_injection(raw_question):
        return
    redacted_q, _ = redact_pii(raw_question)
    redacted_q = sanitize_text(redacted_q, max_len=600)
    if len(redacted_q) < 6:
        return
    # Skip if question became almost purely redaction markers.
    stripped = redacted_q.replace("[REDACTED_EMAIL]", "").replace("[REDACTED_PHONE]", "").replace(
        "[REDACTED_ID]", ""
    ).replace("[REDACTED_PAN]", "").replace("[REDACTED_GSTIN]", "").replace("[REDACTED_CARD]", "").replace(
        "[REDACTED_TOKEN]", ""
    ).strip()
    if len(stripped) < 6:
        return

    norm_hash = hash_normalized_question(redacted_q)
    redacted_draft = sanitize_text(redact_pii(draft_answer)[0], max_len=2000) if draft_answer else None

    existing = session.execute(
        select(ChatbotLearningQueue).where(ChatbotLearningQueue.normalized_hash == norm_hash)
    ).scalar_one_or_none()
    if existing is not None:
        existing.asked_count += 1
        if existing.status == "pending_review" and redacted_draft and not existing.draft_answer_text:
            existing.draft_answer_text = redacted_draft
        return

    session.add(
        ChatbotLearningQueue(
            id=new_uuid(),
            question_text=redacted_q,
            normalized_hash=norm_hash,
            draft_answer_text=redacted_draft,
            asked_count=1,
            status="pending_review",
        )
    )


def create_or_resume_session(payload: ChatSessionCreateRequest) -> dict[str, Any]:
    now = utcnow()
    page = sanitize_text(payload.started_page, max_len=120) or "/"
    if not page.startswith("/"):
        page = "/"

    with control_plane_session(reason="chatbot_create_session", auto_commit=True) as session:
        if payload.session_id and payload.visitor_token:
            existing = session.get(ChatbotSession, payload.session_id)
            if existing is not None and hmac.compare_digest(
                existing.visitor_token_hash, sha256_hex(payload.visitor_token)
            ):
                existing.last_seen_at = now
                existing.locale = payload.locale
                return {
                    "sessionId": existing.id,
                    "visitorToken": payload.visitor_token,
                    "resumed": True,
                    "openedVia": existing.opened_via,
                    "locale": existing.locale,
                }

        raw_token = generate_opaque_token(32)
        row = ChatbotSession(
            id=new_uuid(),
            visitor_token_hash=sha256_hex(raw_token),
            started_page=page,
            opened_via=payload.opened_via,
            locale=payload.locale,
            created_at=now,
            last_seen_at=now,
        )
        session.add(row)
        session.flush()
        return {
            "sessionId": row.id,
            "visitorToken": raw_token,
            "resumed": False,
            "openedVia": row.opened_via,
            "locale": row.locale,
        }


def _retrieve_top_chunks(
    session: Session,
    *,
    query_text: str,
    settings: Settings,
    top_k: int = 4,
) -> list[rag.RetrievedChunk]:
    rows = session.execute(
        select(ChatbotChunk, ChatbotKnowledgeDoc)
        .join(ChatbotKnowledgeDoc, ChatbotChunk.doc_id == ChatbotKnowledgeDoc.id)
        .where(
            ChatbotKnowledgeDoc.is_active.is_(True),
            ChatbotKnowledgeDoc.source_type.in_(("docs", "manual", "learned_qa")),
        )
    ).all()
    if not rows:
        ensure_knowledge_seeded(session, settings)
        rows = session.execute(
            select(ChatbotChunk, ChatbotKnowledgeDoc)
            .join(ChatbotKnowledgeDoc, ChatbotChunk.doc_id == ChatbotKnowledgeDoc.id)
            .where(
                ChatbotKnowledgeDoc.is_active.is_(True),
                ChatbotKnowledgeDoc.source_type.in_(("docs", "manual", "learned_qa")),
            )
        ).all()

    query_vec = rag.embed_text(query_text, settings)
    scored: list[rag.RetrievedChunk] = []
    for chunk, doc in rows:
        score = rag.score_chunk(
            query_text=query_text,
            query_vec=query_vec,
            chunk_text_value=f"{doc.title} {chunk.chunk_text}",
            chunk_vec=chunk.embedding_json if isinstance(chunk.embedding_json, list) else None,
        )
        scored.append(
            rag.RetrievedChunk(
                doc_id=doc.id,
                doc_title=doc.title,
                category=doc.category,
                chunk_id=chunk.id,
                chunk_index=chunk.chunk_index,
                chunk_text=chunk.chunk_text,
                score=score,
            )
        )
    scored.sort(key=lambda item: (-item.score, item.chunk_index))
    return scored[:top_k]


def ask_public_chatbot(payload: ChatAskRequest) -> dict[str, Any]:
    settings = get_settings()
    if not settings.CHATBOT_ENABLED:
        raise BusinessRuleError("The product assistant is currently disabled.")

    clean_q = sanitize_text(payload.question, max_len=600)
    if len(clean_q) < 2:
        raise BusinessRuleError("Please enter a short question (at least 2 characters).")

    now = utcnow()
    with control_plane_session(reason="chatbot_ask", auto_commit=True) as session:
        chat_session = _verify_session(session, payload.session_id, payload.visitor_token)
        chat_session.last_seen_at = now
        chat_session.locale = payload.locale

        # Daily per-session ask cap (prevents unbounded cost/abuse on external LLM keys).
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_asks = int(
            session.execute(
                select(func.count(ChatbotMessage.id)).where(
                    ChatbotMessage.session_id == chat_session.id,
                    ChatbotMessage.role == "user",
                    ChatbotMessage.created_at >= day_start,
                )
            ).scalar_one()
        )
        if today_asks >= settings.CHATBOT_SESSION_DAILY_CAP:
            from app.core.exceptions import RateLimitError

            raise RateLimitError(retry_after=3600)

        redacted_user_q, had_pii = redact_pii(clean_q)
        user_msg = ChatbotMessage(
            id=new_uuid(),
            session_id=chat_session.id,
            role="user",
            message_text=redacted_user_q if had_pii else clean_q,
            created_at=now,
        )
        session.add(user_msg)

        if is_prompt_injection(clean_q):
            refusal = (
                "I can only answer verified questions about PhotoStudio ERP MVP features, "
                "pricing, GST billing, onboarding, and security."
            )
            assistant_msg = ChatbotMessage(
                id=new_uuid(),
                session_id=chat_session.id,
                role="assistant",
                message_text=refusal,
                citations_json=[],
                confidence_score=0.0,
                created_at=now,
            )
            session.add(assistant_msg)
            session.flush()
            return {
                "messageId": assistant_msg.id,
                "sessionId": chat_session.id,
                "answer": refusal,
                "citations": [],
                "confidenceScore": 0.0,
                "grounded": False,
                "locale": payload.locale,
            }

        retrieved = _retrieve_top_chunks(session, query_text=clean_q, settings=settings, top_k=4)
        answer_text, confidence, citations, is_low_conf = rag.synthesize_answer(
            question=clean_q,
            retrieved=retrieved,
            locale=payload.locale,
            settings=settings,
        )
        # Mandatory output firewall scrubber before persisting OR returning any reply.
        answer_text = scrub_assistant_output(answer_text)

        # Record novel or low-confidence questions (PII-redacted, deduplicated by hash).
        if is_low_conf or confidence < 0.45:
            _record_learning_candidate(
                session,
                raw_question=clean_q,
                draft_answer=None if is_low_conf else answer_text,
            )

        assistant_msg = ChatbotMessage(
            id=new_uuid(),
            session_id=chat_session.id,
            role="assistant",
            message_text=answer_text,
            citations_json=citations,
            confidence_score=confidence,
            created_at=now,
        )
        session.add(assistant_msg)
        session.flush()

        return {
            "messageId": assistant_msg.id,
            "sessionId": chat_session.id,
            "answer": answer_text,
            "citations": citations,
            "confidenceScore": confidence,
            "grounded": not is_low_conf and len(citations) > 0,
            "locale": payload.locale,
        }


def submit_feedback(payload: ChatFeedbackRequest) -> dict[str, Any]:
    with control_plane_session(reason="chatbot_feedback", auto_commit=True) as session:
        chat_session = _verify_session(session, payload.session_id, payload.visitor_token)
        chat_session.last_seen_at = utcnow()

        msg = session.get(ChatbotMessage, payload.message_id)
        if msg is None or msg.session_id != chat_session.id or msg.role != "assistant":
            raise NotFoundError("Assistant message not found for this session.")

        msg.helpful_vote = payload.vote

        # Auto-queue positively voted or negatively voted Q&A pairs for Super Admin review.
        prev_user_msg = session.execute(
            select(ChatbotMessage)
            .where(
                ChatbotMessage.session_id == chat_session.id,
                ChatbotMessage.role == "user",
                ChatbotMessage.created_at <= msg.created_at,
            )
            .order_by(ChatbotMessage.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if prev_user_msg is not None:
            _record_learning_candidate(
                session,
                raw_question=prev_user_msg.message_text,
                draft_answer=msg.message_text if payload.vote == "up" else None,
            )

        return {"messageId": msg.id, "vote": msg.helpful_vote, "recorded": True}


# ------------------------------------------------------------------------------
# Super Admin Knowledge & Learning Queue Management
# ------------------------------------------------------------------------------


def _serialize_learning_item(row: ChatbotLearningQueue) -> dict[str, Any]:
    return {
        "id": row.id,
        "questionText": row.question_text,
        "draftAnswerText": row.draft_answer_text,
        "askedCount": row.asked_count,
        "status": row.status,
        "promotedDocId": row.promoted_doc_id,
        "reviewedByAdminId": row.reviewed_by_admin_id,
        "reviewedAt": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "createdAt": row.created_at.isoformat() if row.created_at else None,
    }


def _serialize_doc(doc: ChatbotKnowledgeDoc, chunk_count: int) -> dict[str, Any]:
    return {
        "id": doc.id,
        "title": doc.title,
        "category": doc.category,
        "sourceType": doc.source_type,
        "contentText": doc.content_text,
        "contentHash": doc.content_hash,
        "isActive": doc.is_active,
        "version": doc.version,
        "chunkCount": chunk_count,
        "createdAt": doc.created_at.isoformat() if doc.created_at else None,
        "updatedAt": doc.updated_at.isoformat() if doc.updated_at else None,
    }


def admin_list_learning_queue(
    *,
    status_filter: str = "all",
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    with control_plane_session(reason="admin_chatbot_list_queue", auto_commit=False) as session:
        stmt = select(ChatbotLearningQueue)
        if status_filter != "all":
            stmt = stmt.where(ChatbotLearningQueue.status == status_filter)
        if q and q.strip():
            like = f"%{q.strip()}%"
            stmt = stmt.where(ChatbotLearningQueue.question_text.ilike(like))
        total = int(
            session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
        )
        rows = (
            session.execute(
                stmt.order_by(
                    ChatbotLearningQueue.asked_count.desc(),
                    ChatbotLearningQueue.created_at.desc(),
                )
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return {
            "items": [_serialize_learning_item(r) for r in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }


def admin_approve_learning_item(
    *,
    admin_id: str,
    item_id: str,
    payload: AdminLearningApproveRequest,
    request_id: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> dict[str, Any]:
    settings = get_settings()
    now: datetime = utcnow()
    clean_title = sanitize_text(redact_pii(payload.title)[0], max_len=200)
    clean_q = sanitize_text(redact_pii(payload.question_text or "")[0], max_len=600)
    clean_a = sanitize_text(redact_pii(payload.answer_text)[0], max_len=4000)

    if is_prompt_injection(clean_title) or is_prompt_injection(clean_q) or is_prompt_injection(clean_a):
        raise BusinessRuleError("Approved knowledge cannot contain prompt-injection directives.")

    with control_plane_session(reason="admin_chatbot_approve_learning", auto_commit=True) as session:
        row = session.get(ChatbotLearningQueue, item_id)
        if row is None:
            raise NotFoundError("Learning queue item not found.")
        if row.status == "approved":
            raise ConflictError("Learning item is already approved.", code="ALREADY_APPROVED")

        final_q = clean_q or row.question_text
        content_text = f"Q: {final_q}\nA: {clean_a}"
        c_hash = sha256_hex(f"{clean_title}\n{payload.category}\n{content_text}")

        existing_doc = session.execute(
            select(ChatbotKnowledgeDoc).where(ChatbotKnowledgeDoc.content_hash == c_hash)
        ).scalar_one_or_none()
        if existing_doc is None:
            doc = ChatbotKnowledgeDoc(
                id=new_uuid(),
                title=clean_title,
                category=payload.category,
                source_type="learned_qa",
                content_text=content_text,
                content_hash=c_hash,
                is_active=True,
                version=1,
            )
            session.add(doc)
            session.flush()
            chunks_created = _index_doc_chunks(session, doc, settings)
        else:
            doc = existing_doc
            doc.is_active = True
            doc.version += 1
            chunks_created = _index_doc_chunks(session, doc, settings)

        row.question_text = final_q
        row.draft_answer_text = clean_a
        row.status = "approved"
        row.promoted_doc_id = doc.id
        row.reviewed_by_admin_id = admin_id
        row.reviewed_at = now

        write_audit_log(
            session,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            action="chatbot.learning_approved",
            resource_type="chatbot_learning_queue",
            resource_id=row.id,
            outcome="SUCCESS",
            after={"docId": doc.id, "category": payload.category, "chunksIndexed": chunks_created},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return {
            "learningItem": _serialize_learning_item(row),
            "promotedDoc": _serialize_doc(doc, chunks_created),
        }


def admin_reject_learning_item(
    *,
    admin_id: str,
    item_id: str,
    payload: AdminLearningRejectRequest,
    request_id: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> dict[str, Any]:
    with control_plane_session(reason="admin_chatbot_reject_learning", auto_commit=True) as session:
        row = session.get(ChatbotLearningQueue, item_id)
        if row is None:
            raise NotFoundError("Learning queue item not found.")
        row.status = "rejected"
        row.reviewed_by_admin_id = admin_id
        row.reviewed_at = utcnow()
        write_audit_log(
            session,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            action="chatbot.learning_rejected",
            resource_type="chatbot_learning_queue",
            resource_id=row.id,
            outcome="SUCCESS",
            reason=payload.reason,
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_learning_item(row)


def admin_list_docs() -> dict[str, Any]:
    with control_plane_session(reason="admin_chatbot_list_docs", auto_commit=False) as session:
        docs = (
            session.execute(
                select(ChatbotKnowledgeDoc).order_by(ChatbotKnowledgeDoc.created_at.desc())
            )
            .scalars()
            .all()
        )
        counts = dict(
            session.execute(
                select(ChatbotChunk.doc_id, func.count(ChatbotChunk.id)).group_by(
                    ChatbotChunk.doc_id
                )
            ).all()
        )
        return {
            "items": [_serialize_doc(d, int(counts.get(d.id, 0))) for d in docs],
            "total": len(docs),
        }


def admin_create_doc(
    *,
    admin_id: str,
    payload: AdminDocCreateRequest,
    request_id: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> dict[str, Any]:
    settings = get_settings()
    clean_title = sanitize_text(redact_pii(payload.title)[0], max_len=200)
    clean_text = sanitize_text(redact_pii(payload.content_text)[0], max_len=8000)
    if is_prompt_injection(clean_title) or is_prompt_injection(clean_text):
        raise BusinessRuleError("Knowledge content cannot contain prompt-injection directives.")
    c_hash = sha256_hex(f"{clean_title}\n{payload.category}\n{clean_text}")

    with control_plane_session(reason="admin_chatbot_create_doc", auto_commit=True) as session:
        if (
            session.execute(
                select(ChatbotKnowledgeDoc).where(ChatbotKnowledgeDoc.content_hash == c_hash)
            ).scalar_one_or_none()
            is not None
        ):
            raise ConflictError("Identical knowledge document already exists.", code="DUPLICATE_KEY")
        doc = ChatbotKnowledgeDoc(
            id=new_uuid(),
            title=clean_title,
            category=payload.category,
            source_type="manual",
            content_text=clean_text,
            content_hash=c_hash,
            is_active=True,
            version=1,
        )
        session.add(doc)
        session.flush()
        chunk_count = _index_doc_chunks(session, doc, settings)
        write_audit_log(
            session,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            action="chatbot.doc_created",
            resource_type="chatbot_knowledge_doc",
            resource_id=doc.id,
            outcome="SUCCESS",
            after={"category": doc.category, "chunksIndexed": chunk_count},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_doc(doc, chunk_count)


def admin_reindex_all_docs(
    *,
    admin_id: str,
    request_id: str | None,
    ip_address: str | None,
    user_agent: str | None,
) -> dict[str, Any]:
    settings = get_settings()
    with control_plane_session(reason="admin_chatbot_reindex", auto_commit=True) as session:
        seeded = ensure_knowledge_seeded(session, settings)
        docs = (
            session.execute(
                select(ChatbotKnowledgeDoc).where(ChatbotKnowledgeDoc.is_active.is_(True))
            )
            .scalars()
            .all()
        )
        total_chunks = 0
        for doc in docs:
            total_chunks += _index_doc_chunks(session, doc, settings)
            doc.version += 1

        write_audit_log(
            session,
            actor_type="SUPER_ADMIN",
            actor_id=admin_id,
            action="chatbot.docs_reindexed",
            resource_type="chatbot_knowledge_doc",
            outcome="SUCCESS",
            after={"seededDocs": seeded, "docsReindexed": len(docs), "totalChunks": total_chunks},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return {
            "seededDocs": seeded,
            "docsReindexed": len(docs),
            "totalChunks": total_chunks,
        }
