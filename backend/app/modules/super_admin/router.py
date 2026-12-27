"""Super Admin platform routes (/api/v1/admin/* — requires SUPER_ADMIN JWT + admin aud)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, Request, status

from app.core.deps import (
    SuperAdminPrincipal,
    get_client_ip,
    get_current_super_admin,
    get_user_agent,
)
from app.core.exceptions import build_success_envelope
from app.modules.super_admin import service
from app.modules.super_admin.schemas import (
    ManualSubscriptionActivateRequest,
    PlanCreateRequest,
    PlanUpdateRequest,
    SignupRequestApproveRequest,
    SignupRequestRejectRequest,
    SubscriptionExtendRequest,
    TenantReactivateRequest,
    TenantSuspendRequest,
)

super_admin_router = APIRouter(prefix="/admin", tags=["Super Admin (Control Plane)"])


@super_admin_router.get("/tenants")
def list_tenants(
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
    search: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status"),
    plan_code: str | None = Query(default=None, alias="planCode"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    data = service.list_tenants(
        admin_id=admin.admin_id,
        search=search,
        status_filter=status_filter,
        plan_code=plan_code,
        limit=limit,
        offset=offset,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@super_admin_router.get("/tenants/{tenant_id}")
def get_tenant(
    tenant_id: str,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    data = service.inspect_tenant(
        admin_id=admin.admin_id,
        tenant_id=tenant_id,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@super_admin_router.post("/tenants/{tenant_id}/suspend")
def suspend_tenant(
    tenant_id: str,
    payload: TenantSuspendRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    data = service.suspend_tenant(
        admin_id=admin.admin_id,
        tenant_id=tenant_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@super_admin_router.post("/tenants/{tenant_id}/reactivate")
def reactivate_tenant(
    tenant_id: str,
    payload: TenantReactivateRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    data = service.reactivate_tenant(
        admin_id=admin.admin_id,
        tenant_id=tenant_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@super_admin_router.get("/plans")
def list_plans(
    request: Request,
    _admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    return build_success_envelope(service.list_all_plans(), request)


@super_admin_router.post("/plans", status_code=status.HTTP_201_CREATED)
def create_plan(
    payload: PlanCreateRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    data = service.create_plan(
        admin_id=admin.admin_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@super_admin_router.patch("/plans/{plan_id}")
def update_plan(
    plan_id: str,
    payload: PlanUpdateRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    data = service.update_plan(
        admin_id=admin.admin_id,
        plan_id=plan_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@super_admin_router.post("/subscriptions/activate")
def activate_subscription(
    payload: ManualSubscriptionActivateRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    data, is_replay = service.manual_activate_subscription(
        admin_id=admin.admin_id,
        payload=payload,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(
        data,
        request,
        meta={"idempotencyReplay": is_replay} if is_replay else None,
    )


@super_admin_router.post("/subscriptions/{tenant_id}/extend")
def extend_subscription(
    tenant_id: str,
    payload: SubscriptionExtendRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    data = service.extend_subscription(
        admin_id=admin.admin_id,
        tenant_id=tenant_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@super_admin_router.get("/kpis")
def platform_kpis(
    request: Request,
    _admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    return build_success_envelope(service.get_platform_kpis(), request)


@super_admin_router.get("/requests")
def list_requests(
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
    status_filter: str = Query(
        default="pending", alias="status", pattern=r"^(pending|approved|rejected|all)$"
    ),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    data = service.list_signup_requests(
        admin_id=admin.admin_id,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@super_admin_router.post("/requests/{request_id}/approve")
def approve_request(
    request_id: str,
    request: Request,
    payload: SignupRequestApproveRequest | None = None,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    data = service.approve_signup_request(
        admin_id=admin.admin_id,
        signup_request_id=request_id,
        payload=payload or SignupRequestApproveRequest(),
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@super_admin_router.post("/requests/{request_id}/reject")
def reject_request(
    request_id: str,
    payload: SignupRequestRejectRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    data = service.reject_signup_request(
        admin_id=admin.admin_id,
        signup_request_id=request_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)
