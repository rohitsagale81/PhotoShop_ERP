"""Studio Expenses routes (/api/v1/expenses/* — entitlement-gated via expenses_module)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status

from app.core.deps import (
    StudioPrincipal,
    build_studio_owner_guard,
    get_client_ip,
    get_current_studio_owner,
    get_user_agent,
)
from app.core.exceptions import build_success_envelope
from app.modules.expenses import service
from app.modules.expenses.schemas import (
    ExpenseCategory,
    ExpenseCreateRequest,
    ExpensePaymentMode,
    ExpenseUpdateRequest,
    ReceiptMetadataInput,
)
from app.modules.subscriptions.guards import require_feature

expenses_router = APIRouter(prefix="/expenses", tags=["Expenses (Studio Ops)"])
_read_owner = build_studio_owner_guard(allow_in_read_only=True, allow_when_inactive=False)


@expenses_router.post("", status_code=status.HTTP_201_CREATED)
def create_expense(
    payload: ExpenseCreateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    require_feature(principal.subscription, "expenses_module")
    data, is_replay = service.create_expense(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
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


@expenses_router.get("")
def list_expenses(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    category: ExpenseCategory | None = Query(default=None),
    payment_mode: ExpensePaymentMode | None = Query(default=None, alias="paymentMode"),
    date_from: date | None = Query(default=None, alias="dateFrom"),
    date_to: date | None = Query(default=None, alias="dateTo"),
    q: str | None = Query(default=None, max_length=100),
    status_filter: str = Query(
        default="active", alias="status", pattern=r"^(active|archived|all)$"
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    require_feature(principal.subscription, "expenses_module")
    data = service.list_expenses(
        principal.tenant_id,
        category=category,
        payment_mode=payment_mode,
        date_from=date_from,
        date_to=date_to,
        q=q,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )
    return build_success_envelope(data, request)


@expenses_router.get("/export")
def export_expenses(
    principal: StudioPrincipal = Depends(_read_owner),
    category: ExpenseCategory | None = Query(default=None),
    payment_mode: ExpensePaymentMode | None = Query(default=None, alias="paymentMode"),
    date_from: date | None = Query(default=None, alias="dateFrom"),
    date_to: date | None = Query(default=None, alias="dateTo"),
) -> Response:
    require_feature(principal.subscription, "expenses_module")
    require_feature(principal.subscription, "export_csv")
    csv_body, filename = service.export_expenses_csv(
        principal.tenant_id,
        category=category,
        payment_mode=payment_mode,
        date_from=date_from,
        date_to=date_to,
    )
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@expenses_router.get("/{expense_id}")
def get_expense(
    expense_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
) -> dict:
    require_feature(principal.subscription, "expenses_module")
    return build_success_envelope(service.get_expense(principal.tenant_id, expense_id), request)


@expenses_router.patch("/{expense_id}")
def update_expense(
    expense_id: str,
    payload: ExpenseUpdateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "expenses_module")
    data = service.update_expense(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        expense_id=expense_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@expenses_router.post("/{expense_id}/receipt")
def attach_receipt(
    expense_id: str,
    payload: ReceiptMetadataInput,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "expenses_module")
    data = service.register_expense_receipt(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        expense_id=expense_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@expenses_router.delete("/{expense_id}")
def archive_expense(
    expense_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "expenses_module")
    data = service.archive_expense(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        expense_id=expense_id,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@expenses_router.post("/{expense_id}/restore")
def restore_expense(
    expense_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "expenses_module")
    data = service.restore_expense(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        expense_id=expense_id,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)
