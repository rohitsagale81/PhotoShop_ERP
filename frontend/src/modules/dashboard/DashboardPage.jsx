import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowDownRight,
  ArrowUpRight,
  CalendarCheck,
  Clock,
  FilePlus2,
  IndianRupee,
  LifeBuoy,
  MessageCircle,
  Package,
  Receipt,
  RefreshCw,
  TrendingUp,
  UserPlus,
  Wallet,
} from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, StatusBadge } from '../../components/Feedback.jsx';
import { useSubscription } from '../../hooks/useSubscription.js';
import { formatDate, formatDateTime, formatInr } from '../../utils/format.js';
import { buildWhatsAppLink } from '../../utils/whatsapp.js';
import { RaiseTicketModal } from '../support/SupportPage.jsx';
import { fetchDashboardSummaryApi } from './api.js';

const SALES_PERIODS = [
  { key: 'today', label: "Today's Sale" },
  { key: 'yesterday', label: "Yesterday's Sale" },
  { key: 'last_7d', label: "Last Week's Sale" },
];

/**
 * Simple, accessible, zero-dependency SVG grouped bar chart with hover tooltips.
 * Fully themed via CSS custom properties (`--st-*`) for Light/Dark and Studio Themes.
 */
function SalesTrendChart({ data = [] }) {
  const [hoveredIdx, setHoveredIdx] = useState(null);
  if (!data.length) {
    return (
      <div className="flex h-[248px] flex-col items-center justify-center rounded-xl border border-dashed border-[var(--st-border)] bg-[var(--st-surface-soft)] px-4 text-center">
        <p className="text-xs font-medium text-[var(--st-ink)]">No trend data yet</p>
        <p className="mt-1 text-[11px] text-[var(--st-ink-muted)]">
          Daily collections and expenses will appear here once recorded.
        </p>
      </div>
    );
  }
  const maxVal = Math.max(
    10000,
    ...data.flatMap((d) => [Math.max(0, d.revenueMinor), Math.max(0, d.expensesPaise)])
  );
  const width = 560;
  const height = 210;
  const padLeft = 56;
  const padRight = 12;
  const padTop = 16;
  const padBottom = 34;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;
  const slotW = data.length > 0 ? plotW / data.length : plotW;
  const barW = Math.min(20, Math.max(8, Math.floor((slotW - 14) / 2)));

  const yTicks = [0, 0.5, 1].map((frac) => ({
    val: Math.round(maxVal * frac),
    y: padTop + plotH - frac * plotH,
  }));

  const hovered = hoveredIdx !== null ? data[hoveredIdx] : null;

  return (
    <div className="relative">
      <div className="mb-2 flex items-center justify-end gap-4 text-[11px] text-[var(--st-ink-muted)]">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-[var(--st-sage)]" />
          Collections
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-[var(--st-accent-chart)]" />
          Expenses
        </span>
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full overflow-visible"
        role="img"
        aria-label="7-day sales and expenses trend chart"
      >
        {yTicks.map((t) => (
          <g key={t.val}>
            <line
              x1={padLeft}
              y1={t.y}
              x2={width - padRight}
              y2={t.y}
              stroke="var(--st-border)"
              strokeWidth="1"
              strokeDasharray={t.val === 0 ? undefined : '3 3'}
            />
            <text
              x={padLeft - 8}
              y={t.y + 4}
              textAnchor="end"
              fill="var(--st-ink-muted)"
              fontSize="10"
              fontFamily="ui-monospace, monospace"
            >
              {t.val === 0 ? '₹0' : `₹${Math.round(t.val / 100).toLocaleString('en-IN')}`}
            </text>
          </g>
        ))}

        {data.map((d, idx) => {
          const cx = padLeft + idx * slotW + slotW / 2;
          const revH = Math.max(0, (Math.max(0, d.revenueMinor) / maxVal) * plotH);
          const expH = Math.max(0, (Math.max(0, d.expensesPaise) / maxVal) * plotH);
          const isHovered = hoveredIdx === idx;
          return (
            <g
              key={d.date}
              onMouseEnter={() => setHoveredIdx(idx)}
              onMouseLeave={() => setHoveredIdx(null)}
              className="cursor-pointer"
            >
              {isHovered && (
                <rect
                  x={padLeft + idx * slotW + 2}
                  y={padTop}
                  width={slotW - 4}
                  height={plotH}
                  fill="var(--st-surface-alt)"
                  rx="4"
                />
              )}
              <rect
                x={cx - barW - 2}
                y={padTop + plotH - revH}
                width={barW}
                height={revH}
                fill="var(--st-sage)"
                rx="2"
              />
              <rect
                x={cx + 2}
                y={padTop + plotH - expH}
                width={barW}
                height={expH}
                fill="var(--st-accent-chart)"
                rx="2"
              />
              <text
                x={cx}
                y={height - 12}
                textAnchor="middle"
                fill={isHovered ? 'var(--st-ink)' : 'var(--st-ink-muted)'}
                fontSize="10"
                fontWeight={isHovered ? '700' : '500'}
              >
                {d.label}
              </text>
            </g>
          );
        })}
      </svg>

      <div className="mt-2 min-h-[34px] rounded-lg border border-[var(--st-border)] bg-[var(--st-surface-soft)] px-3 py-2 text-xs">
        {hovered ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono font-semibold tabular-nums text-[var(--st-ink)]">
              {hovered.date}
            </span>
            <div className="flex flex-wrap gap-4 tabular-nums">
              <span className="text-[var(--st-sage)]">
                Collections: <strong>{formatInr(hovered.revenueMinor)}</strong>
              </span>
              <span className="text-[var(--st-accent-text)]">
                Expenses: <strong>{formatInr(hovered.expensesPaise)}</strong>
              </span>
              <span className="text-[var(--st-ink)]">
                Net: <strong>{formatInr(hovered.netProfitPaise)}</strong>
              </span>
            </div>
          </div>
        ) : (
          <p className="text-[11px] text-[var(--st-ink-muted)]">
            Hover over any day above to inspect exact collections, expenses, and net profit.
          </p>
        )}
      </div>
    </div>
  );
}

