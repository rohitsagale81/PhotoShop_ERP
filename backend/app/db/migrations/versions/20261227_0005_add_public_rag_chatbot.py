"""Add public landing page RAG chatbot & auto-learning tables (control-plane).

Revision ID: 20261227_0005
Revises: 20261226_0004
Create Date: 2026-12-27 00:40:00+00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "20261227_0005"
down_revision: Union[str, None] = "20261226_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = mysql.CHAR(36, charset="ascii", collation="ascii_bin")
_HASH64 = mysql.CHAR(64, charset="ascii", collation="ascii_bin")
_UTC_DT = mysql.DATETIME(fsp=6)


def upgrade() -> None:
    op.create_table(
        "chatbot_knowledge_docs",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("source_type", sa.String(20), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column("content_hash", _HASH64, nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", _UTC_DT, nullable=False),
        sa.Column("updated_at", _UTC_DT, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_chatbot_knowledge_docs"),
        sa.UniqueConstraint("content_hash", name="uq_chatbot_docs_content_hash"),
        sa.CheckConstraint(
            "category IN ('product', 'pricing', 'gst_fy', 'onboarding', 'security', 'faq')",
            name="ck_chatbot_knowledge_docs_category_valid",
        ),
        sa.CheckConstraint(
            "source_type IN ('docs', 'manual', 'learned_qa')",
            name="ck_chatbot_knowledge_docs_source_type_valid",
        ),
        sa.CheckConstraint("version >= 1", name="ck_chatbot_knowledge_docs_version_pos"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_unicode_ci",
    )
    op.create_index(
        "ix_chatbot_docs_cat_active", "chatbot_knowledge_docs", ["category", "is_active"]
    )

    op.create_table(
        "chatbot_chunks",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("doc_id", _UUID, nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("embedding_json", sa.JSON(), nullable=True),
        sa.Column("created_at", _UTC_DT, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_chatbot_chunks"),
        sa.ForeignKeyConstraint(
            ["doc_id"],
            ["chatbot_knowledge_docs.id"],
            name="fk_chatbot_chunks_doc_id_chatbot_knowledge_docs",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("doc_id", "chunk_index", name="uq_chatbot_chunks_doc_idx"),
        sa.CheckConstraint("chunk_index >= 0", name="ck_chatbot_chunks_chunk_index_nn"),
        sa.CheckConstraint("token_count >= 0", name="ck_chatbot_chunks_token_count_nn"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_unicode_ci",
    )

    op.create_table(
        "chatbot_sessions",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("visitor_token_hash", _HASH64, nullable=False),
        sa.Column("started_page", sa.String(120), nullable=False),
        sa.Column("opened_via", sa.String(30), nullable=False),
        sa.Column("locale", sa.String(10), nullable=False),
        sa.Column("created_at", _UTC_DT, nullable=False),
        sa.Column("last_seen_at", _UTC_DT, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_chatbot_sessions"),
        sa.CheckConstraint(
            "opened_via IN ('auto_15s_popup', 'icon_click')",
            name="ck_chatbot_sessions_opened_via_valid",
        ),
        sa.CheckConstraint(
            "locale IN ('en', 'hi', 'mr')",
            name="ck_chatbot_sessions_locale_valid",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_unicode_ci",
    )
    op.create_index(
        "ix_chatbot_sessions_visitor_hash", "chatbot_sessions", ["visitor_token_hash"]
    )
    op.create_index("ix_chatbot_sessions_last_seen", "chatbot_sessions", ["last_seen_at"])

    op.create_table(
        "chatbot_messages",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("session_id", _UUID, nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("message_text", sa.Text(), nullable=False),
        sa.Column("citations_json", sa.JSON(), nullable=True),
        sa.Column("confidence_score", sa.Numeric(5, 4), nullable=True),
        sa.Column("helpful_vote", sa.String(10), nullable=True),
        sa.Column("created_at", _UTC_DT, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_chatbot_messages"),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["chatbot_sessions.id"],
            name="fk_chatbot_messages_session_id_chatbot_sessions",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_chatbot_messages_role_valid"),
        sa.CheckConstraint(
            "(confidence_score IS NULL) OR (confidence_score >= 0 AND confidence_score <= 1)",
            name="ck_chatbot_messages_confidence_range",
        ),
        sa.CheckConstraint(
            "(helpful_vote IS NULL) OR (helpful_vote IN ('up', 'down'))",
            name="ck_chatbot_messages_helpful_vote_valid",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_unicode_ci",
    )
    op.create_index(
        "ix_chatbot_msgs_session_created", "chatbot_messages", ["session_id", "created_at"]
    )

    op.create_table(
        "chatbot_learning_queue",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("question_text", sa.String(600), nullable=False),
        sa.Column("normalized_hash", _HASH64, nullable=False),
        sa.Column("draft_answer_text", sa.Text(), nullable=True),
        sa.Column("asked_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("promoted_doc_id", _UUID, nullable=True),
        sa.Column("reviewed_by_admin_id", _UUID, nullable=True),
        sa.Column("reviewed_at", _UTC_DT, nullable=True),
        sa.Column("created_at", _UTC_DT, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_chatbot_learning_queue"),
        sa.ForeignKeyConstraint(
            ["promoted_doc_id"],
            ["chatbot_knowledge_docs.id"],
            name="fk_chatbot_learning_queue_promoted_doc_id_chatbot_knowledge_docs",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by_admin_id"],
            ["super_admins.id"],
            name="fk_chatbot_learning_queue_reviewed_by_admin_id_super_admins",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("normalized_hash", name="uq_chatbot_learning_norm_hash"),
        sa.CheckConstraint(
            "status IN ('pending_review', 'approved', 'rejected')",
            name="ck_chatbot_learning_queue_status_valid",
        ),
        sa.CheckConstraint("asked_count >= 1", name="ck_chatbot_learning_queue_asked_count_pos"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_unicode_ci",
    )
    op.create_index(
        "ix_chatbot_learning_status_count", "chatbot_learning_queue", ["status", "asked_count"]
    )


def downgrade() -> None:
    op.drop_index("ix_chatbot_learning_status_count", table_name="chatbot_learning_queue")
    op.drop_table("chatbot_learning_queue")
    op.drop_index("ix_chatbot_msgs_session_created", table_name="chatbot_messages")
    op.drop_table("chatbot_messages")
    op.drop_index("ix_chatbot_sessions_last_seen", table_name="chatbot_sessions")
    op.drop_index("ix_chatbot_sessions_visitor_hash", table_name="chatbot_sessions")
    op.drop_table("chatbot_sessions")
    op.drop_table("chatbot_chunks")
    op.drop_index("ix_chatbot_docs_cat_active", table_name="chatbot_knowledge_docs")
    op.drop_table("chatbot_knowledge_docs")
