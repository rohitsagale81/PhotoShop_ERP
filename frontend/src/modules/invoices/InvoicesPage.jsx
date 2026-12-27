import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  Download,
  Edit3,
  Eye,
  FileMinus2,
  FileText,
  Lock,
  Plus,
  Printer,
  RefreshCw,
  Search,
  Trash2,
} from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader, StatusBadge } from '../../components/Feedback.jsx';
import {
  createEmptyLine,
  LineItemsEditor,
  mapServerItemToDraft,
  serializeDraftLines,
} from '../../components/LineItemsEditor.jsx';
import { Modal, QuotaPill } from '../../components/Modal.jsx';
import { useSubscription } from '../../hooks/useSubscription.js';
import {
  formatDate,
  formatDateTime,
  formatInr,
  newIdempotencyKey,
  paiseToRupeeInput,
  rupeesToPaise,
} from '../../utils/format.js';
import { listBookingsApi } from '../bookings/api.js';
import { listCustomersApi } from '../customers/api.js';
import { listOrdersApi } from '../orders/api.js';
import { listServicesApi } from '../services/api.js';
import {
  createCreditNoteApi,
  createInvoiceApi,
  deleteDraftInvoiceApi,
  downloadInvoicePdfApi,
  fetchInvoicePrintHtmlApi,
  getInvoiceApi,
  issueInvoiceApi,
  listInvoicesApi,
  updateDraftInvoiceApi,
  voidInvoiceApi,
} from './api.js';

const INVOICE_STATUS_TABS = [
  { key: '', label: 'All' },
  { key: 'draft', label: 'Draft' },
  { key: 'issued', label: 'Issued' },
  { key: 'partially_paid', label: 'Partially Paid' },
  { key: 'paid', label: 'Paid' },
  { key: 'void', label: 'Void' },
];

const INVOICE_STATUS_BADGE_MAP = {
  draft: 'bg-slate-100 text-slate-700 border-slate-200',
  issued: 'bg-indigo-100 text-indigo-800 border-indigo-200',
  partially_paid: 'bg-amber-100 text-amber-800 border-amber-200',
  paid: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  void: 'bg-rose-100 text-rose-800 border-rose-200',
};

const PRINT_FORMATS = [
  { key: 'a4', label: 'A4 Tax Invoice', feature: 'print_a4' },
  { key: 'thermal80', label: '80mm Thermal', feature: 'print_thermal' },
  { key: 'thermal58', label: '58mm Thermal', feature: 'print_thermal' },
];

