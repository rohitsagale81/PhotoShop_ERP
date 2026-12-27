import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Download, Lock, MessageCircle, RefreshCw, Sparkles } from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader } from '../../components/Feedback.jsx';
import { useSubscription } from '../../hooks/useSubscription.js';
import { formatDate, formatInr } from '../../utils/format.js';
import { buildWhatsAppLink } from '../../utils/whatsapp.js';
import {
  exportReportCsvApi,
  fetchBookingsOrdersReportApi,
  fetchCashbookApi,
  fetchCustomerReportApi,
  fetchPaymentsReportApi,
  fetchRevenueReportApi,
  fetchServiceReportApi,
} from './api.js';

const REPORT_TABS = [
  { key: 'revenue', label: 'Revenue & Profit', feature: 'reports_basic' },
  { key: 'cashbook', label: 'Daily Cashbook', feature: 'reports_basic' },
  { key: 'payments', label: 'Payments & Pending', feature: 'reports_basic' },
  { key: 'bookings-orders', label: 'Bookings & Orders', feature: 'reports_basic' },
  { key: 'customers', label: 'Customer Report', feature: 'reports_advanced' },
  { key: 'services', label: 'Service Report', feature: 'reports_advanced' },
];

function triggerBlobDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function UpgradeRequiredCard({ message }) {
  return (
    <div className="card-surface flex flex-col items-center justify-center px-6 py-12 text-center">
      <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-amber-100 text-amber-700">
        <Lock className="h-5 w-5" />
      </div>
      <h3 className="text-base font-bold text-slate-900">Plan Upgrade Required</h3>
      <p className="mt-1 max-w-md text-xs text-slate-600">
        {message ||
          'This report tier is not enabled on your current subscription plan. Upgrade to Advanced or Premium to unlock it.'}
      </p>
      <Link to="/subscriptions" className="btn-primary mt-4 text-xs">
        <Sparkles className="h-3.5 w-3.5" />
        View Upgrade Plans
      </Link>
    </div>
  );
}

