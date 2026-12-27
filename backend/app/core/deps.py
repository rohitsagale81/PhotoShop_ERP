"""FastAPI dependency injection for auth, RBAC, anti-spoofing, CSRF, and tenant sessions."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from urllib.parse import urlparse

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.config import get_settings
from app.core.exceptions import (
    ForbiddenError,
    TenantSuspendedError,
    UnauthenticatedError,
)
from app.core.security import TokenClaims, constant_time_equals, decode_access_token
from app.core.security_alerts import record_security_alert
from app.db.models import SuperAdmin, Tenant, User
from app.db.session import control_plane_session, tenant_session
from app.modules.subscriptions.guards import (
    EffectiveSubscription,
    enforce_subscription_access,
    load_effective_subscription,
)


@dataclass(frozen=True)
class StudioPrincipal:
    """Verified, DB-backed STUDIO_OWNER identity bound to a single tenant & subscription."""

    user_id: str
    tenant_id: str
    email: str
    full_name: str
    role: str
    session_family_id: str
    token_version: int
    subscription: EffectiveSubscription


@dataclass(frozen=True)
class SuperAdminPrincipal:
    """Verified, DB-backed SUPER_ADMIN identity (zero tenant scope)."""

    admin_id: str
    email: str
    full_name: str
    role: str
    session_family_id: str
    token_version: int


def get_client_ip(request: Request) -> str | None:
    """Return best-effort client IP (note: trust X-Forwarded-For only behind known proxy)."""
    return request.client.host if request.client else None


def get_user_agent(request: Request) -> str | None:
    ua = request.headers.get("User-Agent")
    return ua[:512] if ua else None


def verify_csrf_for_cookie_mutation(request: Request) -> None:
    """Validate Origin (if present), custom header, and double-submit CSRF cookie/header."""
    settings = get_settings()

    # 1. Validate Origin / Referer against exact allowed origins allowlist when present.
    origin = request.headers.get("Origin")
    if origin:
        if origin.rstrip("/") not in {o.rstrip("/") for o in settings.cors_origins_list}:
            raise ForbiddenError("Invalid request origin.", code="CSRF_VALIDATION_FAILED")
    else:
        referer = request.headers.get("Referer")
        if referer:
            parsed = urlparse(referer)
            ref_origin = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
            if ref_origin not in {o.rstrip("/") for o in settings.cors_origins_list}:
                raise ForbiddenError("Invalid request referer.", code="CSRF_VALIDATION_FAILED")

    # 2. Require custom anti-CSRF header.
    req_with = request.headers.get(settings.CSRF_HEADER_NAME, "")
    if not constant_time_equals(req_with, settings.CSRF_HEADER_VALUE):
        raise ForbiddenError(
            "Missing or invalid CSRF protection header.",
            code="CSRF_VALIDATION_FAILED",
        )

    # 3. Double-submit cookie <-> header token match (constant-time).
    csrf_cookie = request.cookies.get(settings.CSRF_COOKIE_NAME, "")
    csrf_header = request.headers.get(settings.CSRF_TOKEN_HEADER_NAME, "")
    if not csrf_cookie or not csrf_header or not constant_time_equals(csrf_cookie, csrf_header):
        raise ForbiddenError(
            "Missing or mismatched CSRF double-submit token.",
            code="CSRF_VALIDATION_FAILED",
        )


def _extract_claims(request: Request, *, expected_audience: str) -> TokenClaims:
    """Read claims verified by TenantContextMiddleware or parse Bearer header directly."""
    cached: TokenClaims | None = getattr(request.state, "auth", None)
    if cached is not None:
        if cached.aud != expected_audience:
            raise UnauthenticatedError("Token audience mismatch.")
        return cached

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise UnauthenticatedError("Missing Bearer access token.")
    raw = auth_header[7:].strip()
    return decode_access_token(raw, expected_audience=expected_audience)


def _reject_tenant_spoofing(
    request: Request,
    *,
    actor_id: str,
    jwt_tenant_id: str,
) -> None:
    """Block any attempt by STUDIO_OWNER to pass a conflicting tenant_id via header/query."""
    candidates: list[tuple[str, str]] = []
    hdr_tid = request.headers.get("X-Tenant-Id")
    if hdr_tid and hdr_tid.strip():
        candidates.append(("header:X-Tenant-Id", hdr_tid.strip()))
    for param in ("tenant_id", "tenantId"):
        val = request.query_params.get(param)
        if val and val.strip():
            candidates.append((f"query:{param}", val.strip()))

    for source, supplied in candidates:
        if supplied != jwt_tenant_id:
            # Persist DENIED security audit in its own committed control-plane tx before raising!
            with control_plane_session(reason="audit_tenant_spoof_attempt", auto_commit=True) as s:
                write_audit_log(
                    s,
                    actor_type="STUDIO_OWNER",
                    actor_id=actor_id,
                    tenant_id=jwt_tenant_id,
                    action="security.tenant_spoof_attempt",
                    resource_type="tenant",
                    resource_id=supplied[:64],
                    outcome="DENIED",
                    reason=f"Conflicting tenant_id supplied via {source}",
                    request_id=getattr(request.state, "request_id", None),
                    ip_address=get_client_ip(request),
                    user_agent=get_user_agent(request),
                )
                record_security_alert(
                    s,
                    alert_type="spoofing_attempt",
                    severity="critical",
                    summary=f"Cross-tenant spoofing attempt via {source}",
                    audience="STUDIO_OWNER",
                    actor_id=actor_id,
                    tenant_id=jwt_tenant_id,
                    ip_address=get_client_ip(request),
                    details={"source": source, "attemptedTenantId": supplied[:64]},
                )
            raise ForbiddenError(
                "Client-supplied tenant_id does not match authenticated tenant.",
                code="TENANT_SPOOFING_DETECTED",
            )


def _resolve_studio_owner(
    request: Request,
    *,
    allow_in_read_only: bool,
    allow_when_inactive: bool,
) -> StudioPrincipal:
    settings = get_settings()
    claims = _extract_claims(request, expected_audience=settings.JWT_AUDIENCE_STUDIO)

    # Deny-by-default RBAC: SUPER_ADMIN or anything else is strictly blocked on studio routes.
    if claims.role != "STUDIO_OWNER" or not claims.tid:
        raise ForbiddenError("Studio owner access required.")

    # Never trust client-supplied tenant_id in headers or query parameters.
    _reject_tenant_spoofing(request, actor_id=claims.sub, jwt_tenant_id=claims.tid)

    with control_plane_session(reason="auth_resolve_studio_owner", auto_commit=False) as session:
        user = session.get(User, claims.sub)
        if (
            user is None
            or user.tenant_id != claims.tid
            or user.role != "STUDIO_OWNER"
            or user.status != "active"
            or user.archived_at is not None
        ):
            raise UnauthenticatedError("Account is inactive or unavailable.")

        if user.token_version != claims.ver:
            raise UnauthenticatedError("Session has been revoked.", code="TOKEN_REVOKED")

        tenant = session.get(Tenant, claims.tid)
        if tenant is None or tenant.archived_at is not None:
            raise TenantSuspendedError("Studio account is unavailable.")
        if tenant.status == "suspended" and not allow_when_inactive:
            raise TenantSuspendedError(
                tenant.suspension_reason or "This studio account is suspended."
            )

        effective_sub = load_effective_subscription(session, tenant.id)
        enforce_subscription_access(
            effective_sub,
            http_method=request.method,
            allow_in_read_only=allow_in_read_only,
            allow_when_inactive=allow_when_inactive,
        )

        return StudioPrincipal(
            user_id=user.id,
            tenant_id=tenant.id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            session_family_id=claims.sid,
            token_version=user.token_version,
            subscription=effective_sub,
        )


def get_current_studio_owner(request: Request) -> StudioPrincipal:
    """Default STUDIO_OWNER guard (blocks read-only grace writes & inactive/suspended tenants)."""
    return _resolve_studio_owner(
        request,
        allow_in_read_only=False,
        allow_when_inactive=False,
    )


def get_current_studio_owner_billing_access(request: Request) -> StudioPrincipal:
    """STUDIO_OWNER guard allowing /auth/me, logout-all, and SaaS renewal even when expired."""
    return _resolve_studio_owner(
        request,
        allow_in_read_only=True,
        allow_when_inactive=True,
    )


def build_studio_owner_guard(
    *,
    allow_in_read_only: bool = False,
    allow_when_inactive: bool = False,
) -> Callable[[Request], StudioPrincipal]:
    """Dependency factory for routes with explicit read-only / inactive access rules."""

    def _dep(request: Request) -> StudioPrincipal:
        return _resolve_studio_owner(
            request,
            allow_in_read_only=allow_in_read_only,
            allow_when_inactive=allow_when_inactive,
        )

    return _dep


def get_current_super_admin(request: Request) -> SuperAdminPrincipal:
    """Deny-by-default SUPER_ADMIN guard (requires separate admin JWT audience)."""
    settings = get_settings()
    claims = _extract_claims(request, expected_audience=settings.JWT_AUDIENCE_ADMIN)

    if claims.role != "SUPER_ADMIN" or claims.tid is not None:
        raise ForbiddenError("Super admin access required.")

    with control_plane_session(reason="auth_resolve_super_admin", auto_commit=False) as session:
        admin = session.get(SuperAdmin, claims.sub)
        if admin is None or admin.status != "active":
            raise UnauthenticatedError("Admin account is inactive or unavailable.")
        if admin.token_version != claims.ver:
            raise UnauthenticatedError("Admin session has been revoked.", code="TOKEN_REVOKED")

        return SuperAdminPrincipal(
            admin_id=admin.id,
            email=admin.email,
            full_name=admin.full_name,
            role="SUPER_ADMIN",
            session_family_id=claims.sid,
            token_version=admin.token_version,
        )


def get_tenant_db(
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> Iterator[Session]:
    """Yield a fail-closed SQLAlchemy session bound strictly to the verified JWT tenant_id."""
    with tenant_session(principal.tenant_id, auto_commit=True) as session:
        yield session
