"""Deterministic integer-paise India GST invoice calculator (zero float arithmetic)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from app.core.exceptions import BusinessRuleError


def round_paise(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class RawLineInput:
    quantity: Decimal
    unit_price_minor: int
    discount_minor: int
    tax_rate_bps: int


@dataclass(frozen=True)
class ComputedLine:
    subtotal_minor: int
    line_discount_minor: int
    taxable_minor: int
    cgst_minor: int
    sgst_minor: int
    igst_minor: int
    tax_minor: int
    line_total_minor: int


@dataclass(frozen=True)
class ComputedInvoiceTotals:
    lines: list[ComputedLine]
    subtotal_minor: int
    line_discount_minor: int
    invoice_discount_minor: int
    taxable_minor: int
    cgst_minor: int
    sgst_minor: int
    igst_minor: int
    tax_minor: int
    round_off_minor: int
    grand_total_minor: int


def compute_invoice_totals(
    *,
    raw_lines: list[RawLineInput],
    invoice_discount_minor: int = 0,
    gst_enabled: bool = False,
    tax_inclusive: bool = False,
    is_inter_state: bool = False,
    apply_round_off: bool = True,
) -> ComputedInvoiceTotals:
    """Compute exact invoice & per-line GST totals in integer paise.

    Order:
      1. line subtotal = round_half_up(qty * unit_price_minor)
      2. line net = line_subtotal - line_discount_minor (must be >= 0)
      3. proportional allocation of invoice_discount_minor across positive line nets
      4. tax extraction (inclusive) or tax addition (exclusive)
      5. CGST/SGST (intra-state) or IGST (inter-state) split
      6. optional round-off to nearest rupee (clamped within [-99, +99] paise)
    """
    if not raw_lines:
        raise BusinessRuleError("Invoice must contain at least one line item.")
    if invoice_discount_minor < 0:
        raise BusinessRuleError("Invoice discount cannot be negative.")

    subtotals: list[int] = []
    line_discounts: list[int] = []
    nets: list[int] = []

    for line in raw_lines:
        if line.quantity <= 0:
            raise BusinessRuleError("Invoice line quantity must be greater than zero.")
        if line.unit_price_minor < 0 or line.discount_minor < 0:
            raise BusinessRuleError("Line price and discount cannot be negative.")
        sub = round_paise(Decimal(str(line.quantity)) * Decimal(line.unit_price_minor))
        if line.discount_minor > sub:
            raise BusinessRuleError("Line discount cannot exceed line subtotal.")
        subtotals.append(sub)
        line_discounts.append(line.discount_minor)
        nets.append(sub - line.discount_minor)

    total_net = sum(nets)
    if invoice_discount_minor > total_net:
        raise BusinessRuleError("Invoice discount cannot exceed net subtotal after line discounts.")

    # Allocate invoice-level discount proportionally across lines; remainder goes to last positive line.
    allocated = [0] * len(nets)
    if invoice_discount_minor > 0 and total_net > 0:
        positive_indices = [i for i, v in enumerate(nets) if v > 0]
        running = 0
        for idx in positive_indices[:-1]:
            share = round_paise(
                Decimal(invoice_discount_minor) * Decimal(nets[idx]) / Decimal(total_net)
            )
            share = min(share, nets[idx], invoice_discount_minor - running)
            allocated[idx] = share
            running += share
        last_idx = positive_indices[-1]
        allocated[last_idx] = invoice_discount_minor - running

    computed_lines: list[ComputedLine] = []
    for i, line in enumerate(raw_lines):
        after_alloc = nets[i] - allocated[i]
        eff_bps = line.tax_rate_bps if gst_enabled else 0
        if eff_bps <= 0 or after_alloc == 0:
            taxable = after_alloc
            tax = 0
            line_total = after_alloc
        else:
            rate = Decimal(eff_bps) / Decimal(10000)
            if tax_inclusive:
                taxable = round_paise(Decimal(after_alloc) / (Decimal(1) + rate))
                tax = after_alloc - taxable
                line_total = after_alloc
            else:
                taxable = after_alloc
                tax = round_paise(Decimal(taxable) * rate)
                line_total = taxable + tax

        if is_inter_state:
            cgst = 0
            sgst = 0
            igst = tax
        else:
            cgst = tax // 2
            sgst = tax - cgst
            igst = 0

        computed_lines.append(
            ComputedLine(
                subtotal_minor=subtotals[i],
                line_discount_minor=line_discounts[i],
                taxable_minor=taxable,
                cgst_minor=cgst,
                sgst_minor=sgst,
                igst_minor=igst,
                tax_minor=tax,
                line_total_minor=line_total,
            )
        )

    tot_taxable = sum(c.taxable_minor for c in computed_lines)
    tot_cgst = sum(c.cgst_minor for c in computed_lines)
    tot_sgst = sum(c.sgst_minor for c in computed_lines)
    tot_igst = sum(c.igst_minor for c in computed_lines)
    tot_tax = sum(c.tax_minor for c in computed_lines)
    raw_grand = tot_taxable + tot_tax

    round_off = 0
    if apply_round_off:
        rem = raw_grand % 100
        if rem != 0:
            round_off = -rem if rem < 50 else (100 - rem)
        round_off = max(-99, min(99, round_off))

    return ComputedInvoiceTotals(
        lines=computed_lines,
        subtotal_minor=sum(subtotals),
        line_discount_minor=sum(line_discounts),
        invoice_discount_minor=invoice_discount_minor,
        taxable_minor=tot_taxable,
        cgst_minor=tot_cgst,
        sgst_minor=tot_sgst,
        igst_minor=tot_igst,
        tax_minor=tot_tax,
        round_off_minor=round_off,
        grand_total_minor=raw_grand + round_off,
    )
