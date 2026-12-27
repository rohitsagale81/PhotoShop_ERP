import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  CheckCircle2,
  Eye,
  Plus,
  RotateCcw,
  Wallet,
} from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader } from '../../components/Feedback.jsx';
import { Modal } from '../../components/Modal.jsx';
import { useSubscription } from '../../hooks/useSubscription.js';
import {
  formatDateTime,
  formatInr,
  localDateTimeToUtcIso,
  newIdempotencyKey,
  paiseToRupeeInput,
  rupeesToPaise,
} from '../../utils/format.js';
import { listBookingsApi } from '../bookings/api.js';
import { listCustomersApi } from '../customers/api.js';
import { listInvoicesApi } from '../invoices/api.js';
import { listOrdersApi } from '../orders/api.js';
import {
  getPaymentReceiptApi,
  listPaymentsApi,
  recordPaymentApi,
  refundPaymentApi,
} from './api.js';

const PAYMENT_MODES = [
  { key: 'cash', label: 'Cash' },
  { key: 'upi', label: 'UPI' },
  { key: 'card', label: 'Card' },
  { key: 'bank_transfer', label: 'Bank Transfer' },
  { key: 'cheque', label: 'Cheque' },
  { key: 'other', label: 'Other' },
];

const PAYMENT_TYPES = [
  { key: 'payment', label: 'Payment' },
  { key: 'advance', label: 'Advance' },
  { key: 'refund', label: 'Refund' },
  { key: 'reversal', label: 'Reversal' },
];

