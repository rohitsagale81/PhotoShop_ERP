"""Reports query helper types & safe CSV export utility."""

from __future__ import annotations

import csv
import io
from typing import Any, Literal

ReportExportKind = Literal[
    "revenue",
    "payments",
    "pending",
    "customers",
    "services",
    "bookings-orders",
]

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def neutralize_csv_cell(value: Any) -> str:
    """Neutralize Excel/Sheets formula injection on exported CSV text cells."""
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def build_safe_csv(headers: list[str], rows: list[list[Any]]) -> str:
    """Serialize rows into UTF-8 CSV with formula-injection neutralization."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([neutralize_csv_cell(h) for h in headers])
    for row in rows:
        writer.writerow([neutralize_csv_cell(cell) for cell in row])
    return buf.getvalue()
