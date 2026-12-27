"""Pydantic v2 DTOs for STUDIO_OWNER SaaS subscription self-service endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.modules.auth.schemas import CamelBaseModel


class SubscriptionChangeRequest(CamelBaseModel):
    """Upgrade or renewal request payload (manual pilot or future gateway checkout)."""

    plan_id: str = Field(min_length=36, max_length=36)
    request_type: Literal["upgrade", "renewal"] = "upgrade"
    notes: str | None = Field(default=None, max_length=500)