function TypeBadge({ type }) {
  const styles = {
    payment: 'bg-emerald-100 text-emerald-800 border-emerald-200',
    advance: 'bg-indigo-100 text-indigo-800 border-indigo-200',
    refund: 'bg-rose-100 text-rose-800 border-rose-200',
    reversal: 'bg-amber-100 text-amber-800 border-amber-200',
  };
  return (
    <span
      className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${
        styles[type] || 'bg-slate-100 text-slate-700 border-slate-200'
      }`}
    >
      {type}
    </span>
  );
}

function emptyPaymentForm() {
  return {
    customerId: '',
    invoiceId: '',
    bookingId: '',
    orderId: '',
    paymentType: 'payment',
    mode: 'upi',
    amountRupees: '',
    referenceNumber: '',
    receivedAtLocal: '',
    notes: '',
  };
}

export function PaymentsPage() {
  const { isGraceReadOnly } = useSubscription();
  const [payments, setPayments] = useState([]);
  const [summary, setSummary] = useState({
    grossCollectedMinor: 0,
    refundedMinor: 0,
    netCollectedMinor: 0,
  });
  const [customers, setCustomers] = useState([]);
  const [invoices, setInvoices] = useState([]);
  const [bookings, setBookings] = useState([]);
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  // Filters
  const [modeFilter, setModeFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [customerFilter, setCustomerFilter] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');

  // Record payment modal
  const [recordOpen, setRecordOpen] = useState(false);
  const [recordForm, setRecordForm] = useState(emptyPaymentForm);
  const [recordIdemKey, setRecordIdemKey] = useState('');
  const [recordSaving, setRecordSaving] = useState(false);
  const [recordError, setRecordError] = useState(null);

  // Receipt detail modal
  const [receiptOpen, setReceiptOpen] = useState(false);
  const [receipt, setReceipt] = useState(null);
  const [receiptLoading, setReceiptLoading] = useState(false);
  const [receiptError, setReceiptError] = useState(null);

  // Refund modal
  const [refundOpen, setRefundOpen] = useState(false);
  const [refundTarget, setRefundTarget] = useState(null);
  const [refundAmountRupees, setRefundAmountRupees] = useState('');
  const [refundMode, setRefundMode] = useState('');
  const [refundReason, setRefundReason] = useState('');
  const [refundRef, setRefundRef] = useState('');
  const [refundNotes, setRefundNotes] = useState('');
  const [refundIdemKey, setRefundIdemKey] = useState('');
  const [refundSaving, setRefundSaving] = useState(false);
  const [refundError, setRefundError] = useState(null);

  const customerMap = useMemo(() => {
    const map = {};
    for (const c of customers) map[c.id] = c;
    return map;
  }, [customers]);

  const openInvoices = useMemo(
    () =>
      invoices.filter(
        (inv) =>
          inv.invoiceType !== 'credit_note' &&
          ['issued', 'partially_paid'].includes(inv.status) &&
          inv.balanceDueMinor > 0
      ),
    [invoices]
  );

  // Track visible refunded totals against each original payment ID as a helpful UI guard.
  const refundedByOriginalId = useMemo(() => {
    const map = {};
    for (const p of payments) {
      if (p.reversesPaymentId && ['refund', 'reversal'].includes(p.paymentType)) {
        map[p.reversesPaymentId] = (map[p.reversesPaymentId] || 0) + p.amountMinor;
      }
    }
    return map;
  }, [payments]);

  const loadLookups = useCallback(async () => {
    const [custRes, invRes, bkgRes, ordRes] = await Promise.allSettled([
      listCustomersApi({ status: 'active', limit: 100 }),
      listInvoicesApi({ limit: 100 }),
      listBookingsApi({ limit: 100 }),
      listOrdersApi({ limit: 100 }),
    ]);
    if (custRes.status === 'fulfilled') setCustomers(custRes.value?.items || []);
    if (invRes.status === 'fulfilled') setInvoices(invRes.value?.items || []);
    if (bkgRes.status === 'fulfilled') setBookings(bkgRes.value?.items || []);
    if (ordRes.status === 'fulfilled') setOrders(ordRes.value?.items || []);
  }, []);

  const loadPayments = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = { limit: 100 };
      if (modeFilter) params.mode = modeFilter;
      if (typeFilter) params.paymentType = typeFilter;
      if (customerFilter) params.customerId = customerFilter;
      if (dateFrom) params.dateFrom = dateFrom;
      if (dateTo) params.dateTo = dateTo;
      const data = await listPaymentsApi(params);
      setPayments(data?.items || []);
      setSummary(
        data?.summary || { grossCollectedMinor: 0, refundedMinor: 0, netCollectedMinor: 0 }
      );
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [modeFilter, typeFilter, customerFilter, dateFrom, dateTo]);

  useEffect(() => {
    loadLookups();
  }, [loadLookups]);

  useEffect(() => {
    loadPayments();
  }, [loadPayments]);

  const disabledReason = isGraceReadOnly
    ? 'Disabled during read-only grace period. Renew your plan to record payments or refunds.'
    : undefined;

  function openRecordModal() {
    setRecordForm(emptyPaymentForm());
    setRecordIdemKey(newIdempotencyKey('pay'));
    setRecordError(null);
    setRecordOpen(true);
  }

  function handleInvoiceSelect(invoiceId) {
    const inv = invoices.find((x) => x.id === invoiceId);
    setRecordForm((prev) => ({
      ...prev,
      invoiceId,
      customerId: inv ? inv.customerId : prev.customerId,
      paymentType: inv ? 'payment' : prev.paymentType,
      amountRupees: inv ? paiseToRupeeInput(inv.balanceDueMinor) : prev.amountRupees,
    }));
  }

  async function handleRecordSubmit(e) {
    e.preventDefault();
    setRecordError(null);
    setNotice(null);

    if (
      !recordForm.customerId &&
      !recordForm.invoiceId &&
      !recordForm.bookingId &&
      !recordForm.orderId
    ) {
      setRecordError({
        code: 'VALIDATION',
        message: 'Select a customer, invoice, booking, or order.',
      });
      return;
    }

    const amountPaise = rupeesToPaise(recordForm.amountRupees);
    if (amountPaise === null || amountPaise <= 0) {
      setRecordError({ code: 'VALIDATION', message: 'Enter a valid positive amount.' });
      return;
    }

    if (recordForm.invoiceId) {
      const inv = invoices.find((x) => x.id === recordForm.invoiceId);
      if (inv && amountPaise > inv.balanceDueMinor) {
        setRecordError({
          code: 'VALIDATION',
          message: `Amount exceeds remaining invoice balance (${formatInr(inv.balanceDueMinor)}).`,
        });
        return;
      }
    }

    const payload = {
      paymentType: recordForm.paymentType,
      mode: recordForm.mode,
      amountMinor: amountPaise,
    };
    if (recordForm.customerId) payload.customerId = recordForm.customerId;
    if (recordForm.invoiceId) payload.invoiceId = recordForm.invoiceId;
    if (recordForm.bookingId) payload.bookingId = recordForm.bookingId;
    if (recordForm.orderId) payload.orderId = recordForm.orderId;
    if (recordForm.referenceNumber.trim()) {
      payload.referenceNumber = recordForm.referenceNumber.trim();
    }
    if (recordForm.receivedAtLocal) {
      const utcIso = localDateTimeToUtcIso(recordForm.receivedAtLocal);
      if (utcIso) payload.receivedAt = utcIso;
    }
    if (recordForm.notes.trim()) payload.notes = recordForm.notes.trim();

    setRecordSaving(true);
    try {
      const created = await recordPaymentApi(payload, recordIdemKey);
      setRecordOpen(false);
      setNotice(
        `Receipt ${created.receiptNumber} recorded (${formatInr(created.amountMinor)} via ${created.mode}).`
      );
      await Promise.all([loadPayments(), loadLookups()]);
    } catch (err) {
      setRecordError(err.apiError || parseApiError(err));
    } finally {
      setRecordSaving(false);
    }
  }

  async function openReceipt(paymentId) {
    setReceiptOpen(true);
    setReceiptLoading(true);
    setReceiptError(null);
    setReceipt(null);
    try {
      const data = await getPaymentReceiptApi(paymentId);
      setReceipt(data);
    } catch (err) {
      setReceiptError(err.apiError || parseApiError(err));
    } finally {
      setReceiptLoading(false);
    }
  }

  function openRefundModal(payment) {
    const already = refundedByOriginalId[payment.id] || 0;
    const estRemaining = Math.max(0, payment.amountMinor - already);
    setRefundTarget(payment);
    setRefundAmountRupees(paiseToRupeeInput(estRemaining));
    setRefundMode(payment.mode);
    setRefundReason('');
    setRefundRef('');
    setRefundNotes('');
    setRefundIdemKey(newIdempotencyKey('ref'));
    setRefundError(null);
    setRefundOpen(true);
  }

  async function handleRefundSubmit(e) {
    e.preventDefault();
    if (!refundTarget) return;
    setRefundError(null);

    const amountPaise = rupeesToPaise(refundAmountRupees);
    const estRemaining = Math.max(
      0,
      refundTarget.amountMinor - (refundedByOriginalId[refundTarget.id] || 0)
    );
    if (amountPaise === null || amountPaise <= 0) {
      setRefundError({ code: 'VALIDATION', message: 'Enter a valid positive refund amount.' });
      return;
    }
    if (amountPaise > estRemaining) {
      setRefundError({
        code: 'VALIDATION',
        message: `Refund exceeds remaining refundable amount (${formatInr(estRemaining)}).`,
      });
      return;
    }
    if (refundReason.trim().length < 3) {
      setRefundError({ code: 'VALIDATION', message: 'Provide a reason (at least 3 characters).' });
      return;
    }

    const payload = {
      amountMinor: amountPaise,
      reason: refundReason.trim(),
    };
    if (refundMode) payload.mode = refundMode;
    if (refundRef.trim()) payload.referenceNumber = refundRef.trim();
    if (refundNotes.trim()) payload.notes = refundNotes.trim();

    setRefundSaving(true);
    try {
      const res = await refundPaymentApi(refundTarget.id, payload, refundIdemKey);
      setRefundOpen(false);
      setNotice(`Refund receipt ${res.receiptNumber} recorded (${formatInr(res.amountMinor)}).`);
      await Promise.all([loadPayments(), loadLookups()]);
    } catch (err) {
      setRefundError(err.apiError || parseApiError(err));
    } finally {
      setRefundSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Payments"
        subtitle="Customer advances, invoice settlements, receipts, and audited refunds."
        action={
          <button
            type="button"
            onClick={openRecordModal}
            disabled={isGraceReadOnly}
            title={disabledReason}
            className="btn-primary"
          >
            <Plus className="h-4 w-4" />
            Record Payment
          </button>
        }
      />

      {notice && (
        <div className="flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-800">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" />
            {notice}
          </span>
          <button type="button" onClick={() => setNotice(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      <ApiErrorBanner error={error} onDismiss={() => setError(null)} />

      {/* Net Summary Cards */}
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="card-surface p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Gross Collected
          </p>
          <p className="mt-2 text-2xl font-bold text-slate-900">
            {formatInr(summary.grossCollectedMinor)}
          </p>
          <p className="mt-1 text-xs text-slate-500">Payments + advances matching filters</p>
        </div>
        <div className="card-surface p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Refunded / Reversed
          </p>
          <p className="mt-2 text-2xl font-bold text-rose-700">
            {formatInr(summary.refundedMinor)}
          </p>
          <p className="mt-1 text-xs text-slate-500">Audited reversal entries</p>
        </div>
        <div className="card-surface p-5">
          <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
            <Wallet className="h-3.5 w-3.5 text-emerald-600" />
            Net Collected
          </p>
          <p className="mt-2 text-2xl font-bold text-emerald-700">
            {formatInr(summary.netCollectedMinor)}
          </p>
          <p className="mt-1 text-xs text-slate-500">Studio collections only (not SaaS fees)</p>
        </div>
      </div>

      {/* Filters */}
      <div className="card-surface grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-5">
        <select
          value={modeFilter}
          onChange={(e) => setModeFilter(e.target.value)}
          className="input-field text-xs"
        >
          <option value="">All modes</option>
          {PAYMENT_MODES.map((m) => (
            <option key={m.key} value={m.key}>
              {m.label}
            </option>
          ))}
        </select>
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="input-field text-xs"
        >
          <option value="">All types</option>
          {PAYMENT_TYPES.map((t) => (
            <option key={t.key} value={t.key}>
              {t.label}
            </option>
          ))}
        </select>
        <select
          value={customerFilter}
          onChange={(e) => setCustomerFilter(e.target.value)}
          className="input-field text-xs"
        >
          <option value="">All customers</option>
          {customers.map((c) => (
            <option key={c.id} value={c.id}>
              {c.fullName}
            </option>
          ))}
        </select>
        <input
          type="date"
          value={dateFrom}
          onChange={(e) => setDateFrom(e.target.value)}
          className="input-field text-xs"
          aria-label="Date from"
        />
        <input
          type="date"
          value={dateTo}
          onChange={(e) => setDateTo(e.target.value)}
          className="input-field text-xs"
          aria-label="Date to"
        />
      </div>

      {/* Payments Table */}
      <div className="card-surface overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Receipt</th>
                <th className="px-4 py-3">Customer</th>
                <th className="px-4 py-3">Type</th>
                <th className="px-4 py-3">Mode / Ref</th>
                <th className="px-4 py-3">Received</th>
                <th className="px-4 py-3 text-right">Amount</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-xs text-slate-500">
                    Loading payments...
                  </td>
                </tr>
              ) : payments.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-xs text-slate-500">
                    No payments recorded for the selected filters.
                  </td>
                </tr>
              ) : (
                payments.map((p) => {
                  const isNegative = ['refund', 'reversal'].includes(p.paymentType);
                  const refunded = refundedByOriginalId[p.id] || 0;
                  const canRefund = !isNegative && refunded < p.amountMinor;
                  return (
                    <tr key={p.id} className="hover:bg-slate-50">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-slate-900">{p.receiptNumber}</div>
                        {p.invoiceId && (
                          <div className="text-[11px] text-slate-500">
                            Invoice linked
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-700">
                        {customerMap[p.customerId]?.fullName || p.customerId.slice(0, 8)}
                      </td>
                      <td className="px-4 py-3">
                        <TypeBadge type={p.paymentType} />
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <span className="font-medium capitalize text-slate-800">
                          {p.mode.replace(/_/g, ' ')}
                        </span>
                        {p.referenceNumber && (
                          <div className="font-mono text-[11px] text-slate-500">
                            {p.referenceNumber}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">
                        {formatDateTime(p.receivedAt)}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-semibold ${
                          isNegative ? 'text-rose-700' : 'text-emerald-700'
                        }`}
                      >
                        {isNegative ? '-' : ''}
                        {formatInr(p.amountMinor)}
                        {!isNegative && refunded > 0 && (
                          <div className="text-[10px] font-normal text-rose-600">
                            Refunded: {formatInr(refunded)}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => openReceipt(p.id)}
                            className="rounded-md border border-slate-200 px-2 py-1 text-xs text-slate-700 hover:bg-slate-100"
                            title="View Receipt"
                          >
                            <Eye className="h-3.5 w-3.5" />
                          </button>
                          {canRefund && (
                            <button
                              type="button"
                              disabled={isGraceReadOnly}
                              title={disabledReason || 'Issue Refund'}
                              onClick={() => openRefundModal(p)}
                              className="inline-flex items-center gap-1 rounded-md border border-rose-200 px-2 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                            >
                              <RotateCcw className="h-3 w-3" />
                              Refund
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Record Payment Modal */}
      <Modal
        open={recordOpen}
        title="Record Customer Payment"
        subtitle="Record an advance, partial, or full settlement (idempotent)."
        onClose={() => setRecordOpen(false)}
        maxWidth="max-w-2xl"
      >
        <form onSubmit={handleRecordSubmit} className="space-y-4">
          <ApiErrorBanner error={recordError} onDismiss={() => setRecordError(null)} />

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Link Invoice (optional)
              </label>
              <select
                value={recordForm.invoiceId}
                onChange={(e) => handleInvoiceSelect(e.target.value)}
                className="input-field text-xs"
              >
                <option value="">None (advance / unallocated)</option>
                {openInvoices.map((inv) => (
                  <option key={inv.id} value={inv.id}>
                    {inv.invoiceNumber} — Due {formatInr(inv.balanceDueMinor)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Customer</label>
              <select
                value={recordForm.customerId}
                onChange={(e) => setRecordForm((p) => ({ ...p, customerId: e.target.value }))}
                className="input-field text-xs"
                required={!recordForm.invoiceId && !recordForm.bookingId && !recordForm.orderId}
              >
                <option value="">Select customer...</option>
                {customers.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.fullName}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Link Booking (optional)
              </label>
              <select
                value={recordForm.bookingId}
                onChange={(e) => setRecordForm((p) => ({ ...p, bookingId: e.target.value }))}
                className="input-field text-xs"
              >
                <option value="">None</option>
                {bookings.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.bookingNumber || b.id.slice(0, 8)} — {b.title}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Link Order (optional)
              </label>
              <select
                value={recordForm.orderId}
                onChange={(e) => setRecordForm((p) => ({ ...p, orderId: e.target.value }))}
                className="input-field text-xs"
              >
                <option value="">None</option>
                {orders.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.orderNumber || o.id.slice(0, 8)} — {o.title}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Payment Type</label>
              <select
                value={recordForm.paymentType}
                onChange={(e) => setRecordForm((p) => ({ ...p, paymentType: e.target.value }))}
                className="input-field text-xs"
              >
                <option value="payment">Payment (settlement)</option>
                <option value="advance">Advance (deposit)</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Mode</label>
              <select
                value={recordForm.mode}
                onChange={(e) => setRecordForm((p) => ({ ...p, mode: e.target.value }))}
                className="input-field text-xs"
              >
                {PAYMENT_MODES.map((m) => (
                  <option key={m.key} value={m.key}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Amount (₹)</label>
              <input
                type="number"
                step="0.01"
                min="0.01"
                required
                value={recordForm.amountRupees}
                onChange={(e) => setRecordForm((p) => ({ ...p, amountRupees: e.target.value }))}
                placeholder="0.00"
                className="input-field text-sm"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Reference / UTR / Cheque No
              </label>
              <input
                value={recordForm.referenceNumber}
                onChange={(e) =>
                  setRecordForm((p) => ({ ...p, referenceNumber: e.target.value }))
                }
                placeholder="Optional UPI/UTR ref"
                className="input-field text-xs"
              />
            </div>

            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Received Date/Time (optional, defaults to now)
              </label>
              <input
                type="datetime-local"
                value={recordForm.receivedAtLocal}
                onChange={(e) =>
                  setRecordForm((p) => ({ ...p, receivedAtLocal: e.target.value }))
                }
                className="input-field text-xs"
              />
            </div>

            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-medium text-slate-700">Notes</label>
              <textarea
                rows={2}
                value={recordForm.notes}
                onChange={(e) => setRecordForm((p) => ({ ...p, notes: e.target.value }))}
                className="input-field text-xs"
              />
            </div>
          </div>

          <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
            <button type="button" onClick={() => setRecordOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={recordSaving} className="btn-primary">
              {recordSaving ? 'Recording...' : 'Record Payment'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Receipt Detail Modal */}
      <Modal
        open={receiptOpen}
        title={receipt ? `Receipt ${receipt.receiptNumber}` : 'Payment Receipt'}
        onClose={() => setReceiptOpen(false)}
        maxWidth="max-w-lg"
      >
        {receiptLoading ? (
          <p className="py-8 text-center text-xs text-slate-500">Loading receipt...</p>
        ) : receiptError ? (
          <ApiErrorBanner error={receiptError} onDismiss={() => setReceiptError(null)} />
        ) : receipt ? (
          <div className="space-y-4">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-center">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                {receipt.studioDisplayName}
              </p>
              <p className="mt-1 text-2xl font-bold text-slate-900">
                {['refund', 'reversal'].includes(receipt.paymentType) ? '-' : ''}
                {formatInr(receipt.amountMinor)}
              </p>
              <div className="mt-2 flex justify-center">
                <TypeBadge type={receipt.paymentType} />
              </div>
            </div>

            <dl className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white px-4 text-xs">
              <div className="flex justify-between py-2.5">
                <dt className="text-slate-500">Receipt Number</dt>
                <dd className="font-mono font-semibold text-slate-900">{receipt.receiptNumber}</dd>
              </div>
              <div className="flex justify-between py-2.5">
                <dt className="text-slate-500">Customer</dt>
                <dd className="font-medium text-slate-900">{receipt.customerName}</dd>
              </div>
              {receipt.customerPhone && (
                <div className="flex justify-between py-2.5">
                  <dt className="text-slate-500">Phone</dt>
                  <dd className="text-slate-700">{receipt.customerPhone}</dd>
                </div>
              )}
              {receipt.invoiceNumber && (
                <div className="flex justify-between py-2.5">
                  <dt className="text-slate-500">Invoice</dt>
                  <dd className="font-mono text-slate-800">{receipt.invoiceNumber}</dd>
                </div>
              )}
              <div className="flex justify-between py-2.5">
                <dt className="text-slate-500">Mode</dt>
                <dd className="capitalize text-slate-800">{receipt.mode.replace(/_/g, ' ')}</dd>
              </div>
              <div className="flex justify-between py-2.5">
                <dt className="text-slate-500">Reference</dt>
                <dd className="font-mono text-slate-700">{receipt.referenceNumber || '—'}</dd>
              </div>
              <div className="flex justify-between py-2.5">
                <dt className="text-slate-500">Received At</dt>
                <dd className="text-slate-700">{formatDateTime(receipt.receivedAt)}</dd>
              </div>
              {receipt.reason && (
                <div className="flex justify-between py-2.5">
                  <dt className="text-slate-500">Reason</dt>
                  <dd className="text-rose-700">{receipt.reason}</dd>
                </div>
              )}
              {receipt.notes && (
                <div className="py-2.5">
                  <dt className="text-slate-500">Notes</dt>
                  <dd className="mt-1 text-slate-700">{receipt.notes}</dd>
                </div>
              )}
            </dl>
          </div>
        ) : null}
      </Modal>

      {/* Refund Modal */}
      <Modal
        open={refundOpen}
        title={refundTarget ? `Refund ${refundTarget.receiptNumber}` : 'Issue Refund'}
        subtitle={
          refundTarget
            ? `Original: ${formatInr(refundTarget.amountMinor)} • Est. refundable: ${formatInr(
                Math.max(0, refundTarget.amountMinor - (refundedByOriginalId[refundTarget.id] || 0))
              )} (server enforces exact balance)`
            : undefined
        }
        onClose={() => setRefundOpen(false)}
        maxWidth="max-w-lg"
      >
        <form onSubmit={handleRefundSubmit} className="space-y-4">
          <ApiErrorBanner error={refundError} onDismiss={() => setRefundError(null)} />
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Refund Amount (₹)
              </label>
              <input
                type="number"
                step="0.01"
                min="0.01"
                required
                value={refundAmountRupees}
                onChange={(e) => setRefundAmountRupees(e.target.value)}
                className="input-field text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Refund Mode</label>
              <select
                value={refundMode}
                onChange={(e) => setRefundMode(e.target.value)}
                className="input-field text-xs"
              >
                {PAYMENT_MODES.map((m) => (
                  <option key={m.key} value={m.key}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Reason (mandatory)
            </label>
            <textarea
              rows={2}
              minLength={3}
              required
              value={refundReason}
              onChange={(e) => setRefundReason(e.target.value)}
              placeholder="e.g. Booking cancelled before shoot date"
              className="input-field text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Reference Number (optional)
            </label>
            <input
              value={refundRef}
              onChange={(e) => setRefundRef(e.target.value)}
              className="input-field text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Notes</label>
            <textarea
              rows={2}
              value={refundNotes}
              onChange={(e) => setRefundNotes(e.target.value)}
              className="input-field text-xs"
            />
          </div>
          <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
            <button type="button" onClick={() => setRefundOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button
              type="submit"
              disabled={refundSaving}
              className="rounded-lg bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
            >
              {refundSaving ? 'Refunding...' : 'Confirm Refund'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
