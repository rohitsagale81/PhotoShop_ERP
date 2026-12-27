import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, Clock, X } from 'lucide-react';
import { parseApiError } from '../api/client.js';
import { ApiErrorBanner } from './Feedback.jsx';
import { registerStudioApi } from '../modules/auth/api.js';

const VALID_PLANS = new Set(['basic', 'advanced', 'premium']);

function ApertureMark({ className = 'h-4 w-4' }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d="M4 8V5a1 1 0 0 1 1-1h3" />
      <path d="M16 4h3a1 1 0 0 1 1 1v3" />
      <path d="M20 16v3a1 1 0 0 1-1 1h-3" />
      <path d="M8 20H5a1 1 0 0 1-1-1v-3" />
      <circle cx="12" cy="12" r="4" />
    </svg>
  );
}

/**
 * Editorial "Request Access" modal wired to POST /api/v1/auth/register.
 * Uses CSS variables (`--lp-*`) so it inherits Archival Paper / Darkroom / Lens Slate cleanly.
 */
export function RequestAccessModal({
  open,
  initialPlan = 'basic',
  initialCycle = 'monthly',
  onClose,
  onSubmitted,
}) {
  const safePlan = VALID_PLANS.has(initialPlan) ? initialPlan : 'basic';
  const safeCycle = initialCycle === 'yearly' ? 'yearly' : 'monthly';

  const [form, setForm] = useState({
    studioName: '',
    ownerName: '',
    email: '',
    phoneE164: '',
    city: '',
    password: '',
    requestedPlanCode: safePlan,
    billingCycle: safeCycle,
    notes: '',
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [submitted, setSubmitted] = useState(null);

  // Sync plan/cycle when opened from a pricing card CTA.
  useEffect(() => {
    if (!open) return;
    setForm((prev) => ({
      ...prev,
      requestedPlanCode: VALID_PLANS.has(initialPlan) ? initialPlan : prev.requestedPlanCode,
      billingCycle: initialCycle === 'yearly' ? 'yearly' : initialCycle === 'monthly' ? 'monthly' : prev.billingCycle,
    }));
  }, [open, initialPlan, initialCycle]);

  // Esc key dismissal & body scroll lock while open.
  useEffect(() => {
    if (!open) return undefined;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    function onKeyDown(e) {
      if (e.key === 'Escape') {
        onClose();
      }
    }
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [open, onClose]);

  if (!open) return null;

  function updateField(field) {
    return (e) => setForm((prev) => ({ ...prev, [field]: e.target.value }));
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const payload = {
        studioName: form.studioName.trim(),
        ownerName: form.ownerName.trim(),
        email: form.email.trim(),
        password: form.password,
        requestedPlanCode: form.requestedPlanCode,
        billingCycle: form.billingCycle,
      };
      if (form.phoneE164.trim()) payload.phoneE164 = form.phoneE164.trim();
      if (form.city.trim()) payload.city = form.city.trim();
      if (form.notes.trim()) payload.notes = form.notes.trim();
      const data = await registerStudioApi(payload);
      setSubmitted(data);
      if (onSubmitted) onSubmitted(data);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setSubmitting(false);
    }
  }

  const inputStyle = {
    backgroundColor: 'var(--lp-bg)',
    borderColor: 'var(--lp-rule-strong)',
    color: 'var(--lp-ink)',
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="request-access-title"
      className="fixed inset-0 z-50 flex items-end justify-center p-0 sm:items-center sm:p-6"
      style={{ backgroundColor: 'var(--lp-modal-backdrop)' }}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className="lp-modal-enter relative flex max-h-[92dvh] w-full max-w-xl flex-col overflow-hidden rounded-t-2xl border sm:rounded-xl"
        style={{
          backgroundColor: 'var(--lp-surface)',
          borderColor: 'var(--lp-rule)',
          color: 'var(--lp-ink)',
        }}
      >
        {/* Header */}
        <div
          className="flex shrink-0 items-start justify-between gap-3 border-b px-4 py-3.5 sm:px-6 sm:py-4"
          style={{
            backgroundColor: 'var(--lp-surface)',
            borderColor: 'var(--lp-rule)',
          }}
        >
          <div className="flex items-center gap-3">
            <span
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-white"
              style={{ backgroundColor: 'var(--lp-accent)' }}
            >
              <ApertureMark className="h-4 w-4" />
            </span>
            <div className="leading-tight">
              <h2
                id="request-access-title"
                className="font-serif text-xl font-semibold tracking-tight"
                style={{ color: 'var(--lp-ink)' }}
              >
                {submitted ? 'Request Received' : 'Request Studio Access'}
              </h2>
              <p className="mt-0.5 text-xs" style={{ color: 'var(--lp-ink-muted)' }}>
                {submitted
                  ? 'Pending Platform Owner approval before first login'
                  : 'Single owner login • Reviewed before activation'}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close request access modal"
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg border transition-colors focus-visible:outline-none focus-visible:ring-2 sm:h-9 sm:w-9"
            style={{
              borderColor: 'var(--lp-rule)',
              color: 'var(--lp-ink-muted)',
            }}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div
          className="flex-1 overflow-y-auto px-4 py-4 sm:px-6 sm:py-5"
          style={{ paddingBottom: 'max(1.25rem, env(safe-area-inset-bottom))' }}
        >
          {submitted ? (
            <div className="text-center">
              <div
                className="mx-auto flex h-12 w-12 items-center justify-center rounded-full border"
                style={{
                  backgroundColor: 'var(--lp-proof-soft)',
                  borderColor: 'var(--lp-proof-border)',
                  color: 'var(--lp-proof)',
                }}
              >
                <CheckCircle2 className="h-6 w-6" />
              </div>
              <p className="mt-4 text-sm font-medium" style={{ color: 'var(--lp-ink)' }}>
                Your studio request has been submitted for review.
              </p>
              <p className="mt-1 text-xs leading-relaxed" style={{ color: 'var(--lp-ink-muted)' }}>
                You can sign in once the Platform Owner approves your workspace. No session or
                access token is issued until approval.
              </p>

              <dl
                className="mt-5 space-y-2 rounded-lg border p-4 text-left text-xs"
                style={{
                  backgroundColor: 'var(--lp-bg)',
                  borderColor: 'var(--lp-rule)',
                }}
              >
                <div className="flex items-center gap-2 font-semibold" style={{ color: 'var(--lp-accent-text)' }}>
                  <Clock className="h-3.5 w-3.5" />
                  Status: Pending Approval
                </div>
                <div className="flex justify-between gap-3 pt-1">
                  <dt style={{ color: 'var(--lp-ink-muted)' }}>Studio</dt>
                  <dd className="font-semibold" style={{ color: 'var(--lp-ink)' }}>
                    {submitted.studioName}
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt style={{ color: 'var(--lp-ink-muted)' }}>Email</dt>
                  <dd className="font-mono" style={{ color: 'var(--lp-ink)' }}>
                    {submitted.email}
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt style={{ color: 'var(--lp-ink-muted)' }}>Requested Plan</dt>
                  <dd className="font-semibold capitalize" style={{ color: 'var(--lp-ink)' }}>
                    {submitted.requestedPlanCode} ({submitted.billingCycle})
                  </dd>
                </div>
              </dl>

              <div className="mt-6 flex flex-col gap-2 sm:flex-row">
                <Link
                  to="/login"
                  className="inline-flex flex-1 items-center justify-center rounded-lg px-4 py-2.5 text-xs font-semibold text-white transition-opacity hover:opacity-90"
                  style={{ backgroundColor: 'var(--lp-accent)' }}
                >
                  Go to Studio Login
                </Link>
                <button
                  type="button"
                  onClick={onClose}
                  className="inline-flex flex-1 items-center justify-center rounded-lg border px-4 py-2.5 text-xs font-semibold transition-opacity hover:opacity-80"
                  style={{
                    borderColor: 'var(--lp-rule-strong)',
                    color: 'var(--lp-ink)',
                  }}
                >
                  Continue Reading
                </button>
              </div>
            </div>
          ) : (
            <>
              <ApiErrorBanner error={error} onDismiss={() => setError(null)} />

              <form onSubmit={handleSubmit} className="mt-3 space-y-3.5">
                <div className="grid gap-3.5 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="modal-studioName"
                      className="mb-1 block text-xs font-semibold"
                      style={{ color: 'var(--lp-ink)' }}
                    >
                      Studio Name
                    </label>
                    <input
                      id="modal-studioName"
                      required
                      minLength={2}
                      value={form.studioName}
                      onChange={updateField('studioName')}
                      style={inputStyle}
                      className="block w-full rounded-lg border px-3 py-2 text-base outline-none transition-colors focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15 sm:text-sm"
                      placeholder="Lens Craft Studio"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="modal-ownerName"
                      className="mb-1 block text-xs font-semibold"
                      style={{ color: 'var(--lp-ink)' }}
                    >
                      Owner Name
                    </label>
                    <input
                      id="modal-ownerName"
                      required
                      minLength={2}
                      value={form.ownerName}
                      onChange={updateField('ownerName')}
                      style={inputStyle}
                      className="block w-full rounded-lg border px-3 py-2 text-base outline-none transition-colors focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15 sm:text-sm"
                      placeholder="Rohit Sharma"
                    />
                  </div>
                </div>

                <div className="grid gap-3.5 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="modal-email"
                      className="mb-1 block text-xs font-semibold"
                      style={{ color: 'var(--lp-ink)' }}
                    >
                      Email Address
                    </label>
                    <input
                      id="modal-email"
                      type="email"
                      required
                      value={form.email}
                      onChange={updateField('email')}
                      style={inputStyle}
                      className="block w-full rounded-lg border px-3 py-2 text-base outline-none transition-colors focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15 sm:text-sm"
                      placeholder="owner@yourstudio.in"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="modal-phone"
                      className="mb-1 block text-xs font-semibold"
                      style={{ color: 'var(--lp-ink)' }}
                    >
                      Mobile (E.164)
                    </label>
                    <input
                      id="modal-phone"
                      type="tel"
                      required
                      pattern="^\+[1-9]\d{7,14}$"
                      value={form.phoneE164}
                      onChange={updateField('phoneE164')}
                      style={inputStyle}
                      className="block w-full rounded-lg border px-3 py-2 font-mono text-base outline-none transition-colors focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15 sm:text-sm"
                      placeholder="+919876543210"
                    />
                  </div>
                </div>

                <div className="grid gap-3.5 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="modal-city"
                      className="mb-1 block text-xs font-semibold"
                      style={{ color: 'var(--lp-ink)' }}
                    >
                      City
                    </label>
                    <input
                      id="modal-city"
                      required
                      maxLength={100}
                      value={form.city}
                      onChange={updateField('city')}
                      style={inputStyle}
                      className="block w-full rounded-lg border px-3 py-2 text-base outline-none transition-colors focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15 sm:text-sm"
                      placeholder="Pune"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="modal-password"
                      className="mb-1 block text-xs font-semibold"
                      style={{ color: 'var(--lp-ink)' }}
                    >
                      Password (min 10 chars)
                    </label>
                    <input
                      id="modal-password"
                      type="password"
                      required
                      minLength={10}
                      value={form.password}
                      onChange={updateField('password')}
                      style={inputStyle}
                      className="block w-full rounded-lg border px-3 py-2 text-base outline-none transition-colors focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15 sm:text-sm"
                      placeholder="Create a strong password"
                    />
                  </div>
                </div>

                <div className="grid gap-3.5 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="modal-plan"
                      className="mb-1 block text-xs font-semibold"
                      style={{ color: 'var(--lp-ink)' }}
                    >
                      Requested Plan
                    </label>
                    <select
                      id="modal-plan"
                      value={form.requestedPlanCode}
                      onChange={updateField('requestedPlanCode')}
                      style={inputStyle}
                      className="block w-full rounded-lg border px-3 py-2 text-base outline-none transition-colors focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15 sm:text-sm"
                    >
                      <option value="basic">Basic — ₹499/mo</option>
                      <option value="advanced">Advanced — ₹999/mo</option>
                      <option value="premium">Premium — ₹1,999/mo</option>
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor="modal-cycle"
                      className="mb-1 block text-xs font-semibold"
                      style={{ color: 'var(--lp-ink)' }}
                    >
                      Billing Cycle
                    </label>
                    <select
                      id="modal-cycle"
                      value={form.billingCycle}
                      onChange={updateField('billingCycle')}
                      style={inputStyle}
                      className="block w-full rounded-lg border px-3 py-2 text-base outline-none transition-colors focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15 sm:text-sm"
                    >
                      <option value="monthly">Monthly</option>
                      <option value="yearly">Yearly (2 mo free)</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="modal-notes"
                    className="mb-1 block text-xs font-semibold"
                    style={{ color: 'var(--lp-ink)' }}
                  >
                    Studio Notes (optional)
                  </label>
                  <textarea
                    id="modal-notes"
                    rows={2}
                    maxLength={1000}
                    value={form.notes}
                    onChange={updateField('notes')}
                    style={inputStyle}
                    className="block w-full rounded-lg border px-3 py-2 text-xs outline-none transition-colors focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15"
                    placeholder="Weddings, portraits, passport prints, studio size..."
                  />
                </div>

                <div className="flex flex-col gap-2 pt-1 sm:flex-row sm:items-center sm:justify-between">
                  <Link
                    to="/register"
                    className="text-[11px] underline underline-offset-4"
                    style={{ color: 'var(--lp-ink-muted)' }}
                  >
                    Open full registration page →
                  </Link>
                  <button
                    type="submit"
                    disabled={submitting}
                    className="inline-flex items-center justify-center rounded-lg px-5 py-2.5 text-sm font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-50"
                    style={{ backgroundColor: 'var(--lp-accent)' }}
                  >
                    {submitting ? 'Submitting...' : 'Submit Access Request'}
                  </button>
                </div>
              </form>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
