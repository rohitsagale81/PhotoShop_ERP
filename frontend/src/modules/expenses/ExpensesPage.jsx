import React, { useCallback, useEffect, useState } from 'react';
import {
  Archive,
  CheckCircle2,
  Download,
  Edit3,
  Plus,
  Receipt,
  RefreshCw,
  RotateCcw,
  Search,
  Upload,
} from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader } from '../../components/Feedback.jsx';
import { Modal } from '../../components/Modal.jsx';
import { useSubscription } from '../../hooks/useSubscription.js';
import {
  formatDate,
  formatInr,
  newIdempotencyKey,
  paiseToRupeeInput,
  rupeesToPaise,
} from '../../utils/format.js';
import {
  archiveExpenseApi,
  attachExpenseReceiptApi,
  createExpenseApi,
  exportExpensesCsvApi,
  getExpenseApi,
  listExpensesApi,
  restoreExpenseApi,
  updateExpenseApi,
} from './api.js';

const EXPENSE_CATEGORIES = [
  { key: 'equipment_purchase', label: 'Equipment Purchase' },
  { key: 'printing_material', label: 'Printing Material' },
  { key: 'frames_albums', label: 'Frames & Albums' },
  { key: 'rent', label: 'Rent' },
  { key: 'electricity', label: 'Electricity' },
  { key: 'travel', label: 'Travel' },
  { key: 'internet', label: 'Internet' },
  { key: 'marketing', label: 'Marketing' },
  { key: 'maintenance', label: 'Maintenance' },
  { key: 'other', label: 'Other' },
];

const PAYMENT_MODES = [
  { key: 'cash', label: 'Cash' },
  { key: 'upi', label: 'UPI' },
  { key: 'card', label: 'Card' },
  { key: 'bank_transfer', label: 'Bank Transfer' },
  { key: 'cheque', label: 'Cheque' },
  { key: 'other', label: 'Other' },
];

const ALLOWED_RECEIPT_MIMES = new Set([
  'image/png',
  'image/jpeg',
  'image/webp',
  'application/pdf',
]);
const MAX_RECEIPT_BYTES = 5 * 1024 * 1024;

