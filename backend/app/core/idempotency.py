"""Reusable 24-hour idempotency ledger helpers backed by MySQL `idempotency_keys`."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.db.base import new_uuid, utcnow
from app.db.models import IdempotencyKey


@dataclass(frozen=True)
class IdempotencyCheckResult:
    """Result of checking or reserving an idempotency key."""

    is_replay: bool
    record: IdempotencyKey
    cached_status_code: int | None = None
    cached_body: dict[str, Any] | None = None


def compute_request_hash(payload: dict[str, Any]) -> str:
    """Compute canonical SHA-256 hex digest of a request payload."""
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def check_or_reserve_idempotency(
    session: Session,
    *,
    scope: str,
    idempotency_key: str,
    request_hash: str,
    tenant_id: str | None = None,
    ttl_hours: int = 24,
) -> IdempotencyCheckResult:
    """Lookup or insert an idempotency key row (raises 409 on payload hash mismatch)."""
    clean_key = idempotency_key.strip()
    if not clean_key or len(clean_key) > 128:
        raise ConflictError("Invalid Idempotency-Key header length.", code="INVALID_IDEMPOTENCY_KEY")

    scope_key = tenant_id if tenant_id else "PLATFORM"
    existing = session.execute(
        select(IdempotencyKey)
        .where(
            IdempotencyKey.scope == scope,
            IdempotencyKey.tenant_scope_key == scope_key,
            IdempotencyKey.idempotency_key == clean_key,
        )
        .with_for_update()
    ).scalar_one_or_none()

    if existing is not None:
        if existing.request_hash != request_hash:
            raise ConflictError(
                "Idempotency-Key was already used with a different request payload.",
                code="IDEMPOTENCY_KEY_CONFLICT",
            )
        if existing.response_status_code is not None and existing.response_body_json is not None:
            return IdempotencyCheckResult(
                is_replay=True,
                record=existing,
                cached_status_code=existing.response_status_code,
                cached_body=existing.response_body_json,
            )
        raise ConflictError(
            "A request with this Idempotency-Key is already in progress.",
            code="IDEMPOTENCY_IN_PROGRESS",
        )

    now = utcnow()
    row = IdempotencyKey(
        id=new_uuid(),
        tenant_id=tenant_id,
        scope=scope[:60],
        idempotency_key=clean_key,
        request_hash=request_hash,
        created_at=now,
        expires_at=now + timedelta(hours=ttl_hours),
    )
    session.add(row)
    session.flush()
    return IdempotencyCheckResult(is_replay=False, record=row)


def complete_idempotency(
    session: Session,
    record: IdempotencyKey,
    *,
    status_code: int,
    response_body: dict[str, Any],
) -> None:
    """Persist serialized response onto the reserved idempotency row."""
    record.response_status_code = status_code
    record.response_body_json = response_body
    session.flush()
