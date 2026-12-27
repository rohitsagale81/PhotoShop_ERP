import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, Pencil, Plus, Search } from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader, StatusBadge } from '../../components/Feedback.jsx';
import {
  LineItemsEditor,
  createEmptyLine,
  mapServerItemToDraft,
  serializeDraftLines,
} from '../../components/LineItemsEditor.jsx';
import { Modal, QuotaPill } from '../../components/Modal.jsx';
import { useSubscription } from '../../hooks/useSubscription.js';
import { formatDate, formatDateTime, formatInr, newIdempotencyKey } from '../../utils/format.js';
import { listBookingsApi } from '../bookings/api.js';
import { listCustomersApi } from '../customers/api.js';
import { listServicesApi } from '../services/api.js';
import {
  createOrderApi,
  getOrderApi,
  listOrdersApi,
  transitionOrderStatusApi,
  updateOrderApi,
} from './api.js';

const ORDER_TABS = ['all', 'new', 'in_progress', 'ready', 'delivered', 'cancelled'];
const NEXT_STATUS_OPTIONS = {
  new: ['in_progress', 'ready', 'cancelled'],
  in_progress: ['ready', 'delivered', 'cancelled'],
  ready: ['in_progress', 'delivered', 'cancelled'],
  delivered: [],
  cancelled: [],
};