function StatusBreakdownCard({ title, linkTo, linkLabel, segments }) {
  const total = segments.reduce((sum, s) => sum + s.count, 0);
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-bold uppercase tracking-[0.06em] text-[var(--st-ink-muted)]">
          {title}
        </h3>
        <Link
          to={linkTo}
          className="text-[11px] font-semibold text-[var(--st-accent-text)] underline-offset-4 hover:underline"
        >
          {linkLabel} →
        </Link>
      </div>

      {/* Segmented stacked bar */}
      <div className="flex h-3 w-full overflow-hidden rounded-full bg-[var(--st-scroll-track)]">
        {total === 0 ? (
          <div className="h-full w-full bg-[var(--st-divider)]" />
        ) : (
          segments.map((seg) =>
            seg.count > 0 ? (
              <div
                key={seg.label}
                title={`${seg.label}: ${seg.count} (${Math.round((seg.count / total) * 100)}%)`}
                className="h-full transition-all"
                style={{ width: `${(seg.count / total) * 100}%`, backgroundColor: seg.color }}
              />
            ) : null
          )
        )}
      </div>

      {/* Legend counts */}
      <div className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-xs">
        {segments.map((seg) => (
          <div key={seg.label} className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[var(--st-ink-muted)]">
              <span
                className="h-2 w-2 rounded-sm"
                style={{ backgroundColor: seg.color }}
              />
              {seg.label}
            </span>
            <span className="font-semibold tabular-nums text-[var(--st-ink)]">{seg.count}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function DashboardPage() {
  const { isGraceReadOnly, isInactive, isSuspended } = useSubscription();
  const [salesPeriod, setSalesPeriod] = useState('today');
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [ticketModalOpen, setTicketModalOpen] = useState(false);
  const [ticketNotice, setTicketNotice] = useState(null);

  const mutationsBlocked = isGraceReadOnly || isInactive || isSuspended;
  const blockedHint = isGraceReadOnly
    ? 'Disabled during read-only grace period'
    : 'Disabled while subscription is inactive';

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchDashboardSummaryApi(salesPeriod);
      setSummary(data);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [salesPeriod]);

  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  const sale = summary?.selectedSale;
  const deltaMinor = sale?.deltaMinor ?? 0;
  const deltaBps = sale?.deltaBps;
  const deltaPositive = deltaMinor >= 0;

  const monthRev = summary?.monthlyRevenueMinor ?? 0;
  const monthExp = summary?.monthlyExpensesPaise ?? 0;
  const monthProfit = summary?.netProfitEstimatePaise ?? monthRev - monthExp;

  const pipeline = summary?.orderPipeline || { new: 0, inProgress: 0, ready: 0, delivered: 0 };
  const bkgStatus = summary?.bookingsByStatus || {
    pending: 0,
    confirmed: 0,
    rescheduled: 0,
    completed: 0,
    cancelled: 0,
  };

  const quickActions = [
    { to: '/customers', label: '+ Customer', icon: UserPlus },
    { to: '/bookings', label: '+ Booking', icon: CalendarCheck },
    { to: '/orders', label: '+ Order', icon: Package },
    { to: '/invoices', label: '+ Invoice', icon: FilePlus2 },
    { to: '/expenses', label: '+ Expense', icon: Receipt },
  ];

  const openTickets = summary?.supportTickets?.openCount ?? 0;
  const waitingTickets = summary?.supportTickets?.waitingOwnerCount ?? 0;

  return (
    <div className="space-y-6">
      {/* Compact Executive Utility Header */}
      <div
        className="rounded-2xl border border-[var(--st-border)] bg-[var(--st-surface)] p-5"
        style={{ boxShadow: 'var(--st-card-shadow)' }}
      >
        <div className="flex flex-col gap-4 xl:flex-row xl:items-center xl:justify-between">
          {/* Sales Period Select Bar */}
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <label
                htmlFor="sales-period-select"
                className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--st-ink-muted)]"
              >
                Period
              </label>
              <select
                id="sales-period-select"
                value={salesPeriod}
                onChange={(e) => setSalesPeriod(e.target.value)}
                className="min-h-[44px] rounded-lg border border-[var(--st-border-strong)] bg-[var(--st-surface)] px-3 py-2 pr-8 text-base font-semibold text-[var(--st-ink)] transition-colors focus:border-[var(--st-accent)] focus:outline-none focus:ring-2 focus:ring-[var(--st-accent-ring)] sm:min-h-[38px] sm:py-1.5 sm:text-xs"
              >
                {SALES_PERIODS.map((p) => (
                  <option key={p.key} value={p.key}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>
            <Link
              to="/support"
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold tabular-nums transition-colors ${
                waitingTickets > 0
                  ? 'border-[var(--st-accent-soft-border)] bg-[var(--st-accent-soft)] text-[var(--st-accent-text)] hover:bg-[var(--st-accent-soft-hover)]'
                  : 'border-[var(--st-sage-border)] bg-[var(--st-sage-soft)] text-[var(--st-sage)] hover:bg-[var(--st-sage-hover)]'
              }`}
            >
              <LifeBuoy className="h-3 w-3" />
              {openTickets} Open Ticket{openTickets === 1 ? '' : 's'}
            </Link>
          </div>

          {/* Utility Buttons (Uniform System) */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={loadSummary}
              disabled={loading}
              className="btn-secondary px-3 py-1.5 text-xs"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
            <button
              type="button"
              onClick={() => setTicketModalOpen(true)}
              className="btn-secondary px-3 py-1.5 text-xs"
            >
              <LifeBuoy className="h-3.5 w-3.5 text-[var(--st-accent-text)]" />
              Raise Issue Ticket
            </button>
          </div>
        </div>

        {/* Selected Period Sale Callout + Quick Actions */}
        <div className="mt-4 flex flex-col justify-between gap-4 border-t border-[var(--st-border)] pt-4 lg:flex-row lg:items-center">
          <div className="flex flex-wrap items-baseline gap-3">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--st-ink-muted)]">
                {sale?.label || "Today's Sale"}
                {sale?.dateFrom && (
                  <span className="ml-2 font-mono font-normal lowercase tabular-nums text-[var(--st-ink-subtle)]">
                    ({sale.dateFrom === sale.dateTo ? sale.dateFrom : `${sale.dateFrom} → ${sale.dateTo}`})
                  </span>
                )}
              </p>
              {loading ? (
                <div className="mt-1.5 h-9 w-44 animate-pulse rounded-lg bg-[var(--st-divider)]" />
              ) : (
                <p className="mt-0.5 font-serif text-3xl font-semibold tracking-tight tabular-nums text-[var(--st-ink)]">
                  {formatInr(sale?.netRevenueMinor)}
                </p>
              )}
            </div>

            {!loading && sale && (
              <span
                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tabular-nums ${
                  deltaPositive
                    ? 'border-[var(--st-sage-border)] bg-[var(--st-sage-soft)] text-[var(--st-sage)]'
                    : 'border-[var(--st-danger-border)] bg-[var(--st-danger-bg)] text-[var(--st-danger-text)]'
                }`}
              >
                {deltaPositive ? (
                  <ArrowUpRight className="h-3 w-3" />
                ) : (
                  <ArrowDownRight className="h-3 w-3" />
                )}
                {deltaMinor >= 0 ? '+' : ''}
                {formatInr(deltaMinor)}
                {deltaBps !== null && deltaBps !== undefined
                  ? ` (${deltaBps >= 0 ? '+' : ''}${(deltaBps / 100).toFixed(1)}%)`
                  : ''}{' '}
                vs prior
              </span>
            )}
          </div>

          <div className="flex flex-wrap gap-2">
            {quickActions.map(({ to, label, icon: Icon }) =>
              mutationsBlocked ? (
                <button
                  key={label}
                  type="button"
                  disabled
                  title={blockedHint}
                  className="inline-flex cursor-not-allowed items-center gap-1.5 rounded-lg border border-[var(--st-border)] bg-[var(--st-surface-soft)] px-3 py-1.5 text-xs font-medium text-[var(--st-ink-subtle)]"
                >
                  <Icon className="h-3.5 w-3.5" />
                  {label}
                </button>
              ) : (
                <Link
                  key={label}
                  to={to}
                  className="btn-primary px-3 py-1.5 text-xs"
                >
                  <Icon className="h-3.5 w-3.5" />
                  {label}
                </Link>
              )
            )}
          </div>
        </div>
      </div>

      {ticketNotice && (
        <div className="flex items-center justify-between rounded-lg border border-[var(--st-sage-border)] bg-[var(--st-sage-soft)] px-4 py-2.5 text-xs font-medium text-[var(--st-sage)]">
          <span>{ticketNotice}</span>
          <button type="button" onClick={() => setTicketNotice(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      {error && (
        <div className="space-y-2">
          <ApiErrorBanner error={error} onDismiss={() => setError(null)} />
          <button
            type="button"
            onClick={() => setTicketModalOpen(true)}
            className="text-xs font-semibold text-[var(--st-accent-text)] underline"
          >
            Report this issue to support →
          </button>
        </div>
      )}

      {/* Bento KPI Strip — breathable across 360px, tablet, laptop & ultrawide */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3 2xl:grid-cols-6">
        <div
          className="rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)] p-4 transition-colors hover:border-[var(--st-border-strong)]"
          style={{ boxShadow: 'var(--st-card-shadow)' }}
        >
          <div className="flex items-center justify-between text-[var(--st-ink-muted)]">
            <span className="text-[11px] font-semibold uppercase tracking-[0.06em]">
              Period Gross
            </span>
            <IndianRupee className="h-4 w-4 text-[var(--st-sage)]" />
          </div>
          {loading ? (
            <div className="mt-2.5 h-6 w-24 animate-pulse rounded bg-[var(--st-divider)]" />
          ) : (
            <p className="mt-2 font-serif text-xl font-semibold tracking-tight tabular-nums text-[var(--st-ink)]">
              {formatInr(sale?.grossCollectedMinor)}
            </p>
          )}
          <p className="mt-1 text-[11px] tabular-nums text-[var(--st-ink-muted)]">
            Refunds: {loading ? '—' : formatInr(sale?.refundedMinor)}
          </p>
        </div>

        <div
          className="rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)] p-4 transition-colors hover:border-[var(--st-border-strong)]"
          style={{ boxShadow: 'var(--st-card-shadow)' }}
        >
          <div className="flex items-center justify-between text-[var(--st-ink-muted)]">
            <span className="text-[11px] font-semibold uppercase tracking-[0.06em]">
              Month Rev
            </span>
            <Wallet className="h-4 w-4 text-[var(--st-sage)]" />
          </div>
          {loading ? (
            <div className="mt-2.5 h-6 w-24 animate-pulse rounded bg-[var(--st-divider)]" />
          ) : (
            <p className="mt-2 font-serif text-xl font-semibold tracking-tight tabular-nums text-[var(--st-ink)]">
              {formatInr(monthRev)}
            </p>
          )}
          <p className="mt-1 text-[11px] text-[var(--st-ink-muted)]">Studio billing MTD</p>
        </div>

        <div
          className="rounded-xl border border-[var(--st-border)] bg-[var(--st-surface-alt)] p-4 transition-colors hover:border-[var(--st-border-strong)]"
          style={{ boxShadow: 'var(--st-card-shadow)' }}
        >
          <div className="flex items-center justify-between text-[var(--st-ink-muted)]">
            <span className="text-[11px] font-semibold uppercase tracking-[0.06em]">
              Est. Profit
            </span>
            <TrendingUp className="h-4 w-4 text-[var(--st-accent-text)]" />
          </div>
          {loading ? (
            <div className="mt-2.5 h-6 w-24 animate-pulse rounded bg-[var(--st-border)]" />
          ) : (
            <p
              className={`mt-2 font-serif text-xl font-semibold tracking-tight tabular-nums ${
                monthProfit >= 0 ? 'text-[var(--st-sage)]' : 'text-[var(--st-danger-text)]'
              }`}
            >
              {formatInr(monthProfit)}
            </p>
          )}
          <p className="mt-1 text-[11px] tabular-nums text-[var(--st-accent-text)]">
            MTD Exp: {loading ? '—' : formatInr(monthExp)}
          </p>
        </div>

        <div
          className="rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)] p-4 transition-colors hover:border-[var(--st-border-strong)]"
          style={{ boxShadow: 'var(--st-card-shadow)' }}
        >
          <div className="flex items-center justify-between text-[var(--st-ink-muted)]">
            <span className="text-[11px] font-semibold uppercase tracking-[0.06em]">
              Pending Dues
            </span>
            <Clock className="h-4 w-4 text-[var(--st-accent-chart)]" />
          </div>
          {loading ? (
            <div className="mt-2.5 h-6 w-24 animate-pulse rounded bg-[var(--st-divider)]" />
          ) : (
            <p className="mt-2 font-serif text-xl font-semibold tracking-tight tabular-nums text-[var(--st-accent-text)]">
              {formatInr(summary?.pendingPayments?.totalPendingMinor)}
            </p>
          )}
          <p className="mt-1 text-[11px] tabular-nums text-[var(--st-ink-muted)]">
            {summary?.pendingPayments?.invoiceCount || 0} open •{' '}
            {summary?.pendingPayments?.overdueCount || 0} overdue
          </p>
        </div>

        <div
          className="rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)] p-4 transition-colors hover:border-[var(--st-border-strong)]"
          style={{ boxShadow: 'var(--st-card-shadow)' }}
        >
          <div className="flex items-center justify-between text-[var(--st-ink-muted)]">
            <span className="text-[11px] font-semibold uppercase tracking-[0.06em]">
              Active Orders
            </span>
            <Package className="h-4 w-4 text-[var(--st-ink)]" />
          </div>
          {loading ? (
            <div className="mt-2.5 h-6 w-12 animate-pulse rounded bg-[var(--st-divider)]" />
          ) : (
            <p className="mt-2 font-serif text-xl font-semibold tracking-tight tabular-nums text-[var(--st-ink)]">
              {summary?.activeOrdersCount ?? 0}
            </p>
          )}
          <p className="mt-1 text-[11px] tabular-nums text-[var(--st-ink-muted)]">
            {pipeline.ready} ready for pickup
          </p>
        </div>

        <div
          className="rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)] p-4 transition-colors hover:border-[var(--st-border-strong)]"
          style={{ boxShadow: 'var(--st-card-shadow)' }}
        >
          <div className="flex items-center justify-between text-[var(--st-ink-muted)]">
            <span className="text-[11px] font-semibold uppercase tracking-[0.06em]">
              Today Shoots
            </span>
            <CalendarCheck className="h-4 w-4 text-[var(--st-accent-text)]" />
          </div>
          {loading ? (
            <div className="mt-2.5 h-6 w-12 animate-pulse rounded bg-[var(--st-divider)]" />
          ) : (
            <p className="mt-2 font-serif text-xl font-semibold tracking-tight tabular-nums text-[var(--st-ink)]">
              {summary?.todaysBookingsCount ?? 0}
            </p>
          )}
          <p className="mt-1 text-[11px] tabular-nums text-[var(--st-ink-muted)]">
            {summary?.totalCustomers ?? 0} active customers
          </p>
        </div>
      </div>

      {/* Business Progress Graphs */}
      <div className="grid gap-5 lg:grid-cols-12">
        <div
          className="min-w-0 rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)] p-4 sm:p-5 lg:col-span-7"
          style={{ boxShadow: 'var(--st-card-shadow)' }}
        >
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold tracking-tight text-[var(--st-ink)]">
                Sales &amp; Collections Trend
              </h2>
              <p className="text-xs text-[var(--st-ink-muted)]">
                Daily net collections vs. operating expenses (last 7 days)
              </p>
            </div>
            <Link
              to="/reports"
              className="shrink-0 text-xs font-semibold text-[var(--st-accent-text)] underline-offset-4 hover:underline"
            >
              Reports &amp; Cashbook →
            </Link>
          </div>
          <div className="mt-4">
            {loading ? (
              <div className="h-[248px] w-full animate-pulse rounded-xl bg-[var(--st-surface-alt)]" />
            ) : (
              <SalesTrendChart data={summary?.salesTrend || []} />
            )}
          </div>
        </div>

        <div
          className="flex flex-col justify-between gap-6 rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)] p-5 lg:col-span-5"
          style={{ boxShadow: 'var(--st-card-shadow)' }}
        >
          <StatusBreakdownCard
            title="Orders Status Breakdown"
            linkTo="/orders"
            linkLabel="Manage orders"
            segments={[
              { label: 'New', count: pipeline.new, color: 'var(--st-neutral-bar)' },
              { label: 'In Progress', count: pipeline.inProgress, color: 'var(--st-accent-chart)' },
              { label: 'Ready', count: pipeline.ready, color: 'var(--st-sage)' },
              { label: 'Delivered', count: pipeline.delivered, color: 'var(--st-ink)' },
            ]}
          />

          <div className="border-t border-[var(--st-divider)] pt-5">
            <StatusBreakdownCard
              title="Bookings Status Breakdown"
              linkTo="/bookings"
              linkLabel="Open calendar"
              segments={[
                { label: 'Pending', count: bkgStatus.pending, color: 'var(--st-neutral-bar)' },
                { label: 'Confirmed', count: bkgStatus.confirmed, color: 'var(--st-sage)' },
                {
                  label: 'Rescheduled',
                  count: bkgStatus.rescheduled,
                  color: 'var(--st-accent-chart)',
                },
                { label: 'Completed', count: bkgStatus.completed, color: 'var(--st-ink)' },
                { label: 'Cancelled', count: bkgStatus.cancelled, color: '#e11d48' },
              ]}
            />
          </div>
        </div>
      </div>

      {/* Upcoming 7-Day Shoots & Pending Follow-ups */}
      <div className="grid gap-5 lg:grid-cols-2">
        <div
          className="overflow-hidden rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)]"
          style={{ boxShadow: 'var(--st-card-shadow)' }}
        >
          <div className="flex items-center justify-between border-b border-[var(--st-border)] px-5 py-3.5">
            <div>
              <h2 className="text-sm font-bold tracking-tight text-[var(--st-ink)]">
                Upcoming 7-Day Shoots
              </h2>
              <p className="text-[11px] text-[var(--st-ink-muted)]">
                Quick confirmation via WhatsApp
              </p>
            </div>
            <Link
              to="/bookings"
              className="text-xs font-semibold text-[var(--st-accent-text)] underline-offset-4 hover:underline"
            >
              Calendar →
            </Link>
          </div>
          <div className="divide-y divide-[var(--st-divider)]">
            {loading ? (
              <div className="space-y-3 p-5">
                {[0, 1].map((i) => (
                  <div key={i} className="space-y-1.5">
                    <div className="h-3.5 w-3/5 animate-pulse rounded bg-[var(--st-divider)]" />
                    <div className="h-2.5 w-2/5 animate-pulse rounded bg-[var(--st-surface-alt)]" />
                  </div>
                ))}
              </div>
            ) : !summary?.upcomingShoots?.length ? (
              <div className="flex flex-col items-center justify-center px-5 py-8 text-center">
                <span className="mb-2 flex h-9 w-9 items-center justify-center rounded-full border border-[var(--st-border)] bg-[var(--st-surface-soft)] text-[var(--st-ink-subtle)]">
                  <CalendarCheck className="h-4 w-4" />
                </span>
                <p className="text-xs font-medium text-[var(--st-ink)]">Schedule is clear</p>
                <p className="mt-0.5 text-[11px] text-[var(--st-ink-muted)]">
                  No upcoming shoots in the next 7 days.
                </p>
              </div>
            ) : (
              summary.upcomingShoots.map((b) => {
                const waUrl = buildWhatsAppLink(
                  b.customerPhone,
                  `Hi ${b.customerName}, reminder for your upcoming shoot "${b.title}" (${b.bookingNumber || 'Booking'}) scheduled on ${formatDateTime(b.eventStartAt)}. Please reply to confirm!`
                );
                return (
                  <div
                    key={b.id}
                    className="flex items-center justify-between gap-3 px-5 py-3 text-xs transition-colors hover:bg-[var(--st-surface-hover)]"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-semibold text-[var(--st-ink)]">
                        {b.title} — {b.customerName}
                      </p>
                      <p className="tabular-nums text-[11px] text-[var(--st-ink-muted)]">
                        {formatDateTime(b.eventStartAt)} • {b.bookingNumber}
                      </p>
                    </div>
                    {waUrl && (
                      <a
                        href={waUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex shrink-0 items-center gap-1 rounded-md border border-[var(--st-sage-border)] bg-[var(--st-sage-soft)] px-2.5 py-1 text-[11px] font-semibold text-[var(--st-sage)] transition-colors hover:bg-[var(--st-sage-hover)]"
                      >
                        <MessageCircle className="h-3 w-3" />
                        WhatsApp
                      </a>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>

        <div
          className="overflow-hidden rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)]"
          style={{ boxShadow: 'var(--st-card-shadow)' }}
        >
          <div className="flex items-center justify-between border-b border-[var(--st-border)] px-5 py-3.5">
            <div>
              <h2 className="text-sm font-bold tracking-tight text-[var(--st-ink)]">
                Pending Dues Follow-Ups
              </h2>
              <p className="text-[11px] text-[var(--st-ink-muted)]">
                Overdue &amp; partially paid invoices
              </p>
            </div>
            <Link
              to="/payments"
              className="text-xs font-semibold text-[var(--st-accent-text)] underline-offset-4 hover:underline"
            >
              Collect →
            </Link>
          </div>
          <div className="divide-y divide-[var(--st-divider)]">
            {loading ? (
              <div className="space-y-3 p-5">
                {[0, 1].map((i) => (
                  <div key={i} className="space-y-1.5">
                    <div className="h-3.5 w-3/5 animate-pulse rounded bg-[var(--st-divider)]" />
                    <div className="h-2.5 w-2/5 animate-pulse rounded bg-[var(--st-surface-alt)]" />
                  </div>
                ))}
              </div>
            ) : !summary?.pendingFollowups?.length ? (
              <div className="flex flex-col items-center justify-center px-5 py-8 text-center">
                <span className="mb-2 flex h-9 w-9 items-center justify-center rounded-full border border-[var(--st-sage-border)] bg-[var(--st-sage-soft)] text-[var(--st-sage)]">
                  <Wallet className="h-4 w-4" />
                </span>
                <p className="text-xs font-medium text-[var(--st-ink)]">All caught up</p>
                <p className="mt-0.5 text-[11px] text-[var(--st-ink-muted)]">
                  All issued invoices are settled!
                </p>
              </div>
            ) : (
              summary.pendingFollowups.map((inv) => {
                const waUrl = buildWhatsAppLink(
                  inv.customerPhone,
                  `Hi ${inv.customerName}, friendly reminder regarding balance ${formatInr(inv.balanceDueMinor)} for invoice ${inv.invoiceNumber || ''}. Thank you!`
                );
                return (
                  <div
                    key={inv.invoiceId}
                    className="flex items-center justify-between gap-3 px-5 py-3 text-xs transition-colors hover:bg-[var(--st-surface-hover)]"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-semibold tabular-nums text-[var(--st-ink)]">
                          {inv.invoiceNumber}
                        </span>
                        {inv.isOverdue && (
                          <span className="rounded-full border border-[var(--st-danger-border)] bg-[var(--st-danger-bg)] px-2 py-0.5 text-[10px] font-semibold text-[var(--st-danger-text)]">
                            Overdue
                          </span>
                        )}
                      </div>
                      <p className="truncate tabular-nums text-[11px] text-[var(--st-ink-muted)]">
                        {inv.customerName} • Due {inv.dueDate ? formatDate(inv.dueDate) : '—'}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <span className="font-bold tabular-nums text-[var(--st-accent-text)]">
                        {formatInr(inv.balanceDueMinor)}
                      </span>
                      {waUrl && (
                        <a
                          href={waUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 rounded-md border border-[var(--st-sage-border)] bg-[var(--st-sage-soft)] px-2.5 py-1 text-[11px] font-semibold text-[var(--st-sage)] transition-colors hover:bg-[var(--st-sage-hover)]"
                        >
                          <MessageCircle className="h-3 w-3" />
                          WA
                        </a>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>

      {/* Period Transactions Ledger */}
      <div
        className="overflow-hidden rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)]"
        style={{ boxShadow: 'var(--st-card-shadow)' }}
      >
        <div className="flex items-center justify-between border-b border-[var(--st-border)] px-5 py-4">
          <div>
            <h2 className="text-sm font-bold tracking-tight text-[var(--st-ink)]">
              Transactions — {sale?.label || "Today's Sale"}
            </h2>
            <p className="text-xs text-[var(--st-ink-muted)]">
              Receipts, advances &amp; refunds matching the selected sales period
            </p>
          </div>
          <Link
            to="/payments"
            className="text-xs font-semibold text-[var(--st-accent-text)] underline-offset-4 hover:underline"
          >
            View all →
          </Link>
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-[var(--st-border)] text-sm">
            <thead className="bg-[var(--st-surface-soft)] text-left text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--st-ink-muted)]">
              <tr>
                <th className="px-5 py-3">Receipt</th>
                <th className="px-5 py-3">Customer</th>
                <th className="px-5 py-3">Type</th>
                <th className="px-5 py-3">Mode</th>
                <th className="px-5 py-3">Received</th>
                <th className="px-5 py-3 text-right">Amount</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--st-divider)] bg-[var(--st-surface)]">
              {loading ? (
                [0, 1, 2].map((i) => (
                  <tr key={i}>
                    <td colSpan={6} className="px-5 py-3.5">
                      <div className="h-4 w-full animate-pulse rounded bg-[var(--st-surface-alt)]" />
                    </td>
                  </tr>
                ))
              ) : !summary?.recentTransactions?.length ? (
                <tr>
                  <td colSpan={6} className="px-5 py-10 text-center">
                    <div className="flex flex-col items-center justify-center">
                      <span className="mb-2 flex h-9 w-9 items-center justify-center rounded-full border border-[var(--st-border)] bg-[var(--st-surface-soft)] text-[var(--st-ink-subtle)]">
                        <IndianRupee className="h-4 w-4" />
                      </span>
                      <p className="text-xs font-medium text-[var(--st-ink)]">
                        No transactions yet
                      </p>
                      <p className="mt-0.5 text-[11px] text-[var(--st-ink-muted)]">
                        No customer payments recorded in this period.
                      </p>
                    </div>
                  </td>
                </tr>
              ) : (
                summary.recentTransactions.map((tx) => {
                  const isRefund = tx.paymentType === 'refund' || tx.paymentType === 'reversal';
                  return (
                    <tr
                      key={tx.id}
                      className="transition-colors hover:bg-[var(--st-surface-hover)]"
                    >
                      <td className="whitespace-nowrap px-5 py-3 font-mono text-xs font-medium tabular-nums text-[var(--st-ink)]">
                        {tx.receiptNumber}
                      </td>
                      <td className="px-5 py-3 text-xs font-medium text-[var(--st-ink)]">
                        {tx.customerName}
                      </td>
                      <td className="px-5 py-3">
                        <StatusBadge
                          status={isRefund ? 'expired' : 'active'}
                          label={tx.paymentType}
                        />
                      </td>
                      <td className="px-5 py-3 text-xs uppercase tracking-wide text-[var(--st-ink-muted)]">
                        {tx.mode.replace('_', ' ')}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 text-xs tabular-nums text-[var(--st-ink-muted)]">
                        {formatDateTime(tx.receivedAt, summary?.timezone || 'Asia/Kolkata')}
                      </td>
                      <td
                        className={`whitespace-nowrap px-5 py-3 text-right text-xs font-bold tabular-nums ${
                          isRefund ? 'text-[var(--st-danger-text)]' : 'text-[var(--st-sage)]'
                        }`}
                      >
                        {isRefund ? '-' : '+'}
                        {formatInr(tx.amountMinor)}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      <RaiseTicketModal
        open={ticketModalOpen}
        onClose={() => setTicketModalOpen(false)}
        onCreated={(t) => {
          setTicketNotice(`Support ticket ${t.ticketNumber} created.`);
          loadSummary();
        }}
      />
    </div>
  );
}
