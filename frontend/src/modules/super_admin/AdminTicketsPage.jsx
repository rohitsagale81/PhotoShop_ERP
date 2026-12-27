import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Send } from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader, StatusBadge } from '../../components/Feedback.jsx';
import { Modal } from '../../components/Modal.jsx';
import { formatDateTime } from '../../utils/format.js';
import {
  getAdminTicketApi,
  listAdminTicketsApi,
  replyAdminTicketApi,
  updateAdminTicketApi,
} from '../support/api.js';

const MODULE_AREAS = [
  'dashboard',
  'bookings',
  'orders',
  'invoices',
  'payments',
  'expenses',
  'subscriptions',
  'settings',
  'other',
];
const PRIORITIES = ['low', 'medium', 'high', 'urgent'];
const STATUSES = ['open', 'in_progress', 'waiting_owner', 'resolved', 'closed'];

export function AdminTicketsPage() {
  const [statusFilter, setStatusFilter] = useState('all');
  const [priorityFilter, setPriorityFilter] = useState('');
  const [moduleFilter, setModuleFilter] = useState('');
  const [items, setItems] = useState([]);
  const [counts, setCounts] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [activeTicket, setActiveTicket] = useState(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [threadLoading, setThreadLoading] = useState(false);
  const [replyBody, setReplyBody] = useState('');
  const [nextStatus, setNextStatus] = useState('waiting_owner');
  const [saving, setSaving] = useState(false);
  const [modalError, setModalError] = useState(null);

  const loadTickets = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = { status: statusFilter, limit: 100 };
      if (priorityFilter) params.priority = priorityFilter;
      if (moduleFilter) params.moduleArea = moduleFilter;
      const data = await listAdminTicketsApi(params);
      setItems(data?.items || []);
      setCounts(data?.counts || {});
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [statusFilter, priorityFilter, moduleFilter]);

  useEffect(() => {
    loadTickets();
  }, [loadTickets]);

  async function openTicket(ticketId) {
    setModalOpen(true);
    setThreadLoading(true);
    setModalError(null);
    setReplyBody('');
    setNextStatus('waiting_owner');
    try {
      setActiveTicket(await getAdminTicketApi(ticketId));
    } catch (err) {
      setModalError(err.apiError || parseApiError(err));
    } finally {
      setThreadLoading(false);
    }
  }

  async function handleUpdateMeta(patch) {
    if (!activeTicket) return;
    setModalError(null);
    try {
      const updated = await updateAdminTicketApi(activeTicket.id, patch);
      setActiveTicket(updated);
      await loadTickets();
    } catch (err) {
      setModalError(err.apiError || parseApiError(err));
    }
  }

  async function handleReply(e) {
    e.preventDefault();
    if (!activeTicket || !replyBody.trim()) return;
    setSaving(true);
    setModalError(null);
    try {
      const updated = await replyAdminTicketApi(activeTicket.id, {
        body: replyBody.trim(),
        nextStatus,
      });
      setActiveTicket(updated);
      setReplyBody('');
      await loadTickets();
    } catch (err) {
      setModalError(err.apiError || parseApiError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Support Ticket Queue"
        subtitle="Respond to Studio Owner issues, assign tickets, and update status (fully audited)."
        action={
          <button type="button" onClick={loadTickets} disabled={loading} className="btn-secondary text-xs">
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        }
      />

      <ApiErrorBanner error={error} onDismiss={() => setError(null)} />

      <div className="card-surface grid gap-3 p-4 sm:grid-cols-4">
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="input-field text-xs capitalize"
        >
          <option value="all">All statuses ({counts.all ?? 0})</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {s.replace(/_/g, ' ')}
            </option>
          ))}
        </select>
        <select
          value={priorityFilter}
          onChange={(e) => setPriorityFilter(e.target.value)}
          className="input-field text-xs capitalize"
        >
          <option value="">All priorities</option>
          {PRIORITIES.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>
        <select
          value={moduleFilter}
          onChange={(e) => setModuleFilter(e.target.value)}
          className="input-field text-xs capitalize"
        >
          <option value="">All modules</option>
          {MODULE_AREAS.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>
        <div className="flex items-center justify-end text-xs text-slate-600">
          Unread: <strong className="ml-1 text-rose-700">{counts.unreadByAdmin ?? 0}</strong>
        </div>
      </div>

      <div className="card-surface overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="bg-slate-50 text-left font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Ticket / Subject</th>
                <th className="px-4 py-3">Studio</th>
                <th className="px-4 py-3">Module</th>
                <th className="px-4 py-3">Priority</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Updated</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-slate-500">
                    Loading ticket queue...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-slate-500">
                    No support tickets found.
                  </td>
                </tr>
              ) : (
                items.map((t) => (
                  <tr key={t.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2 font-semibold text-slate-900">
                        <span>{t.subject}</span>
                        {t.unreadByAdmin && (
                          <span className="rounded-full bg-rose-600 px-2 py-0.5 text-[10px] font-bold text-white">
                            New
                          </span>
                        )}
                      </div>
                      <div className="font-mono text-[10px] text-slate-500">{t.ticketNumber}</div>
                    </td>
                    <td className="px-4 py-3 font-medium text-slate-800">{t.studioName}</td>
                    <td className="px-4 py-3 capitalize text-slate-600">{t.moduleArea}</td>
                    <td className="px-4 py-3 capitalize font-semibold">{t.priority}</td>
                    <td className="px-4 py-3">
                      <StatusBadge
                        status={
                          t.status === 'resolved' || t.status === 'closed'
                            ? 'active'
                            : t.status === 'open'
                            ? 'past_due'
                            : 'trialing'
                        }
                        label={t.status.replace(/_/g, ' ')}
                      />
                    </td>
                    <td className="px-4 py-3 text-slate-600">{formatDateTime(t.lastReplyAt)}</td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => openTicket(t.id)}
                        className="rounded-md border border-slate-300 px-2.5 py-1 font-semibold text-slate-800 hover:bg-slate-100"
                      >
                        Manage
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <Modal
        open={modalOpen}
        title={activeTicket ? `${activeTicket.ticketNumber} — ${activeTicket.studioName}` : 'Ticket'}
        subtitle={activeTicket?.subject}
        onClose={() => setModalOpen(false)}
        maxWidth="max-w-3xl"
      >
        {threadLoading ? (
          <p className="py-8 text-center text-xs text-slate-500">Loading thread...</p>
        ) : activeTicket ? (
          <div className="space-y-4">
            <ApiErrorBanner error={modalError} onDismiss={() => setModalError(null)} />

            <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
              <select
                value={activeTicket.status}
                onChange={(e) => handleUpdateMeta({ status: e.target.value })}
                className="input-field w-40 py-1 text-xs capitalize"
              >
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s.replace(/_/g, ' ')}
                  </option>
                ))}
              </select>
              <select
                value={activeTicket.priority}
                onChange={(e) => handleUpdateMeta({ priority: e.target.value })}
                className="input-field w-32 py-1 text-xs capitalize"
              >
                {PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => handleUpdateMeta({ assignToMe: true })}
                className="btn-secondary px-3 py-1 text-xs"
              >
                {activeTicket.assignedAdminId ? 'Reassign to Me' : 'Assign to Me'}
              </button>
            </div>

            <div className="max-h-72 space-y-2.5 overflow-y-auto pr-1">
              {(activeTicket.messages || []).map((m) => (
                <div
                  key={m.id}
                  className={`rounded-xl border p-3 text-xs ${
                    m.senderType === 'SUPER_ADMIN'
                      ? 'border-emerald-200 bg-emerald-50'
                      : 'border-slate-200 bg-white'
                  }`}
                >
                  <div className="mb-1 flex justify-between text-[10px] font-semibold">
                    <span>
                      {m.senderType === 'SUPER_ADMIN' ? 'Super Admin' : activeTicket.studioName}
                    </span>
                    <span className="font-normal text-slate-500">
                      {formatDateTime(m.createdAt)}
                    </span>
                  </div>
                  <p className="whitespace-pre-wrap text-slate-800">{m.body}</p>
                </div>
              ))}
            </div>

            <form onSubmit={handleReply} className="space-y-3 border-t border-slate-200 pt-3">
              <textarea
                required
                rows={3}
                value={replyBody}
                onChange={(e) => setReplyBody(e.target.value)}
                placeholder="Write a reply to the Studio Owner..."
                className="input-field text-xs"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <select
                  value={nextStatus}
                  onChange={(e) => setNextStatus(e.target.value)}
                  className="input-field w-44 py-1.5 text-xs capitalize"
                >
                  <option value="waiting_owner">Set Waiting Owner</option>
                  <option value="in_progress">Set In Progress</option>
                  <option value="resolved">Set Resolved</option>
                  <option value="closed">Set Closed</option>
                </select>
                <button type="submit" disabled={saving} className="btn-primary text-xs">
                  <Send className="h-3.5 w-3.5" />
                  {saving ? 'Sending...' : 'Send Reply'}
                </button>
              </div>
            </form>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
