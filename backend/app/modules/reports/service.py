"""Service layer for tenant-scoped Studio Dashboard metrics & plan-gated reports."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
import threading
import time as _mono_time
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.db.base import utcnow
from app.db.models import (
    Booking,
    Customer,
    Expense,
    Invoice,
    InvoiceItem,
    Order,
    Payment,
    SupportTicket,
    TenantSetting,
    UsageCounter,
)
from app.db.session import control_plane_session, register_tenant_write_hook, tenant_session
from app.modules.reports.schemas import build_safe_csv
from app.modules.subscriptions.guards import EffectiveSubscription, current_period_key


def _tenant_tz(session, tenant_id: str) -> ZoneInfo:
    tz_name = session.execute(
        select(TenantSetting.timezone).where(TenantSetting.tenant_id == tenant_id)
    ).scalar_one_or_none()
    try:
        return ZoneInfo(tz_name or "Asia/Kolkata")
    except Exception:
        return ZoneInfo("Asia/Kolkata")


def _local_date_bounds_utc(
    d_from: date, d_to: date, tz: ZoneInfo
) -> tuple[datetime, datetime]:
    utc = ZoneInfo("UTC")
    start_utc = datetime.combine(d_from, time.min, tzinfo=tz).astimezone(utc).replace(tzinfo=None)
    end_utc = (
        datetime.combine(d_to + timedelta(days=1), time.min, tzinfo=tz)
        .astimezone(utc)
        .replace(tzinfo=None)
    )
    return start_utc, end_utc


def _signed_payment_amount(payment_type: str, amount_minor: int) -> int:
    return -amount_minor if payment_type in {"refund", "reversal"} else amount_minor


def _compute_sale_window(
    sales_period: str, local_today: date
) -> tuple[str, date, date, date, date, date]:
    """Return (label, cur_from, cur_to, prev_from, prev_to, trend_end)."""
    if sales_period == "yesterday":
        y = local_today - timedelta(days=1)
        prev = local_today - timedelta(days=2)
        return "Yesterday's Sale", y, y, prev, prev, y
    if sales_period == "last_7d":
        cur_from = local_today - timedelta(days=6)
        prev_to = cur_from - timedelta(days=1)
        prev_from = prev_to - timedelta(days=6)
        return "Last Week's Sale", cur_from, local_today, prev_from, prev_to, local_today
    y = local_today - timedelta(days=1)
    return "Today's Sale", local_today, local_today, y, y, local_today


def _safe_delta_bps(delta_minor: int, previous_minor: int) -> int | None:
    """Compute integer basis-point change without floating-point math."""
    if previous_minor <= 0:
        return None
    return (delta_minor * 10000) // previous_minor


# Bounded short-TTL cache for dashboard summaries (strictly keyed by (tenant_id, period)).
_DASH_CACHE_TTL_SECONDS = 15.0
_DASH_CACHE_MAX_ENTRIES = 2048
_DASH_CACHE_LOCK = threading.RLock()
_DASH_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}


def invalidate_dashboard_cache(tenant_id: str) -> None:
    """Evict cached dashboard summaries for a single tenant immediately."""
    tid = str(tenant_id)
    with _DASH_CACHE_LOCK:
        for key in [k for k in _DASH_CACHE if k[0] == tid]:
            _DASH_CACHE.pop(key, None)


register_tenant_write_hook(invalidate_dashboard_cache)


def get_dashboard_summary(
    tenant_id: str,
    *,
    sales_period: str = "today",
    use_cache: bool = True,
) -> dict[str, Any]:
    """Return owner dashboard metrics strictly scoped to `tenant_id` in tenant TZ."""
    now_utc = utcnow()
    utc = ZoneInfo("UTC")
    normalized_period = (
        sales_period if sales_period in {"today", "yesterday", "last_7d"} else "today"
    )
    cache_key = (str(tenant_id), normalized_period)
    if use_cache:
        now_m = _mono_time.monotonic()
        with _DASH_CACHE_LOCK:
            cached = _DASH_CACHE.get(cache_key)
            if cached is not None and cached[0] > now_m:
                return cached[1]
    with tenant_session(tenant_id, auto_commit=False) as s:
        tz = _tenant_tz(s, tenant_id)
        local_today = now_utc.replace(tzinfo=utc).astimezone(tz).date()
        month_first = local_today.replace(day=1)

        (
            period_label,
            cur_from,
            cur_to,
            prev_from,
            prev_to,
            trend_end,
        ) = _compute_sale_window(normalized_period, local_today)

        today_start, today_end = _local_date_bounds_utc(local_today, local_today, tz)
        month_start, month_end = _local_date_bounds_utc(month_first, local_today, tz)
        cur_start, cur_end = _local_date_bounds_utc(cur_from, cur_to, tz)
        prev_start, prev_end = _local_date_bounds_utc(prev_from, prev_to, tz)
        trend_start_date = trend_end - timedelta(days=6)
        trend_start_utc, trend_end_utc = _local_date_bounds_utc(trend_start_date, trend_end, tz)

        today_pay_rows = s.execute(
            select(Payment.payment_type, Payment.amount_minor).where(
                Payment.received_at >= today_start, Payment.received_at < today_end
            )
        ).all()
        today_revenue = sum(_signed_payment_amount(pt, int(amt)) for pt, amt in today_pay_rows)

        month_pay_rows = s.execute(
            select(Payment.payment_type, Payment.amount_minor).where(
                Payment.received_at >= month_start, Payment.received_at < month_end
            )
        ).all()
        month_revenue = sum(_signed_payment_amount(pt, int(amt)) for pt, amt in month_pay_rows)

        cur_pay_rows = s.execute(
            select(Payment.payment_type, Payment.amount_minor).where(
                Payment.received_at >= cur_start, Payment.received_at < cur_end
            )
        ).all()
        cur_gross = sum(int(amt) for pt, amt in cur_pay_rows if pt not in {"refund", "reversal"})
        cur_refunded = sum(int(amt) for pt, amt in cur_pay_rows if pt in {"refund", "reversal"})
        cur_net = cur_gross - cur_refunded

        prev_pay_rows = s.execute(
            select(Payment.payment_type, Payment.amount_minor).where(
                Payment.received_at >= prev_start, Payment.received_at < prev_end
            )
        ).all()
        prev_net = sum(_signed_payment_amount(pt, int(amt)) for pt, amt in prev_pay_rows)
        cur_expense = int(
            s.execute(
                select(
                    func.coalesce(func.sum(Expense.amount_paise + Expense.tax_paise), 0)
                ).where(
                    Expense.archived_at.is_(None),
                    Expense.expense_date >= cur_from,
                    Expense.expense_date <= cur_to,
                )
            ).scalar_one()
        )
        delta_minor = cur_net - prev_net

        # 7-day Sales & Expenses Trend (exact integer paise buckets).
        trend_buckets: dict[date, dict[str, int]] = {
            trend_start_date + timedelta(days=i): {"revenueMinor": 0, "expensesPaise": 0}
            for i in range(7)
        }
        trend_pay_rows = s.execute(
            select(Payment.received_at, Payment.payment_type, Payment.amount_minor).where(
                Payment.received_at >= trend_start_utc, Payment.received_at < trend_end_utc
            )
        ).all()
        for recv_at, pt, amt in trend_pay_rows:
            local_d = recv_at.replace(tzinfo=utc).astimezone(tz).date()
            if local_d in trend_buckets:
                trend_buckets[local_d]["revenueMinor"] += _signed_payment_amount(pt, int(amt))

        trend_exp_rows = s.execute(
            select(Expense.expense_date, Expense.amount_paise, Expense.tax_paise).where(
                Expense.archived_at.is_(None),
                Expense.expense_date >= trend_start_date,
                Expense.expense_date <= trend_end,
            )
        ).all()
        for exp_d, amt_p, tax_p in trend_exp_rows:
            if exp_d in trend_buckets:
                trend_buckets[exp_d]["expensesPaise"] += int(amt_p) + int(tax_p)

        sales_trend = [
            {
                "date": d.isoformat(),
                "label": d.strftime("%d %b"),
                "revenueMinor": vals["revenueMinor"],
                "expensesPaise": vals["expensesPaise"],
                "netProfitPaise": vals["revenueMinor"] - vals["expensesPaise"],
            }
            for d, vals in sorted(trend_buckets.items())
        ]

        total_customers = int(
            s.execute(
                select(func.count())
                .select_from(Customer)
                .where(Customer.archived_at.is_(None))
            ).scalar_one()
        )
        pending_payments_agg = s.execute(
            select(
                func.count(),
                func.coalesce(func.sum(Invoice.balance_due_minor), 0),
            ).where(
                Invoice.status.in_(["issued", "partially_paid"]),
                Invoice.invoice_type != "credit_note",
            )
        ).one()
        overdue_count = int(
            s.execute(
                select(func.count())
                .select_from(Invoice)
                .where(
                    Invoice.status.in_(["issued", "partially_paid"]),
                    Invoice.due_date.is_not(None),
                    Invoice.due_date < local_today,
                    Invoice.balance_due_minor > 0,
                )
            ).scalar_one()
        )
        active_orders = int(
            s.execute(
                select(func.count())
                .select_from(Order)
                .where(
                    Order.archived_at.is_(None),
                    Order.status.in_(["new", "pending", "in_progress", "ready"]),
                )
            ).scalar_one()
        )
        todays_bookings = int(
            s.execute(
                select(func.count())
                .select_from(Booking)
                .where(
                    Booking.archived_at.is_(None),
                    Booking.status != "cancelled",
                    Booking.event_start_at >= today_start,
                    Booking.event_start_at < today_end,
                )
            ).scalar_one()
        )
        recent_txns = (
            s.execute(
                select(Payment, Customer.full_name)
                .join(Customer, Customer.id == Payment.customer_id)
                .where(Payment.received_at >= cur_start, Payment.received_at < cur_end)
                .order_by(Payment.received_at.desc())
                .limit(10)
            )
            .all()
        )

        # Studio expenses (today + current month) for Est. Profit KPI.
        today_expense_paise = int(
            s.execute(
                select(
                    func.coalesce(func.sum(Expense.amount_paise + Expense.tax_paise), 0)
                ).where(
                    Expense.archived_at.is_(None),
                    Expense.expense_date == local_today,
                )
            ).scalar_one()
        )
        monthly_expense_paise = int(
            s.execute(
                select(
                    func.coalesce(func.sum(Expense.amount_paise + Expense.tax_paise), 0)
                ).where(
                    Expense.archived_at.is_(None),
                    Expense.expense_date >= month_first,
                    Expense.expense_date <= local_today,
                )
            ).scalar_one()
        )

        # Order & Booking status breakdowns for clean progress charts.
        order_status_rows = s.execute(
            select(Order.status, func.count())
            .where(Order.archived_at.is_(None))
            .group_by(Order.status)
        ).all()
        ord_counts = {st: int(cnt) for st, cnt in order_status_rows}

        bkg_status_rows = s.execute(
            select(Booking.status, func.count())
            .where(Booking.archived_at.is_(None))
            .group_by(Booking.status)
        ).all()
        bkg_counts = {st: int(cnt) for st, cnt in bkg_status_rows}

        # Upcoming shoots in the next 7 days (with customer phone for WhatsApp reminders).
        week_start, week_end = _local_date_bounds_utc(local_today, local_today + timedelta(days=7), tz)
        upcoming_rows = s.execute(
            select(Booking, Customer.full_name, Customer.phone_e164)
            .join(Customer, Customer.id == Booking.customer_id)
            .where(
                Booking.archived_at.is_(None),
                Booking.status.in_(["pending", "confirmed", "rescheduled"]),
                Booking.event_start_at >= week_start,
                Booking.event_start_at < week_end,
            )
            .order_by(Booking.event_start_at.asc())
            .limit(8)
        ).all()

        # Pending & overdue invoice follow-ups (top 8 by due date).
        followup_rows = s.execute(
            select(Invoice, Customer.full_name, Customer.phone_e164)
            .join(Customer, Customer.id == Invoice.customer_id)
            .where(
                Invoice.status.in_(["issued", "partially_paid"]),
                Invoice.balance_due_minor > 0,
                Invoice.invoice_type != "credit_note",
            )
            .order_by(Invoice.due_date.asc(), Invoice.created_at.asc())
            .limit(8)
        ).all()

    with control_plane_session(reason="dashboard_open_ticket_count", auto_commit=False) as cs:
        open_tickets_count = int(
            cs.execute(
                select(func.count())
                .select_from(SupportTicket)
                .where(
                    SupportTicket.tenant_id == tenant_id,
                    SupportTicket.status.in_(["open", "in_progress", "waiting_owner"]),
                )
            ).scalar_one()
        )
        waiting_owner_tickets = int(
            cs.execute(
                select(func.count())
                .select_from(SupportTicket)
                .where(
                    SupportTicket.tenant_id == tenant_id,
                    SupportTicket.status == "waiting_owner",
                )
            ).scalar_one()
        )

    result = {
        "asOfDate": local_today.isoformat(),
        "timezone": str(tz),
        "currency": "INR",
        "revenueLabel": "Collections (Net Revenue)",
        "salesPeriod": normalized_period,
        "selectedSale": {
            "period": normalized_period,
            "label": period_label,
            "dateFrom": cur_from.isoformat(),
            "dateTo": cur_to.isoformat(),
            "grossCollectedMinor": cur_gross,
            "refundedMinor": cur_refunded,
            "netRevenueMinor": cur_net,
            "expensesPaise": cur_expense,
            "netProfitEstimatePaise": cur_net - cur_expense,
            "previousNetRevenueMinor": prev_net,
            "deltaMinor": delta_minor,
            "deltaBps": _safe_delta_bps(delta_minor, prev_net),
        },
        "salesTrend": sales_trend,
        "todayRevenueMinor": today_revenue,
        "monthlyRevenueMinor": month_revenue,
        "todayExpensesPaise": today_expense_paise,
        "monthlyExpensesPaise": monthly_expense_paise,
        "expensesPaise": monthly_expense_paise,
        "netProfitEstimatePaise": month_revenue - monthly_expense_paise,
        "totalCustomers": total_customers,
        "pendingPayments": {
            "invoiceCount": int(pending_payments_agg[0]),
            "overdueCount": overdue_count,
            "totalPendingMinor": int(pending_payments_agg[1]),
        },
        "activeOrdersCount": active_orders,
        "orderPipeline": {
            "new": ord_counts.get("new", 0) + ord_counts.get("pending", 0),
            "inProgress": ord_counts.get("in_progress", 0),
            "ready": ord_counts.get("ready", 0),
            "delivered": ord_counts.get("delivered", 0),
        },
        "bookingsByStatus": {
            "pending": bkg_counts.get("pending", 0) + bkg_counts.get("inquiry", 0),
            "confirmed": bkg_counts.get("confirmed", 0),
            "rescheduled": bkg_counts.get("rescheduled", 0),
            "completed": bkg_counts.get("completed", 0),
            "cancelled": bkg_counts.get("cancelled", 0),
        },
        "todaysBookingsCount": todays_bookings,
        "upcomingShoots": [
            {
                "id": b.id,
                "bookingNumber": b.booking_number,
                "title": b.title,
                "customerName": c_name,
                "customerPhone": c_phone,
                "status": b.status,
                "eventStartAt": b.event_start_at.isoformat(),
                "estimatedTotalMinor": int(b.estimated_total_minor),
            }
            for b, c_name, c_phone in upcoming_rows
        ],
        "pendingFollowups": [
            {
                "invoiceId": inv.id,
                "invoiceNumber": inv.invoice_number,
                "customerName": c_name,
                "customerPhone": c_phone,
                "balanceDueMinor": inv.balance_due_minor,
                "dueDate": inv.due_date.isoformat() if inv.due_date else None,
                "isOverdue": bool(inv.due_date and inv.due_date < local_today),
            }
            for inv, c_name, c_phone in followup_rows
        ],
        "supportTickets": {
            "openCount": open_tickets_count,
            "waitingOwnerCount": waiting_owner_tickets,
        },
        "recentTransactions": [
            {
                "id": p.id,
                "receiptNumber": p.receipt_number,
                "customerName": cust_name,
                "paymentType": p.payment_type,
                "mode": p.mode,
                "amountMinor": p.amount_minor,
                "receivedAt": p.received_at.isoformat(),
            }
            for p, cust_name in recent_txns
        ],
    }

    if use_cache:
        with _DASH_CACHE_LOCK:
            if len(_DASH_CACHE) >= _DASH_CACHE_MAX_ENTRIES:
                now_m = _mono_time.monotonic()
                expired = [k for k, (exp, _) in _DASH_CACHE.items() if exp <= now_m]
                for k in expired:
                    _DASH_CACHE.pop(k, None)
                if len(_DASH_CACHE) >= _DASH_CACHE_MAX_ENTRIES:
                    for k in list(_DASH_CACHE.keys())[:256]:
                        _DASH_CACHE.pop(k, None)
            _DASH_CACHE[cache_key] = (_mono_time.monotonic() + _DASH_CACHE_TTL_SECONDS, result)
    return result


def get_revenue_report(
    tenant_id: str,
    *,
    granularity: str = "daily",
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        tz = _tenant_tz(s, tenant_id)
        utc = ZoneInfo("UTC")
        local_today = utcnow().replace(tzinfo=utc).astimezone(tz).date()
        d_to = date_to or local_today
        d_from = date_from or (d_to - timedelta(days=29))
        start_utc, end_utc = _local_date_bounds_utc(d_from, d_to, tz)

        pay_rows = s.execute(
            select(Payment.received_at, Payment.payment_type, Payment.amount_minor).where(
                Payment.received_at >= start_utc, Payment.received_at < end_utc
            )
        ).all()

        buckets: dict[str, dict[str, int]] = defaultdict(
            lambda: {
                "collectedMinor": 0,
                "refundedMinor": 0,
                "netRevenueMinor": 0,
                "expensesPaise": 0,
                "netProfitEstimatePaise": 0,
            }
        )
        for recv_at, ptype, amt in pay_rows:
            local_d = recv_at.replace(tzinfo=utc).astimezone(tz).date()
            key = local_d.strftime("%Y-%m") if granularity == "monthly" else local_d.isoformat()
            if ptype in {"refund", "reversal"}:
                buckets[key]["refundedMinor"] += int(amt)
                buckets[key]["netRevenueMinor"] -= int(amt)
            else:
                buckets[key]["collectedMinor"] += int(amt)
                buckets[key]["netRevenueMinor"] += int(amt)

        exp_rows = s.execute(
            select(Expense.expense_date, Expense.amount_paise, Expense.tax_paise).where(
                Expense.archived_at.is_(None),
                Expense.expense_date >= d_from,
                Expense.expense_date <= d_to,
            )
        ).all()
        for exp_d, amt_p, tax_p in exp_rows:
            key = exp_d.strftime("%Y-%m") if granularity == "monthly" else exp_d.isoformat()
            buckets[key]["expensesPaise"] += int(amt_p) + int(tax_p)

        series = []
        for k, v in sorted(buckets.items()):
            v["netProfitEstimatePaise"] = v["netRevenueMinor"] - v["expensesPaise"]
            series.append({"period": k, **v})

        total_net = sum(r["netRevenueMinor"] for r in series)
        total_exp = sum(r["expensesPaise"] for r in series)
        return {
            "granularity": granularity,
            "dateFrom": d_from.isoformat(),
            "dateTo": d_to.isoformat(),
            "totals": {
                "collectedMinor": sum(r["collectedMinor"] for r in series),
                "refundedMinor": sum(r["refundedMinor"] for r in series),
                "netRevenueMinor": total_net,
                "expensesPaise": total_exp,
                "netProfitEstimatePaise": total_net - total_exp,
            },
            "series": series,
        }


def get_daily_cashbook(tenant_id: str, *, target_date: date | None = None) -> dict[str, Any]:
    """Reconcile daily Cash / UPI / Card / Bank collections vs expenses for a date."""
    with tenant_session(tenant_id, auto_commit=False) as s:
        tz = _tenant_tz(s, tenant_id)
        local_today = utcnow().replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).date()
        day = target_date or local_today
        start_utc, end_utc = _local_date_bounds_utc(day, day, tz)

        modes = ("cash", "upi", "card", "bank_transfer", "cheque", "other")
        by_mode: dict[str, dict[str, int]] = {
            m: {"collectedPaise": 0, "refundedPaise": 0, "expensesPaise": 0, "netPaise": 0}
            for m in modes
        }

        pay_rows = s.execute(
            select(Payment.mode, Payment.payment_type, Payment.amount_minor).where(
                Payment.received_at >= start_utc, Payment.received_at < end_utc
            )
        ).all()
        for mode, ptype, amt in pay_rows:
            bucket = by_mode.setdefault(
                mode, {"collectedPaise": 0, "refundedPaise": 0, "expensesPaise": 0, "netPaise": 0}
            )
            if ptype in {"refund", "reversal"}:
                bucket["refundedPaise"] += int(amt)
            else:
                bucket["collectedPaise"] += int(amt)

        exp_rows = s.execute(
            select(Expense.payment_mode, Expense.amount_paise, Expense.tax_paise).where(
                Expense.archived_at.is_(None),
                Expense.expense_date == day,
            )
        ).all()
        for mode, amt_p, tax_p in exp_rows:
            bucket = by_mode.setdefault(
                mode, {"collectedPaise": 0, "refundedPaise": 0, "expensesPaise": 0, "netPaise": 0}
            )
            bucket["expensesPaise"] += int(amt_p) + int(tax_p)

        mode_list = []
        for m, b in by_mode.items():
            b["netPaise"] = b["collectedPaise"] - b["refundedPaise"] - b["expensesPaise"]
            mode_list.append({"mode": m, **b})

        return {
            "date": day.isoformat(),
            "timezone": str(tz),
            "byMode": mode_list,
            "summary": {
                "totalCollectedPaise": sum(x["collectedPaise"] for x in mode_list),
                "totalRefundedPaise": sum(x["refundedPaise"] for x in mode_list),
                "totalExpensesPaise": sum(x["expensesPaise"] for x in mode_list),
                "netCashInHandPaise": by_mode["cash"]["netPaise"],
                "netDayTotalPaise": sum(x["netPaise"] for x in mode_list),
            },
        }


def get_payments_and_pending_report(
    tenant_id: str,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        tz = _tenant_tz(s, tenant_id)
        local_today = utcnow().replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).date()
        d_to = date_to or local_today
        d_from = date_from or (d_to - timedelta(days=29))
        start_utc, end_utc = _local_date_bounds_utc(d_from, d_to, tz)

        pay_rows = s.execute(
            select(Payment.mode, Payment.payment_type, Payment.amount_minor).where(
                Payment.received_at >= start_utc, Payment.received_at < end_utc
            )
        ).all()
        by_mode: dict[str, dict[str, int]] = defaultdict(
            lambda: {"collectedMinor": 0, "refundedMinor": 0, "netMinor": 0}
        )
        for mode, ptype, amt in pay_rows:
            if ptype in {"refund", "reversal"}:
                by_mode[mode]["refundedMinor"] += int(amt)
                by_mode[mode]["netMinor"] -= int(amt)
            else:
                by_mode[mode]["collectedMinor"] += int(amt)
                by_mode[mode]["netMinor"] += int(amt)

        pending_rows = s.execute(
            select(Invoice, Customer.full_name, Customer.phone_e164)
            .join(Customer, Customer.id == Invoice.customer_id)
            .where(
                Invoice.status.in_(["issued", "partially_paid"]),
                Invoice.balance_due_minor > 0,
                Invoice.invoice_type != "credit_note",
            )
            .order_by(Invoice.due_date.asc())
        ).all()

        pending_items = [
            {
                "invoiceId": inv.id,
                "invoiceNumber": inv.invoice_number,
                "customerId": inv.customer_id,
                "customerName": cust_name,
                "customerPhone": cust_phone,
                "grandTotalMinor": inv.grand_total_minor,
                "paidMinor": inv.paid_minor,
                "balanceDueMinor": inv.balance_due_minor,
                "dueDate": inv.due_date.isoformat() if inv.due_date else None,
                "isOverdue": bool(inv.due_date and inv.due_date < local_today),
            }
            for inv, cust_name, cust_phone in pending_rows
        ]
        return {
            "dateFrom": d_from.isoformat(),
            "dateTo": d_to.isoformat(),
            "byMode": [{"mode": m, **v} for m, v in sorted(by_mode.items())],
            "pendingInvoices": pending_items,
            "totalPendingMinor": sum(i["balanceDueMinor"] for i in pending_items),
        }


def get_bookings_orders_summary(
    tenant_id: str,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        tz = _tenant_tz(s, tenant_id)
        local_today = utcnow().replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).date()
        d_to = date_to or (local_today + timedelta(days=30))
        d_from = date_from or (local_today - timedelta(days=30))
        start_utc, end_utc = _local_date_bounds_utc(d_from, d_to, tz)

        bkg_rows = s.execute(
            select(Booking.status, func.count())
            .where(
                Booking.archived_at.is_(None),
                Booking.event_start_at >= start_utc,
                Booking.event_start_at < end_utc,
            )
            .group_by(Booking.status)
        ).all()
        ord_rows = s.execute(
            select(Order.status, func.count())
            .where(
                Order.archived_at.is_(None),
                Order.order_date >= d_from,
                Order.order_date <= d_to,
            )
            .group_by(Order.status)
        ).all()

        bkg_map = {st: int(cnt) for st, cnt in bkg_rows}
        ord_map = {st: int(cnt) for st, cnt in ord_rows}
        return {
            "dateFrom": d_from.isoformat(),
            "dateTo": d_to.isoformat(),
            "bookings": {"total": sum(bkg_map.values()), "byStatus": bkg_map},
            "orders": {"total": sum(ord_map.values()), "byStatus": ord_map},
        }


def get_customer_report(tenant_id: str, *, limit: int = 50) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        rows = s.execute(
            select(
                Customer.id,
                Customer.full_name,
                Customer.phone_e164,
                func.count(Invoice.id),
                func.coalesce(func.sum(Invoice.grand_total_minor), 0),
                func.coalesce(func.sum(Invoice.paid_minor), 0),
                func.coalesce(func.sum(Invoice.balance_due_minor), 0),
            )
            .outerjoin(
                Invoice,
                (Invoice.customer_id == Customer.id)
                & Invoice.status.in_(["issued", "partially_paid", "paid"])
                & (Invoice.invoice_type != "credit_note"),
            )
            .where(Customer.archived_at.is_(None))
            .group_by(Customer.id, Customer.full_name, Customer.phone_e164)
            .order_by(func.coalesce(func.sum(Invoice.grand_total_minor), 0).desc())
            .limit(max(1, min(limit, 200)))
        ).all()

        return {
            "items": [
                {
                    "customerId": r[0],
                    "fullName": r[1],
                    "phoneE164": r[2],
                    "invoiceCount": int(r[3]),
                    "totalBilledMinor": int(r[4]),
                    "totalPaidMinor": int(r[5]),
                    "balanceDueMinor": int(r[6]),
                }
                for r in rows
            ]
        }


def get_service_report(
    tenant_id: str,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    with tenant_session(tenant_id, auto_commit=False) as s:
        stmt = (
            select(
                InvoiceItem.item_name_snapshot,
                func.coalesce(func.sum(InvoiceItem.quantity), 0),
                func.coalesce(func.sum(InvoiceItem.taxable_minor), 0),
                func.coalesce(func.sum(InvoiceItem.tax_minor), 0),
                func.coalesce(func.sum(InvoiceItem.line_total_minor), 0),
            )
            .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
            .where(
                Invoice.status.in_(["issued", "partially_paid", "paid"]),
                Invoice.invoice_type != "credit_note",
            )
        )
        if date_from:
            stmt = stmt.where(Invoice.issue_date >= date_from)
        if date_to:
            stmt = stmt.where(Invoice.issue_date <= date_to)

        rows = s.execute(
            stmt.group_by(InvoiceItem.item_name_snapshot)
            .order_by(func.coalesce(func.sum(InvoiceItem.line_total_minor), 0).desc())
            .limit(max(1, min(limit, 200)))
        ).all()

        return {
            "items": [
                {
                    "serviceName": r[0],
                    "totalQuantity": str(r[1]),
                    "taxableMinor": int(r[2]),
                    "taxMinor": int(r[3]),
                    "totalMinor": int(r[4]),
                }
                for r in rows
            ]
        }


def export_report_csv(
    tenant_id: str,
    *,
    report_kind: str,
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[str, str]:
    """Generate formula-injection-neutralized CSV export string and filename."""
    if report_kind == "revenue":
        data = get_revenue_report(tenant_id, date_from=date_from, date_to=date_to)
        headers = ["Period", "Collected (Paise)", "Refunded (Paise)", "Net Revenue (Paise)"]
        rows = [
            [r["period"], r["collectedMinor"], r["refundedMinor"], r["netRevenueMinor"]]
            for r in data["series"]
        ]
    elif report_kind == "payments":
        data = get_payments_and_pending_report(tenant_id, date_from=date_from, date_to=date_to)
        headers = ["Mode", "Collected (Paise)", "Refunded (Paise)", "Net (Paise)"]
        rows = [
            [r["mode"], r["collectedMinor"], r["refundedMinor"], r["netMinor"]]
            for r in data["byMode"]
        ]
    elif report_kind == "pending":
        data = get_payments_and_pending_report(tenant_id, date_from=date_from, date_to=date_to)
        headers = [
            "Invoice No",
            "Customer Name",
            "Phone",
            "Grand Total (Paise)",
            "Paid (Paise)",
            "Balance Due (Paise)",
            "Due Date",
            "Overdue",
        ]
        rows = [
            [
                r["invoiceNumber"],
                r["customerName"],
                r["customerPhone"] or "",
                r["grandTotalMinor"],
                r["paidMinor"],
                r["balanceDueMinor"],
                r["dueDate"] or "",
                r["isOverdue"],
            ]
            for r in data["pendingInvoices"]
        ]
    elif report_kind == "customers":
        data = get_customer_report(tenant_id, limit=200)
        headers = [
            "Customer Name",
            "Phone",
            "Invoices",
            "Total Billed (Paise)",
            "Paid (Paise)",
            "Balance Due (Paise)",
        ]
        rows = [
            [
                r["fullName"],
                r["phoneE164"] or "",
                r["invoiceCount"],
                r["totalBilledMinor"],
                r["totalPaidMinor"],
                r["balanceDueMinor"],
            ]
            for r in data["items"]
        ]
    elif report_kind == "services":
        data = get_service_report(tenant_id, date_from=date_from, date_to=date_to, limit=200)
        headers = ["Service Name", "Quantity", "Taxable (Paise)", "Tax (Paise)", "Total (Paise)"]
        rows = [
            [
                r["serviceName"],
                r["totalQuantity"],
                r["taxableMinor"],
                r["taxMinor"],
                r["totalMinor"],
            ]
            for r in data["items"]
        ]
    else:
        data = get_bookings_orders_summary(tenant_id, date_from=date_from, date_to=date_to)
        headers = ["Domain", "Status", "Count"]
        rows = [
            *[["booking", k, v] for k, v in data["bookings"]["byStatus"].items()],
            *[["order", k, v] for k, v in data["orders"]["byStatus"].items()],
        ]

    return build_safe_csv(headers, rows), f"photostudio-{report_kind}-report.csv"


def get_tenant_notifications(
    tenant_id: str,
    subscription: EffectiveSubscription,
) -> dict[str, Any]:
    """Aggregate real tenant-scoped Reminders, Bookings, and Subscription/Quota State alerts."""
    now_utc = utcnow()
    utc = ZoneInfo("UTC")
    items: list[dict[str, Any]] = []

    with tenant_session(tenant_id, auto_commit=False) as s:
        tz = _tenant_tz(s, tenant_id)
        local_today = now_utc.replace(tzinfo=utc).astimezone(tz).date()
        today_start, today_end = _local_date_bounds_utc(local_today, local_today, tz)
        week_start, week_end = _local_date_bounds_utc(local_today, local_today + timedelta(days=7), tz)
        recent_cutoff = now_utc - timedelta(days=7)

        # --- Reminders: overdue / pending invoices ---
        due_rows = s.execute(
            select(Invoice, Customer.full_name)
            .join(Customer, Customer.id == Invoice.customer_id)
            .where(
                Invoice.status.in_(["issued", "partially_paid"]),
                Invoice.balance_due_minor > 0,
                Invoice.invoice_type != "credit_note",
            )
            .order_by(Invoice.due_date.asc(), Invoice.created_at.asc())
            .limit(10)
        ).all()
        for inv, cust_name in due_rows:
            is_overdue = bool(inv.due_date and inv.due_date < local_today)
            rupees = inv.balance_due_minor / 100
            items.append(
                {
                    "id": f"rem-inv-{inv.id}",
                    "category": "reminders",
                    "severity": "urgent" if is_overdue else "warning",
                    "title": f"{'Overdue' if is_overdue else 'Pending'} invoice {inv.invoice_number}",
                    "body": f"{cust_name} — ₹{rupees:,.2f} balance due"
                    + (f" (due {inv.due_date.isoformat()})" if inv.due_date else ""),
                    "to": "/payments",
                    "timestamp": inv.updated_at.isoformat(),
                }
            )

        # --- Bookings: today's/upcoming shoots + recent reschedules/cancellations ---
        upcoming_rows = s.execute(
            select(Booking, Customer.full_name)
            .join(Customer, Customer.id == Booking.customer_id)
            .where(
                Booking.archived_at.is_(None),
                Booking.status.in_(["pending", "confirmed", "rescheduled"]),
                Booking.event_start_at >= today_start,
                Booking.event_start_at < week_end,
            )
            .order_by(Booking.event_start_at.asc())
            .limit(10)
        ).all()
        for b, cust_name in upcoming_rows:
            is_today = today_start <= b.event_start_at < today_end
            local_dt = b.event_start_at.replace(tzinfo=utc).astimezone(tz)
            items.append(
                {
                    "id": f"bkg-up-{b.id}",
                    "category": "bookings",
                    "severity": "warning" if is_today else "info",
                    "title": f"{'Today' if is_today else 'Upcoming'} shoot: {b.title}",
                    "body": f"{cust_name} • {local_dt.strftime('%d %b, %I:%M %p')}",
                    "to": "/bookings",
                    "timestamp": b.event_start_at.isoformat(),
                }
            )
            items.append(
                {
                    "id": f"rem-bkg-{b.id}",
                    "category": "reminders",
                    "severity": "info",
                    "title": f"Shoot reminder: {b.booking_number or b.title}",
                    "body": f"Confirm with {cust_name} before {local_dt.strftime('%d %b')}",
                    "to": "/bookings",
                    "timestamp": b.event_start_at.isoformat(),
                }
            )

        chg_rows = s.execute(
            select(Booking, Customer.full_name)
            .join(Customer, Customer.id == Booking.customer_id)
            .where(
                Booking.archived_at.is_(None),
                Booking.status.in_(["rescheduled", "cancelled"]),
                Booking.updated_at >= recent_cutoff,
            )
            .order_by(Booking.updated_at.desc())
            .limit(6)
        ).all()
        for b, cust_name in chg_rows:
            items.append(
                {
                    "id": f"bkg-{b.status}-{b.id}",
                    "category": "bookings",
                    "severity": "warning" if b.status == "cancelled" else "info",
                    "title": f"Booking {b.status}: {b.title}",
                    "body": f"{cust_name}"
                    + (f" — {b.cancellation_reason}" if b.cancellation_reason else ""),
                    "to": "/bookings",
                    "timestamp": b.updated_at.isoformat(),
                }
            )

        # --- Quota-near-limit checks (>= 80%) ---
        metrics = [
            ("bookings_monthly", "max_monthly_bookings", "Monthly bookings"),
            ("orders_monthly", "max_monthly_orders", "Monthly orders"),
            ("invoices_monthly", "max_monthly_invoices", "Monthly invoices"),
            ("customers_total", "max_customers", "Customers"),
            ("catalog_total", "max_catalog_items", "Catalog services"),
        ]
        counters = s.execute(
            select(UsageCounter).where(
                UsageCounter.metric_key.in_([m[0] for m in metrics])
            )
        ).scalars().all()
        c_map = {(c.metric_key, c.period_key): int(c.current_value) for c in counters}

        for m_key, l_key, m_label in metrics:
            raw_lim = subscription.entitlements.get(l_key, 0)
            if isinstance(raw_lim, bool) or not isinstance(raw_lim, int) or raw_lim <= 0:
                continue
            p_key = current_period_key(m_key, now_utc)
            used = c_map.get((m_key, p_key), 0)
            if used * 100 >= raw_lim * 80:
                at_limit = used >= raw_lim
                items.append(
                    {
                        "id": f"state-quota-{m_key}-{p_key}",
                        "category": "states",
                        "severity": "urgent" if at_limit else "warning",
                        "title": f"{m_label} {'limit reached' if at_limit else 'near limit'}",
                        "body": f"{used} / {raw_lim} used ({p_key}). Upgrade plan to raise quota.",
                        "to": "/subscriptions",
                        "timestamp": now_utc.isoformat(),
                    }
                )

    # --- Subscription state alerts ---
    st = subscription.status
    if st in {"grace_period", "past_due", "expired", "cancelled", "suspended"}:
        sev = "warning" if st == "past_due" else "urgent"
        msg_map = {
            "grace_period": "Workspace is read-only. Renew soon to restore creating & editing.",
            "past_due": "Renewal payment is overdue. Renew to avoid read-only mode.",
            "expired": "Subscription expired. Renew from Subscriptions to restore access.",
            "cancelled": "Subscription cancelled. Pick a plan to reactivate.",
            "suspended": "Studio account suspended. Contact Platform Owner.",
        }
        items.append(
            {
                "id": f"state-sub-{st}",
                "category": "states",
                "severity": sev,
                "title": f"Subscription: {st.replace('_', ' ').title()}",
                "body": msg_map[st],
                "to": "/subscriptions",
                "timestamp": now_utc.isoformat(),
            }
        )
    elif st == "trialing" and subscription.trial_ends_at:
        days_left = (subscription.trial_ends_at - now_utc).days
        if days_left <= 5:
            items.append(
                {
                    "id": "state-trial-ending",
                    "category": "states",
                    "severity": "warning",
                    "title": f"Trial ends in {max(0, days_left)} day(s)",
                    "body": "Request a Basic, Advanced, or Premium plan to avoid interruption.",
                    "to": "/subscriptions",
                    "timestamp": now_utc.isoformat(),
                }
            )

    counts = {
        "all": len(items),
        "reminders": sum(1 for i in items if i["category"] == "reminders"),
        "bookings": sum(1 for i in items if i["category"] == "bookings"),
        "states": sum(1 for i in items if i["category"] == "states"),
    }
    return {"items": items, "counts": counts}
