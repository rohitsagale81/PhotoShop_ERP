"""FastAPI routes for Studio Owner auth and physically separated Super Admin auth."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from app.core.config import get_settings
from app.core.deps import (
    StudioPrincipal,
    get_client_ip,
    get_current_studio_owner_billing_access,
    get_user_agent,
    verify_csrf_for_cookie_mutation,
)
from app.core.exceptions import build_success_envelope
from app.modules.auth import service
from app.modules.auth.schemas import (
    LoginRequest,
    MeResponseData,
    StudioRegisterRequest,
    TokenResponseData,
)

studio_auth_router = APIRouter(prefix="/auth", tags=["Auth (Studio Owner)"])
admin_auth_router = APIRouter(prefix="/admin/auth", tags=["Auth (Super Admin)"])

_ADMIN_REFRESH_COOKIE_NAME = "ps_admin_rt"


def _set_auth_cookies(
    response: Response,
    *,
    refresh_token: str,
    refresh_max_age: int,
    csrf_token: str,
    cookie_name: str,
    cookie_path: str,
) -> None:
    settings = get_settings()
    response.set_cookie(
        key=cookie_name,
        value=refresh_token,
        max_age=refresh_max_age,
        httponly=True,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
        path=cookie_path,
    )
    # Non-HttpOnly CSRF double-submit cookie readable by our SPA for X-CSRF-Token header.
    response.set_cookie(
        key=settings.CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=refresh_max_age,
        httponly=False,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
        path="/",
    )


def _clear_auth_cookies(
    response: Response,
    *,
    cookie_name: str,
    cookie_path: str,
) -> None:
    settings = get_settings()
    response.delete_cookie(key=cookie_name, path=cookie_path)
    response.delete_cookie(key=settings.CSRF_COOKIE_NAME, path="/")


def _to_token_payload(result: service.AuthSessionResult) -> dict:
    return TokenResponseData(
        access_token=result.access_token,
        expires_in_seconds=result.expires_in_seconds,
        role=result.role,
        user=result.user_payload,
        tenant=result.tenant_payload,
        subscription=result.subscription_payload,
    ).model_dump(by_alias=True)


@studio_auth_router.post("/register", status_code=status.HTTP_202_ACCEPTED)
def register(
    payload: StudioRegisterRequest,
    request: Request,
) -> dict:
    """Submit approval-gated Studio Owner signup request (returns 202; no tokens/cookies)."""
    data = service.register_studio_owner(
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@studio_auth_router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
) -> dict:
    """Authenticate a STUDIO_OWNER and issue short-lived EdDSA JWT + HttpOnly refresh cookie."""
    settings = get_settings()
    result = service.login_studio_owner(
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    _set_auth_cookies(
        response,
        refresh_token=result.refresh_token,
        refresh_max_age=result.refresh_max_age_seconds,
        csrf_token=result.csrf_token,
        cookie_name=settings.REFRESH_COOKIE_NAME,
        cookie_path=f"{settings.API_V1_PREFIX}/auth",
    )
    return build_success_envelope(_to_token_payload(result), request)


@studio_auth_router.post("/refresh")
def refresh(
    request: Request,
    response: Response,
) -> dict:
    """Rotate STUDIO_OWNER HttpOnly refresh cookie (CSRF double-submit + reuse detection)."""
    verify_csrf_for_cookie_mutation(request)
    settings = get_settings()
    raw_rt = request.cookies.get(settings.REFRESH_COOKIE_NAME, "")
    result = service.rotate_refresh_token(
        raw_rt,
        subject_type="STUDIO_OWNER",
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    _set_auth_cookies(
        response,
        refresh_token=result.refresh_token,
        refresh_max_age=result.refresh_max_age_seconds,
        csrf_token=result.csrf_token,
        cookie_name=settings.REFRESH_COOKIE_NAME,
        cookie_path=f"{settings.API_V1_PREFIX}/auth",
    )
    return build_success_envelope(_to_token_payload(result), request)


@studio_auth_router.post("/logout")
def logout(
    request: Request,
    response: Response,
) -> dict:
    """Revoke current STUDIO_OWNER refresh family and clear cookies (CSRF-verified)."""
    verify_csrf_for_cookie_mutation(request)
    settings = get_settings()
    raw_rt = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    service.logout_by_refresh_token(
        raw_rt,
        subject_type="STUDIO_OWNER",
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    _clear_auth_cookies(
        response,
        cookie_name=settings.REFRESH_COOKIE_NAME,
        cookie_path=f"{settings.API_V1_PREFIX}/auth",
    )
    return build_success_envelope({"loggedOut": True}, request)


@studio_auth_router.post("/logout-all")
def logout_all(
    request: Request,
    response: Response,
    principal: StudioPrincipal = Depends(get_current_studio_owner_billing_access),
) -> dict:
    """Revoke every active STUDIO_OWNER session and bump token_version."""
    settings = get_settings()
    service.logout_all_studio_sessions(
        user_id=principal.user_id,
        tenant_id=principal.tenant_id,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    _clear_auth_cookies(
        response,
        cookie_name=settings.REFRESH_COOKIE_NAME,
        cookie_path=f"{settings.API_V1_PREFIX}/auth",
    )
    return build_success_envelope({"loggedOutAll": True}, request)


@studio_auth_router.get("/me")
def me(
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner_billing_access),
) -> dict:
    """Return owner identity, tenant summary, and effective entitlements (UX hydration only)."""
    sub = principal.subscription
    data = MeResponseData(
        user_id=principal.user_id,
        full_name=principal.full_name,
        email=principal.email,
        role=principal.role,
        tenant_id=principal.tenant_id,
        subscription_status=sub.status,
        plan_code=sub.plan_code,
        plan_name=sub.plan_name,
        trial_ends_at=sub.trial_ends_at,
        current_period_end=sub.current_period_end,
        grace_ends_at=sub.grace_ends_at,
        entitlements=sub.entitlements,
    ).model_dump(by_alias=True, mode="json")
    return build_success_envelope(data, request)


# ------------------------------------------------------------------------------
# Separate SUPER_ADMIN Auth Surface (distinct JWT audience & cookie path)
# ------------------------------------------------------------------------------


@admin_auth_router.post("/login")
def admin_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
) -> dict:
    """Authenticate a SUPER_ADMIN (issues photostudio-admin audience EdDSA JWT)."""
    settings = get_settings()
    result = service.login_super_admin(
        payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    _set_auth_cookies(
        response,
        refresh_token=result.refresh_token,
        refresh_max_age=result.refresh_max_age_seconds,
        csrf_token=result.csrf_token,
        cookie_name=_ADMIN_REFRESH_COOKIE_NAME,
        cookie_path=f"{settings.API_V1_PREFIX}/admin/auth",
    )
    return build_success_envelope(_to_token_payload(result), request)


@admin_auth_router.post("/refresh")
def admin_refresh(
    request: Request,
    response: Response,
) -> dict:
    """Rotate SUPER_ADMIN HttpOnly refresh cookie (CSRF double-submit + reuse detection)."""
    verify_csrf_for_cookie_mutation(request)
    settings = get_settings()
    raw_rt = request.cookies.get(_ADMIN_REFRESH_COOKIE_NAME, "")
    result = service.rotate_refresh_token(
        raw_rt,
        subject_type="SUPER_ADMIN",
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    _set_auth_cookies(
        response,
        refresh_token=result.refresh_token,
        refresh_max_age=result.refresh_max_age_seconds,
        csrf_token=result.csrf_token,
        cookie_name=_ADMIN_REFRESH_COOKIE_NAME,
        cookie_path=f"{settings.API_V1_PREFIX}/admin/auth",
    )
    return build_success_envelope(_to_token_payload(result), request)


@admin_auth_router.post("/logout")
def admin_logout(
    request: Request,
    response: Response,
) -> dict:
    """Revoke current SUPER_ADMIN refresh family and clear admin cookies (CSRF-verified)."""
    verify_csrf_for_cookie_mutation(request)
    settings = get_settings()
    raw_rt = request.cookies.get(_ADMIN_REFRESH_COOKIE_NAME)
    service.logout_by_refresh_token(
        raw_rt,
        subject_type="SUPER_ADMIN",
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    _clear_auth_cookies(
        response,
        cookie_name=_ADMIN_REFRESH_COOKIE_NAME,
        cookie_path=f"{settings.API_V1_PREFIX}/admin/auth",
    )
    return build_success_envelope({"loggedOut": True}, request)
