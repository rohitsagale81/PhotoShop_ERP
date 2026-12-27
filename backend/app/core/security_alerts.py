"""Safe, redacted writer for Admin Panel `security_alerts` notifications."""

from __future__ import annotations

import hashlib
import logging
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.core.audit import redact_payload
from app.db.base import new_uuid, utcnow
from app.db.models import SecurityAlert
from app.db.session import control_plane_session

logger = logging.getLogger("photostudio.security_alerts")

AlertType = Literal["login_lockout", "token_reuse", "spoofing_attempt", "rate_limit_spike"]
AlertSeverity = Literal["medium", "high", "critical"]


def hash_security_key(value: str | None) -> str:
    """Return SHA-256 hex hash of normalized email/IP so alerts never expose raw PII."""
    normalized = (value or "unknown").strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def record_security_alert(
    session: Session,
    *,
    alert_type: AlertType,
    severity: AlertSeverity,
    summary: str,
    audience: str | None = None,
    actor_id: str | None = None,
    tenant_id: str | None = None,
    principal_identifier: str | None = None,
    ip_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> SecurityAlert:
    """Insert a redacted SecurityAlert inside an active control-plane session."""
    safe_details = redact_payload(details) if details else None
    alert = SecurityAlert(
        id=new_uuid(),
        alert_type=alert_type,
        severity=severity,
        status="open",
        audience=audience,
        actor_id=actor_id,
        tenant_id=tenant_id,
        principal_hash=hash_security_key(principal_identifier) if principal_identifier else None,
        ip_hash=hash_security_key(ip_address) if ip_address else None,
        summary=summary[:300],
        details_json=safe_details,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    session.add(alert)
    return alert


def emit_security_alert_safe(
    *,
    alert_type: AlertType,
    severity: AlertSeverity,
    summary: str,
    audience: str | None = None,
    actor_id: str | None = None,
    tenant_id: str | None = None,
    principal_identifier: str | None = None,
    ip_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Best-effort committed alert emitter (never breaks the caller's HTTP response)."""
    try:
        with control_plane_session(reason=f"security_alert_{alert_type}", auto_commit=True) as s:
            record_security_alert(
                s,
                alert_type=alert_type,
                severity=severity,
                summary=summary,
                audience=audience,
                actor_id=actor_id,
                tenant_id=tenant_id,
                principal_identifier=principal_identifier,
                ip_address=ip_address,
                details=details,
            )
    except Exception as exc:
        logger.warning(
            "Failed to persist security alert [%s]: %s", alert_type, exc.__class__.__name__
        )
