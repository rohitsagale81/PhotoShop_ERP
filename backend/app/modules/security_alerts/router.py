"""Super Admin routes for Security Alerts (/api/v1/admin/alerts/*)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, EmailStr
from pydantic.alias_generators import to_camel
from sqlalchemy import func, select, update

from app.core.audit import write_audit_log
from app.core.deps import (
    SuperAdminPrincipal,
    get_client_ip,
    get_current_super_admin,
    get_user_agent,
)
from app.core.exceptions import NotFoundError, build_success_envelope
from app.core.security_alerts import hash_security_key
from app.db.base import utcnow
from app.db.models import LoginLockout, SecurityAlert, SuperAdmin, User
from app.db.session import control_plane_session

admin_alerts_router = APIRouter(prefix="/admin/alerts", tags=["Security Alerts (Super Admin)"])


class AdminUnlockLoginRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        alias_generator=to_camel,
        populate_by_name=True,
        str_strip_whitespace=True,
    )

    audience: Literal["STUDIO_OWNER", "SUPER_ADMIN"] = "STUDIO_OWNER"
    email: EmailStr


def _serialize_alert(row: SecurityAlert) -> dict:
    return {
        "id": row.id,
        "alertType": row.alert_type,
        "severity": row.severity,
        "status": row.status,
        "audience": row.audience,
        "actorId": row.actor_id,
        "tenantId": row.tenant_id,
        "summary": row.summary,
        "details": row.details_json,
        "acknowledgedByAdminId": row.acknowledged_by_admin_id,
        "acknowledgedAt": row.acknowledged_at.isoformat() if row.acknowledged_at else None,
        "resolvedAt": row.resolved_at.isoformat() if row.resolved_at else None,
        "createdAt": row.created_at.isoformat() if row.created_at else None,
    }


def _alert_counts(session) -> dict[str, int]:
    status_rows = session.execute(
        select(SecurityAlert.status, func.count(SecurityAlert.id)).group_by(SecurityAlert.status)
    ).all()
    counts = {str(k): int(v) for k, v in status_rows}
    critical_open = int(
        session.execute(
            select(func.count(SecurityAlert.id)).where(
                SecurityAlert.status == "open",
                SecurityAlert.severity == "critical",
            )
        ).scalar_one()
    )
    return {
        "open": counts.get("open", 0),
        "acknowledged": counts.get("acknowledged", 0),
        "resolved": counts.get("resolved", 0),
        "criticalOpen": critical_open,
    }


@admin_alerts_router.get("/unread-count")
def get_unread_alert_count(
    request: Request,
    _admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    with control_plane_session(reason="admin_alerts_unread_count", auto_commit=False) as s:
        return build_success_envelope(_alert_counts(s), request)


@admin_alerts_router.get("")
def list_security_alerts(
    request: Request,
    _admin: SuperAdminPrincipal = Depends(get_current_super_admin),
    status_filter: str = Query(
        default="all", alias="status", pattern=r"^(open|acknowledged|resolved|all)$"
    ),
    alert_type: str = Query(
        default="all",
        alias="alertType",
        pattern=r"^(login_lockout|token_reuse|spoofing_attempt|rate_limit_spike|all)$",
    ),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    with control_plane_session(reason="admin_alerts_list", auto_commit=False) as s:
        stmt = select(SecurityAlert)
        if status_filter != "all":
            stmt = stmt.where(SecurityAlert.status == status_filter)
        if alert_type != "all":
            stmt = stmt.where(SecurityAlert.alert_type == alert_type)
        total = int(s.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
        rows = (
            s.execute(
                stmt.order_by(SecurityAlert.created_at.desc()).limit(limit).offset(offset)
            )
            .scalars()
            .all()
        )
        return build_success_envelope(
            {
                "items": [_serialize_alert(r) for r in rows],
                "total": total,
                "limit": limit,
                "offset": offset,
                "counts": _alert_counts(s),
            },
            request,
        )


@admin_alerts_router.post("/{alert_id}/acknowledge")
def acknowledge_alert(
    alert_id: str,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    with control_plane_session(reason="admin_alerts_acknowledge", auto_commit=True) as s:
        row = s.get(SecurityAlert, alert_id)
        if row is None:
            raise NotFoundError("Security alert not found.")
        if row.status == "open":
            row.status = "acknowledged"
            row.acknowledged_by_admin_id = admin.admin_id
            row.acknowledged_at = utcnow()
        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin.admin_id,
            action="security_alert.acknowledged",
            resource_type="security_alert",
            resource_id=row.id,
            outcome="SUCCESS",
            request_id=getattr(request.state, "request_id", None),
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
        )
        return build_success_envelope(_serialize_alert(row), request)


@admin_alerts_router.post("/{alert_id}/resolve")
def resolve_alert(
    alert_id: str,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    with control_plane_session(reason="admin_alerts_resolve", auto_commit=True) as s:
        row = s.get(SecurityAlert, alert_id)
        if row is None:
            raise NotFoundError("Security alert not found.")
        now = utcnow()
        row.status = "resolved"
        if row.acknowledged_by_admin_id is None:
            row.acknowledged_by_admin_id = admin.admin_id
            row.acknowledged_at = now
        row.resolved_at = now
        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin.admin_id,
            action="security_alert.resolved",
            resource_type="security_alert",
            resource_id=row.id,
            outcome="SUCCESS",
            request_id=getattr(request.state, "request_id", None),
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
        )
        return build_success_envelope(_serialize_alert(row), request)


@admin_alerts_router.post("/unlock-login")
def unlock_login(
    payload: AdminUnlockLoginRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    """Explicit Super Admin unlock clearing login_lockouts and account lockout timers."""
    normalized_email = payload.email.lower().strip()
    p_hash = hash_security_key(normalized_email)

    with control_plane_session(reason="admin_unlock_login", auto_commit=True) as s:
        res = s.execute(
            update(LoginLockout)
            .where(
                LoginLockout.audience == payload.audience,
                LoginLockout.principal_hash == p_hash,
            )
            .values(failed_attempts=0, locked_until=None, lockout_count=0, updated_at=utcnow())
        )
        cleared_rows = int(res.rowcount or 0)
        if payload.audience == "STUDIO_OWNER":
            user = s.execute(select(User).where(User.email == normalized_email)).scalar_one_or_none()
            if user is not None:
                user.failed_login_attempts = 0
                user.locked_until = None
        else:
            target = s.execute(
                select(SuperAdmin).where(SuperAdmin.email == normalized_email)
            ).scalar_one_or_none()
            if target is not None:
                target.failed_login_attempts = 0
                target.locked_until = None

        write_audit_log(
            s,
            actor_type="SUPER_ADMIN",
            actor_id=admin.admin_id,
            action="security.login_unlocked",
            resource_type="login_lockout",
            outcome="SUCCESS",
            after={"audience": payload.audience, "principalHash": p_hash, "clearedRows": cleared_rows},
            request_id=getattr(request.state, "request_id", None),
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
        )
        return build_success_envelope(
            {"unlocked": True, "audience": payload.audience, "clearedLockouts": cleared_rows},
            request,
        )
