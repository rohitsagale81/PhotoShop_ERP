"""Studio Support Desk & Super Admin ticket queue routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status

from app.core.deps import (
    StudioPrincipal,
    SuperAdminPrincipal,
    get_client_ip,
    get_current_studio_owner_billing_access,
    get_current_super_admin,
    get_user_agent,
)
from app.core.exceptions import build_success_envelope
from app.modules.support import service
from app.modules.support.schemas import (
    AdminTicketUpdateRequest,
    OwnerTicketStatusRequest,
    TicketCreateRequest,
    TicketMessageCreateRequest,
    TicketModuleArea,
    TicketPriority,
)

studio_support_router = APIRouter(prefix="/support/tickets", tags=["Support Desk (Studio Owner)"])
admin_support_router = APIRouter(prefix="/admin/tickets", tags=["Support Desk (Super Admin)"])


@studio_support_router.post("", status_code=status.HTTP_201_CREATED)
def create_ticket(
    payload: TicketCreateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner_billing_access),
) -> dict:
    """Create a support ticket (accessible even in grace_period/expired to request help)."""
    data = service.create_owner_ticket(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@studio_support_router.get("")
def list_my_tickets(
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner_billing_access),
    status_filter: str = Query(
        default="all",
        alias="status",
        pattern=r"^(open|in_progress|waiting_owner|resolved|closed|all)$",
    ),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    data = service.list_owner_tickets(
        principal.tenant_id, status_filter=status_filter, limit=limit, offset=offset
    )
    return build_success_envelope(data, request)


@studio_support_router.get("/{ticket_id}")
def get_my_ticket(
    ticket_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner_billing_access),
) -> dict:
    return build_success_envelope(
        service.get_owner_ticket(principal.tenant_id, ticket_id), request
    )


@studio_support_router.post("/{ticket_id}/messages", status_code=status.HTTP_201_CREATED)
def reply_my_ticket(
    ticket_id: str,
    payload: TicketMessageCreateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner_billing_access),
) -> dict:
    data = service.reply_owner_ticket(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        ticket_id=ticket_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@studio_support_router.post("/{ticket_id}/status")
def set_my_ticket_status(
    ticket_id: str,
    payload: OwnerTicketStatusRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner_billing_access),
) -> dict:
    data = service.update_owner_ticket_status(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        ticket_id=ticket_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


# ------------------------------------------------------------------------------
# Super Admin Support Queue
# ------------------------------------------------------------------------------


@admin_support_router.get("")
def admin_list_tickets(
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
    status_filter: str = Query(
        default="all",
        alias="status",
        pattern=r"^(open|in_progress|waiting_owner|resolved|closed|all)$",
    ),
    priority: TicketPriority | None = Query(default=None),
    module_area: TicketModuleArea | None = Query(default=None, alias="moduleArea"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    data = service.list_admin_tickets(
        admin_id=admin.admin_id,
        status_filter=status_filter,
        priority_filter=priority,
        module_filter=module_area,
        limit=limit,
        offset=offset,
    )
    return build_success_envelope(data, request)


@admin_support_router.get("/{ticket_id}")
def admin_get_ticket(
    ticket_id: str,
    request: Request,
    _admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    return build_success_envelope(service.get_admin_ticket(ticket_id), request)


@admin_support_router.patch("/{ticket_id}")
def admin_update_ticket(
    ticket_id: str,
    payload: AdminTicketUpdateRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    data = service.update_admin_ticket(
        admin_id=admin.admin_id,
        ticket_id=ticket_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@admin_support_router.post("/{ticket_id}/messages", status_code=status.HTTP_201_CREATED)
def admin_reply_ticket(
    ticket_id: str,
    payload: TicketMessageCreateRequest,
    request: Request,
    admin: SuperAdminPrincipal = Depends(get_current_super_admin),
) -> dict:
    data = service.reply_admin_ticket(
        admin_id=admin.admin_id,
        ticket_id=ticket_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)
