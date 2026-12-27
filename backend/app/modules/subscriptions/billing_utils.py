"""Shared pure helpers for SaaS Billing (integer paise GST math & SAAS FY numbering)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SubscriptionInvoice


@dataclass(frozen=True)
class SaasGstTotals:
    """Integer-paise GST breakdown for a SaaS subscription invoice."""

    subtotal_minor: int
    discount_minor: int
    taxable_minor: int
    cgst_minor: int
    sgst_minor: int
    igst_minor: int
    tax_minor: int
    grand_total_minor: int


def compute_fy_label(now_utc: datetime, tz_name: str = "Asia/Kolkata", fy_start_month: int = 4) -> str:
    """Compute April-March India financial year label (e.g., '2026-27')."""
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    local_dt = now_utc.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
    start_year = local_dt.year - 1 if local_dt.month < fy_start_month else local_dt.year
    if fy_start_month == 1:
        return f"{start_year:04d}"
    return f"{start_year:04d}-{(start_year + 1) % 100:02d}"


def _round_half_up(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def compute_saas_gst_totals(
    *,
    subtotal_minor: int,
    discount_minor: int = 0,
    tax_rate_bps: int = 1800,
    is_inter_state: bool = True,
) -> SaasGstTotals:
    """Compute exact integer-paise GST totals (zero floating-point math)."""
    if subtotal_minor < 0 or discount_minor < 0 or discount_minor > subtotal_minor:
        raise ValueError("Invalid SaaS invoice subtotal or discount values.")
    taxable = subtotal_minor - discount_minor
    raw_tax = Decimal(taxable) * Decimal(tax_rate_bps) / Decimal(10000)
    tax_minor = _round_half_up(raw_tax)
    if is_inter_state:
        cgst = 0
        sgst = 0
        igst = tax_minor
    else:
        cgst = tax_minor // 2
        sgst = tax_minor - cgst
        igst = 0
    return SaasGstTotals(
        subtotal_minor=subtotal_minor,
        discount_minor=discount_minor,
        taxable_minor=taxable,
        cgst_minor=cgst,
        sgst_minor=sgst,
        igst_minor=igst,
        tax_minor=tax_minor,
        grand_total_minor=taxable + tax_minor,
    )


def next_saas_invoice_number(session: Session, fiscal_year: str) -> str:
    """Generate sequential platform-global SaaS invoice number (e.g., SAAS/2026-27/0001).

    Locks existing latest row for that FY inside the caller's InnoDB transaction.
    Strictly separate from studio `document_sequences` / `invoices`.
    """
    prefix = f"SAAS/{fiscal_year}/"
    latest = session.execute(
        select(SubscriptionInvoice.invoice_number)
        .where(SubscriptionInvoice.fiscal_year == fiscal_year)
        .order_by(SubscriptionInvoice.invoice_number.desc())
        .limit(1)
        .with_for_update()
    ).scalar_one_or_none()

    if latest is None or not latest.startswith(prefix):
        seq = 1
    else:
        tail = latest[len(prefix) :]
        seq = int(tail) + 1 if tail.isdigit() else 1
    return f"{prefix}{seq:04d}"
