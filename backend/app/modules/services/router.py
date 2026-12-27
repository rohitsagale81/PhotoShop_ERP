"""Services & packages routes (/api/v1/services/*)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status

from app.core.deps import (
    StudioPrincipal,
    build_studio_owner_guard,
    get_client_ip,
    get_current_studio_owner,
    get_user_agent,
)
from app.core.exceptions import build_success_envelope
from app.modules.services import service
from app.modules.services.schemas import (
    ServiceCreateRequest,
    ServiceToggleActiveRequest,
    ServiceUpdateRequest,
)
from app.modules.subscriptions.guards import require_feature

services_router = APIRouter(prefix="/services", tags=["Services & Packages"])
_read_owner = build_studio_owner_guard(allow_in_read_only=True, allow_when_inactive=False)


@services_router.post("", status_code=status.HTTP_201_CREATED)
def create_service(
    payload: ServiceCreateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "services_catalog")
    data = service.create_service(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        subscription=principal.subscription,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@services_router.get("")
def list_services(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    q: str | None = Query(default=None, max_length=100),
    item_type: Literal["service", "package", "product"] | None = Query(
        default=None, alias="itemType"
    ),
    category: str | None = Query(default=None, max_length=80),
    is_active: bool | None = Query(default=None, alias="isActive"),
    status_filter: Literal["active", "archived", "all"] = Query(default="active", alias="status"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    require_feature(principal.subscription, "services_catalog")
    data = service.list_services(
        principal.tenant_id,
        q=q,
        item_type=item_type,
        category=category,
        is_active=is_active,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )
    return build_success_envelope(data, request)


@services_router.get("/{service_id}")
def get_service(
    service_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
) -> dict:
    require_feature(principal.subscription, "services_catalog")
    return build_success_envelope(service.get_service(principal.tenant_id, service_id), request)


@services_router.patch("/{service_id}")
def update_service(
    service_id: str,
    payload: ServiceUpdateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "services_catalog")
    data = service.update_service(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        service_id=service_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@services_router.post("/{service_id}/toggle-active")
def toggle_active(
    service_id: str,
    payload: ServiceToggleActiveRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "services_catalog")
    data = service.toggle_service_active(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        service_id=service_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@services_router.delete("/{service_id}")
def archive_service(
    service_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "services_catalog")
    data = service.archive_service(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        service_id=service_id,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@services_router.post("/{service_id}/restore")
def restore_service(
    service_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "services_catalog")
    data = service.restore_service(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        subscription=principal.subscription,
        service_id=service_id,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)
