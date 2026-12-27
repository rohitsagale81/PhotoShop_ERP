"""Studio Billing invoice routes (/api/v1/invoices/*)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.responses import HTMLResponse

from app.core.deps import (
    StudioPrincipal,
    build_studio_owner_guard,
    get_client_ip,
    get_current_studio_owner,
    get_user_agent,
)
from app.core.exceptions import build_success_envelope
from app.modules.invoices import service
from app.modules.invoices.print_renderer import PrintFormat
from app.modules.invoices.schemas import (
    CreditNoteCreateRequest,
    InvoiceCreateRequest,
    InvoiceIssueRequest,
    InvoiceStatus,
    InvoiceUpdateRequest,
    InvoiceVoidRequest,
)
from app.modules.subscriptions.guards import WRITABLE_SUBSCRIPTION_STATES, require_feature

invoices_router = APIRouter(prefix="/invoices", tags=["Invoices (Studio Billing)"])
_read_owner = build_studio_owner_guard(allow_in_read_only=True, allow_when_inactive=False)


@invoices_router.post("", status_code=status.HTTP_201_CREATED)
def create_invoice(
    payload: InvoiceCreateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    require_feature(principal.subscription, "invoices")
    data, is_replay = service.create_invoice(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        subscription=principal.subscription,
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


@invoices_router.get("")
def list_invoices(
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
    status_filter: InvoiceStatus | None = Query(default=None, alias="status"),
    customer_id: str | None = Query(default=None, alias="customerId"),
    date_from: date | None = Query(default=None, alias="dateFrom"),
    date_to: date | None = Query(default=None, alias="dateTo"),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    require_feature(principal.subscription, "invoices")
    data = service.list_invoices(
        principal.tenant_id,
        status_filter=status_filter,
        customer_id=customer_id,
        date_from=date_from,
        date_to=date_to,
        q=q,
        limit=limit,
        offset=offset,
    )
    return build_success_envelope(data, request)


@invoices_router.get("/{invoice_id}")
def get_invoice(
    invoice_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(_read_owner),
) -> dict:
    require_feature(principal.subscription, "invoices")
    return build_success_envelope(service.get_invoice(principal.tenant_id, invoice_id), request)


@invoices_router.patch("/{invoice_id}")
def update_draft(
    invoice_id: str,
    payload: InvoiceUpdateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "invoices")
    data = service.update_draft_invoice(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        invoice_id=invoice_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@invoices_router.delete("/{invoice_id}")
def delete_draft(
    invoice_id: str,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "invoices")
    data = service.delete_draft_invoice(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        invoice_id=invoice_id,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@invoices_router.post("/{invoice_id}/issue")
def issue_invoice(
    invoice_id: str,
    payload: InvoiceIssueRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    require_feature(principal.subscription, "invoices")
    data, is_replay = service.issue_invoice(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        subscription=principal.subscription,
        invoice_id=invoice_id,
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


@invoices_router.post("/{invoice_id}/void")
def void_invoice(
    invoice_id: str,
    payload: InvoiceVoidRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "invoices")
    data = service.void_invoice(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        invoice_id=invoice_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@invoices_router.post("/{invoice_id}/credit-note", status_code=status.HTTP_201_CREATED)
def create_credit_note(
    invoice_id: str,
    payload: CreditNoteCreateRequest,
    request: Request,
    principal: StudioPrincipal = Depends(get_current_studio_owner),
) -> dict:
    require_feature(principal.subscription, "invoices")
    data = service.create_credit_note(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        subscription=principal.subscription,
        invoice_id=invoice_id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
    )
    return build_success_envelope(data, request)


@invoices_router.get("/{invoice_id}/print", response_class=HTMLResponse)
def print_invoice_html(
    invoice_id: str,
    format: PrintFormat = Query(default="a4"),
    principal: StudioPrincipal = Depends(_read_owner),
) -> HTMLResponse:
    if format == "a4":
        require_feature(principal.subscription, "print_a4")
    else:
        require_feature(principal.subscription, "print_thermal")
    can_bump = principal.subscription.status in WRITABLE_SUBSCRIPTION_STATES
    html, _ = service.render_invoice_document(
        principal.tenant_id,
        invoice_id,
        print_format=format,
        as_pdf=False,
        increment_print_count=can_bump,
    )
    assert isinstance(html, str)
    return HTMLResponse(
        content=html,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": (
                "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
                "frame-ancestors 'none'"
            ),
        },
    )


@invoices_router.get("/{invoice_id}/pdf")
def download_invoice_pdf(
    invoice_id: str,
    format: PrintFormat = Query(default="a4"),
    principal: StudioPrincipal = Depends(_read_owner),
) -> Response:
    require_feature(principal.subscription, "pdf_download")
    if format != "a4":
        require_feature(principal.subscription, "print_thermal")
    can_bump = principal.subscription.status in WRITABLE_SUBSCRIPTION_STATES
    pdf_bytes, filename = service.render_invoice_document(
        principal.tenant_id,
        invoice_id,
        print_format=format,
        as_pdf=True,
        increment_print_count=can_bump,
    )
    assert isinstance(pdf_bytes, bytes)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
