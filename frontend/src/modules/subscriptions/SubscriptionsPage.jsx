import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Check, CheckCircle2, RefreshCw, Sparkles, X } from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader, StatusBadge } from '../../components/Feedback.jsx';
import { Modal } from '../../components/Modal.jsx';
import { useSubscription } from '../../hooks/useSubscription.js';
import { formatDate, formatInr, newIdempotencyKey } from '../../utils/format.js';
import {
  createSubscriptionRequestApi,
  getBillingHistoryApi,
  listPublicPlansApi,
} from './api.js';

const QUOTA_META = [
  { key: 'bookings_monthly', label: 'Monthly Bookings' },
  { key: 'orders_monthly', label: 'Monthly Orders' },
  { key: 'invoices_monthly', label: 'Monthly Invoices' },
  { key: 'customers_total', label: 'Total Customers' },
  { key: 'catalog_total', label: 'Catalog Services' },
];

const FEATURE_LABELS = [
  { key: 'print_a4', label: 'A4 Invoice Print' },
  { key: 'print_thermal', label: '58mm/80mm Thermal Print' },
  { key: 'pdf_download', label: 'PDF Download' },
  { key: 'reports_advanced', label: 'Customer & Service Reports' },
  { key: 'export_csv', label: 'CSV Exports' },
  { key: 'custom_branding', label: 'Logo & UPI QR Branding' },
];

function QuotaBar({ label, quota }) {
  const used = quota?.used ?? 0;
  const limit = quota?.limit ?? 0;
  const unlimited = limit === -1;
  const pct = unlimited ? 12 : limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  const danger = !unlimited && limit > 0 && used >= limit;
  const warn = !danger && !unlimited && limit > 0 && pct >= 80;

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-slate-700">{label}</span>
        <span className={`font-semibold ${danger ? 'text-rose-700' : 'text-slate-900'}`}>
          {used} / {unlimited ? 'Unlimited' : limit}
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-slate-100">
        <div
          className={`h-full rounded-full transition-all ${
            danger
              ? 'bg-rose-500'
              : warn
              ? 'bg-amber-500'
              : unlimited
              ? 'bg-emerald-500'
              : 'bg-[var(--st-accent)]'
          }`}
          style={{ width: `${unlimited ? 100 : pct}%`, opacity: unlimited ? 0.35 : 1 }}
        />
      </div>
      {quota?.periodKey && (
        <p className="text-[10px] text-slate-400">Period: {quota.periodKey}</p>
      )}
    </div>
  );
}