function InvoiceBadge({ status }) {
  const cls = INVOICE_STATUS_BADGE_MAP[status] || 'bg-slate-100 text-slate-700 border-slate-200';
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${cls}`}
    >
      {String(status || 'unknown').replace(/_/g, ' ')}
    </span>
  );
}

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

function emptyCreateForm() {
  return {
    source: 'manual',
    customerId: '',
    bookingId: '',
    orderId: '',
    invoiceType: 'tax_invoice',
    taxMode: 'default', // default | exclusive | inclusive
    interStateMode: 'auto', // auto | intra | inter
    placeOfSupplyStateCode: '',
    invoiceDiscountRupees: '0',
    applyRoundOff: true,
    issueDate: '',
    dueDate: '',
    notes: '',
    issueNow: false,
  };
}

export function InvoicesPage() {
  const { isGraceReadOnly, getQuota, hasFeature, refreshSubscription } = useSubscription();
  const [invoices, setInvoices] = useState([]);
  const [customers, setCustomers] = useState([]);
  const [services, setServices] = useState([]);
  const [bookings, setBookings] = useState([]);
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [pdfWarning, setPdfWarning] = useState(null);

  // Filters
  const [statusFilter, setStatusFilter] = useState('');
  const [customerFilter, setCustomerFilter] = useState('');
  const [searchText, setSearchText] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');

  // Create modal
  const [createOpen, setCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState(emptyCreateForm);
  const [createLines, setCreateLines] = useState([createEmptyLine()]);
  const [createIdemKey, setCreateIdemKey] = useState('');
  const [createSaving, setCreateSaving] = useState(false);
  const [createError, setCreateError] = useState(null);

  // Detail modal
  const [detailOpen, setDetailOpen] = useState(false);
  const [selectedInvoice, setSelectedInvoice] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState(null);
  const [actionBusy, setActionBusy] = useState(false);

  // Edit draft modal
  const [editOpen, setEditOpen] = useState(false);
  const [editForm, setEditForm] = useState(null);
  const [editLines, setEditLines] = useState([]);
  const [editSaving, setEditSaving] = useState(false);
  const [editError, setEditError] = useState(null);

  // Void modal
  const [voidOpen, setVoidOpen] = useState(false);
  const [voidReason, setVoidReason] = useState('');
  const [voidError, setVoidError] = useState(null);
  const [voidSaving, setVoidSaving] = useState(false);

  // Credit Note modal
  const [creditOpen, setCreditOpen] = useState(false);
  const [creditAmountRupees, setCreditAmountRupees] = useState('');
  const [creditReason, setCreditReason] = useState('');
  const [creditIssueDate, setCreditIssueDate] = useState('');
  const [creditError, setCreditError] = useState(null);
  const [creditSaving, setCreditSaving] = useState(false);

  // Print preview modal
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewFormat, setPreviewFormat] = useState('a4');
  const [previewHtml, setPreviewHtml] = useState('');
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState(null);
  const [previewInvoice, setPreviewInvoice] = useState(null);

  const customerMap = useMemo(() => {
    const map = {};
    for (const c of customers) map[c.id] = c;
    return map;
  }, [customers]);

  const loadLookups = useCallback(async () => {
    const [custRes, svcRes, bkgRes, ordRes] = await Promise.allSettled([
      listCustomersApi({ status: 'active', limit: 100 }),
      listServicesApi({ status: 'active', activeOnly: true, limit: 100 }),
      listBookingsApi({ limit: 100 }),
      listOrdersApi({ limit: 100 }),
    ]);
    if (custRes.status === 'fulfilled') setCustomers(custRes.value?.items || []);
    if (svcRes.status === 'fulfilled') setServices(svcRes.value?.items || []);
    if (bkgRes.status === 'fulfilled') setBookings(bkgRes.value?.items || []);
    if (ordRes.status === 'fulfilled') setOrders(ordRes.value?.items || []);
  }, []);

  const loadInvoices = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = { limit: 100 };
      if (statusFilter) params.status = statusFilter;
      if (customerFilter) params.customerId = customerFilter;
      if (searchText.trim()) params.q = searchText.trim();
      if (dateFrom) params.dateFrom = dateFrom;
      if (dateTo) params.dateTo = dateTo;
      const data = await listInvoicesApi(params);
      setInvoices(data?.items || []);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [statusFilter, customerFilter, searchText, dateFrom, dateTo]);

  useEffect(() => {
    loadLookups();
  }, [loadLookups]);

  useEffect(() => {
    loadInvoices();
  }, [loadInvoices]);

  const mutateDisabledReason = isGraceReadOnly
    ? 'Disabled during read-only grace period. Renew your plan to edit or issue invoices.'
    : undefined;

  function openCreateModal() {
    setCreateForm(emptyCreateForm());
    setCreateLines([createEmptyLine()]);
    setCreateIdemKey(newIdempotencyKey('inv'));
    setCreateError(null);
    setCreateOpen(true);
  }

  async function openDetail(invoiceId) {
    setDetailOpen(true);
    setDetailLoading(true);
    setDetailError(null);
    setPdfWarning(null);
    try {
      const data = await getInvoiceApi(invoiceId);
      setSelectedInvoice(data);
    } catch (err) {
      setDetailError(err.apiError || parseApiError(err));
    } finally {
      setDetailLoading(false);
    }
  }

  function handleBookingSelect(bookingId) {
    const b = bookings.find((x) => x.id === bookingId);
    setCreateForm((prev) => ({
      ...prev,
      bookingId,
      customerId: b ? b.customerId : prev.customerId,
    }));
  }

  function handleOrderSelect(orderId) {
    const o = orders.find((x) => x.id === orderId);
    setCreateForm((prev) => ({
      ...prev,
      orderId,
      customerId: o ? o.customerId : prev.customerId,
    }));
  }

  async function handleCreateSubmit(e) {
    e.preventDefault();
    setCreateError(null);
    setNotice(null);

    if (createForm.source === 'manual' && !createForm.customerId) {
      setCreateError({ code: 'VALIDATION', message: 'Select a customer for manual invoice.' });
      return;
    }
    if (createForm.source === 'booking' && !createForm.bookingId) {
      setCreateError({ code: 'VALIDATION', message: 'Select a booking to convert.' });
      return;
    }
    if (createForm.source === 'order' && !createForm.orderId) {
      setCreateError({ code: 'VALIDATION', message: 'Select an order to convert.' });
      return;
    }

    const serializedLines = serializeDraftLines(createLines);
    if (createForm.source === 'manual' && serializedLines.length === 0) {
      setCreateError({ code: 'VALIDATION', message: 'Add at least one line item.' });
      return;
    }

    const discPaise = rupeesToPaise(createForm.invoiceDiscountRupees || '0');
    if (discPaise === null) {
      setCreateError({ code: 'VALIDATION', message: 'Invalid invoice discount amount.' });
      return;
    }

    const payload = {
      invoiceType: createForm.invoiceType,
      invoiceDiscountMinor: discPaise,
      applyRoundOff: Boolean(createForm.applyRoundOff),
      issueNow: Boolean(createForm.issueNow),
      items: serializedLines,
    };
    if (createForm.customerId) payload.customerId = createForm.customerId;
    if (createForm.source === 'booking') payload.bookingId = createForm.bookingId;
    if (createForm.source === 'order') payload.orderId = createForm.orderId;
    if (createForm.taxMode !== 'default') {
      payload.taxInclusive = createForm.taxMode === 'inclusive';
    }
    if (createForm.interStateMode !== 'auto') {
      payload.isInterState = createForm.interStateMode === 'inter';
    }
    if (createForm.placeOfSupplyStateCode.trim()) {
      payload.placeOfSupplyStateCode = createForm.placeOfSupplyStateCode.trim();
    }
    if (createForm.issueDate) payload.issueDate = createForm.issueDate;
    if (createForm.dueDate) payload.dueDate = createForm.dueDate;
    if (createForm.notes.trim()) payload.notes = createForm.notes.trim();

    setCreateSaving(true);
    try {
      const created = await createInvoiceApi(payload, createIdemKey);
      setCreateOpen(false);
      setNotice(
        created.status === 'issued'
          ? `Invoice ${created.invoiceNumber} issued (${formatInr(created.grandTotalMinor)}).`
          : `Draft invoice saved (${formatInr(created.grandTotalMinor)}).`
      );
      await Promise.all([loadInvoices(), refreshSubscription()]);
      setSelectedInvoice(created);
      setDetailOpen(true);
    } catch (err) {
      setCreateError(err.apiError || parseApiError(err));
    } finally {
      setCreateSaving(false);
    }
  }

  function openEditDraft(inv) {
    setEditForm({
      expectedVersion: inv.version,
      taxMode: inv.taxInclusive ? 'inclusive' : 'exclusive',
      interStateMode: inv.isInterState ? 'inter' : 'intra',
      placeOfSupplyStateCode: inv.placeOfSupplyStateCode || '',
      invoiceDiscountRupees: paiseToRupeeInput(inv.invoiceDiscountMinor || 0),
      applyRoundOff: true,
      dueDate: inv.dueDate || '',
      notes: inv.notes || '',
    });
    setEditLines((inv.items || []).map(mapServerItemToDraft));
    setEditError(null);
    setEditOpen(true);
  }

  async function handleEditSubmit(e) {
    e.preventDefault();
    if (!selectedInvoice || !editForm) return;
    setEditError(null);

    const discPaise = rupeesToPaise(editForm.invoiceDiscountRupees || '0');
    if (discPaise === null) {
      setEditError({ code: 'VALIDATION', message: 'Invalid discount amount.' });
      return;
    }

    const lines = serializeDraftLines(editLines);
    if (lines.length === 0) {
      setEditError({ code: 'VALIDATION', message: 'Draft invoice needs at least one line item.' });
      return;
    }

    const payload = {
      expectedVersion: editForm.expectedVersion,
      taxInclusive: editForm.taxMode === 'inclusive',
      isInterState: editForm.interStateMode === 'inter',
      invoiceDiscountMinor: discPaise,
      applyRoundOff: Boolean(editForm.applyRoundOff),
      notes: editForm.notes.trim() || null,
      items: lines,
    };
    if (editForm.placeOfSupplyStateCode.trim()) {
      payload.placeOfSupplyStateCode = editForm.placeOfSupplyStateCode.trim();
    }
    if (editForm.dueDate) payload.dueDate = editForm.dueDate;

    setEditSaving(true);
    try {
      const updated = await updateDraftInvoiceApi(selectedInvoice.id, payload);
      setSelectedInvoice(updated);
      setEditOpen(false);
      setNotice('Draft invoice updated.');
      await loadInvoices();
    } catch (err) {
      setEditError(err.apiError || parseApiError(err));
    } finally {
      setEditSaving(false);
    }
  }

  async function handleDeleteDraft(inv) {
    if (!window.confirm('Discard this draft invoice permanently?')) return;
    setDetailError(null);
    setActionBusy(true);
    try {
      await deleteDraftInvoiceApi(inv.id);
      setDetailOpen(false);
      setSelectedInvoice(null);
      setNotice('Draft invoice deleted.');
      await loadInvoices();
    } catch (err) {
      setDetailError(err.apiError || parseApiError(err));
    } finally {
      setActionBusy(false);
    }
  }

  async function handleIssueInvoice(inv) {
    if (
      !window.confirm(
        'Issuing locks an April–March FY invoice number and makes tax lines immutable. Proceed?'
      )
    ) {
      return;
    }
    setDetailError(null);
    setActionBusy(true);
    try {
      const issued = await issueInvoiceApi(
        inv.id,
        { expectedVersion: inv.version },
        newIdempotencyKey('issue')
      );
      setSelectedInvoice(issued);
      setNotice(`Issued ${issued.invoiceNumber} (FY ${issued.fiscalYear}).`);
      await Promise.all([loadInvoices(), refreshSubscription()]);
    } catch (err) {
      setDetailError(err.apiError || parseApiError(err));
    } finally {
      setActionBusy(false);
    }
  }

  async function handleVoidSubmit(e) {
    e.preventDefault();
    if (!selectedInvoice) return;
    setVoidError(null);
    if (voidReason.trim().length < 3) {
      setVoidError({ code: 'VALIDATION', message: 'Provide a reason (at least 3 characters).' });
      return;
    }
    setVoidSaving(true);
    try {
      const updated = await voidInvoiceApi(selectedInvoice.id, {
        expectedVersion: selectedInvoice.version,
        reason: voidReason.trim(),
      });
      setSelectedInvoice(updated);
      setVoidOpen(false);
      setVoidReason('');
      setNotice(`Invoice ${updated.invoiceNumber} marked void.`);
      await loadInvoices();
    } catch (err) {
      setVoidError(err.apiError || parseApiError(err));
    } finally {
      setVoidSaving(false);
    }
  }

  async function handleCreditSubmit(e) {
    e.preventDefault();
    if (!selectedInvoice) return;
    setCreditError(null);
    const amountPaise = rupeesToPaise(creditAmountRupees);
    const remaining = Math.max(
      0,
      selectedInvoice.grandTotalMinor - (selectedInvoice.creditedMinor || 0)
    );
    if (amountPaise === null || amountPaise <= 0) {
      setCreditError({ code: 'VALIDATION', message: 'Enter a valid positive amount.' });
      return;
    }
    if (amountPaise > remaining) {
      setCreditError({
        code: 'VALIDATION',
        message: `Amount exceeds remaining creditable balance (${formatInr(remaining)}).`,
      });
      return;
    }
    if (creditReason.trim().length < 3) {
      setCreditError({ code: 'VALIDATION', message: 'Provide a reason (at least 3 characters).' });
      return;
    }
    setCreditSaving(true);
    try {
      const payload = { amountMinor: amountPaise, reason: creditReason.trim() };
      if (creditIssueDate) payload.issueDate = creditIssueDate;
      const cn = await createCreditNoteApi(selectedInvoice.id, payload);
      setCreditOpen(false);
      setCreditAmountRupees('');
      setCreditReason('');
      setCreditIssueDate('');
      setNotice(`Credit note ${cn.invoiceNumber} issued (${formatInr(cn.grandTotalMinor)}).`);
      const refreshed = await getInvoiceApi(selectedInvoice.id);
      setSelectedInvoice(refreshed);
      await Promise.all([loadInvoices(), refreshSubscription()]);
    } catch (err) {
      setCreditError(err.apiError || parseApiError(err));
    } finally {
      setCreditSaving(false);
    }
  }

  async function loadPrintPreview(inv, format) {
    setPreviewInvoice(inv);
    setPreviewFormat(format);
    setPreviewOpen(true);
    setPreviewLoading(true);
    setPreviewError(null);
    setPreviewHtml('');
    try {
      const html = await fetchInvoicePrintHtmlApi(inv.id, format);
      setPreviewHtml(html);
    } catch (err) {
      setPreviewError(err.apiError || parseApiError(err));
    } finally {
      setPreviewLoading(false);
    }
  }

  async function handlePdfDownload(inv, format = 'a4') {
    setPdfWarning(null);
    setDetailError(null);
    setError(null);
    try {
      const { blob, filename } = await downloadInvoicePdfApi(inv.id, format);
      triggerBlobDownload(blob, filename);
      setNotice(`Downloaded ${filename}.`);
    } catch (err) {
      const parsed = err.apiError || parseApiError(err);
      if (parsed.status === 503 || parsed.code === 'PDF_ENGINE_UNAVAILABLE') {
        setPdfWarning({
          code: 'PDF_ENGINE_UNAVAILABLE',
          message:
            'PDF rendering engine (GTK/Pango for WeasyPrint) is unavailable on this server right now. Use the A4 / 80mm / 58mm safe Print Preview instead.',
          requestId: parsed.requestId,
        });
      } else if (detailOpen) {
        setDetailError(parsed);
      } else {
        setError(parsed);
      }
    }
  }

  const creditableMinor = selectedInvoice
    ? Math.max(0, selectedInvoice.grandTotalMinor - (selectedInvoice.creditedMinor || 0))
    : 0;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Invoices"
        subtitle="Studio GST billing (Owner → Customer). April–March FY numbering locked on issue."
        badge={<QuotaPill label="Monthly Invoices" quota={getQuota('invoices_monthly')} />}
        action={
          <button
            type="button"
            onClick={openCreateModal}
            disabled={isGraceReadOnly}
            title={mutateDisabledReason}
            className="btn-primary"
          >
            <Plus className="h-4 w-4" />
            Create Invoice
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

      {pdfWarning && (
        <div className="flex items-start justify-between gap-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <p className="font-semibold">{pdfWarning.code}</p>
              <p className="mt-0.5">{pdfWarning.message}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setPdfWarning(null)}
            className="font-medium underline"
          >
            Dismiss
          </button>
        </div>
      )}

      <ApiErrorBanner error={error} onDismiss={() => setError(null)} />

      {/* Filters & Status Tabs */}
      <div className="card-surface p-4 space-y-3">
        <div className="flex flex-wrap gap-1.5">
          {INVOICE_STATUS_TABS.map((tab) => (
            <button
              key={tab.key || 'all'}
              type="button"
              onClick={() => setStatusFilter(tab.key)}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                statusFilter === tab.key
                  ? 'bg-[var(--st-accent)] text-white'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div className="relative lg:col-span-2">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="Search invoice number or notes..."
              className="input-field pl-9 text-xs"
            />
          </div>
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
            aria-label="Issue date from"
          />
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="input-field text-xs"
            aria-label="Issue date to"
          />
        </div>
      </div>

      {/* Invoices Table */}
      <div className="card-surface overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Invoice / Type</th>
                <th className="px-4 py-3">Customer</th>
                <th className="px-4 py-3">Issue Date</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Total</th>
                <th className="px-4 py-3 text-right">Balance Due</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-xs text-slate-500">
                    Loading invoices...
                  </td>
                </tr>
              ) : invoices.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-xs text-slate-500">
                    No invoices match these filters.
                  </td>
                </tr>
              ) : (
                invoices.map((inv) => {
                  const cust = customerMap[inv.customerId];
                  return (
                    <tr key={inv.id} className="hover:bg-slate-50">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-slate-900">
                          {inv.invoiceNumber || 'DRAFT'}
                        </div>
                        <div className="text-[11px] capitalize text-slate-500">
                          {inv.invoiceType.replace(/_/g, ' ')}
                          {inv.fiscalYear ? ` • FY ${inv.fiscalYear}` : ''}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-700">
                        {cust ? cust.fullName : inv.customerId.slice(0, 8)}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">
                        {inv.issueDate ? formatDate(inv.issueDate) : '—'}
                      </td>
                      <td className="px-4 py-3">
                        <InvoiceBadge status={inv.status} />
                      </td>
                      <td className="px-4 py-3 text-right font-semibold text-slate-900">
                        {formatInr(inv.grandTotalMinor)}
                      </td>
                      <td className="px-4 py-3 text-right text-xs font-semibold text-rose-700">
                        {inv.balanceDueMinor > 0 ? formatInr(inv.balanceDueMinor) : '₹0.00'}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => openDetail(inv.id)}
                            className="rounded-md border border-slate-200 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                            title="View Details"
                          >
                            <Eye className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => loadPrintPreview(inv, 'a4')}
                            className="rounded-md border border-slate-200 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                            title="Print Preview"
                          >
                            <Printer className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handlePdfDownload(inv, 'a4')}
                            className="rounded-md border border-slate-200 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                            title="Download A4 PDF"
                          >
                            <Download className="h-3.5 w-3.5" />
                          </button>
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

      {/* Create Invoice Modal */}
      <Modal
        open={createOpen}
        title="Create Studio Invoice"
        subtitle="Create a draft or issue immediately from a booking, order, or manual items."
        onClose={() => setCreateOpen(false)}
        maxWidth="max-w-4xl"
      >
        <form onSubmit={handleCreateSubmit} className="space-y-4">
          <ApiErrorBanner error={createError} onDismiss={() => setCreateError(null)} />

          <div className="flex flex-wrap gap-2">
            {[
              { key: 'manual', label: 'Manual Lines' },
              { key: 'booking', label: 'From Booking' },
              { key: 'order', label: 'From Order' },
            ].map((s) => (
              <button
                key={s.key}
                type="button"
                onClick={() =>
                  setCreateForm((prev) => ({
                    ...prev,
                    source: s.key,
                    bookingId: s.key === 'booking' ? prev.bookingId : '',
                    orderId: s.key === 'order' ? prev.orderId : '',
                  }))
                }
                className={`rounded-lg border px-3 py-1.5 text-xs font-semibold ${
                  createForm.source === s.key
                    ? 'border-brand-600 bg-indigo-50 text-brand-700'
                    : 'border-slate-300 bg-white text-slate-600'
                }`}
              >
                {s.label}
              </button>
            ))}
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {createForm.source === 'booking' && (
              <div className="lg:col-span-2">
                <label className="mb-1 block text-xs font-medium text-slate-700">Booking</label>
                <select
                  value={createForm.bookingId}
                  onChange={(e) => handleBookingSelect(e.target.value)}
                  className="input-field text-xs"
                  required
                >
                  <option value="">Select booking...</option>
                  {bookings.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.bookingNumber || b.id.slice(0, 8)} — {b.title} ({formatInr(b.totalMinor)})
                    </option>
                  ))}
                </select>
              </div>
            )}

            {createForm.source === 'order' && (
              <div className="lg:col-span-2">
                <label className="mb-1 block text-xs font-medium text-slate-700">Order</label>
                <select
                  value={createForm.orderId}
                  onChange={(e) => handleOrderSelect(e.target.value)}
                  className="input-field text-xs"
                  required
                >
                  <option value="">Select order...</option>
                  {orders.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.orderNumber || o.id.slice(0, 8)} — {o.title} ({formatInr(o.totalMinor)})
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Customer</label>
              <select
                value={createForm.customerId}
                onChange={(e) => setCreateForm((p) => ({ ...p, customerId: e.target.value }))}
                className="input-field text-xs"
                required={createForm.source === 'manual'}
              >
                <option value="">Select customer...</option>
                {customers.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.fullName} {c.phoneE164 ? `(${c.phoneE164})` : ''}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Invoice Type</label>
              <select
                value={createForm.invoiceType}
                onChange={(e) => setCreateForm((p) => ({ ...p, invoiceType: e.target.value }))}
                className="input-field text-xs"
              >
                <option value="tax_invoice">Tax Invoice (GST)</option>
                <option value="bill_of_supply">Bill of Supply (Non-GST)</option>
                <option value="receipt">Receipt</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Tax Mode</label>
              <select
                value={createForm.taxMode}
                onChange={(e) => setCreateForm((p) => ({ ...p, taxMode: e.target.value }))}
                className="input-field text-xs"
              >
                <option value="default">Use studio default</option>
                <option value="exclusive">Tax Exclusive</option>
                <option value="inclusive">Tax Inclusive</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">GST Split</label>
              <select
                value={createForm.interStateMode}
                onChange={(e) => setCreateForm((p) => ({ ...p, interStateMode: e.target.value }))}
                className="input-field text-xs"
              >
                <option value="auto">Auto (Place of Supply)</option>
                <option value="intra">Intra-State (CGST + SGST)</option>
                <option value="inter">Inter-State (IGST)</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Place of Supply Code
              </label>
              <input
                value={createForm.placeOfSupplyStateCode}
                onChange={(e) =>
                  setCreateForm((p) => ({ ...p, placeOfSupplyStateCode: e.target.value }))
                }
                placeholder="e.g. 27"
                maxLength={2}
                pattern="[0-9]{2}"
                className="input-field text-xs"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Invoice Discount (₹)
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={createForm.invoiceDiscountRupees}
                onChange={(e) =>
                  setCreateForm((p) => ({ ...p, invoiceDiscountRupees: e.target.value }))
                }
                className="input-field text-xs"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Issue Date</label>
              <input
                type="date"
                value={createForm.issueDate}
                onChange={(e) => setCreateForm((p) => ({ ...p, issueDate: e.target.value }))}
                className="input-field text-xs"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Due Date</label>
              <input
                type="date"
                value={createForm.dueDate}
                onChange={(e) => setCreateForm((p) => ({ ...p, dueDate: e.target.value }))}
                className="input-field text-xs"
              />
            </div>
          </div>

          {createForm.source !== 'manual' && (
            <p className="rounded-lg bg-indigo-50 px-3 py-2 text-xs text-indigo-800">
              Tip: Leave Line Items blank to automatically copy items from the selected{' '}
              {createForm.source}, or add custom lines below to override them.
            </p>
          )}

          <LineItemsEditor
            lines={createLines}
            onChange={setCreateLines}
            services={services}
            disabled={createSaving}
          />

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Notes</label>
            <textarea
              rows={2}
              value={createForm.notes}
              onChange={(e) => setCreateForm((p) => ({ ...p, notes: e.target.value }))}
              className="input-field text-xs"
              placeholder="Optional delivery or payment notes..."
            />
          </div>

          <div className="flex flex-wrap items-center gap-6 text-xs text-slate-700">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={createForm.applyRoundOff}
                onChange={(e) => setCreateForm((p) => ({ ...p, applyRoundOff: e.target.checked }))}
              />
              Apply nearest ₹1 round-off
            </label>
            <label className="flex items-center gap-2 font-semibold text-slate-900">
              <input
                type="checkbox"
                checked={createForm.issueNow}
                onChange={(e) => setCreateForm((p) => ({ ...p, issueNow: e.target.checked }))}
              />
              Issue immediately (locks FY invoice number)
            </label>
          </div>

          <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
            <button
              type="button"
              onClick={() => setCreateOpen(false)}
              className="btn-secondary"
            >
              Cancel
            </button>
            <button type="submit" disabled={createSaving} className="btn-primary">
              {createSaving
                ? 'Saving...'
                : createForm.issueNow
                ? 'Create & Issue Invoice'
                : 'Save Draft'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Detail Modal */}
      <Modal
        open={detailOpen}
        title={
          selectedInvoice
            ? `${selectedInvoice.invoiceNumber || 'Draft Invoice'}`
            : 'Invoice Details'
        }
        subtitle={
          selectedInvoice
            ? `${selectedInvoice.invoiceType.replace(/_/g, ' ')} • Version ${selectedInvoice.version}`
            : undefined
        }
        onClose={() => setDetailOpen(false)}
        maxWidth="max-w-4xl"
      >
        {detailLoading ? (
          <p className="py-8 text-center text-sm text-slate-500">Loading invoice...</p>
        ) : (
          <div className="space-y-4">
            <ApiErrorBanner error={detailError} onDismiss={() => setDetailError(null)} />
            {pdfWarning && (
              <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
                <strong>{pdfWarning.code}:</strong> {pdfWarning.message}
              </div>
            )}

            {selectedInvoice && (
              <>
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4">
                  <div className="space-y-1 text-xs">
                    <div className="flex items-center gap-2">
                      <InvoiceBadge status={selectedInvoice.status} />
                      {selectedInvoice.fiscalYear && (
                        <span className="font-mono text-slate-600">
                          FY {selectedInvoice.fiscalYear}
                        </span>
                      )}
                      {selectedInvoice.printCount > 0 && (
                        <span className="text-slate-500">
                          Printed {selectedInvoice.printCount}×
                        </span>
                      )}
                    </div>
                    <p className="text-slate-600">
                      Customer:{' '}
                      <strong className="text-slate-900">
                        {customerMap[selectedInvoice.customerId]?.fullName ||
                          selectedInvoice.printSnapshot?.customer?.fullName ||
                          selectedInvoice.customerId}
                      </strong>
                    </p>
                    <p className="text-slate-500">
                      Issued: {selectedInvoice.issuedAt ? formatDateTime(selectedInvoice.issuedAt) : 'Not issued yet'} •
                      Due: {selectedInvoice.dueDate ? formatDate(selectedInvoice.dueDate) : '—'}
                    </p>
                    {selectedInvoice.voidReason && (
                      <p className="font-medium text-rose-700">
                        Void reason: {selectedInvoice.voidReason}
                      </p>
                    )}
                  </div>

                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => loadPrintPreview(selectedInvoice, 'a4')}
                      className="btn-secondary px-3 py-1.5 text-xs"
                    >
                      <Printer className="h-3.5 w-3.5" />
                      Preview Print
                    </button>
                    <button
                      type="button"
                      onClick={() => handlePdfDownload(selectedInvoice, 'a4')}
                      className="btn-secondary px-3 py-1.5 text-xs"
                    >
                      <Download className="h-3.5 w-3.5" />
                      PDF (A4)
                    </button>
                  </div>
                </div>

                {/* Items */}
                <div className="overflow-x-auto rounded-xl border border-slate-200">
                  <table className="min-w-full divide-y divide-slate-200 text-xs">
                    <thead className="bg-slate-50 text-left font-semibold uppercase text-slate-500">
                      <tr>
                        <th className="px-3 py-2">Item</th>
                        <th className="px-3 py-2 text-right">Qty</th>
                        <th className="px-3 py-2 text-right">Rate</th>
                        <th className="px-3 py-2 text-right">Taxable</th>
                        <th className="px-3 py-2 text-right">GST</th>
                        <th className="px-3 py-2 text-right">Line Total</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 bg-white">
                      {(selectedInvoice.items || []).map((item) => (
                        <tr key={item.id}>
                          <td className="px-3 py-2">
                            <p className="font-medium text-slate-900">{item.itemNameSnapshot}</p>
                            {item.hsnSacCode && (
                              <p className="text-[11px] text-slate-500">HSN/SAC: {item.hsnSacCode}</p>
                            )}
                          </td>
                          <td className="px-3 py-2 text-right">{item.quantity}</td>
                          <td className="px-3 py-2 text-right">{formatInr(item.unitPriceMinor)}</td>
                          <td className="px-3 py-2 text-right">{formatInr(item.taxableMinor)}</td>
                          <td className="px-3 py-2 text-right">
                            {formatInr(item.taxMinor)}{' '}
                            <span className="text-slate-400">({item.taxRateBps / 100}%)</span>
                          </td>
                          <td className="px-3 py-2 text-right font-semibold text-slate-900">
                            {formatInr(item.lineTotalMinor)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Totals */}
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="rounded-xl border border-slate-200 bg-white p-4 text-xs text-slate-600">
                    <p className="font-semibold text-slate-800">Notes</p>
                    <p className="mt-1 whitespace-pre-wrap">{selectedInvoice.notes || '—'}</p>
                    {selectedInvoice.printSnapshot?.amountInWords && (
                      <p className="mt-3 text-[11px] italic text-slate-500">
                        {selectedInvoice.printSnapshot.amountInWords}
                      </p>
                    )}
                  </div>
                  <dl className="space-y-1.5 rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs">
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Subtotal</dt>
                      <dd>{formatInr(selectedInvoice.subtotalMinor)}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Discounts</dt>
                      <dd>
                        -{formatInr(selectedInvoice.lineDiscountMinor + selectedInvoice.invoiceDiscountMinor)}
                      </dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Taxable Value</dt>
                      <dd>{formatInr(selectedInvoice.taxableMinor)}</dd>
                    </div>
                    {selectedInvoice.isInterState ? (
                      <div className="flex justify-between">
                        <dt className="text-slate-500">IGST</dt>
                        <dd>{formatInr(selectedInvoice.igstMinor)}</dd>
                      </div>
                    ) : (
                      <>
                        <div className="flex justify-between">
                          <dt className="text-slate-500">CGST</dt>
                          <dd>{formatInr(selectedInvoice.cgstMinor)}</dd>
                        </div>
                        <div className="flex justify-between">
                          <dt className="text-slate-500">SGST</dt>
                          <dd>{formatInr(selectedInvoice.sgstMinor)}</dd>
                        </div>
                      </>
                    )}
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Round Off</dt>
                      <dd>{formatInr(selectedInvoice.roundOffMinor)}</dd>
                    </div>
                    <div className="flex justify-between border-t border-slate-300 pt-2 text-sm font-bold text-slate-900">
                      <dt>Grand Total</dt>
                      <dd>{formatInr(selectedInvoice.grandTotalMinor)}</dd>
                    </div>
                    <div className="flex justify-between text-emerald-700">
                      <dt>Paid</dt>
                      <dd>{formatInr(selectedInvoice.paidMinor)}</dd>
                    </div>
                    {selectedInvoice.creditedMinor > 0 && (
                      <div className="flex justify-between text-indigo-700">
                        <dt>Credited (CN)</dt>
                        <dd>{formatInr(selectedInvoice.creditedMinor)}</dd>
                      </div>
                    )}
                    <div className="flex justify-between font-bold text-rose-700">
                      <dt>Balance Due</dt>
                      <dd>{formatInr(selectedInvoice.balanceDueMinor)}</dd>
                    </div>
                  </dl>
                </div>

                {/* Action bar */}
                <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-200 pt-4">
                  {selectedInvoice.status === 'draft' && (
                    <>
                      <button
                        type="button"
                        disabled={isGraceReadOnly || actionBusy}
                        title={mutateDisabledReason}
                        onClick={() => openEditDraft(selectedInvoice)}
                        className="btn-secondary"
                      >
                        <Edit3 className="h-4 w-4" />
                        Edit Draft
                      </button>
                      <button
                        type="button"
                        disabled={isGraceReadOnly || actionBusy}
                        title={mutateDisabledReason}
                        onClick={() => handleDeleteDraft(selectedInvoice)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-4 py-2 text-sm font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                      >
                        <Trash2 className="h-4 w-4" />
                        Delete Draft
                      </button>
                      <button
                        type="button"
                        disabled={isGraceReadOnly || actionBusy}
                        title={mutateDisabledReason}
                        onClick={() => handleIssueInvoice(selectedInvoice)}
                        className="btn-primary"
                      >
                        <FileText className="h-4 w-4" />
                        Issue / Finalize
                      </button>
                    </>
                  )}

                  {selectedInvoice.status === 'issued' &&
                    selectedInvoice.paidMinor === 0 &&
                    selectedInvoice.invoiceType !== 'credit_note' && (
                      <button
                        type="button"
                        disabled={isGraceReadOnly || actionBusy}
                        title={mutateDisabledReason}
                        onClick={() => {
                          setVoidReason('');
                          setVoidError(null);
                          setVoidOpen(true);
                        }}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-4 py-2 text-sm font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                      >
                        <Ban className="h-4 w-4" />
                        Void Invoice
                      </button>
                    )}

                  {['issued', 'partially_paid', 'paid'].includes(selectedInvoice.status) &&
                    selectedInvoice.invoiceType !== 'credit_note' &&
                    creditableMinor > 0 && (
                      <button
                        type="button"
                        disabled={isGraceReadOnly || actionBusy}
                        title={mutateDisabledReason}
                        onClick={() => {
                          setCreditAmountRupees(paiseToRupeeInput(creditableMinor));
                          setCreditReason('');
                          setCreditIssueDate('');
                          setCreditError(null);
                          setCreditOpen(true);
                        }}
                        className="btn-secondary"
                      >
                        <FileMinus2 className="h-4 w-4" />
                        Issue Credit Note
                      </button>
                    )}
                </div>
              </>
            )}
          </div>
        )}
      </Modal>

      {/* Edit Draft Modal */}
      <Modal
        open={editOpen}
        title="Edit Draft Invoice"
        subtitle={editForm ? `Optimistic lock version: v${editForm.expectedVersion}` : undefined}
        onClose={() => setEditOpen(false)}
        maxWidth="max-w-4xl"
      >
        {editForm && (
          <form onSubmit={handleEditSubmit} className="space-y-4">
            <ApiErrorBanner error={editError} onDismiss={() => setEditError(null)} />
            {editError?.code === 'STALE_VERSION' && (
              <button
                type="button"
                onClick={async () => {
                  const latest = await getInvoiceApi(selectedInvoice.id);
                  setSelectedInvoice(latest);
                  openEditDraft(latest);
                }}
                className="btn-secondary text-xs"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Reload Latest Version
              </button>
            )}
            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Tax Mode</label>
                <select
                  value={editForm.taxMode}
                  onChange={(e) => setEditForm((p) => ({ ...p, taxMode: e.target.value }))}
                  className="input-field text-xs"
                >
                  <option value="exclusive">Tax Exclusive</option>
                  <option value="inclusive">Tax Inclusive</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">GST Split</label>
                <select
                  value={editForm.interStateMode}
                  onChange={(e) => setEditForm((p) => ({ ...p, interStateMode: e.target.value }))}
                  className="input-field text-xs"
                >
                  <option value="intra">Intra-State (CGST + SGST)</option>
                  <option value="inter">Inter-State (IGST)</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Invoice Discount (₹)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={editForm.invoiceDiscountRupees}
                  onChange={(e) =>
                    setEditForm((p) => ({ ...p, invoiceDiscountRupees: e.target.value }))
                  }
                  className="input-field text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Due Date</label>
                <input
                  type="date"
                  value={editForm.dueDate}
                  onChange={(e) => setEditForm((p) => ({ ...p, dueDate: e.target.value }))}
                  className="input-field text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Place of Supply Code
                </label>
                <input
                  value={editForm.placeOfSupplyStateCode}
                  onChange={(e) =>
                    setEditForm((p) => ({ ...p, placeOfSupplyStateCode: e.target.value }))
                  }
                  maxLength={2}
                  pattern="[0-9]{2}"
                  className="input-field text-xs"
                />
              </div>
            </div>

            <LineItemsEditor
              lines={editLines}
              onChange={setEditLines}
              services={services}
              disabled={editSaving}
            />

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Notes</label>
              <textarea
                rows={2}
                value={editForm.notes}
                onChange={(e) => setEditForm((p) => ({ ...p, notes: e.target.value }))}
                className="input-field text-xs"
              />
            </div>

            <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
              <button type="button" onClick={() => setEditOpen(false)} className="btn-secondary">
                Cancel
              </button>
              <button type="submit" disabled={editSaving} className="btn-primary">
                {editSaving ? 'Updating...' : 'Save Changes'}
              </button>
            </div>
          </form>
        )}
      </Modal>

      {/* Void Invoice Modal */}
      <Modal
        open={voidOpen}
        title="Void Unpaid Invoice"
        subtitle="Voiding is permanent and audited. Allowed only for unpaid issued invoices."
        onClose={() => setVoidOpen(false)}
        maxWidth="max-w-lg"
      >
        <form onSubmit={handleVoidSubmit} className="space-y-4">
          <ApiErrorBanner error={voidError} onDismiss={() => setVoidError(null)} />
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Mandatory Reason
            </label>
            <textarea
              required
              minLength={3}
              rows={3}
              value={voidReason}
              onChange={(e) => setVoidReason(e.target.value)}
              placeholder="e.g. Duplicate draft issued in error before customer settlement"
              className="input-field text-xs"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setVoidOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button
              type="submit"
              disabled={voidSaving}
              className="btn-danger"
            >
              {voidSaving ? 'Voiding...' : 'Confirm Void'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Credit Note Modal */}
      <Modal
        open={creditOpen}
        title="Issue Credit Note"
        subtitle={`Remaining creditable balance: ${formatInr(creditableMinor)}`}
        onClose={() => setCreditOpen(false)}
        maxWidth="max-w-lg"
      >
        <form onSubmit={handleCreditSubmit} className="space-y-4">
          <ApiErrorBanner error={creditError} onDismiss={() => setCreditError(null)} />
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Amount (₹)</label>
            <input
              type="number"
              step="0.01"
              min="0.01"
              required
              value={creditAmountRupees}
              onChange={(e) => setCreditAmountRupees(e.target.value)}
              className="input-field text-sm"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Issue Date</label>
            <input
              type="date"
              value={creditIssueDate}
              onChange={(e) => setCreditIssueDate(e.target.value)}
              className="input-field text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Reason (mandatory)
            </label>
            <textarea
              rows={3}
              minLength={3}
              required
              value={creditReason}
              onChange={(e) => setCreditReason(e.target.value)}
              placeholder="e.g. Discount adjustment or returned album frame"
              className="input-field text-xs"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setCreditOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={creditSaving} className="btn-primary">
              {creditSaving ? 'Issuing...' : 'Issue Credit Note'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Safe Sandboxed Print Preview Modal */}
      <Modal
        open={previewOpen}
        title={
          previewInvoice
            ? `Print Preview — ${previewInvoice.invoiceNumber || 'Draft'}`
            : 'Print Preview'
        }
        subtitle="Rendered inside a sandboxed iframe with zero JavaScript execution."
        onClose={() => setPreviewOpen(false)}
        maxWidth="max-w-4xl"
      >
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1.5">
              {PRINT_FORMATS.map((fmt) => {
                const locked = !hasFeature(fmt.feature);
                return (
                  <button
                    key={fmt.key}
                    type="button"
                    onClick={() => previewInvoice && loadPrintPreview(previewInvoice, fmt.key)}
                    className={`inline-flex items-center gap-1 rounded-lg border px-3 py-1.5 text-xs font-semibold ${
                      previewFormat === fmt.key
                        ? 'border-brand-600 bg-indigo-50 text-brand-700'
                        : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                    }`}
                  >
                    {locked && <Lock className="h-3 w-3 text-amber-600" />}
                    {fmt.label}
                  </button>
                );
              })}
            </div>
            {previewInvoice && (
              <button
                type="button"
                onClick={() => handlePdfDownload(previewInvoice, previewFormat)}
                className="btn-secondary px-3 py-1.5 text-xs"
              >
                <Download className="h-3.5 w-3.5" />
                Download PDF
              </button>
            )}
          </div>

          <ApiErrorBanner error={previewError} onDismiss={() => setPreviewError(null)} />

          {previewLoading ? (
            <div className="flex h-72 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-500 sm:h-96">
              Rendering {previewFormat} template...
            </div>
          ) : previewHtml ? (
            <div className="overflow-x-auto rounded-xl border border-slate-300 bg-slate-100 p-1 sm:p-2">
              <iframe
                title={`Invoice preview ${previewFormat}`}
                sandbox=""
                srcDoc={previewHtml}
                className="min-h-[55dvh] w-full rounded-lg bg-white sm:h-[60dvh]"
                style={{ minWidth: previewFormat === 'a4' ? '560px' : '100%' }}
              />
            </div>
          ) : null}
          {!previewError && (
            <p className="flex items-center gap-1.5 text-[11px] text-slate-500">
              <StatusBadge status="active" label="Sandboxed" />
              Scripts, external requests, and forms are completely disabled in this preview.
            </p>
          )}
        </div>
      </Modal>
    </div>
  );
}