export function OrdersPage() {
  const { getQuota, isGraceReadOnly, isInactive, isSuspended, refreshSubscription } =
    useSubscription();
  const mutationsBlocked = isGraceReadOnly || isInactive || isSuspended;
  const blockedHint = isGraceReadOnly
    ? 'Disabled during read-only grace period'
    : 'Subscription inactive';

  const [orders, setOrders] = useState([]);
  const [statusCounts, setStatusCounts] = useState({});
  const [customers, setCustomers] = useState([]);
  const [bookings, setBookings] = useState([]);
  const [services, setServices] = useState([]);
  const [statusTab, setStatusTab] = useState('all');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [unpaidBanner, setUnpaidBanner] = useState(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [idemKey, setIdemKey] = useState('');
  const [form, setForm] = useState({ customerId: '', bookingId: '', dueDate: '', notes: '' });
  const [items, setItems] = useState([]);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState(null);

  const loadOrders = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = { limit: 100 };
      if (statusTab !== 'all') params.status = statusTab;
      if (search.trim()) params.q = search.trim();
      const data = await listOrdersApi(params);
      setOrders(data.items || []);
      setStatusCounts(data.statusCounts || {});
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [statusTab, search]);

  const loadRefs = useCallback(async () => {
    try {
      const [cData, bData, sData] = await Promise.all([
        listCustomersApi({ status: 'active', limit: 100 }),
        listBookingsApi({ limit: 100 }),
        listServicesApi({ status: 'active', isActive: true, limit: 100 }),
      ]);
      setCustomers(cData.items || []);
      setBookings(bData.items || []);
      setServices(sData.items || []);
    } catch {
      // Non-fatal.
    }
  }, []);

  useEffect(() => {
    loadOrders();
  }, [loadOrders]);

  useEffect(() => {
    loadRefs();
  }, [loadRefs]);

  function openCreate() {
    setEditing(null);
    setIdemKey(newIdempotencyKey('ord'));
    setForm({ customerId: customers[0]?.id || '', bookingId: '', dueDate: '', notes: '' });
    setItems([createEmptyLine()]);
    setFormError(null);
    setModalOpen(true);
  }

  async function openEdit(o) {
    setError(null);
    try {
      const full = await getOrderApi(o.id);
      setEditing(full);
      setForm({
        customerId: full.customerId,
        bookingId: full.bookingId || '',
        dueDate: full.dueDate || '',
        notes: full.notes || '',
      });
      setItems((full.items || []).map(mapServerItemToDraft));
      setFormError(null);
      setModalOpen(true);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  async function handleSave(e) {
    e.preventDefault();
    setFormError(null);
    setSaving(true);
    try {
      const serializedItems = serializeDraftLines(items);
      if (editing) {
        await updateOrderApi(editing.id, {
          expectedVersion: editing.version,
          dueDate: form.dueDate || undefined,
          notes: form.notes.trim() || undefined,
          items: serializedItems,
        });
      } else {
        const payload = {
          dueDate: form.dueDate || undefined,
          notes: form.notes.trim() || undefined,
          items: serializedItems,
        };
        if (form.bookingId) payload.bookingId = form.bookingId;
        if (form.customerId && !form.bookingId) payload.customerId = form.customerId;
        await createOrderApi(payload, idemKey);
        await refreshSubscription();
      }
      setModalOpen(false);
      await loadOrders();
    } catch (err) {
      setFormError(err.apiError || parseApiError(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleTransition(order, nextStatus) {
    setError(null);
    let reason;
    if (nextStatus === 'cancelled') {
      reason = window.prompt('Enter cancellation reason:');
      if (!reason || reason.trim().length < 3) return;
    }
    try {
      const updated = await transitionOrderStatusApi(order.id, {
        expectedVersion: order.version,
        status: nextStatus,
        reason: reason?.trim(),
      });
      if (updated.unpaidBalanceWarning?.hasUnpaidBalance) {
        setUnpaidBanner({
          orderNumber: updated.orderNumber,
          balanceDueMinor: updated.unpaidBalanceWarning.balanceDueMinor,
        });
      }
      await loadOrders();
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  const customerNameById = Object.fromEntries(customers.map((c) => [c.id, c.fullName]));
  const totalOrdersCount = Object.values(statusCounts).reduce((a, b) => a + Number(b || 0), 0);

  return (
    <div>
      <PageHeader
        title="Orders & Production"
        subtitle="Track prints, albums, framing, and post-shoot deliverables from new to delivered."
        badge={<QuotaPill label="This Month" quota={getQuota('orders_monthly')} />}
        action={
          <button
            type="button"
            disabled={mutationsBlocked}
            title={mutationsBlocked ? blockedHint : 'Create order'}
            onClick={openCreate}
            className="btn-primary"
          >
            <Plus className="h-4 w-4" />
            Create Order
          </button>
        }
      />

      {unpaidBanner && (
        <div className="mb-4 flex items-start justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <p className="font-semibold">Unpaid balance warning</p>
              <p className="mt-0.5">
                Order <strong>{unpaidBanner.orderNumber}</strong> was delivered with{' '}
                <strong>{formatInr(unpaidBanner.balanceDueMinor)}</strong> still pending on linked
                invoice(s).
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setUnpaidBanner(null)}
            className="font-semibold underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {error && (
        <div className="mb-4">
          <ApiErrorBanner error={error} onDismiss={() => setError(null)} />
        </div>
      )}

      {/* Status Tabs with live counts */}
      <div className="card-surface mb-4 space-y-3 p-4">
        <div className="flex flex-wrap gap-1.5">
          {ORDER_TABS.map((tab) => {
            const count = tab === 'all' ? totalOrdersCount : statusCounts[tab] || 0;
            return (
              <button
                key={tab}
                type="button"
                onClick={() => setStatusTab(tab)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold capitalize transition ${
                  statusTab === tab
                    ? 'bg-[var(--st-accent)] text-white'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                {tab.replace('_', ' ')}
                <span
                  className={`rounded-full px-1.5 py-0.5 text-[10px] ${
                    statusTab === tab ? 'bg-white/20 text-white' : 'bg-white text-slate-600'
                  }`}
                >
                  {count}
                </span>
              </button>
            );
          })}
        </div>
        <div className="relative sm:max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search order # or notes..."
            className="input-field pl-9"
          />
        </div>
      </div>

      {/* Table */}
      <div className="card-surface overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-3">Order #</th>
                <th className="px-5 py-3">Customer</th>
                <th className="px-5 py-3">Dates</th>
                <th className="px-5 py-3 text-right">Est. Total</th>
                <th className="px-5 py-3">Status</th>
                <th className="px-5 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-5 py-8 text-center text-xs text-slate-500">
                    Loading orders...
                  </td>
                </tr>
              ) : orders.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-5 py-8 text-center text-xs text-slate-500">
                    No orders match this status tab.
                  </td>
                </tr>
              ) : (
                orders.map((o) => {
                  const nextOpts = NEXT_STATUS_OPTIONS[o.status] || [];
                  const terminal = o.status === 'delivered' || o.status === 'cancelled';
                  return (
                    <tr key={o.id} className="hover:bg-slate-50">
                      <td className="px-5 py-3">
                        <div className="font-mono text-xs font-semibold text-slate-900">
                          {o.orderNumber}
                        </div>
                        {o.bookingId && (
                          <div className="text-[11px] text-brand-600">Linked to booking</div>
                        )}
                      </td>
                      <td className="px-5 py-3 text-xs text-slate-700">
                        {customerNameById[o.customerId] || o.customerId.slice(0, 8)}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 text-xs text-slate-600">
                        <div>Ordered: {formatDate(o.orderDate)}</div>
                        {o.dueDate && <div className="text-[11px]">Due: {formatDate(o.dueDate)}</div>}
                        {o.deliveredAt && (
                          <div className="text-[11px] font-medium text-emerald-700">
                            Delivered: {formatDateTime(o.deliveredAt)}
                          </div>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 text-right font-semibold text-slate-900">
                        {formatInr(o.estimatedTotalMinor)}
                      </td>
                      <td className="px-5 py-3">
                        <StatusBadge status={o.status} />
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          {!terminal && (
                            <>
                              <select
                                disabled={mutationsBlocked}
                                title={mutationsBlocked ? blockedHint : 'Transition status'}
                                value=""
                                onChange={(e) => {
                                  if (e.target.value) handleTransition(o, e.target.value);
                                }}
                                className="rounded-md border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 disabled:opacity-40"
                              >
                                <option value="">Move to...</option>
                                {nextOpts.map((st) => (
                                  <option key={st} value={st}>
                                    {st.replace('_', ' ')}
                                  </option>
                                ))}
                              </select>
                              <button
                                type="button"
                                disabled={mutationsBlocked}
                                title={mutationsBlocked ? blockedHint : 'Edit order'}
                                onClick={() => openEdit(o)}
                                className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 disabled:opacity-40"
                              >
                                <Pencil className="h-4 w-4" />
                              </button>
                            </>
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

      {/* Create / Edit Modal */}
      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? `Edit Order (${editing.orderNumber})` : 'Create Order'}
        subtitle="Create a standalone walk-in order or link to an existing booking (copies items if empty)."
        maxWidth="max-w-4xl"
      >
        {formError && (
          <div className="mb-4 space-y-2">
            <ApiErrorBanner error={formError} onDismiss={() => setFormError(null)} />
            {formError.code === 'STALE_VERSION' && (
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={async () => {
                  setModalOpen(false);
                  await loadOrders();
                }}
              >
                Reload Latest Order
              </button>
            )}
          </div>
        )}
        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            {!editing && (
              <>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Link to Booking (optional)
                  </label>
                  <select
                    value={form.bookingId}
                    onChange={(e) => {
                      const bId = e.target.value;
                      const bObj = bookings.find((b) => b.id === bId);
                      setForm((p) => ({
                        ...p,
                        bookingId: bId,
                        customerId: bObj ? bObj.customerId : p.customerId,
                      }));
                    }}
                    className="input-field"
                  >
                    <option value="">Standalone walk-in order</option>
                    {bookings.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.bookingNumber} — {b.title}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Customer {!form.bookingId ? '*' : '(inherited from booking)'}
                  </label>
                  <select
                    required={!form.bookingId}
                    disabled={Boolean(form.bookingId)}
                    value={form.customerId}
                    onChange={(e) => setForm((p) => ({ ...p, customerId: e.target.value }))}
                    className="input-field"
                  >
                    <option value="">Select customer...</option>
                    {customers.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.fullName}
                      </option>
                    ))}
                  </select>
                </div>
              </>
            )}
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Due Date</label>
              <input
                type="date"
                value={form.dueDate}
                onChange={(e) => setForm((p) => ({ ...p, dueDate: e.target.value }))}
                className="input-field"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Notes</label>
              <input
                value={form.notes}
                onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))}
                placeholder="e.g. Glossy matte finish, pick up at 6 PM"
                className="input-field"
              />
            </div>
          </div>

          <LineItemsEditor
            lines={items}
            onChange={setItems}
            services={services}
            disabled={mutationsBlocked}
          />

          <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
            <button type="button" onClick={() => setModalOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={saving || mutationsBlocked} className="btn-primary">
              {saving ? 'Saving...' : editing ? 'Save Changes' : 'Create Order'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