export function SubscriptionsPage() {
  const { subscription, status, refreshSubscription, loading } = useSubscription();
  const [plans, setPlans] = useState([]);
  const [history, setHistory] = useState({ invoices: [], payments: [] });
  const [intervalFilter, setIntervalFilter] = useState('monthly');
  const [historyTab, setHistoryTab] = useState('invoices');
  const [pageError, setPageError] = useState(null);
  const [dataLoading, setDataLoading] = useState(true);

  // Request modal
  const [reqOpen, setReqOpen] = useState(false);
  const [reqPlan, setReqPlan] = useState(null);
  const [reqType, setReqType] = useState('upgrade');
  const [reqNotes, setReqNotes] = useState('');
  const [reqIdemKey, setReqIdemKey] = useState('');
  const [reqSaving, setReqSaving] = useState(false);
  const [reqError, setReqError] = useState(null);
  const [reqResult, setReqResult] = useState(null);

  const loadData = useCallback(async () => {
    setDataLoading(true);
    setPageError(null);
    try {
      const [planList, billingHist] = await Promise.all([
        listPublicPlansApi(),
        getBillingHistoryApi({ limit: 50, offset: 0 }),
      ]);
      setPlans(Array.isArray(planList) ? planList : []);
      setHistory(billingHist || { invoices: [], payments: [] });
    } catch (err) {
      setPageError(err.apiError || parseApiError(err));
    } finally {
      setDataLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const filteredPlans = useMemo(
    () => plans.filter((p) => p.billingInterval === intervalFilter),
    [plans, intervalFilter]
  );

  function openRequestModal(plan) {
    const isSame = subscription?.plan?.code === plan.code;
    setReqPlan(plan);
    setReqType(isSame ? 'renewal' : 'upgrade');
    setReqNotes('');
    setReqIdemKey(newIdempotencyKey('subreq'));
    setReqError(null);
    setReqResult(null);
    setReqOpen(true);
  }

  async function handleRequestSubmit(e) {
    e.preventDefault();
    if (!reqPlan) return;
    setReqSaving(true);
    setReqError(null);
    try {
      const res = await createSubscriptionRequestApi(
        {
          planId: reqPlan.id,
          requestType: reqType,
          notes: reqNotes.trim() || null,
        },
        reqIdemKey
      );
      setReqResult(res);
      await Promise.all([loadData(), refreshSubscription()]);
    } catch (err) {
      setReqError(err.apiError || parseApiError(err));
    } finally {
      setReqSaving(false);
    }
  }

  const quotas = subscription?.quotaUsage || {};

  return (
    <div className="space-y-6">
      <PageHeader
        title="SaaS Subscription"
        subtitle="Platform subscription plan, quotas, upgrades, and SaaS billing history (strictly separate from Studio customer invoices)."
        badge={status ? <StatusBadge status={status} /> : null}
        action={
          <button
            type="button"
            onClick={() => {
              refreshSubscription();
              loadData();
            }}
            disabled={loading || dataLoading}
            className="btn-secondary text-xs"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading || dataLoading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        }
      />

      <ApiErrorBanner error={pageError} onDismiss={() => setPageError(null)} />

      {/* Current Status & Dates */}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card-surface p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Current Plan
          </p>
          <p className="mt-2 text-2xl font-bold text-slate-900">
            {subscription?.plan?.name || '—'}
          </p>
          <p className="mt-1 text-xs capitalize text-slate-500">
            Tier: {subscription?.plan?.code || '—'} • Provider:{' '}
            {subscription?.billingProvider || 'manual'}
          </p>
          {subscription?.overrideActive && (
            <p className="mt-2 inline-flex rounded-full bg-amber-100 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800">
              Admin override active
            </p>
          )}
        </div>

        <div className="card-surface p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Lifecycle Dates
          </p>
          <dl className="mt-3 space-y-2 text-xs">
            <div className="flex justify-between">
              <dt className="text-slate-500">Trial Ends</dt>
              <dd className="font-medium text-slate-900">
                {formatDate(subscription?.trialEndsAt)}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Current Period Start</dt>
              <dd className="font-medium text-slate-900">
                {formatDate(subscription?.currentPeriodStart)}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Current Period Ends</dt>
              <dd className="font-medium text-slate-900">
                {formatDate(subscription?.currentPeriodEnd)}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Grace Ends (Read-Only)</dt>
              <dd className="font-semibold text-orange-700">
                {formatDate(subscription?.graceEndsAt)}
              </dd>
            </div>
          </dl>
        </div>

        <div className="card-surface space-y-3 p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Usage Quotas
          </p>
          {QUOTA_META.map((q) => (
            <QuotaBar key={q.key} label={q.label} quota={quotas[q.key]} />
          ))}
        </div>
      </div>

      {/* Plan Comparison */}
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold text-slate-900">Available Plans</h2>
            <p className="text-xs text-slate-500">
              Pilot mode: submitting a request generates an unpaid SaaS invoice for bank transfer verification. Plans never activate until payment is confirmed.
            </p>
          </div>
          <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1">
            {['monthly', 'yearly'].map((iv) => (
              <button
                key={iv}
                type="button"
                onClick={() => setIntervalFilter(iv)}
                className={`rounded-md px-3 py-1 text-xs font-semibold capitalize transition ${
                  intervalFilter === iv
                    ? 'bg-[var(--st-accent)] text-white'
                    : 'text-slate-600 hover:bg-slate-100'
                }`}
              >
                {iv}
              </button>
            ))}
          </div>
        </div>

        <div className="grid gap-4 md:grid-cols-3">
          {dataLoading ? (
            <div className="card-surface col-span-full py-10 text-center text-xs text-slate-500">
              Loading plans...
            </div>
          ) : filteredPlans.length === 0 ? (
            <div className="card-surface col-span-full py-10 text-center text-xs text-slate-500">
              No {intervalFilter} plans available.
            </div>
          ) : (
            filteredPlans.map((plan) => {
              const isCurrent = subscription?.plan?.id === plan.id;
              const ents = plan.entitlements || {};
              const fmtLim = (k) =>
                ents[k] === -1 ? 'Unlimited' : ents[k] ?? 0;

              return (
                <div
                  key={plan.id}
                  className={`card-surface flex flex-col p-5 ${
                    isCurrent ? 'ring-2 ring-brand-600' : ''
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <h3 className="text-base font-bold text-slate-900">{plan.name}</h3>
                    {isCurrent && (
                      <span className="rounded-full bg-indigo-100 px-2.5 py-0.5 text-[10px] font-bold text-brand-700">
                        Current
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-xs text-slate-500">{plan.description || '—'}</p>

                  <div className="mt-4">
                    <span className="text-2xl font-bold text-slate-900">
                      {formatInr(plan.priceMinor)}
                    </span>
                    <span className="text-xs text-slate-500">
                      {' '}
                      / {plan.billingInterval === 'yearly' ? 'year' : 'month'} +{' '}
                      {plan.taxRateBps / 100}% GST
                    </span>
                  </div>

                  <div className="mt-4 space-y-1.5 border-t border-slate-100 pt-4 text-xs text-slate-700">
                    <p>Bookings/mo: <strong>{fmtLim('max_monthly_bookings')}</strong></p>
                    <p>Orders/mo: <strong>{fmtLim('max_monthly_orders')}</strong></p>
                    <p>Invoices/mo: <strong>{fmtLim('max_monthly_invoices')}</strong></p>
                    <p>Customers: <strong>{fmtLim('max_customers')}</strong></p>
                    <p>Services: <strong>{fmtLim('max_catalog_items')}</strong></p>
                  </div>

                  <ul className="mt-4 flex-1 space-y-1.5 border-t border-slate-100 pt-4 text-xs">
                    {FEATURE_LABELS.map((f) => {
                      const on = ents[f.key] === true;
                      return (
                        <li
                          key={f.key}
                          className={`flex items-center gap-2 ${
                            on ? 'text-slate-800' : 'text-slate-400'
                          }`}
                        >
                          {on ? (
                            <Check className="h-3.5 w-3.5 text-emerald-600" />
                          ) : (
                            <X className="h-3.5 w-3.5 text-slate-300" />
                          )}
                          {f.label}
                        </li>
                      );
                    })}
                  </ul>

                  <button
                    type="button"
                    onClick={() => openRequestModal(plan)}
                    className={`mt-5 w-full ${isCurrent ? 'btn-secondary' : 'btn-primary'} text-xs`}
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    {isCurrent ? 'Request Renewal' : 'Request Upgrade'}
                  </button>
                </div>
              );
            })
          )}
        </div>
      </div>

      {/* SaaS Billing History */}
      <div className="card-surface overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
          <div>
            <h2 className="text-sm font-bold text-slate-900">SaaS Billing History</h2>
            <p className="text-[11px] text-slate-500">
              Platform invoices & payments (PhotoStudio ERP → You). Not your studio customer invoices.
            </p>
          </div>
          <div className="flex gap-1.5">
            {['invoices', 'payments'].map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setHistoryTab(t)}
                className={`rounded-lg px-3 py-1 text-xs font-semibold capitalize ${
                  historyTab === t
                    ? 'bg-slate-900 text-white'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                SaaS {t}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          {historyTab === 'invoices' ? (
            <table className="min-w-full divide-y divide-slate-100 text-xs">
              <thead className="bg-slate-50 text-left font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Invoice No</th>
                  <th className="px-4 py-2.5">FY</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Issued</th>
                  <th className="px-4 py-2.5 text-right">Total</th>
                  <th className="px-4 py-2.5 text-right">Paid</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {!history.invoices?.length ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                      No SaaS invoices yet.
                    </td>
                  </tr>
                ) : (
                  history.invoices.map((inv) => (
                    <tr key={inv.id}>
                      <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">
                        {inv.invoiceNumber}
                      </td>
                      <td className="px-4 py-2.5 text-slate-600">{inv.fiscalYear}</td>
                      <td className="px-4 py-2.5">
                        <StatusBadge status={inv.status === 'paid' ? 'active' : 'past_due'} label={inv.status} />
                      </td>
                      <td className="px-4 py-2.5 text-slate-600">{formatDate(inv.issuedAt)}</td>
                      <td className="px-4 py-2.5 text-right font-semibold">
                        {formatInr(inv.grandTotalMinor)}
                      </td>
                      <td className="px-4 py-2.5 text-right text-emerald-700">
                        {formatInr(inv.paidMinor)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          ) : (
            <table className="min-w-full divide-y divide-slate-100 text-xs">
              <thead className="bg-slate-50 text-left font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Mode</th>
                  <th className="px-4 py-2.5">Reference</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Paid At</th>
                  <th className="px-4 py-2.5 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {!history.payments?.length ? (
                  <tr>
                    <td colSpan={5} className="px-4 py-8 text-center text-slate-500">
                      No SaaS payments recorded yet.
                    </td>
                  </tr>
                ) : (
                  history.payments.map((pay) => (
                    <tr key={pay.id}>
                      <td className="px-4 py-2.5 font-medium capitalize text-slate-900">
                        {pay.paymentMode.replace(/_/g, ' ')}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-slate-600">
                        {pay.referenceNumber || '—'}
                      </td>
                      <td className="px-4 py-2.5">
                        <StatusBadge
                          status={pay.status === 'captured' ? 'active' : 'suspended'}
                          label={pay.status}
                        />
                      </td>
                      <td className="px-4 py-2.5 text-slate-600">{formatDate(pay.paidAt)}</td>
                      <td className="px-4 py-2.5 text-right font-semibold text-emerald-700">
                        {formatInr(pay.amountMinor)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {/* Upgrade/Renewal Request Modal */}
      <Modal
        open={reqOpen}
        title={reqPlan ? `${reqType === 'renewal' ? 'Renew' : 'Upgrade to'} ${reqPlan.name}` : 'Plan Request'}
        subtitle="Generates an unpaid SaaS invoice with manual transfer instructions."
        onClose={() => setReqOpen(false)}
        maxWidth="max-w-lg"
      >
        {reqResult ? (
          <div className="space-y-4">
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-900">
              <p className="flex items-center gap-2 text-sm font-bold">
                <CheckCircle2 className="h-4 w-4" />
                Request Created — {reqResult.invoiceNumber}
              </p>
              <p className="mt-1">
                Total Payable (incl. GST):{' '}
                <strong>{formatInr(reqResult.grandTotalMinor)}</strong>
              </p>
            </div>
            {reqResult.paymentInstructions && (
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-700">
                <p className="font-semibold text-slate-900">Payment Instructions</p>
                <p className="mt-1 whitespace-pre-wrap">{reqResult.paymentInstructions}</p>
              </div>
            )}
            <div className="flex justify-end">
              <button type="button" onClick={() => setReqOpen(false)} className="btn-primary text-xs">
                Done
              </button>
            </div>
          </div>
        ) : (
          <form onSubmit={handleRequestSubmit} className="space-y-4">
            <ApiErrorBanner error={reqError} onDismiss={() => setReqError(null)} />
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Request Type</label>
              <select
                value={reqType}
                onChange={(e) => setReqType(e.target.value)}
                className="input-field text-xs"
              >
                <option value="upgrade">Upgrade</option>
                <option value="renewal">Renewal</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Notes (optional)</label>
              <textarea
                rows={3}
                maxLength={500}
                value={reqNotes}
                onChange={(e) => setReqNotes(e.target.value)}
                placeholder="e.g. Will transfer via NEFT tonight from HDFC current account"
                className="input-field text-xs"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setReqOpen(false)} className="btn-secondary">
                Cancel
              </button>
              <button type="submit" disabled={reqSaving} className="btn-primary">
                {reqSaving ? 'Submitting...' : 'Submit Request'}
              </button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}
