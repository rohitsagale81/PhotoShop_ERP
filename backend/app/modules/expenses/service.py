"""Service layer for Studio Expenses (strictly tenant-scoped inside `tenant_session`)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import func, or_, select

from app.core.audit import write_audit_log
from app.core.exceptions import ConflictError, NotFoundError
from app.core.idempotency import (
    check_or_reserve_idempotency,
    complete_idempotency,
    compute_request_hash,
)
from app.db.base import new_uuid, utcnow
from app.db.models import Expense
from app.db.session import tenant_session
from app.modules.expenses.schemas import (
    ExpenseCreateRequest,
    ExpenseUpdateRequest,
    ReceiptMetadataInput,
)
from app.modules.reports.schemas import build_safe_csv

_EXT_NORMALIZATION = {".jpeg": ".jpg", ".jpg": ".jpg", ".png": ".png", ".webp": ".webp", ".pdf": ".pdf"}


def _build_receipt_key(tenant_id: str, filename: str) -> str:
    ext = _EXT_NORMALIZATION[PurePosixPath(filename).suffix.lower()]
    return f"tenants/{tenant_id}/expenses/receipts/{new_uuid()}{ext}"


def _serialize_expense(e: Expense) -> dict[str, Any]:
    return {
        "id": e.id,
        "tenantId": e.tenant_id,
        "category": e.category,
        "title": e.title,
        "vendorName": e.vendor_name,
        "amountPaise": e.amount_paise,
        "taxPaise": e.tax_paise,
        "totalPaise": e.amount_paise + e.tax_paise,
        "paymentMode": e.payment_mode,
        "expenseDate": e.expense_date.isoformat(),
        "referenceNo": e.reference_no,
        "notes": e.notes,
        "receipt": (
            {
                "objectKey": e.receipt_key,
                "mimeType": e.receipt_mime_type,
                "sizeBytes": e.receipt_size_bytes,
            }
            if e.receipt_key
            else None
        ),
        "version": e.version,
        "archivedAt": e.archived_at.isoformat() if e.archived_at else None,
        "createdAt": e.created_at.isoformat(),
        "updatedAt": e.updated_at.isoformat(),
    }


def create_expense(
    *,
    tenant_id: str,
    user_id: str,
    payload: ExpenseCreateRequest,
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
                scope="expense_create",
                tenant_id=tenant_id,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
            )
            if idem_res.is_replay and idem_res.cached_body is not None:
                return idem_res.cached_body, True

        receipt_key = None
        receipt_mime = None
        receipt_size = None
        if payload.receipt is not None:
            receipt_key = _build_receipt_key(tenant_id, payload.receipt.filename)
            receipt_mime = payload.receipt.mime_type
            receipt_size = payload.receipt.size_bytes

        row = Expense(
            id=new_uuid(),
            category=payload.category,
            title=payload.title,
            vendor_name=payload.vendor_name,
            amount_paise=payload.amount_paise,
            tax_paise=payload.tax_paise,
            payment_mode=payload.payment_mode,
            expense_date=payload.expense_date,
            reference_no=payload.reference_no,
            notes=payload.notes,
            receipt_key=receipt_key,
            receipt_mime_type=receipt_mime,
            receipt_size_bytes=receipt_size,
        )
        s.add(row)
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="expense.created",
            resource_type="expense",
            resource_id=row.id,
            outcome="SUCCESS",
            after={
                "category": row.category,
                "amountPaise": row.amount_paise,
                "taxPaise": row.tax_paise,
                "paymentMode": row.payment_mode,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        result = _serialize_expense(row)
        if idem_res is not None:
            complete_idempotency(s, idem_res.record, status_code=201, response_body=result)
        return result, False


def list_expenses(
    tenant_id: str,
    *,
    category: str | None = None,
    payment_mode: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: str | None = None,
    status_filter: str = "active",
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    bounded_limit = max(1, min(limit, 200))
    bounded_offset = max(0, offset)

    with tenant_session(tenant_id, auto_commit=False) as s:
        stmt = select(Expense)
        if status_filter == "active":
            stmt = stmt.where(Expense.archived_at.is_(None))
        elif status_filter == "archived":
            stmt = stmt.where(Expense.archived_at.is_not(None))
        if category:
            stmt = stmt.where(Expense.category == category)
        if payment_mode:
            stmt = stmt.where(Expense.payment_mode == payment_mode)
        if date_from:
            stmt = stmt.where(Expense.expense_date >= date_from)
        if date_to:
            stmt = stmt.where(Expense.expense_date <= date_to)
        if q and q.strip():
            pat = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    Expense.title.ilike(pat),
                    Expense.vendor_name.ilike(pat),
                    Expense.reference_no.ilike(pat),
                )
            )

        rows = (
            s.execute(
                stmt.order_by(Expense.expense_date.desc(), Expense.created_at.desc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            .scalars()
            .all()
        )

        # Summary across matching active (or filtered) scope.
        subq = stmt.subquery()
        cat_rows = s.execute(
            select(
                subq.c.category,
                func.coalesce(func.sum(subq.c.amount_paise), 0),
                func.coalesce(func.sum(subq.c.tax_paise), 0),
            ).group_by(subq.c.category)
        ).all()

        total_amount = 0
        total_tax = 0
        equipment_purchases = 0
        by_category: list[dict[str, Any]] = []
        for cat, amt, tax in cat_rows:
            amt_i = int(amt)
            tax_i = int(tax)
            total_amount += amt_i
            total_tax += tax_i
            if cat in {"equipment_purchase", "frames_albums", "printing_material"}:
                equipment_purchases += amt_i + tax_i
            by_category.append(
                {
                    "category": cat,
                    "amountPaise": amt_i,
                    "taxPaise": tax_i,
                    "totalPaise": amt_i + tax_i,
                }
            )
        by_category.sort(key=lambda x: x["totalPaise"], reverse=True)

        return {
            "items": [_serialize_expense(r) for r in rows],
            "summary": {
                "totalAmountPaise": total_amount,
                "totalTaxPaise": total_tax,
                "totalSpendPaise": total_amount + total_tax,
                "equipmentAndProductPaise": equipment_purchases,
                "byCategory": by_category,
            },
            "limit": bounded_limit,
            "offset": bounded_offset,
        }


def get_expense(tenant_id: str, expense_id: str) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        row = s.execute(select(Expense).where(Expense.id == expense_id)).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Expense not found.")
        return _serialize_expense(row)


def update_expense(
    *,
    tenant_id: str,
    user_id: str,
    expense_id: str,
    payload: ExpenseUpdateRequest,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Expense).where(Expense.id == expense_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Expense not found.")
        if row.version != payload.expected_version:
            raise ConflictError(
                "Expense was modified by another request. Reload and retry.",
                code="STALE_VERSION",
            )

        updates = payload.model_dump(exclude_unset=True, exclude={"expected_version"})
        for field, value in updates.items():
            setattr(row, field, value)
        row.version += 1
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="expense.updated",
            resource_type="expense",
            resource_id=row.id,
            outcome="SUCCESS",
            after={"amountPaise": row.amount_paise, "taxPaise": row.tax_paise},
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_expense(row)


def register_expense_receipt(
    *,
    tenant_id: str,
    user_id: str,
    expense_id: str,
    payload: ReceiptMetadataInput,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Expense).where(Expense.id == expense_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Expense not found.")
        row.receipt_key = _build_receipt_key(tenant_id, payload.filename)
        row.receipt_mime_type = payload.mime_type
        row.receipt_size_bytes = payload.size_bytes
        row.version += 1
        s.flush()

        write_audit_log(
            s,
            actor_type="STUDIO_OWNER",
            actor_id=user_id,
            tenant_id=tenant_id,
            action="expense.receipt_attached",
            resource_type="expense",
            resource_id=row.id,
            outcome="SUCCESS",
            after={
                "receiptKey": row.receipt_key,
                "mimeType": row.receipt_mime_type,
                "sizeBytes": row.receipt_size_bytes,
            },
            request_id=request_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return _serialize_expense(row)


def archive_expense(
    *,
    tenant_id: str,
    user_id: str,
    expense_id: str,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Expense).where(Expense.id == expense_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Expense not found.")
        if row.archived_at is None:
            row.archived_at = utcnow()
            row.version += 1
            s.flush()
            write_audit_log(
                s,
                actor_type="STUDIO_OWNER",
                actor_id=user_id,
                tenant_id=tenant_id,
                action="expense.archived",
                resource_type="expense",
                resource_id=row.id,
                outcome="SUCCESS",
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        return _serialize_expense(row)


def restore_expense(
    *,
    tenant_id: str,
    user_id: str,
    expense_id: str,
    request_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=True) as s:
        row = s.execute(
            select(Expense).where(Expense.id == expense_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Expense not found.")
        if row.archived_at is not None:
            row.archived_at = None
            row.version += 1
            s.flush()
            write_audit_log(
                s,
                actor_type="STUDIO_OWNER",
                actor_id=user_id,
                tenant_id=tenant_id,
                action="expense.restored",
                resource_type="expense",
                resource_id=row.id,
                outcome="SUCCESS",
                request_id=request_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        return _serialize_expense(row)


def export_expenses_csv(
    tenant_id: str,
    *,
    category: str | None = None,
    payment_mode: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[str, str]:
    data = list_expenses(
        tenant_id,
        category=category,
        payment_mode=payment_mode,
        date_from=date_from,
        date_to=date_to,
        status_filter="active",
        limit=200,
        offset=0,
    )
    headers = [
        "Date",
        "Category",
        "Title",
        "Vendor",
        "Mode",
        "Amount (Paise)",
        "Tax (Paise)",
        "Total (Paise)",
        "Reference",
    ]
    rows = [
        [
            e["expenseDate"],
            e["category"],
            e["title"],
            e["vendorName"] or "",
            e["paymentMode"],
            e["amountPaise"],
            e["taxPaise"],
            e["totalPaise"],
            e["referenceNo"] or "",
        ]
        for e in data["items"]
    ]
    return build_safe_csv(headers, rows), "photostudio-expenses.csv"
