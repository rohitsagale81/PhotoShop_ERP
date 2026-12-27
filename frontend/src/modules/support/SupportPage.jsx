import React, { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  LifeBuoy,
  MessageSquarePlus,
  RefreshCw,
  Send,
} from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader, StatusBadge } from '../../components/Feedback.jsx';
import { Modal } from '../../components/Modal.jsx';
import { formatDateTime } from '../../utils/format.js';
import {
  createOwnerTicketApi,
  getOwnerTicketApi,
  listOwnerTicketsApi,
  replyOwnerTicketApi,
  updateOwnerTicketStatusApi,
} from './api.js';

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

function PriorityPill({ priority }) {
  const map = {
    low: 'bg-stone-100 text-stone-700 border-stone-200',
    medium: 'bg-amber-50 text-amber-800 border-amber-200',
    high: 'bg-orange-100 text-orange-800 border-orange-200',
    urgent: 'bg-rose-100 text-rose-800 border-rose-200',
  };
  return (
    <span
      className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-semibold capitalize ${
        map[priority] || map.medium
      }`}
    >
      {priority}
    </span>
  );
}

/**
 * Reusable Raise Ticket modal (also triggered directly from DashboardPage).
 */
export function RaiseTicketModal({ open, onClose, onCreated }) {
  const [form, setForm] = useState({
    subject: '',
    moduleArea: 'other',
    priority: 'medium',
    message: '',
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (open) {
      setForm({ subject: '', moduleArea: 'other', priority: 'medium', message: '' });
      setError(null);
    }
  }, [open]);

  async function handleSubmit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const created = await createOwnerTicketApi({
        subject: form.subject.trim(),
        moduleArea: form.moduleArea,
        priority: form.priority,
        message: form.message.trim(),
      });
      if (onCreated) onCreated(created);
      onClose();
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open={open}
      title="Raise Support Ticket"
      subtitle="Reach the Platform Owner directly for billing, technical, or GST questions."
      onClose={onClose}
      maxWidth="max-w-lg"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <ApiErrorBanner error={error} onDismiss={() => setError(null)} />
        <div>
          <label className="mb-1 block text-xs font-medium text-stone-700">Subject</label>
          <input
            required
            minLength={4}
            maxLength={200}
            value={form.subject}
            onChange={(e) => setForm((p) => ({ ...p, subject: e.target.value }))}
            placeholder="e.g. Thermal 80mm slip spacing issue"
            className="input-field text-xs"
          />
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-medium text-stone-700">Module Area</label>
            <select
              value={form.moduleArea}
              onChange={(e) => setForm((p) => ({ ...p, moduleArea: e.target.value }))}
              className="input-field text-xs capitalize"
            >
              {MODULE_AREAS.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-stone-700">Priority</label>
            <select
              value={form.priority}
              onChange={(e) => setForm((p) => ({ ...p, priority: e.target.value }))}
              className="input-field text-xs capitalize"
            >
              {PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-stone-700">Describe Issue</label>
          <textarea
            required
            minLength={5}
            rows={4}
            value={form.message}
            onChange={(e) => setForm((p) => ({ ...p, message: e.target.value }))}
            placeholder="Share steps, invoice/order number (if any), and what you expected..."
            className="input-field text-xs"
          />
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="btn-secondary">
            Cancel
          </button>
          <button
            type="submit"
            disabled={saving}
            className="btn-primary"
          >
            {saving ? 'Submitting...' : 'Submit Ticket'}
          </button>
        </div>
      </form>
    </Modal>
  );
}

const STATUS_TABS = [
  { key: 'all', label: 'All' },
  { key: 'open', label: 'Open' },
  { key: 'in_progress', label: 'In Progress' },
  { key: 'waiting_owner', label: 'Waiting for You' },
  { key: 'resolved', label: 'Resolved' },
  { key: 'closed', label: 'Closed' },
];

export function SupportPage() {
  const [statusTab, setStatusTab] = useState('all');
  const [tickets, setTickets] = useState([]);
  const [counts, setCounts] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [createOpen, setCreateOpen] = useState(false);

  // Thread modal
  const [threadOpen, setThreadOpen] = useState(false);
  const [activeTicket, setActiveTicket] = useState(null);
  const [threadLoading, setThreadLoading] = useState(false);
  const [replyBody, setReplyBody] = useState('');
  const [replySaving, setReplySaving] = useState(false);
  const [threadError, setThreadError] = useState(null);

  const loadTickets = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listOwnerTicketsApi({ status: statusTab, limit: 100 });
      setTickets(data?.items || []);
      setCounts(data?.counts || {});
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [statusTab]);

  useEffect(() => {
    loadTickets();
  }, [loadTickets]);

  async function openThread(ticketId) {
    setThreadOpen(true);
    setThreadLoading(true);
    setThreadError(null);
    setReplyBody('');
    try {
      setActiveTicket(await getOwnerTicketApi(ticketId));
    } catch (err) {
      setThreadError(err.apiError || parseApiError(err));
    } finally {
      setThreadLoading(false);
    }
  }

  async function handleReply(e) {
    e.preventDefault();
    if (!activeTicket || !replyBody.trim()) return;
    setReplySaving(true);
    setThreadError(null);
    try {
      const updated = await replyOwnerTicketApi(activeTicket.id, { body: replyBody.trim() });
      setActiveTicket(updated);
      setReplyBody('');
      await loadTickets();
    } catch (err) {
      setThreadError(err.apiError || parseApiError(err));
    } finally {
      setReplySaving(false);
    }
  }

  async function handleToggleStatus(nextStatus) {
    if (!activeTicket) return;
    setThreadError(null);
    try {
      const updated = await updateOwnerTicketStatusApi(activeTicket.id, nextStatus);
      setActiveTicket(updated);
      await loadTickets();
    } catch (err) {
      setThreadError(err.apiError || parseApiError(err));
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Support Tickets"
        subtitle="Raise issues and chat directly with the PhotoStudio ERP Platform Owner (accessible even in grace period)."
        action={
          <div className="flex gap-2">
            <button type="button" onClick={loadTickets} disabled={loading} className="btn-secondary text-xs">
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
            <button
              type="button"
              onClick={() => setCreateOpen(true)}
              className="btn-primary text-xs"
            >
              <MessageSquarePlus className="h-4 w-4" />
              Raise Ticket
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

      <div className="flex flex-wrap gap-1.5 rounded-xl border border-[#E7E0D5] bg-white p-3">
        {STATUS_TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setStatusTab(t.key)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
              statusTab === t.key
                ? 'bg-[var(--st-accent)] text-white'
                : 'bg-[var(--st-surface-alt)] text-[var(--st-ink-muted)] hover:text-[var(--st-ink)]'
            }`}
          >
            {t.label}
          </button>
        ))}
        <span className="ml-auto self-center text-xs text-[#57534E]">
          Active: <strong>{counts.activeTotal ?? 0}</strong>
        </span>
      </div>

      <div className="overflow-hidden rounded-xl border border-[#E7E0D5] bg-white shadow-sm">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-[#E7E0D5] text-xs">
          <thead className="bg-[#FAF7F2] text-left font-semibold uppercase tracking-wide text-[#57534E]">
            <tr>
              <th className="px-4 py-3">Ticket</th>
              <th className="px-4 py-3">Module</th>
              <th className="px-4 py-3">Priority</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Last Update</th>
              <th className="px-4 py-3 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#EFEAE2]">
            {loading ? (
              <tr>
                <td colSpan={6} className="px-4 py-10 text-center text-[#57534E]">
                  Loading tickets...
                </td>
              </tr>
            ) : tickets.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-4 py-10 text-center text-[#57534E]">
                  <LifeBuoy className="mx-auto mb-2 h-6 w-6 text-stone-300" />
                  No support tickets yet.
                </td>
              </tr>
            ) : (
              tickets.map((t) => (
                <tr key={t.id} className="hover:bg-[#FAF7F2]/60">
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2 font-semibold text-[#1C1917]">
                      <span>{t.subject}</span>
                      {t.unreadByOwner && (
                        <span className="rounded-full bg-[var(--st-accent)] px-2 py-0.5 text-[10px] font-bold tabular-nums text-white">
                          Reply
                        </span>
                      )}
                    </div>
                    <div className="font-mono text-[10px] text-[#57534E]">{t.ticketNumber}</div>
                  </td>
                  <td className="px-4 py-3 capitalize text-[#57534E]">{t.moduleArea}</td>
                  <td className="px-4 py-3">
                    <PriorityPill priority={t.priority} />
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge
                      status={
                        t.status === 'resolved' || t.status === 'closed'
                          ? 'active'
                          : t.status === 'waiting_owner'
                          ? 'past_due'
                          : 'trialing'
                      }
                      label={t.status.replace(/_/g, ' ')}
                    />
                  </td>
                  <td className="px-4 py-3 text-[#57534E]">{formatDateTime(t.lastReplyAt)}</td>
                  <td className="px-4 py-3 text-right">
                    <button
                      type="button"
                      onClick={() => openThread(t.id)}
                      className="rounded-md border border-[#D6CCC0] px-2.5 py-1 font-semibold text-[#1C1917] hover:bg-[#FAF7F2]"
                    >
                      Open Thread
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
        </div>
      </div>

      <RaiseTicketModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(t) => {
          setNotice(`Ticket ${t.ticketNumber} submitted.`);
          loadTickets();
        }}
      />

      {/* Thread Modal */}
      <Modal
        open={threadOpen}
        title={activeTicket ? `${activeTicket.ticketNumber} — ${activeTicket.subject}` : 'Ticket'}
        subtitle={
          activeTicket
            ? `${activeTicket.moduleArea} • ${activeTicket.priority} priority • ${activeTicket.status.replace(/_/g, ' ')}`
            : undefined
        }
        onClose={() => setThreadOpen(false)}
        maxWidth="max-w-2xl"
      >
        {threadLoading ? (
          <p className="py-8 text-center text-xs text-stone-500">Loading thread...</p>
        ) : activeTicket ? (
          <div className="space-y-4">
            <ApiErrorBanner error={threadError} onDismiss={() => setThreadError(null)} />

            <div className="max-h-80 space-y-3 overflow-y-auto pr-1">
              {(activeTicket.messages || []).map((m) => {
                const isAdmin = m.senderType === 'SUPER_ADMIN';
                return (
                  <div
                    key={m.id}
                    className={`rounded-xl border p-3 text-xs ${
                      isAdmin
                        ? 'border-[#BDD9CF] bg-[#EAF4F0] text-[#1C1917]'
                        : 'border-[#E7E0D5] bg-[#FAF7F2] text-[#1C1917]'
                    }`}
                  >
                    <div className="mb-1 flex items-center justify-between text-[10px] font-semibold">
                      <span className={isAdmin ? 'text-[#2F6F5E]' : 'text-[#9A3412]'}>
                        {isAdmin ? 'Platform Owner' : 'You (Studio Owner)'}
                      </span>
                      <span className="font-normal text-[#57534E]">
                        {formatDateTime(m.createdAt)}
                      </span>
                    </div>
                    <p className="whitespace-pre-wrap">{m.body}</p>
                  </div>
                );
              })}
            </div>

            {activeTicket.status !== 'closed' ? (
              <form onSubmit={handleReply} className="space-y-2 border-t border-stone-200 pt-3">
                <textarea
                  rows={3}
                  required
                  value={replyBody}
                  onChange={(e) => setReplyBody(e.target.value)}
                  placeholder="Write a follow-up reply..."
                  className="input-field text-xs"
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => handleToggleStatus('closed')}
                    className="btn-secondary text-xs"
                  >
                    Close Ticket
                  </button>
                  <button
                    type="submit"
                    disabled={replySaving}
                    className="btn-primary text-xs"
                  >
                    <Send className="h-3.5 w-3.5" />
                    {replySaving ? 'Sending...' : 'Send Reply'}
                  </button>
                </div>
              </form>
            ) : (
              <div className="flex items-center justify-between rounded-lg bg-stone-100 px-4 py-3 text-xs">
                <span>This ticket is closed.</span>
                <button
                  type="button"
                  onClick={() => handleToggleStatus('open')}
                  className="btn-secondary text-xs"
                >
                  Reopen Ticket
                </button>
              </div>
            )}
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
