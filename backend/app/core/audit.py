"""Append-only audit log writer with strict secret & PII redaction."""

from __future__ import annotations

import re
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.db.base import new_uuid, utcnow
from app.db.models import AuditLog

ActorType = Literal["STUDIO_OWNER", "SUPER_ADMIN", "SYSTEM", "WEBHOOK"]
OutcomeType = Literal["SUCCESS", "FAILURE", "DENIED"]

_SENSITIVE_KEY_PATTERN = re.compile(
    r"(password|passwd|secret|token|authorization|cookie|csrf|signature|"
    r"api[_-]?key|private[_-]?key|mfa|recovery|card[_-]?num|cvv|pan|"
    r"bank[_-]?account(?!_masked)|hash)",
    re.IGNORECASE,
)

_PII_PARTIAL_MASK_KEYS = frozenset(
    {
        "email",
        "phone",
        "phone_e164",
        "phoneE164",
        "alt_phone_e164",
        "altPhoneE164",
        "gstin",
        "upi_id",
        "upiId",
    }
)


def _mask_pii_value(value: str) -> str:
    """Redact middle characters while preserving minimal troubleshooting signal."""
    if "@" in value:
        local, _, domain = value.partition("@")
        prefix = local[:2] if len(local) >= 2 else local[:1]
        return f"{prefix}***@{domain}"
    if len(value) <= 4:
        return "***"
    return f"{value[:2]}***{value[-2:]}"


def redact_payload(data: Any) -> Any:
    """Recursively redact secrets and partially mask PII before writing audit JSON."""
    if data is None:
        return None
    if isinstance(data, dict):
        cleaned: dict[str, Any] = {}
        for key, value in data.items():
            key_str = str(key)
            if _SENSITIVE_KEY_PATTERN.search(key_str):
                cleaned[key_str] = "[REDACTED]"
            elif key_str in _PII_PARTIAL_MASK_KEYS and isinstance(value, str):
                cleaned[key_str] = _mask_pii_value(value)
            else:
                cleaned[key_str] = redact_payload(value)
        return cleaned
    if isinstance(data, (list, tuple)):
        return [redact_payload(item) for item in data]
    if isinstance(data, (str, int, float, bool)):
        return data
    return str(data)


def write_audit_log(
    session: Session,
    *,
    actor_type: ActorType,
    action: str,
    resource_type: str,
    outcome: OutcomeType,
    actor_id: str | None = None,
    tenant_id: str | None = None,
    resource_id: str | None = None,
    reason: str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuditLog:
    """Append an immutable redacted record to `audit_logs` within the caller's transaction."""
    record = AuditLog(
        id=new_uuid(),
        occurred_at=utcnow(),
        actor_type=actor_type,
        actor_id=actor_id,
        tenant_id=tenant_id,
        action=action[:100],
        resource_type=resource_type[:60],
        resource_id=str(resource_id)[:64] if resource_id is not None else None,
        outcome=outcome,
        reason=reason[:500] if reason is not None else None,
        before_redacted_json=redact_payload(before),
        after_redacted_json=redact_payload(after),
        request_id=request_id[:80] if request_id is not None else None,
        ip_address=ip_address[:45] if ip_address is not None else None,
        user_agent=user_agent[:512] if user_agent is not None else None,
    )
    session.add(record)
    return record
