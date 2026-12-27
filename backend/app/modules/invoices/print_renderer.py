"""SSRF-safe Jinja2 + WeasyPrint HTML/PDF renderer for A4, 58mm & 80mm thermal receipts."""

from __future__ import annotations

import re
from typing import Any, Literal

from jinja2 import Environment, select_autoescape

from app.core.exceptions import AppError

PrintFormat = Literal["a4", "thermal80", "thermal58"]

_SAFE_DATA_IMAGE_RE = re.compile(r"^data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=\s]+$")

_ONES = (
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
)
_TENS = ("", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety")


def _two_digits(n: int) -> str:
    if n < 20:
        return _ONES[n]
    return f"{_TENS[n // 10]} {_ONES[n % 10]}".strip()


def _indian_int_to_words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts: list[str] = []
    crore = n // 10_000_000
    n %= 10_000_000
    lakh = n // 100_000
    n %= 100_000
    thousand = n // 1_000
    n %= 1_000
    hundred = n // 100
    n %= 100
    if crore:
        parts.append(f"{_indian_int_to_words(crore)} Crore")
    if lakh:
        parts.append(f"{_two_digits(lakh)} Lakh")
    if thousand:
        parts.append(f"{_two_digits(thousand)} Thousand")
    if hundred:
        parts.append(f"{_ONES[hundred]} Hundred")
    if n:
        parts.append(_two_digits(n))
    return " ".join(parts)


def amount_in_words_inr(paise: int) -> str:
    """Format integer paise into Indian Rupee words."""
    abs_paise = abs(int(paise))
    rupees = abs_paise // 100
    rem_paise = abs_paise % 100
    prefix = "Minus " if paise < 0 else ""
    if rem_paise:
        return f"{prefix}Rupees {_indian_int_to_words(rupees)} and {_two_digits(rem_paise)} Paise Only"
    return f"{prefix}Rupees {_indian_int_to_words(rupees)} Only"


def format_inr(paise: int) -> str:
    """Format integer paise cleanly as Indian Rupee string (e.g., ₹1,250.50)."""
    sign = "-" if paise < 0 else ""
    abs_p = abs(int(paise))
    rupees = abs_p // 100
    rem = abs_p % 100
    s = str(rupees)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted_int = ",".join(groups) + "," + last3
    else:
        formatted_int = s
    return f"{sign}₹{formatted_int}.{rem:02d}"


def safe_url_fetcher(url: str) -> dict[str, Any]:
    """Strict SSRF-safe WeasyPrint URL fetcher.

    Blocks ALL http/https/ftp/file/private/metadata URLs and SVGs.
    Allows ONLY inline base64 PNG/JPEG/WebP data URIs.
    """
    if _SAFE_DATA_IMAGE_RE.match(url):
        import base64

        header, _, b64_data = url.partition(",")
        mime = header.split(";")[0][5:]
        return {"string": base64.b64decode(b64_data), "mime_type": mime}
    raise ValueError(f"Blocked external or unsafe URL in PDF renderer: {url[:80]}")


_JINJA_ENV = Environment(autoescape=select_autoescape(["html", "xml"]))
_JINJA_ENV.filters["inr"] = format_inr

_A4_TEMPLATE = _JINJA_ENV.from_string(
    """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{{ doc_title }} {{ snapshot.invoiceNumber or "DRAFT" }}</title>
<style>
  @page { size: A4 portrait; margin: 12mm; }
  body { font-family: Arial, Helvetica, sans-serif; color: #111827; font-size: 11px; margin: 0; }
  .banner { text-align: center; font-weight: bold; padding: 6px; margin-bottom: 10px;
            border: 1px dashed #9ca3af; letter-spacing: 2px; color: #6b7280; }
  .header { display: flex; justify-content: space-between; border-bottom: 2px solid #111827; padding-bottom: 10px; }
  .studio-name { font-size: 18px; font-weight: bold; margin: 0 0 4px 0; }
  .meta-box { text-align: right; }
  .grid { display: flex; justify-content: space-between; margin: 12px 0; gap: 16px; }
  .card { width: 48%; }
  table { width: 100%; border-collapse: collapse; margin-top: 10px; }
  th, td { border: 1px solid #d1d5db; padding: 6px; text-align: left; }
  th { background: #f3f4f6; font-weight: bold; }
  .num { text-align: right; white-space: nowrap; }
  .totals { width: 45%; margin-left: auto; margin-top: 10px; }
  .totals td { border: none; border-bottom: 1px solid #e5e7eb; padding: 4px 6px; }
  .grand td { font-size: 13px; font-weight: bold; border-top: 2px solid #111827; border-bottom: 2px solid #111827; }
  .footer { margin-top: 18px; font-size: 10px; color: #374151; }
  tr { break-inside: avoid; }
</style>
</head>
<body>
  {% if watermark %}<div class="banner">{{ watermark }}</div>{% endif %}
  <div class="header">
    <div>
      <h1 class="studio-name">{{ snapshot.studio.displayName }}</h1>
      <div>{{ snapshot.studio.legalName }}</div>
      {% if snapshot.studio.address %}<div>{{ snapshot.studio.address }}</div>{% endif %}
      {% if snapshot.studio.phone %}<div>Phone: {{ snapshot.studio.phone }}</div>{% endif %}
      {% if snapshot.studio.gstin %}<div>GSTIN: {{ snapshot.studio.gstin }}</div>{% endif %}
    </div>
    <div class="meta-box">
      <div style="font-size:15px;font-weight:bold;">{{ doc_title }}</div>
      <div><strong>No:</strong> {{ snapshot.invoiceNumber or "DRAFT" }}</div>
      <div><strong>Date:</strong> {{ snapshot.issueDate or "-" }}</div>
      {% if snapshot.dueDate %}<div><strong>Due:</strong> {{ snapshot.dueDate }}</div>{% endif %}
      <div><strong>Status:</strong> {{ status|upper }}</div>
    </div>
  </div>

  <div class="grid">
    <div class="card">
      <strong>Bill To:</strong><br/>
      {{ snapshot.customer.fullName }}<br/>
      {% if snapshot.customer.address %}{{ snapshot.customer.address }}<br/>{% endif %}
      {% if snapshot.customer.phone %}Phone: {{ snapshot.customer.phone }}<br/>{% endif %}
      {% if snapshot.customer.gstin %}GSTIN: {{ snapshot.customer.gstin }}<br/>{% endif %}
    </div>
    <div class="card" style="text-align:right;">
      {% if snapshot.placeOfSupplyStateCode %}
      <div><strong>Place of Supply Code:</strong> {{ snapshot.placeOfSupplyStateCode }}</div>
      {% endif %}
      {% if snapshot.studio.upiId %}
      <div><strong>UPI ID:</strong> {{ snapshot.studio.upiId }}</div>
      {% endif %}
      {% if snapshot.studio.bankName %}
      <div><strong>Bank:</strong> {{ snapshot.studio.bankName }} ({{ snapshot.studio.bankAccountMasked or "" }})</div>
      {% endif %}
    </div>
  </div>

  <table>
    <thead>
      <tr>
        <th>#</th>
        <th>Item / Service</th>
        <th>HSN/SAC</th>
        <th class="num">Qty</th>
        <th class="num">Rate</th>
        <th class="num">Discount</th>
        <th class="num">Taxable</th>
        <th class="num">Tax</th>
        <th class="num">Total</th>
      </tr>
    </thead>
    <tbody>
      {% for item in snapshot["items"] %}
      <tr>
        <td>{{ loop.index }}</td>
        <td>{{ item.itemNameSnapshot }}{% if item.description %}<br/><small>{{ item.description }}</small>{% endif %}</td>
        <td>{{ item.hsnSacCode or "-" }}</td>
        <td class="num">{{ item.quantity }}</td>
        <td class="num">{{ item.unitPriceMinor|inr }}</td>
        <td class="num">{{ item.discountMinor|inr }}</td>
        <td class="num">{{ item.taxableMinor|inr }}</td>
        <td class="num">{{ item.taxMinor|inr }}</td>
        <td class="num">{{ item.lineTotalMinor|inr }}</td>
      </tr>
      {% endfor %}
    </tbody>
  </table>

  <table class="totals">
    <tr><td>Subtotal</td><td class="num">{{ snapshot.totals.subtotalMinor|inr }}</td></tr>
    {% if snapshot.totals.lineDiscountMinor or snapshot.totals.invoiceDiscountMinor %}
    <tr><td>Discount</td><td class="num">-{{ (snapshot.totals.lineDiscountMinor + snapshot.totals.invoiceDiscountMinor)|inr }}</td></tr>
    {% endif %}
    <tr><td>Taxable Value</td><td class="num">{{ snapshot.totals.taxableMinor|inr }}</td></tr>
    {% if snapshot.totals.isInterState %}
    <tr><td>IGST</td><td class="num">{{ snapshot.totals.igstMinor|inr }}</td></tr>
    {% else %}
    <tr><td>CGST</td><td class="num">{{ snapshot.totals.cgstMinor|inr }}</td></tr>
    <tr><td>SGST</td><td class="num">{{ snapshot.totals.sgstMinor|inr }}</td></tr>
    {% endif %}
    {% if snapshot.totals.roundOffMinor %}
    <tr><td>Round Off</td><td class="num">{{ snapshot.totals.roundOffMinor|inr }}</td></tr>
    {% endif %}
    <tr class="grand"><td>Grand Total</td><td class="num">{{ snapshot.totals.grandTotalMinor|inr }}</td></tr>
    <tr><td>Paid</td><td class="num">{{ paid_minor|inr }}</td></tr>
    <tr><td><strong>Balance Due</strong></td><td class="num"><strong>{{ balance_due_minor|inr }}</strong></td></tr>
  </table>

  <div class="footer">
    <div><strong>Amount in Words:</strong> {{ snapshot.amountInWords }}</div>
    {% if snapshot.terms %}<p><strong>Terms:</strong> {{ snapshot.terms }}</p>{% endif %}
    {% if snapshot.footerNote %}<p>{{ snapshot.footerNote }}</p>{% endif %}
  </div>
</body>
</html>"""
)

_THERMAL_TEMPLATE = _JINJA_ENV.from_string(
    """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{{ snapshot.invoiceNumber or "DRAFT" }}</title>
<style>
  @page { size: {{ width_mm }}mm auto; margin: 2mm; }
  body { font-family: "Courier New", Courier, monospace; font-size: {{ font_px }}px; color: #000; margin: 0; width: {{ content_mm }}mm; }
  .center { text-align: center; }
  .bold { font-weight: bold; }
  .rule { border-top: 1px dashed #000; margin: 4px 0; }
  .row { display: flex; justify-content: space-between; }
  .item { margin-bottom: 3px; }
</style>
</head>
<body>
  {% if watermark %}<div class="center bold">*** {{ watermark }} ***</div>{% endif %}
  <div class="center bold">{{ snapshot.studio.displayName }}</div>
  {% if snapshot.studio.phone %}<div class="center">{{ snapshot.studio.phone }}</div>{% endif %}
  {% if snapshot.studio.gstin %}<div class="center">GSTIN: {{ snapshot.studio.gstin }}</div>{% endif %}
  <div class="rule"></div>
  <div>No: {{ snapshot.invoiceNumber or "DRAFT" }}</div>
  <div>Date: {{ snapshot.issueDate or "-" }}</div>
  <div>Cust: {{ snapshot.customer.fullName }}</div>
  {% if snapshot.customer.phone %}<div>Ph: {{ snapshot.customer.phone }}</div>{% endif %}
  <div class="rule"></div>
  {% for item in snapshot["items"] %}
  <div class="item">
    <div class="bold">{{ item.itemNameSnapshot }}</div>
    <div class="row"><span>{{ item.quantity }} x {{ item.unitPriceMinor|inr }}</span><span>{{ item.lineTotalMinor|inr }}</span></div>
  </div>
  {% endfor %}
  <div class="rule"></div>
  <div class="row"><span>Subtotal</span><span>{{ snapshot.totals.subtotalMinor|inr }}</span></div>
  {% if snapshot.totals.taxMinor %}<div class="row"><span>GST</span><span>{{ snapshot.totals.taxMinor|inr }}</span></div>{% endif %}
  {% if snapshot.totals.roundOffMinor %}<div class="row"><span>Round Off</span><span>{{ snapshot.totals.roundOffMinor|inr }}</span></div>{% endif %}
  <div class="row bold"><span>TOTAL</span><span>{{ snapshot.totals.grandTotalMinor|inr }}</span></div>
  <div class="row"><span>Paid</span><span>{{ paid_minor|inr }}</span></div>
  <div class="row bold"><span>Balance</span><span>{{ balance_due_minor|inr }}</span></div>
  <div class="rule"></div>
  {% if snapshot.thermalFooter %}<div class="center">{{ snapshot.thermalFooter }}</div>{% endif %}
  <div class="center">Thank you!</div>
</body>
</html>"""
)


def render_invoice_html(
    *,
    snapshot: dict[str, Any],
    status: str,
    paid_minor: int,
    balance_due_minor: int,
    print_format: PrintFormat = "a4",
    is_reprint: bool = False,
) -> str:
    """Render XSS-escaped HTML for A4, 80mm thermal, or 58mm thermal printing."""
    watermark: str | None = None
    if status == "draft":
        watermark = "DRAFT"
    elif status == "void":
        watermark = "VOID"
    elif is_reprint:
        watermark = "REPRINT / DUPLICATE COPY"

    inv_type = snapshot.get("invoiceType", "tax_invoice")
    doc_title_map = {
        "tax_invoice": "TAX INVOICE",
        "bill_of_supply": "BILL OF SUPPLY",
        "receipt": "RECEIPT",
        "credit_note": "CREDIT NOTE",
    }
    doc_title = doc_title_map.get(inv_type, "INVOICE")

    if print_format == "a4":
        return _A4_TEMPLATE.render(
            snapshot=snapshot,
            status=status,
            paid_minor=paid_minor,
            balance_due_minor=balance_due_minor,
            watermark=watermark,
            doc_title=doc_title,
        )

    width_mm = 80 if print_format == "thermal80" else 58
    content_mm = 72 if print_format == "thermal80" else 48
    font_px = 11 if print_format == "thermal80" else 9
    return _THERMAL_TEMPLATE.render(
        snapshot=snapshot,
        status=status,
        paid_minor=paid_minor,
        balance_due_minor=balance_due_minor,
        watermark=watermark,
        width_mm=width_mm,
        content_mm=content_mm,
        font_px=font_px,
    )


def render_invoice_pdf(html_content: str) -> bytes:
    """Convert HTML to PDF via WeasyPrint with strict SSRF-safe `url_fetcher`."""
    try:
        from weasyprint import HTML  # type: ignore[import-untyped]
    except (ImportError, OSError) as exc:
        raise AppError(
            status_code=503,
            code="PDF_ENGINE_UNAVAILABLE",
            message=(
                "WeasyPrint PDF engine system libraries (GTK/Pango) are unavailable "
                "on this host. Use HTML print view or install GTK/Pango runtime."
            ),
        ) from exc

    return HTML(string=html_content, url_fetcher=safe_url_fetcher).write_pdf()
