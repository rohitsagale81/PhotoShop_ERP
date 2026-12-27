"""Service layer for Studio Billing invoices, GST calculation, immutability & print snapshots."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, or_, select

from app.core.audit import write_audit_log
from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.core.idempotency import (
    check_or_reserve_idempotency,
    complete_idempotency,
    compute_request_hash,
)
from app.core.tenant_utils import next_tenant_document_number
from app.db.base import new_uuid, utcnow
from app.db.models import (
    Booking,
    BookingItem,
    Customer,
    Invoice,
    InvoiceItem,
    Order,
    OrderItem,
    Service,
    TenantSetting,
)
from app.db.session import tenant_session
from app.modules.invoices.gst_calc import RawLineInput, compute_invoice_totals
from app.modules.invoices.print_renderer import PrintFormat, amount_in_words_inr, render_invoice_html, render_invoice_pdf
from app.modules.invoices.schemas import (
    CreditNoteCreateRequest,
    InvoiceCreateRequest,
    InvoiceIssueRequest,
    InvoiceItemInput,
    InvoiceUpdateRequest,
    InvoiceVoidRequest,
)
from app.modules.subscriptions.guards import EffectiveSubscription, consume_quota


def _join_address(obj: Any) -> str | None:
    parts = [obj.address_line1, obj.address_line2, obj.city, obj.state_name, obj.postal_code]
    cleaned = [str(p).strip() for p in parts if p and str(p).strip()]
    return ", ".join(cleaned) if cleaned else None


def _resolve_lines_from_inputs(
    session,
    item_inputs: list[InvoiceItemInput],
) -> tuple[list[dict[str, Any]], list[RawLineInput]]:
    svc_ids = {i.service_id for i in item_inputs if i.service_id}
    svc_map: dict[str, Service] = {}
    if svc_ids:
        rows = (
            session.execute(
                select(Service).where(Service.id.in_(svc_ids), Service.archived_at.is_(None))
            )
            .scalars()
            .all()
        )
        svc_map = {r.id: r for r in rows}
        if svc_ids - set(svc_map.keys()):
            raise NotFoundError("One or more referenced services were not found.")

    meta_list: list[dict[str, Any]] = []
    raw_list: list[RawLineInput] = []
    for inp in item_inputs:
        svc = svc_map.get(inp.service_id) if inp.service_id else None
        name = inp.item_name or (svc.name if svc else "")
        unit_price = (
            inp.unit_price_minor
            if inp.unit_price_minor is not None
            else (svc.default_price_minor if svc else 0)
        )
        tax_bps = (
            inp.tax_rate_bps if inp.tax_rate_bps is not None else (svc.tax_rate_bps if svc else 0)
        )
        hsn = inp.hsn_sac_code if inp.hsn_sac_code is not None else (svc.hsn_sac_code if svc else None)
        unit_label = inp.unit_label or (svc.unit_label if svc else "unit")
        meta_list.append(
            {
                "service_id": svc.id if svc else None,
                "item_name_snapshot": name,
                "description": inp.description,
                "unit_label": unit_label,
                "hsn_sac_code": hsn,
                "quantity": inp.quantity,
                "unit_price_minor": unit_price,
                "tax_rate_bps": tax_bps,
            }
        )
        raw_list.append(
            RawLineInput(
                quantity=inp.quantity,
                unit_price_minor=unit_price,
                discount_minor=inp.discount_minor,
                tax_rate_bps=tax_bps,
            )
        )
    return meta_list, raw_list


def _resolve_lines_from_existing_source(
    source_items: list[Any],
) -> tuple[list[dict[str, Any]], list[RawLineInput]]:
    meta_list: list[dict[str, Any]] = []
    raw_list: list[RawLineInput] = []
    for src in source_items:
        meta_list.append(
            {
                "service_id": src.service_id,
                "item_name_snapshot": src.item_name_snapshot,
                "description": src.description,
                "unit_label": "unit",
                "hsn_sac_code": src.hsn_sac_code,
                "quantity": Decimal(str(src.quantity)),
                "unit_price_minor": src.unit_price_minor,
                "tax_rate_bps": src.tax_rate_bps,
            }
        )
        raw_list.append(
            RawLineInput(
                quantity=Decimal(str(src.quantity)),
                unit_price_minor=src.unit_price_minor,
                discount_minor=src.discount_minor,
                tax_rate_bps=src.tax_rate_bps,
            )
        )
    return meta_list, raw_list


def _build_snapshot(
    *,
    invoice: Invoice,
    items: list[InvoiceItem],
    settings_row: TenantSetting,
    customer: Customer,
) -> dict[str, Any]:
    return {
        "invoiceId": invoice.id,
        "invoiceType": invoice.invoice_type,
        "invoiceNumber": invoice.invoice_number,
        "fiscalYear": invoice.fiscal_year,
        "issueDate": invoice.issue_date.isoformat() if invoice.issue_date else None,
        "dueDate": invoice.due_date.isoformat() if invoice.due_date else None,
        "placeOfSupplyStateCode": invoice.place_of_supply_state_code,
        "studio": {
            "legalName": settings_row.studio_legal_name,
            "displayName": settings_row.studio_display_name,
            "address": _join_address(settings_row),
            "stateCode": settings_row.state_code,
            "phone": settings_row.phone_e164,
            "email": settings_row.email,
            "gstEnabled": settings_row.gst_enabled,
            "gstin": settings_row.gstin,
            "upiId": settings_row.upi_id,
            "bankName": settings_row.bank_name,
            "bankAccountName": settings_row.bank_account_name,
            "bankAccountMasked": settings_row.bank_account_masked,
            "bankIfsc": settings_row.bank_ifsc,
            "logoObjectKey": settings_row.logo_object_key,
            "upiQrObjectKey": settings_row.upi_qr_object_key,
        },
        "customer": {
            "id": customer.id,
            "fullName": customer.full_name,
            "phone": customer.phone_e164,
            "email": customer.email,
            "address": _join_address(customer),
            "stateCode": customer.state_code,
            "gstin": customer.gstin,
        },
        "items": [
            {
                "itemNameSnapshot": i.item_name_snapshot,
                "description": i.description,
                "unitLabel": i.unit_label,
                "hsnSacCode": i.hsn_sac_code,
                "quantity": str(i.quantity),
                "unitPriceMinor": i.unit_price_minor,
                "discountMinor": i.discount_minor,
                "taxableMinor": i.taxable_minor,
                "taxRateBps": i.tax_rate_bps,
                "cgstMinor": i.cgst_minor,
                "sgstMinor": i.sgst_minor,
                "igstMinor": i.igst_minor,
                "taxMinor": i.tax_minor,
                "lineTotalMinor": i.line_total_minor,
            }
            for i in sorted(items, key=lambda r: r.sort_order)
        ],
        "totals": {
            "isInterState": invoice.is_inter_state,
            "subtotalMinor": invoice.subtotal_minor,
            "lineDiscountMinor": invoice.line_discount_minor,
            "invoiceDiscountMinor": invoice.invoice_discount_minor,
            "taxableMinor": invoice.taxable_minor,
            "cgstMinor": invoice.cgst_minor,
            "sgstMinor": invoice.sgst_minor,
            "igstMinor": invoice.igst_minor,
            "taxMinor": invoice.tax_minor,
            "roundOffMinor": invoice.round_off_minor,
            "grandTotalMinor": invoice.grand_total_minor,
        },
        "amountInWords": amount_in_words_inr(invoice.grand_total_minor),
        "terms": settings_row.invoice_terms,
        "footerNote": settings_row.invoice_footer_note,
        "thermalFooter": settings_row.thermal_footer_note,
    }


def _serialize_invoice(inv: Invoice, items: list[InvoiceItem] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": inv.id,
        "tenantId": inv.tenant_id,
        "invoiceType": inv.invoice_type,
        "originalInvoiceId": inv.original_invoice_id,
        "invoiceNumber": inv.invoice_number,
        "fiscalYear": inv.fiscal_year,
        "customerId": inv.customer_id,
        "bookingId": inv.booking_id,
        "orderId": inv.order_id,
        "status": inv.status,
        "taxInclusive": inv.tax_inclusive,
        "placeOfSupplyStateCode": inv.place_of_supply_state_code,
        "isInterState": inv.is_inter_state,
        "currency": inv.currency,
        "subtotalMinor": inv.subtotal_minor,
        "lineDiscountMinor": inv.line_discount_minor,
        "invoiceDiscountMinor": inv.invoice_discount_minor,
        "taxableMinor": inv.taxable_minor,
        "cgstMinor": inv.cgst_minor,
        "sgstMinor": inv.sgst_minor,
        "igstMinor": inv.igst_minor,
        "taxMinor": inv.tax_minor,
        "roundOffMinor": inv.round_off_minor,
        "grandTotalMinor": inv.grand_total_minor,
        "paidMinor": inv.paid_minor,
        "creditedMinor": inv.credited_minor,
        "balanceDueMinor": inv.balance_due_minor,
        "issueDate": inv.issue_date.isoformat() if inv.issue_date else None,
        "dueDate": inv.due_date.isoformat() if inv.due_date else None,
        "issuedAt": inv.issued_at.isoformat() if inv.issued_at else None,
        "voidedAt": inv.voided_at.isoformat() if inv.voided_at else None,
        "voidReason": inv.void_reason,
        "printCount": inv.print_count,
        "notes": inv.notes,
        "termsSnapshot": inv.terms_snapshot,
        "printSnapshot": inv.print_snapshot_json,
        "version": inv.version,
        "createdAt": inv.created_at.isoformat(),
        "updatedAt": inv.updated_at.isoformat(),
    }
    if items is not None:
        out["items"] = [
            {
                "id": i.id,
                "serviceId": i.service_id,
                "itemNameSnapshot": i.item_name_snapshot,
                "description": i.description,
                "unitLabel": i.unit_label,
                "hsnSacCode": i.hsn_sac_code,
                "quantity": str(i.quantity),
                "unitPriceMinor": i.unit_price_minor,
                "subtotalMinor": i.subtotal_minor,
                "discountMinor": i.discount_minor,
                "taxableMinor": i.taxable_minor,
                "taxRateBps": i.tax_rate_bps,
                "cgstMinor": i.cgst_minor,
                "sgstMinor": i.sgst_minor,
                "igstMinor": i.igst_minor,
                "taxMinor": i.tax_minor,
                "lineTotalMinor": i.line_total_minor,
                "sortOrder": i.sort_order,
            }
            for i in sorted(items, key=lambda r: r.sort_order)
        ]
    return out


def _issue_invoice_in_tx(
    session,
    *,
    tenant_id: str,
    subscription: EffectiveSubscription,
    invoice: Invoice,
    items: list[InvoiceItem],
    settings_row: TenantSetting,
    customer: Customer,
    issue_date: date | None,
) -> None:
    consume_quota(
        session,
        tenant_id=tenant_id,
        subscription=subscription,
        metric_key="invoices_monthly",
        limit_key="max_monthly_invoices",
        delta=1,
    )
    now = utcnow()
    doc_type = "credit_note" if invoice.invoice_type == "credit_note" else "invoice"
    inv_num, fy = next_tenant_document_number(
        session, tenant_id=tenant_id, doc_type=doc_type, now_utc=now
    )
    invoice.invoice_number = inv_num
    invoice.fiscal_year = fy
    invoice.issue_date = issue_date or invoice.issue_date or now.date()
    invoice.issued_at = now
    invoice.status = "issued"
    invoice.terms_snapshot = settings_row.invoice_terms
    invoice.balance_due_minor = max(
        0, invoice.grand_total_minor - invoice.paid_minor - invoice.credited_minor
    )
    invoice.print_snapshot_json = _build_snapshot(
        invoice=invoice, items=items, settings_row=settings_row, customer=customer
    )
    session.flush()


def create_invoice(
    *,
    tenant_id: str,
    user_id: str,
    subscription: EffectiveSubscription,
    payload: InvoiceCreateRequest,
    idempotency_key: str | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[dict[str, Any], bool]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        idem_res = None
        if idempotency_key:
            req_hash = compute_request_hash(payload.model_dump(by_alias=True, mode="json"))
            idem_res = check_or_reserve_idempotency(
                s,
                scope="invoice_create",
                tenant_id=tenant_id,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
            )
            if idem_res.is_replay and idem_res.cached_body is not None:
                return idem_res.cached_body, True

        settings_row = s.execute(
            select(TenantSetting).where(TenantSetting.tenant_id == tenant_id)
        ).scalar_one()

        booking: Booking | None = None
        order: Order | None = None
        resolved_cust_id = payload.customer_id

        if payload.booking_id:
            booking = s.execute(
                select(Booking).where(Booking.id == payload.booking_id)
            ).scalar_one_or_none()
            if booking is None:
                raise NotFoundError("Linked booking not found.")
            if resolved_cust_id is None:
                resolved_cust_id = booking.customer_id
            elif resolved_cust_id != booking.customer_id:
                raise BusinessRuleError("Invoice customerId does not match booking's customer.")

        if payload.order_id:
            order = s.execute(select(Order).where(Order.id == payload.order_id)).scalar_one_or_none()
            if order is None:
                raise NotFoundError("Linked order not found.")
            if resolved_cust_id is None:
                resolved_cust_id = order.customer_id
            elif resolved_cust_id != order.customer_id:
                raise BusinessRuleError("Invoice customerId does not match order's customer.")

        assert resolved_cust_id is not None
        customer = s.execute(
            select(Customer).where(Customer.id == resolved_cust_id)
        ).scalar_one_or_none()
        if customer is None:
            raise NotFoundError("Customer not found.")

        if payload.items:
            meta_list, raw_list = _resolve_lines_from_inputs(s, payload.items)
        elif order is not None:
            src = s.execute(select(OrderItem).where(OrderItem.order_id == order.id)).scalars().all()
            meta_list, raw_list = _resolve_lines_from_existing_source(src)
        elif booking is not None:
            src = (
                s.execute(select(BookingItem).where(BookingItem.booking_id == booking.id))
                .scalars()
                .all()
            )
            meta_list, raw_list = _resolve_lines_from_existing_source(src)
        else:
            raise BusinessRuleError("Invoice requires at least one line item.")

        tax_inclusive = (
            payload.tax_inclusive
            if payload.tax_inclusive is not None
            else settings_row.tax_inclusive_default
        )
        pos_state = payload.place_of_supply_state_code or customer.state_code or settings_row.state_code
        is_inter_state = (
            payload.is_inter_state
            if payload.is_inter_state is not None
            else bool(settings_row.state_code and pos_state and settings_row.state_code != pos_state)
        )
        gst_active = bool(settings_row.gst_enabled and payload.invoice_type != "bill_of_supply")

        calc = compute_invoice_totals(
            raw_lines=raw_list,
            invoice_discount_minor=payload.invoice_discount_minor,
            gst_enabled=gst_active,
            tax_inclusive=tax_inclusive,
            is_inter_state=is_inter_state,
            apply_round_off=payload.apply_round_off,
        )

        invoice_id = new_uuid()
        inv = Invoice(
            id=invoice_id,
            invoice_type=payload.invoice_type,
            customer_id=customer.id,
            booking_id=booking.id if booking else None,
            order_id=order.id if order else None,
            status="draft",
            tax_inclusive=tax_inclusive,
            place_of_supply_state_code=pos_state,
            is_inter_state=is_inter_state,
            currency=settings_row.currency,
            subtotal_minor=calc.subtotal_minor,
            line_discount_minor=calc.line_discount_minor,
            invoice_discount_minor=calc.invoice_discount_minor,
            taxable_minor=calc.taxable_minor,
            cgst_minor=calc.cgst_minor,
            sgst_minor=calc.sgst_minor,
            igst_minor=calc.igst_minor,
            tax_minor=calc.tax_minor,
            round_off_minor=calc.round_off_minor,
            grand_total_minor=calc.grand_total_minor,
            paid_minor=0,
            credited_minor=0,
            balance_due_minor=calc.grand_total_minor,
            issue_date=payload.issue_date,
            due_date=payload.due_date,
            notes=payload.notes,
        )
        s.add(inv)
        s.flush()

        inv_items: list[InvoiceItem] = []
        for idx, (meta, line_calc) in enumerate(zip(meta_list, calc.lines, strict=True)):
            item = InvoiceItem(
                id=new_uuid(),
                invoice_id=inv.id,
                service_id=meta["service_id"],
                item_name_snapshot=meta["item_name_snapshot"],
                description=meta["description"],
                unit_label=meta["unit_label"],
                hsn_sac_code=meta["hsn_sac_code"],
                quantity=meta["quantity"],
                unit_price_minor=meta["unit_price_minor"],
                subtotal_minor=line_calc.subtotal_minor,
                discount_minor=line_calc.line_discount_minor,
                taxable_minor=line_calc.taxable_minor,
                tax_rate_bps=meta["tax_rate_bps"] if gst_active else 0,
                cgst_minor=line_calc.cgst_minor,
                sgst_minor=line_calc.sgst_minor,
                igst_minor=line_calc.igst_minor,
                tax_minor=line_calc.tax_minor,
                line_total_minor=line_calc.line_total_minor,
                sort_order=idx,
            )
            inv_items.append(item)
            s.add(item)
        s.flush()

        if payload.issue_now:
            _issue_invoice_in_tx(
                s,
                tenant_id=tenant_id,
                subscription=subscription,
                invoice=inv,
                items=inv_items,
                settings_row=settings_row,
                customer=customer,
                issue_date=payload.issue_date,
            )

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="invoice.issued" if payload.issue_now else "invoice.draft_created",
            resource_type="invoice",
            resource_id=inv.id,
            outcome="SUCCESS",
            after={
                "invoiceNumber": inv.invoice_number,
                "status": inv.status,
                "grandTotalMinor": inv.grand_total_minor,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        result = _serialize_invoice(inv, inv_items)
        if idem_res is not None:
            complete_idempotency(s, idem_res.record, status_code=201, response_body=result)
        return result, False


def list_invoices(
    tenant_id: str,
    *,
    status_filter: str | None = None,
    customer_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> dict[str, Any]:
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)

    with tenant_session(tenant_id, auto_commit=False) as s:
        stmt = select(Invoice)
        if status_filter:
            stmt = stmt.where(Invoice.status == status_filter)
        if customer_id:
            stmt = stmt.where(Invoice.customer_id == customer_id)
        if date_from:
            stmt = stmt.where(Invoice.issue_date >= date_from)
        if date_to:
            stmt = stmt.where(Invoice.issue_date <= date_to)
        if q and q.strip():
            pat = f"%{q.strip()}%"
            stmt = stmt.where(or_(Invoice.invoice_number.ilike(pat), Invoice.notes.ilike(pat)))

        rows = (
            s.execute(
                stmt.order_by(Invoice.created_at.desc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .scalars()
            .all()
        )
        return {
            "items": [_serialize_invoice(r) for r in rows],
            "limit": bounded_limit,
            "offset": bounded_offset,
        }


def get_invoice(tenant_id: str, invoice_id: str) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        inv = s.execute(select(Invoice).where(Invoice.id == invoice_id)).scalar_one_or_none()
        if inv is None:
            raise NotFoundError("Invoice not found.")
        items = s.execute(select(InvoiceItem).where(InvoiceItem.invoice_id == inv.id)).scalars().all()
        return _serialize_invoice(inv, items)


def update_draft_invoice(
    *,
    tenant_id: str,
    user_id: str,
    invoice_id: str,
    payload: InvoiceUpdateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        inv = s.execute(
            select(Invoice).where(Invoice.id == invoice_id).with_for_update()
        ).scalar_one_or_none()
        if inv is None:
            raise NotFoundError("Invoice not found.")
        if inv.status != "draft":
            raise BusinessRuleError("Issued or voided invoices are immutable and cannot be edited.")
        if inv.version != payload.expected_version:
            raise ConflictError("Invoice version conflict.", code="STALE_VERSION")

        settings_row = s.execute(
            select(TenantSetting).where(TenantSetting.tenant_id == tenant_id)
        ).scalar_one()

        if payload.due_date is not None:
            inv.due_date = payload.due_date
        if payload.notes is not None:
            inv.notes = payload.notes

        needs_recalc = any(
            x is not None
            for x in (
                payload.items,
                payload.tax_inclusive,
                payload.place_of_supply_state_code,
                payload.is_inter_state,
                payload.invoice_discount_minor,
            )
        )
        if needs_recalc:
            if payload.items is not None:
                meta_list, raw_list = _resolve_lines_from_inputs(s, payload.items)
            else:
                curr_items = (
                    s.execute(select(InvoiceItem).where(InvoiceItem.invoice_id == inv.id))
                    .scalars()
                    .all()
                )
                meta_list = [
                    {
                        "service_id": ci.service_id,
                        "item_name_snapshot": ci.item_name_snapshot,
                        "description": ci.description,
                        "unit_label": ci.unit_label,
                        "hsn_sac_code": ci.hsn_sac_code,
                        "quantity": Decimal(str(ci.quantity)),
                        "unit_price_minor": ci.unit_price_minor,
                        "tax_rate_bps": ci.tax_rate_bps,
                    }
                    for ci in curr_items
                ]
                raw_list = [
                    RawLineInput(
                        quantity=Decimal(str(ci.quantity)),
                        unit_price_minor=ci.unit_price_minor,
                        discount_minor=ci.discount_minor,
                        tax_rate_bps=ci.tax_rate_bps,
                    )
                    for ci in curr_items
                ]

            tax_inc = payload.tax_inclusive if payload.tax_inclusive is not None else inv.tax_inclusive
            pos_state = payload.place_of_supply_state_code or inv.place_of_supply_state_code
            is_inter = payload.is_inter_state if payload.is_inter_state is not None else inv.is_inter_state
            inv_disc = (
                payload.invoice_discount_minor
                if payload.invoice_discount_minor is not None
                else inv.invoice_discount_minor
            )
            gst_active = bool(settings_row.gst_enabled and inv.invoice_type != "bill_of_supply")
            calc = compute_invoice_totals(
                raw_lines=raw_list,
                invoice_discount_minor=inv_disc,
                gst_enabled=gst_active,
                tax_inclusive=tax_inc,
                is_inter_state=is_inter,
                apply_round_off=payload.apply_round_off,
            )

            s.execute(delete(InvoiceItem).where(InvoiceItem.invoice_id == inv.id))
            inv_items: list[InvoiceItem] = []
            for idx, (meta, line_calc) in enumerate(zip(meta_list, calc.lines, strict=True)):
                item = InvoiceItem(
                    id=new_uuid(),
                    invoice_id=inv.id,
                    service_id=meta["service_id"],
                    item_name_snapshot=meta["item_name_snapshot"],
                    description=meta["description"],
                    unit_label=meta["unit_label"],
                    hsn_sac_code=meta["hsn_sac_code"],
                    quantity=meta["quantity"],
                    unit_price_minor=meta["unit_price_minor"],
                    subtotal_minor=line_calc.subtotal_minor,
                    discount_minor=line_calc.line_discount_minor,
                    taxable_minor=line_calc.taxable_minor,
                    tax_rate_bps=meta["tax_rate_bps"] if gst_active else 0,
                    cgst_minor=line_calc.cgst_minor,
                    sgst_minor=line_calc.sgst_minor,
                    igst_minor=line_calc.igst_minor,
                    tax_minor=line_calc.tax_minor,
                    line_total_minor=line_calc.line_total_minor,
                    sort_order=idx,
                )
                inv_items.append(item)
                s.add(item)

            inv.tax_inclusive = tax_inc
            inv.place_of_supply_state_code = pos_state
            inv.is_inter_state = is_inter
            inv.subtotal_minor = calc.subtotal_minor
            inv.line_discount_minor = calc.line_discount_minor
            inv.invoice_discount_minor = calc.invoice_discount_minor
            inv.taxable_minor = calc.taxable_minor
            inv.cgst_minor = calc.cgst_minor
            inv.sgst_minor = calc.sgst_minor
            inv.igst_minor = calc.igst_minor
            inv.tax_minor = calc.tax_minor
            inv.round_off_minor = calc.round_off_minor
            inv.grand_total_minor = calc.grand_total_minor
            inv.balance_due_minor = calc.grand_total_minor
        else:
            inv_items = (
                s.execute(select(InvoiceItem).where(InvoiceItem.invoice_id == inv.id)).scalars().all()
            )

        inv.version += 1
        s.flush()
        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="invoice.draft_updated",
            resource_type="invoice",
            resource_id=inv.id,
            outcome="SUCCESS",
            after={"grandTotalMinor": inv.grand_total_minor},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_invoice(inv, inv_items)


def delete_draft_invoice(
    *,
    tenant_id: str,
    user_id: str,
    invoice_id: str,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        inv = s.execute(
            select(Invoice).where(Invoice.id == invoice_id).with_for_update()
        ).scalar_one_or_none()
        if inv is None:
            raise NotFoundError("Invoice not found.")
        if inv.status != "draft":
            raise BusinessRuleError("Only draft invoices can be deleted. Use void or credit note.")
        s.execute(delete(InvoiceItem).where(InvoiceItem.invoice_id == inv.id))
        s.delete(inv)
        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="invoice.draft_discarded",
            resource_type="invoice",
            resource_id=invoice_id,
            outcome="SUCCESS",
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return {"deleted": True, "id": invoice_id}


def issue_invoice(
    *,
    tenant_id: str,
    user_id: str,
    subscription: EffectiveSubscription,
    invoice_id: str,
    payload: InvoiceIssueRequest,
    idempotency_key: str | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[dict[str, Any], bool]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        idem_res = None
        if idempotency_key:
            req_hash = compute_request_hash(
                {"invoiceId": invoice_id, **payload.model_dump(by_alias=True, mode="json")}
            )
            idem_res = check_or_reserve_idempotency(
                s,
                scope="invoice_issue",
                tenant_id=tenant_id,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
            )
            if idem_res.is_replay and idem_res.cached_body is not None:
                return idem_res.cached_body, True

        inv = s.execute(
            select(Invoice).where(Invoice.id == invoice_id).with_for_update()
        ).scalar_one_or_none()
        if inv is None:
            raise NotFoundError("Invoice not found.")
        if inv.status != "draft":
            raise BusinessRuleError(f"Invoice is already '{inv.status}' and cannot be re-issued.")
        if inv.version != payload.expected_version:
            raise ConflictError("Invoice version conflict.", code="STALE_VERSION")

        items = s.execute(select(InvoiceItem).where(InvoiceItem.invoice_id == inv.id)).scalars().all()
        if not items:
            raise BusinessRuleError("Cannot issue an invoice with zero line items.")
        settings_row = s.execute(
            select(TenantSetting).where(TenantSetting.tenant_id == tenant_id)
        ).scalar_one()
        customer = s.execute(select(Customer).where(Customer.id == inv.customer_id)).scalar_one()

        _issue_invoice_in_tx(
            s,
            tenant_id=tenant_id,
            subscription=subscription,
            invoice=inv,
            items=items,
            settings_row=settings_row,
            customer=customer,
            issue_date=payload.issue_date,
        )
        inv.version += 1
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="invoice.issued",
            resource_type="invoice",
            resource_id=inv.id,
            outcome="SUCCESS",
            after={"invoiceNumber": inv.invoice_number, "grandTotalMinor": inv.grand_total_minor},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        result = _serialize_invoice(inv, items)
        if idem_res is not None:
            complete_idempotency(s, idem_res.record, status_code=200, response_body=result)
        return result, False


def void_invoice(
    *,
    tenant_id: str,
    user_id: str,
    invoice_id: str,
    payload: InvoiceVoidRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        inv = s.execute(
            select(Invoice).where(Invoice.id == invoice_id).with_for_update()
        ).scalar_one_or_none()
        if inv is None:
            raise NotFoundError("Invoice not found.")
        if inv.version != payload.expected_version:
            raise ConflictError("Invoice version conflict.", code="STALE_VERSION")
        if inv.status != "issued" or inv.paid_minor > 0:
            raise BusinessRuleError(
                "Only unpaid issued invoices can be voided. Issue a credit note instead."
            )

        before = {"status": inv.status}
        inv.status = "void"
        inv.voided_at = utcnow()
        inv.void_reason = payload.reason
        inv.balance_due_minor = 0
        inv.version += 1
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="invoice.voided",
            resource_type="invoice",
            resource_id=inv.id,
            outcome="SUCCESS",
            reason=payload.reason,
            before=before,
            after={"status": "void"},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        items = s.execute(select(InvoiceItem).where(InvoiceItem.invoice_id == inv.id)).scalars().all()
        return _serialize_invoice(inv, items)


def create_credit_note(
    *,
    tenant_id: str,
    user_id: str,
    subscription: EffectiveSubscription,
    invoice_id: str,
    payload: CreditNoteCreateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        orig = s.execute(
            select(Invoice).where(Invoice.id == invoice_id).with_for_update()
        ).scalar_one_or_none()
        if orig is None:
            raise NotFoundError("Original invoice not found.")
        if orig.invoice_type == "credit_note" or orig.status not in {
            "issued",
            "partially_paid",
            "paid",
        }:
            raise BusinessRuleError("Credit notes can only target issued or paid invoices.")

        remaining_creditable = orig.grand_total_minor - orig.credited_minor
        if payload.amount_minor > remaining_creditable:
            raise BusinessRuleError(
                f"Credit note amount exceeds remaining creditable total ({remaining_creditable} paise)."
            )

        settings_row = s.execute(
            select(TenantSetting).where(TenantSetting.tenant_id == tenant_id)
        ).scalar_one()
        customer = s.execute(select(Customer).where(Customer.id == orig.customer_id)).scalar_one()

        cn = Invoice(
            id=new_uuid(),
            invoice_type="credit_note",
            original_invoice_id=orig.id,
            customer_id=orig.customer_id,
            booking_id=orig.booking_id,
            order_id=orig.order_id,
            status="draft",
            tax_inclusive=False,
            place_of_supply_state_code=orig.place_of_supply_state_code,
            is_inter_state=orig.is_inter_state,
            currency=orig.currency,
            subtotal_minor=payload.amount_minor,
            taxable_minor=payload.amount_minor,
            grand_total_minor=payload.amount_minor,
            balance_due_minor=0,
            issue_date=payload.issue_date,
            notes=payload.reason,
        )
        s.add(cn)
        s.flush()
        cn_item = InvoiceItem(
            id=new_uuid(),
            invoice_id=cn.id,
            item_name_snapshot=f"Credit Note against {orig.invoice_number}",
            description=payload.reason,
            unit_label="unit",
            quantity=Decimal("1.000"),
            unit_price_minor=payload.amount_minor,
            subtotal_minor=payload.amount_minor,
            discount_minor=0,
            taxable_minor=payload.amount_minor,
            tax_rate_bps=0,
            line_total_minor=payload.amount_minor,
            sort_order=0,
        )
        s.add(cn_item)
        s.flush()

        _issue_invoice_in_tx(
            s,
            tenant_id=tenant_id,
            subscription=subscription,
            invoice=cn,
            items=[cn_item],
            settings_row=settings_row,
            customer=customer,
            issue_date=payload.issue_date,
        )

        orig.credited_minor += cn.grand_total_minor
        orig.balance_due_minor = max(0, orig.grand_total_minor - orig.credited_minor - orig.paid_minor)
        if orig.balance_due_minor == 0:
            orig.status = "paid"
        orig.version += 1
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="invoice.credit_note_issued",
            resource_type="invoice",
            resource_id=cn.id,
            outcome="SUCCESS",
            reason=payload.reason,
            after={
                "creditNoteNumber": cn.invoice_number,
                "originalInvoiceId": orig.id,
                "amountMinor": cn.grand_total_minor,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_invoice(cn, [cn_item])


def render_invoice_document(
    tenant_id: str,
    invoice_id: str,
    *,
    print_format: PrintFormat,
    as_pdf: bool,
    increment_print_count: bool = False,
) -> tuple[str | bytes, str]:
    """Render HTML or PDF strictly from frozen snapshot (drafts render live preview)."""
    with tenant_session(tenant_id, auto_commit=increment_print_count) as s:
        inv = s.execute(select(Invoice).where(Invoice.id == invoice_id)).scalar_one_or_none()
        if inv is None:
            raise NotFoundError("Invoice not found.")

        if inv.print_snapshot_json is not None:
            snapshot = inv.print_snapshot_json
        else:
            items = (
                s.execute(select(InvoiceItem).where(InvoiceItem.invoice_id == inv.id))
                .scalars()
                .all()
            )
            settings_row = s.execute(
                select(TenantSetting).where(TenantSetting.tenant_id == tenant_id)
            ).scalar_one()
            customer = s.execute(select(Customer).where(Customer.id == inv.customer_id)).scalar_one()
            snapshot = _build_snapshot(
                invoice=inv, items=items, settings_row=settings_row, customer=customer
            )

        is_reprint = inv.status != "draft" and inv.print_count > 0
        html = render_invoice_html(
            snapshot=snapshot,
            status=inv.status,
            paid_minor=inv.paid_minor,
            balance_due_minor=inv.balance_due_minor,
            print_format=print_format,
            is_reprint=is_reprint,
        )
        if increment_print_count:
            inv.print_count += 1
            s.flush()

        safe_num = (inv.invoice_number or "draft").replace("/", "-")
        if as_pdf:
            pdf_bytes = render_invoice_pdf(html)
            return pdf_bytes, f"invoice-{safe_num}-{print_format}.pdf"
        return html, f"invoice-{safe_num}-{print_format}.html"
