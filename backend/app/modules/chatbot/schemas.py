"""Strict Pydantic v2 schemas for public RAG chatbot & Super Admin curation APIs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

ChatCategory = Literal["product", "pricing", "gst_fy", "onboarding", "security", "faq"]
ChatLocale = Literal["en", "hi", "mr"]
OpenedVia = Literal["auto_15s_popup", "icon_click"]
HelpfulVote = Literal["up", "down"]
LearningStatus = Literal["pending_review", "approved", "rejected"]


class CamelBase(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        alias_generator=to_camel,
        populate_by_name=True,
        str_strip_whitespace=True,
    )


class ChatSessionCreateRequest(CamelBase):
    started_page: str = Field(default="/", min_length=1, max_length=120)
    opened_via: OpenedVia = "icon_click"
    locale: ChatLocale = "en"
    # Optional resume credentials (verified by SHA-256 hash against chatbot_sessions).
    session_id: str | None = Field(default=None, max_length=36)
    visitor_token: str | None = Field(default=None, max_length=128)


class ChatAskRequest(CamelBase):
    session_id: str = Field(min_length=32, max_length=36)
    visitor_token: str = Field(min_length=20, max_length=128)
    question: str = Field(min_length=2, max_length=600)
    locale: ChatLocale = "en"


class ChatFeedbackRequest(CamelBase):
    session_id: str = Field(min_length=32, max_length=36)
    visitor_token: str = Field(min_length=20, max_length=128)
    message_id: str = Field(min_length=32, max_length=36)
    vote: HelpfulVote


class AdminLearningApproveRequest(CamelBase):
    title: str = Field(min_length=3, max_length=200)
    category: ChatCategory = "faq"
    question_text: str | None = Field(default=None, min_length=3, max_length=600)
    answer_text: str = Field(min_length=10, max_length=4000)


class AdminLearningRejectRequest(CamelBase):
    reason: str | None = Field(default=None, max_length=300)


class AdminDocCreateRequest(CamelBase):
    title: str = Field(min_length=3, max_length=200)
    category: ChatCategory = "faq"
    content_text: str = Field(min_length=15, max_length=8000)