export function ReportsPage() {
  const { hasFeature } = useSubscription();
  const [activeTab, setActiveTab] = useState('revenue');
  const [granularity, setGranularity] = useState('daily');
  const [cashbookDate, setCashbookDate] = useState(() => {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  });
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [exporting, setExporting] = useState(false);

  const loadReport = useCallback(async () => {
    setLoading(true);
    setError(null);
    setData(null);
    try {
      const common = {};
      if (dateFrom) common.dateFrom = dateFrom;
      if (dateTo) common.dateTo = dateTo;

      if (activeTab === 'revenue') {
        setData(await fetchRevenueReportApi({ ...common, granularity }));
      } else if (activeTab === 'cashbook') {
        setData(await fetchCashbookApi({ targetDate: cashbookDate }));
      } else if (activeTab === 'payments') {
        setData(await fetchPaymentsReportApi(common));
      } else if (activeTab === 'bookings-orders') {
        setData(await fetchBookingsOrdersReportApi(common));
      } else if (activeTab === 'customers') {
        setData(await fetchCustomerReportApi({ limit: 100 }));
      } else if (activeTab === 'services') {
        setData(await fetchServiceReportApi({ ...common, limit: 100 }));
      }
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [activeTab, granularity, cashbookDate, dateFrom, dateTo]);

  useEffect(() => {
    loadReport();
  }, [loadReport]);

  async function handleExport(reportKind) {
    setExporting(true);
    setError(null);
    try {
      const params = { report: reportKind };
      if (dateFrom) params.dateFrom = dateFrom;
      if (dateTo) params.dateTo = dateTo;
      const { blob, filename } = await exportReportCsvApi(params);
      triggerBlobDownload(blob, filename);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setExporting(false);
    }
  }

  const maxRevenueBar =
    activeTab === 'revenue' && data?.series?.length
      ? Math.max(1, ...data.series.map((s) => Math.max(0, s.netRevenueMinor, s.collectedMinor)))
      : 1;

  const isPlanLocked = error?.status === 403 && error?.code === 'ENTITLEMENT_NOT_IN_PLAN';

  return (
    <div className="space-y-5">
      <PageHeader
        title="Reports"
        subtitle="Plan-gated studio analytics and formula-safe CSV exports (server-enforced entitlements)."
        action={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={loadReport}
              disabled={loading}
              className="btn-secondary text-xs"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
            {activeTab !== 'cashbook' && (
              <button
                type="button"
                onClick={() => handleExport(activeTab)}
                disabled={exporting}
                className="btn-primary text-xs"
              >
                {!hasFeature('export_csv') && <Lock className="h-3.5 w-3.5" />}
                <Download className="h-3.5 w-3.5" />
                {exporting ? 'Exporting...' : 'Export CSV'}
              </button>
            )}
            {activeTab === 'payments' && (
              <button
                type="button"
                onClick={() => handleExport('pending')}
                disabled={exporting}
                className="btn-secondary text-xs"
              >
                <Download className="h-3.5 w-3.5" />
                Pending CSV
              </button>
            )}
          </div>
        }
      />

      {/* Tabs + Date Range */}
      <div className="card-surface space-y-3 p-4">
        <div className="flex flex-wrap gap-1.5">
          {REPORT_TABS.map((tab) => {
            const locked = !hasFeature(tab.feature);
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => setActiveTab(tab.key)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  activeTab === tab.key
                    ? 'bg-[var(--st-accent)] text-white'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                {locked && <Lock className="h-3 w-3 opacity-80" />}
                {tab.label}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-end gap-3">
          {activeTab === 'revenue' && (
            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-500">
                Granularity
              </label>
              <select
                value={granularity}
                onChange={(e) => setGranularity(e.target.value)}
                className="input-field py-1.5 text-xs"
              >
                <option value="daily">Daily</option>
                <option value="monthly">Monthly</option>
              </select>
            </div>
          )}
          {activeTab === 'cashbook' && (
            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-500">
                Register Date
              </label>
              <input
                type="date"
                value={cashbookDate}
                onChange={(e) => setCashbookDate(e.target.value)}
                className="input-field py-1.5 text-xs"
              />
            </div>
          )}
          {activeTab !== 'customers' && activeTab !== 'cashbook' && (
            <>
              <div>
                <label className="mb-1 block text-[11px] font-medium text-slate-500">From</label>
                <input
                  type="date"
                  value={dateFrom}
                  onChange={(e) => setDateFrom(e.target.value)}
                  className="input-field py-1.5 text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] font-medium text-slate-500">To</label>
                <input
                  type="date"
                  value={dateTo}
                  onChange={(e) => setDateTo(e.target.value)}
                  className="input-field py-1.5 text-xs"
                />
              </div>
            </>
          )}
          <p className="text-[11px] text-slate-500">
            CSV exports neutralize formula prefixes (<code>= + - @</code>) on the backend.
          </p>
        </div>
      </div>

      {isPlanLocked ? (
        <UpgradeRequiredCard message={error.message} />
      ) : (
        <ApiErrorBanner error={error} onDismiss={() => setError(null)} />
      )}

      {loading ? (
        <div className="card-surface py-12 text-center text-xs text-slate-500">
          Loading {activeTab} report...
        </div>
      ) : !isPlanLocked && data ? (
        <>
          {/* Revenue & Profit Series */}
          {activeTab === 'revenue' && (
            <div className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
                <div className="card-surface p-4">
                  <p className="text-xs font-medium text-slate-500">Collected</p>
                  <p className="mt-1 text-xl font-bold text-slate-900">
                    {formatInr(data.totals?.collectedMinor)}
                  </p>
                </div>
                <div className="card-surface p-4">
                  <p className="text-xs font-medium text-slate-500">Refunded</p>
                  <p className="mt-1 text-xl font-bold text-rose-700">
                    {formatInr(data.totals?.refundedMinor)}
                  </p>
                </div>
                <div className="card-surface p-4">
                  <p className="text-xs font-medium text-slate-500">Net Revenue</p>
                  <p className="mt-1 text-xl font-bold text-emerald-700">
                    {formatInr(data.totals?.netRevenueMinor)}
                  </p>
                </div>
                <div className="card-surface p-4">
                  <p className="text-xs font-medium text-slate-500">Studio Expenses</p>
                  <p className="mt-1 text-xl font-bold text-[#9A3412]">
                    {formatInr(data.totals?.expensesPaise)}
                  </p>
                </div>
                <div className="card-surface p-4">
                  <p className="text-xs font-medium text-slate-500">Est. Net Profit</p>
                  <p
                    className={`mt-1 text-xl font-bold ${
                      (data.totals?.netProfitEstimatePaise ?? 0) >= 0
                        ? 'text-[#2F6F5E]'
                        : 'text-rose-700'
                    }`}
                  >
                    {formatInr(data.totals?.netProfitEstimatePaise)}
                  </p>
                </div>
              </div>

              <div className="card-surface p-5">
                <h2 className="mb-3 text-sm font-semibold text-slate-900">
                  {data.granularity === 'monthly' ? 'Monthly' : 'Daily'} Collections ({data.dateFrom} → {data.dateTo})
                </h2>
                {!data.series?.length ? (
                  <p className="py-6 text-center text-xs text-slate-500">
                    No collections recorded in this date range.
                  </p>
                ) : (
                  <div className="space-y-2.5">
                    {data.series.map((row) => {
                      const pct = Math.max(2, Math.round((Math.max(0, row.netRevenueMinor) / maxRevenueBar) * 100));
                      return (
                        <div key={row.period} className="grid grid-cols-12 items-center gap-3 text-xs">
                          <span className="col-span-3 font-mono text-slate-600 sm:col-span-2">
                            {row.period}
                          </span>
                          <div className="col-span-5 h-3 overflow-hidden rounded-full bg-slate-100 sm:col-span-7">
                            <div
                              className="h-full rounded-full bg-[var(--st-accent)] transition-all"
                              style={{ width: `${row.netRevenueMinor > 0 ? pct : 0}%` }}
                            />
                          </div>
                          <span className="col-span-4 text-right font-semibold text-slate-900 sm:col-span-3">
                            {formatInr(row.netRevenueMinor)}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Daily Cashbook / Register */}
          {activeTab === 'cashbook' && (
            <div className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="card-surface p-4">
                  <p className="text-xs font-medium text-slate-500">Total Collected</p>
                  <p className="mt-1 text-xl font-bold text-[#2F6F5E]">
                    {formatInr(data.summary?.totalCollectedPaise)}
                  </p>
                </div>
                <div className="card-surface p-4">
                  <p className="text-xs font-medium text-slate-500">Total Expenses</p>
                  <p className="mt-1 text-xl font-bold text-[#9A3412]">
                    {formatInr(data.summary?.totalExpensesPaise)}
                  </p>
                </div>
                <div className="card-surface p-4">
                  <p className="text-xs font-medium text-slate-500">Net Cash in Hand</p>
                  <p className="mt-1 text-xl font-bold text-[#1C1917]">
                    {formatInr(data.summary?.netCashInHandPaise)}
                  </p>
                  <p className="text-[10px] text-slate-500">Cash collected − refunds − cash expenses</p>
                </div>
                <div className="card-surface p-4">
                  <p className="text-xs font-medium text-slate-500">Net Day Position</p>
                  <p className="mt-1 text-xl font-bold text-[#2F6F5E]">
                    {formatInr(data.summary?.netDayTotalPaise)}
                  </p>
                </div>
              </div>

              <div className="card-surface overflow-hidden">
                <div className="border-b border-slate-200 px-4 py-3">
                  <h2 className="text-sm font-semibold text-slate-900">
                    Daily Register — {data.date} ({data.timezone})
                  </h2>
                </div>
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-slate-100 text-xs">
                    <thead className="bg-slate-50 text-left font-semibold uppercase text-slate-500">
                      <tr>
                        <th className="px-4 py-2.5">Mode</th>
                        <th className="px-4 py-2.5 text-right">Collected</th>
                        <th className="px-4 py-2.5 text-right">Refunded</th>
                        <th className="px-4 py-2.5 text-right">Expenses</th>
                        <th className="px-4 py-2.5 text-right">Net Position</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 bg-white">
                      {(data.byMode || []).map((row) => (
                        <tr key={row.mode}>
                          <td className="whitespace-nowrap px-4 py-2.5 font-semibold capitalize text-slate-900">
                            {row.mode.replace(/_/g, ' ')}
                          </td>
                          <td className="whitespace-nowrap px-4 py-2.5 text-right tabular-nums text-[#2F6F5E]">
                            {formatInr(row.collectedPaise)}
                          </td>
                          <td className="whitespace-nowrap px-4 py-2.5 text-right tabular-nums text-rose-700">
                            {formatInr(row.refundedPaise)}
                          </td>
                          <td className="whitespace-nowrap px-4 py-2.5 text-right tabular-nums text-[#9A3412]">
                            {formatInr(row.expensesPaise)}
                          </td>
                          <td className="whitespace-nowrap px-4 py-2.5 text-right font-bold tabular-nums text-[#1C1917]">
                            {formatInr(row.netPaise)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* Payments & Pending */}
          {activeTab === 'payments' && (
            <div className="space-y-4">
              <div className="card-surface overflow-hidden">
                <div className="border-b border-slate-200 px-4 py-3">
                  <h2 className="text-sm font-semibold text-slate-900">Collections by Mode</h2>
                </div>
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-slate-100 text-xs">
                    <thead className="bg-slate-50 text-left font-semibold uppercase text-slate-500">
                      <tr>
                        <th className="px-4 py-2.5">Mode</th>
                        <th className="px-4 py-2.5 text-right">Collected</th>
                        <th className="px-4 py-2.5 text-right">Refunded</th>
                        <th className="px-4 py-2.5 text-right">Net</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 bg-white">
                      {!data.byMode?.length ? (
                        <tr>
                          <td colSpan={4} className="px-4 py-6 text-center text-slate-500">
                            No payments in range.
                          </td>
                        </tr>
                      ) : (
                        data.byMode.map((row) => (
                          <tr key={row.mode}>
                            <td className="whitespace-nowrap px-4 py-2.5 font-medium capitalize text-slate-900">
                              {row.mode.replace(/_/g, ' ')}
                            </td>
                            <td className="whitespace-nowrap px-4 py-2.5 text-right tabular-nums">
                              {formatInr(row.collectedMinor)}
                            </td>
                            <td className="whitespace-nowrap px-4 py-2.5 text-right tabular-nums text-rose-700">
                              {formatInr(row.refundedMinor)}
                            </td>
                            <td className="whitespace-nowrap px-4 py-2.5 text-right font-semibold tabular-nums text-emerald-700">
                              {formatInr(row.netMinor)}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="card-surface overflow-hidden">
                <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
                  <h2 className="text-sm font-semibold text-slate-900">Pending & Overdue Invoices</h2>
                  <span className="text-xs font-bold text-rose-700">
                    Total Pending: {formatInr(data.totalPendingMinor)}
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-slate-100 text-xs">
                    <thead className="bg-slate-50 text-left font-semibold uppercase text-slate-500">
                      <tr>
                        <th className="px-4 py-2.5">Invoice</th>
                        <th className="px-4 py-2.5">Customer</th>
                        <th className="px-4 py-2.5">Due Date</th>
                        <th className="px-4 py-2.5 text-right">Total</th>
                        <th className="px-4 py-2.5 text-right">Paid</th>
                        <th className="px-4 py-2.5 text-right">Balance Due</th>
                        <th className="px-4 py-2.5 text-right">Follow-Up</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 bg-white">
                      {!data.pendingInvoices?.length ? (
                        <tr>
                          <td colSpan={7} className="px-4 py-6 text-center text-slate-500">
                            No unpaid invoices!
                          </td>
                        </tr>
                      ) : (
                        data.pendingInvoices.map((inv) => {
                          const waUrl = buildWhatsAppLink(
                            inv.customerPhone,
                            `Hi ${inv.customerName}, friendly reminder regarding balance ${formatInr(inv.balanceDueMinor)} for invoice ${inv.invoiceNumber}. Thank you!`
                          );
                          return (
                            <tr key={inv.invoiceId}>
                              <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">
                                {inv.invoiceNumber}
                              </td>
                              <td className="px-4 py-2.5 text-slate-700">
                                {inv.customerName}
                                {inv.customerPhone && (
                                  <div className="text-[11px] text-slate-400">{inv.customerPhone}</div>
                                )}
                              </td>
                              <td className="px-4 py-2.5">
                                <span>{inv.dueDate ? formatDate(inv.dueDate) : '—'}</span>
                                {inv.isOverdue && (
                                  <span className="ml-2 rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-semibold text-rose-700">
                                    Overdue
                                  </span>
                                )}
                              </td>
                              <td className="px-4 py-2.5 text-right">{formatInr(inv.grandTotalMinor)}</td>
                              <td className="px-4 py-2.5 text-right text-emerald-700">
                                {formatInr(inv.paidMinor)}
                              </td>
                              <td className="px-4 py-2.5 text-right font-bold text-rose-700">
                                {formatInr(inv.balanceDueMinor)}
                              </td>
                              <td className="px-4 py-2.5 text-right">
                                {waUrl ? (
                                  <a
                                    href={waUrl}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="inline-flex items-center gap-1 rounded border border-[#BDD9CF] bg-[#EAF4F0] px-2 py-0.5 text-[10px] font-semibold text-[#2F6F5E] hover:bg-[#DCECE6]"
                                  >
                                    <MessageCircle className="h-3 w-3" />
                                    WhatsApp
                                  </a>
                                ) : (
                                  <span className="text-slate-400">—</span>
                                )}
                              </td>
                            </tr>
                          );
                        })
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* Bookings & Orders Summary */}
          {activeTab === 'bookings-orders' && (
            <div className="grid gap-4 md:grid-cols-2">
              {[
                { label: 'Bookings', info: data.bookings },
                { label: 'Orders', info: data.orders },
              ].map((block) => (
                <div key={block.label} className="card-surface p-5">
                  <div className="flex items-center justify-between">
                    <h2 className="text-sm font-semibold text-slate-900">{block.label} Summary</h2>
                    <span className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-bold text-brand-700">
                      Total: {block.info?.total || 0}
                    </span>
                  </div>
                  <dl className="mt-4 space-y-2 text-xs">
                    {Object.keys(block.info?.byStatus || {}).length === 0 ? (
                      <p className="text-slate-500">No records in range.</p>
                    ) : (
                      Object.entries(block.info.byStatus).map(([statusKey, count]) => (
                        <div
                          key={statusKey}
                          className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2"
                        >
                          <dt className="font-medium capitalize text-slate-700">
                            {statusKey.replace(/_/g, ' ')}
                          </dt>
                          <dd className="font-bold text-slate-900">{count}</dd>
                        </div>
                      ))
                    )}
                  </dl>
                </div>
              ))}
            </div>
          )}

          {/* Customer Report (Advanced+) */}
          {activeTab === 'customers' && (
            <div className="card-surface overflow-hidden">
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-100 text-xs">
                  <thead className="bg-slate-50 text-left font-semibold uppercase text-slate-500">
                    <tr>
                      <th className="px-4 py-3">Customer</th>
                      <th className="px-4 py-3">Phone</th>
                      <th className="px-4 py-3 text-right">Invoices</th>
                      <th className="px-4 py-3 text-right">Total Billed</th>
                      <th className="px-4 py-3 text-right">Paid</th>
                      <th className="px-4 py-3 text-right">Balance Due</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {!data.items?.length ? (
                      <tr>
                        <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                          No customer billing data yet.
                        </td>
                      </tr>
                    ) : (
                      data.items.map((row) => (
                        <tr key={row.customerId}>
                          <td className="px-4 py-2.5 font-semibold text-slate-900">
                            {row.fullName}
                          </td>
                          <td className="px-4 py-2.5 text-slate-600">{row.phoneE164 || '—'}</td>
                          <td className="px-4 py-2.5 text-right">{row.invoiceCount}</td>
                          <td className="px-4 py-2.5 text-right">{formatInr(row.totalBilledMinor)}</td>
                          <td className="px-4 py-2.5 text-right text-emerald-700">
                            {formatInr(row.totalPaidMinor)}
                          </td>
                          <td className="px-4 py-2.5 text-right font-semibold text-rose-700">
                            {formatInr(row.balanceDueMinor)}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Service Report (Advanced+) */}
          {activeTab === 'services' && (
            <div className="card-surface overflow-hidden">
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-100 text-xs">
                  <thead className="bg-slate-50 text-left font-semibold uppercase text-slate-500">
                    <tr>
                      <th className="px-4 py-3">Service / Item</th>
                      <th className="px-4 py-3 text-right">Qty Sold</th>
                      <th className="px-4 py-3 text-right">Taxable</th>
                      <th className="px-4 py-3 text-right">GST</th>
                      <th className="px-4 py-3 text-right">Total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {!data.items?.length ? (
                      <tr>
                        <td colSpan={5} className="px-4 py-8 text-center text-slate-500">
                          No service revenue data in this range.
                        </td>
                      </tr>
                    ) : (
                      data.items.map((row) => (
                        <tr key={row.serviceName}>
                          <td className="px-4 py-2.5 font-semibold text-slate-900">
                            {row.serviceName}
                          </td>
                          <td className="px-4 py-2.5 text-right">{row.totalQuantity}</td>
                          <td className="px-4 py-2.5 text-right">{formatInr(row.taxableMinor)}</td>
                          <td className="px-4 py-2.5 text-right">{formatInr(row.taxMinor)}</td>
                          <td className="px-4 py-2.5 text-right font-semibold text-slate-900">
                            {formatInr(row.totalMinor)}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}
