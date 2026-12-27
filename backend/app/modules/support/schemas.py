"""Strict Pydantic v2 DTOs for Support Desk tickets & messages."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.modules.auth.schemas import CamelBaseModel

TicketModuleArea = Literal[
    "dashboard",
    "bookings",
    "orders",
    "invoices",
    "payments",
    "expenses",
    "subscriptions",
    "settings",
    "other",
]
TicketPriority = Literal["low", "medium", "high", "urgent"]
TicketStatus = Literal["open", "in_progress", "waiting_owner", "resolved", "closed"]


class TicketCreateRequest(CamelBaseModel):
    subject: str = Field(min_length=4, max_length=200)
    module_area: TicketModuleArea = "other"
    priority: TicketPriority = "medium"
    message: str = Field(min_length=5, max_length=4000)


class TicketMessageCreateRequest(CamelBaseModel):
    body: str = Field(min_length=1, max_length=4000)
    next_status: TicketStatus | None = None


class OwnerTicketStatusRequest(CamelBaseModel):
    status: Literal["open", "closed"]


class AdminTicketUpdateRequest(CamelBaseModel):
    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    assign_to_me: bool = False
    assigned_admin_id: str | None = Field(default=None, min_length=36, max_length=36)
