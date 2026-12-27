"""Shared tenant-plane helpers: locked FY document numbering, usage counters, line math."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError
from app.db.base import new_uuid, utcnow
from app.db.models import DocumentSequence, TenantSetting, UsageCounter
from app.modules.subscriptions.billing_utils import compute_fy_label

_PREFIX_ATTR_MAP = {
    "invoice": ("invoice_prefix", "INV"),
    "credit_note": ("credit_note_prefix", "CN"),
    "receipt": ("receipt_prefix", "RCPT"),
    "booking": ("booking_prefix", "BKG"),
    "order": ("order_prefix", "ORD"),
}


@dataclass(frozen=True)
class LineItemCalc:
    """Exact integer-paise line calculation result (zero floating-point math)."""

    subtotal_minor: int
    discount_minor: int
    taxable_minor: int
    tax_minor: int
    line_total_minor: int


def round_paise(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def calculate_line_item_totals(
    *,
    quantity: Decimal,
    unit_price_minor: int,
    discount_minor: int = 0,
    tax_rate_bps: int = 0,
    tax_inclusive: bool = False,
) -> LineItemCalc:
    """Calculate exact line totals in integer paise using Decimal ROUND_HALF_UP."""
    if quantity <= 0:
        raise BusinessRuleError("Line item quantity must be greater than zero.")
    if unit_price_minor < 0 or discount_minor < 0:
        raise BusinessRuleError("Unit price and discount cannot be negative.")

    subtotal_minor = round_paise(Decimal(str(quantity)) * Decimal(unit_price_minor))
    if discount_minor > subtotal_minor:
        raise BusinessRuleError("Line item discount cannot exceed line subtotal.")

    net_after_discount = subtotal_minor - discount_minor
    if tax_rate_bps <= 0:
        return LineItemCalc(
            subtotal_minor=subtotal_minor,
            discount_minor=discount_minor,
            taxable_minor=net_after_discount,
            tax_minor=0,
            line_total_minor=net_after_discount,
        )

    rate = Decimal(tax_rate_bps) / Decimal(10000)
    if tax_inclusive:
        taxable_dec = Decimal(net_after_discount) / (Decimal(1) + rate)
        taxable_minor = round_paise(taxable_dec)
        tax_minor = net_after_discount - taxable_minor
        line_total_minor = net_after_discount
    else:
        taxable_minor = net_after_discount
        tax_minor = round_paise(Decimal(taxable_minor) * rate)
        line_total_minor = taxable_minor + tax_minor

    return LineItemCalc(
        subtotal_minor=subtotal_minor,
        discount_minor=discount_minor,
        taxable_minor=taxable_minor,
        tax_minor=tax_minor,
        line_total_minor=line_total_minor,
    )


def next_tenant_document_number(
    session: Session,
    *,
    tenant_id: str,
    doc_type: str,
    now_utc: datetime | None = None,
) -> tuple[str, str]:
    """Generate gap-free-per-FY sequential number locked via InnoDB SELECT ... FOR UPDATE.

    Returns `(formatted_number, fiscal_year)` e.g. `('BKG/2026-27/0001', '2026-27')`.
    """
    if doc_type not in _PREFIX_ATTR_MAP:
        raise ValueError(f"Unsupported doc_type '{doc_type}'.")

    ts = now_utc or utcnow()
    settings_row = session.execute(
        select(TenantSetting).where(TenantSetting.tenant_id == tenant_id)
    ).scalar_one_or_none()
    tz_name = settings_row.timezone if settings_row else "Asia/Kolkata"
    fy_start = settings_row.fy_start_month if settings_row else 4
    attr_name, fallback_prefix = _PREFIX_ATTR_MAP[doc_type]
    prefix = getattr(settings_row, attr_name, fallback_prefix) if settings_row else fallback_prefix
    fy = compute_fy_label(ts, tz_name, fy_start_month=fy_start)

    # Lock directly first to prevent InnoDB S->X insert deadlocks under concurrent writes.
    lock_stmt = (
        select(DocumentSequence)
        .where(
            DocumentSequence.tenant_id == tenant_id,
            DocumentSequence.doc_type == doc_type,
            DocumentSequence.fiscal_year == fy,
        )
        .with_for_update()
    )
    seq = session.execute(lock_stmt).scalar_one_or_none()
    if seq is None:
        ensure_stmt = (
            mysql_insert(DocumentSequence)
            .values(
                id=new_uuid(),
                tenant_id=tenant_id,
                doc_type=doc_type,
                series_prefix=prefix,
                fiscal_year=fy,
                next_value=1,
                padding_width=4,
                created_at=ts,
                updated_at=ts,
            )
            .on_duplicate_key_update(next_value=DocumentSequence.next_value)
        )
        session.connection().execute(ensure_stmt)
        seq = session.execute(lock_stmt).scalar_one()

    num_val = seq.next_value
    seq.next_value += 1
    seq.updated_at = ts
    session.flush()
    return f"{seq.series_prefix}/{fy}/{num_val:0{seq.padding_width}d}", fy


def decrement_usage_counter(
    session: Session,
    *,
    tenant_id: str,
    metric_key: str,
    delta: int = 1,
    period_key: str = "total",
) -> int:
    """Safely decrement a usage counter (clamped at 0) when soft-archiving a record."""
    if delta < 1:
        raise ValueError("Decrement delta must be >= 1.")
    lock_stmt = (
        select(UsageCounter)
        .where(
            UsageCounter.tenant_id == tenant_id,
            UsageCounter.metric_key == metric_key,
            UsageCounter.period_key == period_key,
        )
        .with_for_update()
    )
    counter = session.execute(lock_stmt).scalar_one_or_none()
    if counter is None:
        return 0
    counter.current_value = max(0, counter.current_value - delta)
    counter.updated_at = utcnow()
    session.flush()
    return counter.current_value