function validateReceiptFile(file) {
  if (!file) return null;
  const name = (file.name || '').toLowerCase();
  const mime = (file.type || '').toLowerCase();
  if (mime.includes('svg') || name.endsWith('.svg') || name.endsWith('.svgz')) {
    return 'SVG/SVGZ files are strictly blocked. Upload PNG, JPG, WebP, or PDF.';
  }
  if (!ALLOWED_RECEIPT_MIMES.has(mime)) {
    return 'Unsupported file type. Allowed: PNG, JPEG, WebP, PDF.';
  }
  if (file.size <= 0 || file.size > MAX_RECEIPT_BYTES) {
    return 'Receipt exceeds maximum allowed size (5 MB).';
  }
  return null;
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

function todayIso() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function emptyForm() {
  return {
    category: 'printing_material',
    title: '',
    vendorName: '',
    amountRupees: '',
    taxRupees: '0',
    paymentMode: 'upi',
    expenseDate: todayIso(),
    referenceNo: '',
    notes: '',
    receipt: null,
  };
}

export function ExpensesPage() {
  const { isGraceReadOnly } = useSubscription();
  const [items, setItems] = useState([]);
  const [summary, setSummary] = useState({
    totalAmountPaise: 0,
    totalTaxPaise: 0,
    totalSpendPaise: 0,
    equipmentAndProductPaise: 0,
    byCategory: [],
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  // Filters
  const [statusFilter, setStatusFilter] = useState('active');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [modeFilter, setModeFilter] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [searchText, setSearchText] = useState('');

  // Modal state
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(emptyForm);
  const [idemKey, setIdemKey] = useState('');
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState(null);

  const loadExpenses = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = { status: statusFilter, limit: 100 };
      if (categoryFilter) params.category = categoryFilter;
      if (modeFilter) params.paymentMode = modeFilter;
      if (dateFrom) params.dateFrom = dateFrom;
      if (dateTo) params.dateTo = dateTo;
      if (searchText.trim()) params.q = searchText.trim();
      const data = await listExpensesApi(params);
      setItems(data?.items || []);
      setSummary(
        data?.summary || {
          totalAmountPaise: 0,
          totalTaxPaise: 0,
          totalSpendPaise: 0,
          equipmentAndProductPaise: 0,
          byCategory: [],
        }
      );
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [statusFilter, categoryFilter, modeFilter, dateFrom, dateTo, searchText]);

  useEffect(() => {
    loadExpenses();
  }, [loadExpenses]);

  const disabledHint = isGraceReadOnly
    ? 'Disabled during read-only grace period. Renew your plan to modify expenses.'
    : undefined;

  function openCreate() {
    setEditing(null);
    setForm(emptyForm());
    setIdemKey(newIdempotencyKey('exp'));
    setFormError(null);
    setModalOpen(true);
  }

  function openEdit(exp) {
    setEditing(exp);
    setForm({
      category: exp.category,
      title: exp.title,
      vendorName: exp.vendorName || '',
      amountRupees: paiseToRupeeInput(exp.amountPaise),
      taxRupees: paiseToRupeeInput(exp.taxPaise),
      paymentMode: exp.paymentMode,
      expenseDate: exp.expenseDate,
      referenceNo: exp.referenceNo || '',
      notes: exp.notes || '',
      receipt: null,
    });
    setFormError(null);
    setModalOpen(true);
  }

  function handleReceiptPick(e) {
    const file = e.target.files?.[0];
    e.target.value = '';
    setFormError(null);
    if (!file) return;
    const msg = validateReceiptFile(file);
    if (msg) {
      setFormError({ code: 'INVALID_FILE', message: msg });
      return;
    }
    setForm((prev) => ({
      ...prev,
      receipt: { filename: file.name, mimeType: file.type.toLowerCase(), sizeBytes: file.size },
    }));
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setFormError(null);
    setNotice(null);

    const amountPaise = rupeesToPaise(form.amountRupees);
    const taxPaise = rupeesToPaise(form.taxRupees || '0') ?? 0;
    if (amountPaise === null || amountPaise <= 0) {
      setFormError({ code: 'VALIDATION', message: 'Enter a valid positive base amount.' });
      return;
    }

    setSaving(true);
    try {
      if (editing) {
        await updateExpenseApi(editing.id, {
          expectedVersion: editing.version,
          category: form.category,
          title: form.title.trim(),
          vendorName: form.vendorName.trim() || null,
          amountPaise,
          taxPaise,
          paymentMode: form.paymentMode,
          expenseDate: form.expenseDate,
          referenceNo: form.referenceNo.trim() || null,
          notes: form.notes.trim() || null,
        });
        if (form.receipt) {
          await attachExpenseReceiptApi(editing.id, form.receipt);
        }
        setNotice(`Expense "${form.title.trim()}" updated.`);
      } else {
        const payload = {
          category: form.category,
          title: form.title.trim(),
          vendorName: form.vendorName.trim() || null,
          amountPaise,
          taxPaise,
          paymentMode: form.paymentMode,
          expenseDate: form.expenseDate,
          referenceNo: form.referenceNo.trim() || null,
          notes: form.notes.trim() || null,
        };
        if (form.receipt) payload.receipt = form.receipt;
        await createExpenseApi(payload, idemKey);
        setNotice(`Expense "${form.title.trim()}" recorded.`);
      }
      setModalOpen(false);
      await loadExpenses();
    } catch (err) {
      setFormError(err.apiError || parseApiError(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleArchive(exp) {
    if (!window.confirm(`Archive expense "${exp.title}"?`)) return;
    setError(null);
    try {
      await archiveExpenseApi(exp.id);
      setNotice(`Archived "${exp.title}".`);
      await loadExpenses();
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  async function handleRestore(exp) {
    setError(null);
    try {
      await restoreExpenseApi(exp.id);
      setNotice(`Restored "${exp.title}".`);
      await loadExpenses();
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  async function handleExport() {
    setError(null);
    try {
      const params = {};
      if (categoryFilter) params.category = categoryFilter;
      if (modeFilter) params.paymentMode = modeFilter;
      if (dateFrom) params.dateFrom = dateFrom;
      if (dateTo) params.dateTo = dateTo;
      const { blob, filename } = await exportExpensesCsvApi(params);
      triggerBlobDownload(blob, filename);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Studio Expenses"
        subtitle="Track equipment, printing, frames, rent, electricity, travel, and taxes (feeds Net Profit Estimate)."
        action={
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={handleExport} className="btn-secondary text-xs">
              <Download className="h-3.5 w-3.5" />
              Export CSV
            </button>
            <button
              type="button"
              onClick={openCreate}
              disabled={isGraceReadOnly}
              title={disabledHint}
              className="btn-primary text-xs"
            >
              <Plus className="h-4 w-4" />
              Add Expense
            </button>
          </div>
        }
      />

      {notice && (
        <div className="flex items-center justify-between rounded-lg border border-[#BDD9CF] bg-[#EAF4F0] px-4 py-2.5 text-xs font-medium text-[#2F6F5E]">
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

      {/* Summary Cards */}
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-xl border border-[#E7E0D5] bg-white p-5 shadow-sm">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#57534E]">
            Filtered Total Spend
          </p>
          <p className="mt-2 font-serif text-2xl font-semibold tabular-nums text-[#1C1917]">
            {formatInr(summary.totalSpendPaise)}
          </p>
          <p className="mt-1 text-xs text-[#57534E]">
            Base {formatInr(summary.totalAmountPaise)} + Tax
          </p>
        </div>

        <div className="rounded-xl border border-[#E7E0D5] bg-white p-5 shadow-sm">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#57534E]">
            Equipment &amp; Product Purchases
          </p>
          <p className="mt-2 font-serif text-2xl font-semibold tabular-nums text-[#9A3412]">
            {formatInr(summary.equipmentAndProductPaise)}
          </p>
          <p className="mt-1 text-xs text-[#57534E]">
            Cameras, printing materials, frames &amp; albums
          </p>
        </div>

        <div className="rounded-xl border border-[#E7E0D5] bg-white p-5 shadow-sm">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#57534E]">
            Tax / GST Paid
          </p>
          <p className="mt-2 font-serif text-2xl font-semibold tabular-nums text-[#B45309]">
            {formatInr(summary.totalTaxPaise)}
          </p>
          <p className="mt-1 text-xs text-[#57534E]">Recorded on vendor expense bills</p>
        </div>
      </div>

      {/* Filters */}
      <div className="rounded-xl border border-[#E7E0D5] bg-white p-4 shadow-sm">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <div className="relative lg:col-span-2">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-stone-400" />
            <input
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="Search title, vendor, ref..."
              className="input-field pl-9 text-xs"
            />
          </div>
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="input-field text-xs"
          >
            <option value="">All categories</option>
            {EXPENSE_CATEGORIES.map((c) => (
              <option key={c.key} value={c.key}>
                {c.label}
              </option>
            ))}
          </select>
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
        <div className="mt-3 flex gap-1.5">
          {['active', 'archived', 'all'].map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`rounded-md px-3 py-1 text-xs font-semibold capitalize ${
                statusFilter === st
                  ? 'bg-[var(--st-accent)] text-white'
                  : 'bg-[var(--st-surface-alt)] text-[var(--st-ink-muted)] hover:text-[var(--st-ink)]'
              }`}
            >
              {st}
            </button>
          ))}
        </div>
      </div>

      {/* Table */}
      <div className="overflow-hidden rounded-xl border border-[#E7E0D5] bg-white shadow-sm">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-[#E7E0D5] text-xs">
            <thead className="bg-[#FAF7F2] text-left font-semibold uppercase tracking-wide text-[#57534E]">
              <tr>
                <th className="px-4 py-3">Date</th>
                <th className="px-4 py-3">Expense / Vendor</th>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">Mode</th>
                <th className="px-4 py-3">Bill</th>
                <th className="px-4 py-3 text-right">Total (incl. tax)</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#EFEAE2] bg-white">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-[#57534E]">
                    Loading expenses...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-[#57534E]">
                    No expenses match the selected filters.
                  </td>
                </tr>
              ) : (
                items.map((exp) => (
                  <tr key={exp.id} className="hover:bg-[#FAF7F2]/60">
                    <td className="whitespace-nowrap px-4 py-3 text-[#57534E]">
                      {formatDate(exp.expenseDate)}
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-semibold text-[#1C1917]">{exp.title}</div>
                      <div className="text-[11px] text-[#57534E]">
                        {exp.vendorName || '—'}
                        {exp.referenceNo ? ` • Ref: ${exp.referenceNo}` : ''}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <span className="rounded-full border border-[#E7E0D5] bg-[#FAF7F2] px-2.5 py-0.5 text-[11px] font-medium capitalize text-[#57534E]">
                        {exp.category.replace(/_/g, ' ')}
                      </span>
                    </td>
                    <td className="px-4 py-3 capitalize text-[#57534E]">
                      {exp.paymentMode.replace(/_/g, ' ')}
                    </td>
                    <td className="px-4 py-3">
                      {exp.receipt ? (
                        <span className="inline-flex items-center gap-1 rounded bg-[#EAF4F0] px-2 py-0.5 text-[10px] font-semibold text-[#2F6F5E]">
                          <Receipt className="h-3 w-3" />
                          Attached
                        </span>
                      ) : (
                        <span className="text-[#A8A29E]">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      <div className="font-bold text-[#9A3412]">{formatInr(exp.totalPaise)}</div>
                      {exp.taxPaise > 0 && (
                        <div className="text-[10px] text-[#57534E]">
                          incl. {formatInr(exp.taxPaise)} tax
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        {!exp.archivedAt ? (
                          <>
                            <button
                              type="button"
                              disabled={isGraceReadOnly}
                              title={disabledHint || 'Edit'}
                              onClick={() => openEdit(exp)}
                              className="rounded-md border border-[#E7E0D5] p-1.5 text-[#57534E] hover:bg-[#FAF7F2] disabled:opacity-50"
                            >
                              <Edit3 className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              disabled={isGraceReadOnly}
                              title={disabledHint || 'Archive'}
                              onClick={() => handleArchive(exp)}
                              className="rounded-md border border-rose-200 p-1.5 text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                            >
                              <Archive className="h-3.5 w-3.5" />
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            disabled={isGraceReadOnly}
                            title={disabledHint || 'Restore'}
                            onClick={() => handleRestore(exp)}
                            className="inline-flex items-center gap-1 rounded-md border border-[#BDD9CF] px-2 py-1 text-[11px] font-medium text-[#2F6F5E] hover:bg-[#EAF4F0] disabled:opacity-50"
                          >
                            <RotateCcw className="h-3 w-3" />
                            Restore
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Add / Edit Modal */}
      <Modal
        open={modalOpen}
        title={editing ? `Edit Expense (v${editing.version})` : 'Record Studio Expense'}
        subtitle="Safe PNG/JPG/WebP/PDF receipt metadata only — SVG files strictly blocked."
        onClose={() => setModalOpen(false)}
        maxWidth="max-w-2xl"
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          <ApiErrorBanner error={formError} onDismiss={() => setFormError(null)} />
          {formError?.code === 'STALE_VERSION' && editing && (
            <button
              type="button"
              onClick={async () => {
                const latest = await getExpenseApi(editing.id);
                openEdit(latest);
              }}
              className="btn-secondary text-xs"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Reload Latest Version
            </button>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-stone-700">Title</label>
              <input
                required
                minLength={2}
                value={form.title}
                onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
                placeholder="e.g. Sony 50mm f/1.8 lens / A4 glossy paper"
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-stone-700">Category</label>
              <select
                value={form.category}
                onChange={(e) => setForm((p) => ({ ...p, category: e.target.value }))}
                className="input-field text-xs"
              >
                {EXPENSE_CATEGORIES.map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-stone-700">
                Base Amount (₹)
              </label>
              <input
                required
                type="number"
                step="0.01"
                min="0.01"
                value={form.amountRupees}
                onChange={(e) => setForm((p) => ({ ...p, amountRupees: e.target.value }))}
                className="input-field text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-stone-700">
                Tax / GST Paid (₹)
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={form.taxRupees}
                onChange={(e) => setForm((p) => ({ ...p, taxRupees: e.target.value }))}
                className="input-field text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-stone-700">Payment Mode</label>
              <select
                value={form.paymentMode}
                onChange={(e) => setForm((p) => ({ ...p, paymentMode: e.target.value }))}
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
              <label className="mb-1 block text-xs font-medium text-stone-700">Expense Date</label>
              <input
                required
                type="date"
                value={form.expenseDate}
                onChange={(e) => setForm((p) => ({ ...p, expenseDate: e.target.value }))}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-stone-700">
                Vendor Name (optional)
              </label>
              <input
                value={form.vendorName}
                onChange={(e) => setForm((p) => ({ ...p, vendorName: e.target.value }))}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-stone-700">
                Bill / Reference No
              </label>
              <input
                value={form.referenceNo}
                onChange={(e) => setForm((p) => ({ ...p, referenceNo: e.target.value }))}
                className="input-field text-xs"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-stone-700">Notes</label>
            <textarea
              rows={2}
              value={form.notes}
              onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))}
              className="input-field text-xs"
            />
          </div>

          <div className="rounded-lg border border-[#E7E0D5] bg-[#FAF7F2] p-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-medium text-[#1C1917]">
                Receipt Bill Metadata (PNG/JPG/WebP/PDF, max 5 MB, no SVG)
              </span>
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-[#D6CCC0] bg-white px-2.5 py-1 text-xs font-semibold text-[#1C1917] hover:bg-stone-50">
                <Upload className="h-3.5 w-3.5" />
                Select File
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp,application/pdf"
                  className="hidden"
                  onChange={handleReceiptPick}
                />
              </label>
            </div>
            {form.receipt && (
              <p className="mt-1.5 font-mono text-[11px] text-[#2F6F5E]">
                Selected: {form.receipt.filename} ({Math.round(form.receipt.sizeBytes / 1024)} KB)
              </p>
            )}
            {editing?.receipt && !form.receipt && (
              <p className="mt-1.5 font-mono text-[11px] text-[#57534E] break-all">
                Current key: {editing.receipt.objectKey}
              </p>
            )}
          </div>

          <div className="flex justify-end gap-2 border-t border-stone-200 pt-4">
            <button type="button" onClick={() => setModalOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="btn-primary"
            >
              {saving ? 'Saving...' : editing ? 'Update Expense' : 'Save Expense'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
