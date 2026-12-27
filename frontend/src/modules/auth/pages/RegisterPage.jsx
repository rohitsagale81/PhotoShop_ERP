import React, { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Camera, CheckCircle2, Clock } from 'lucide-react';
import { parseApiError } from '../../../api/client.js';
import { ApiErrorBanner } from '../../../components/Feedback.jsx';
import { registerStudioApi } from '../api.js';

const VALID_PLANS = new Set(['basic', 'advanced', 'premium']);

export function RegisterPage() {
  const [searchParams] = useSearchParams();
  const initialPlanParam = (searchParams.get('plan') || 'basic').toLowerCase();
  const initialPlan = VALID_PLANS.has(initialPlanParam) ? initialPlanParam : 'basic';
  const initialCycleParam = (searchParams.get('cycle') || 'monthly').toLowerCase();
  const initialCycle = initialCycleParam === 'yearly' ? 'yearly' : 'monthly';

  const [form, setForm] = useState({
    studioName: '',
    ownerName: '',
    email: '',
    phoneE164: '',
    city: '',
    password: '',
    requestedPlanCode: initialPlan,
    billingCycle: initialCycle,
    notes: '',
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [submitted, setSubmitted] = useState(null);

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
      if (form.phoneE164.trim()) {
        payload.phoneE164 = form.phoneE164.trim();
      }
      if (form.city.trim()) {
        payload.city = form.city.trim();
      }
      if (form.notes.trim()) {
        payload.notes = form.notes.trim();
      }
      const data = await registerStudioApi(payload);
      setSubmitted(data);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setSubmitting(false);
    }
  }

  if (submitted) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-900 px-4 py-12">
        <div className="w-full max-w-md rounded-2xl bg-white p-8 text-center shadow-xl">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-700">
            <CheckCircle2 className="h-7 w-7" />
          </div>
          <h1 className="mt-4 text-xl font-bold text-slate-900">Request Submitted!</h1>
          <p className="mt-2 text-sm text-slate-600">
            You can log in once the Platform Owner approves your studio.
          </p>

          <div className="mt-5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-left text-xs text-amber-950">
            <div className="flex items-center gap-2 font-semibold">
              <Clock className="h-4 w-4 text-amber-700" />
              Status: Pending Platform Owner Approval
            </div>
            <dl className="mt-3 space-y-1.5">
              <div className="flex justify-between">
                <dt className="text-amber-800">Studio</dt>
                <dd className="font-semibold">{submitted.studioName}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-amber-800">Email</dt>
                <dd className="font-mono">{submitted.email}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-amber-800">Requested Plan</dt>
                <dd className="capitalize font-semibold">
                  {submitted.requestedPlanCode} ({submitted.billingCycle})
                </dd>
              </div>
            </dl>
          </div>

          <div className="mt-6 flex flex-col gap-2">
            <Link to="/login" className="btn-primary w-full py-2.5 text-sm">
              Go to Studio Owner Login
            </Link>
            <Link to="/" className="btn-secondary w-full py-2 text-xs">
              Back to Home
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-900 px-4 py-12">
      <div className="w-full max-w-lg rounded-2xl bg-white p-8 shadow-xl">
        <div className="mb-6 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-600 text-white">
              <Camera className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-slate-900">Request Studio Access</h1>
              <p className="text-xs text-slate-500">
                Single owner workspace • Activated after Platform Owner approval
              </p>
            </div>
          </div>
          <Link to="/" className="text-xs font-medium text-slate-500 hover:text-slate-800">
            ← Home
          </Link>
        </div>

        <ApiErrorBanner error={error} onDismiss={() => setError(null)} />

        <form onSubmit={handleSubmit} className="mt-5 space-y-3.5">
          <div className="grid gap-3.5 sm:grid-cols-2">
            <div>
              <label
                htmlFor="studioName"
                className="mb-1 block text-xs font-semibold text-slate-700"
              >
                Studio Name
              </label>
              <input
                id="studioName"
                required
                minLength={2}
                value={form.studioName}
                onChange={updateField('studioName')}
                className="input-field"
                placeholder="Lens Craft Studio"
              />
            </div>

            <div>
              <label htmlFor="ownerName" className="mb-1 block text-xs font-semibold text-slate-700">
                Owner Name
              </label>
              <input
                id="ownerName"
                required
                minLength={2}
                value={form.ownerName}
                onChange={updateField('ownerName')}
                className="input-field"
                placeholder="Rohit Sharma"
              />
            </div>
          </div>

          <div className="grid gap-3.5 sm:grid-cols-2">
            <div>
              <label htmlFor="regEmail" className="mb-1 block text-xs font-semibold text-slate-700">
                Email Address
              </label>
              <input
                id="regEmail"
                type="email"
                required
                value={form.email}
                onChange={updateField('email')}
                className="input-field"
                placeholder="owner@yourstudio.in"
              />
            </div>

            <div>
              <label htmlFor="phoneE164" className="mb-1 block text-xs font-semibold text-slate-700">
                Mobile Number (E.164)
              </label>
              <input
                id="phoneE164"
                type="tel"
                required
                pattern="^\+[1-9]\d{7,14}$"
                value={form.phoneE164}
                onChange={updateField('phoneE164')}
                className="input-field"
                placeholder="+919876543210"
              />
            </div>
          </div>

          <div className="grid gap-3.5 sm:grid-cols-2">
            <div>
              <label htmlFor="city" className="mb-1 block text-xs font-semibold text-slate-700">
                City
              </label>
              <input
                id="city"
                required
                maxLength={100}
                value={form.city}
                onChange={updateField('city')}
                className="input-field"
                placeholder="Pune"
              />
            </div>

            <div>
              <label
                htmlFor="regPassword"
                className="mb-1 block text-xs font-semibold text-slate-700"
              >
                Password (min 10 chars)
              </label>
              <input
                id="regPassword"
                type="password"
                required
                minLength={10}
                value={form.password}
                onChange={updateField('password')}
                className="input-field"
                placeholder="Create a strong password"
              />
            </div>
          </div>

          <div className="grid gap-3.5 sm:grid-cols-2">
            <div>
              <label
                htmlFor="requestedPlanCode"
                className="mb-1 block text-xs font-semibold text-slate-700"
              >
                Requested Plan
              </label>
              <select
                id="requestedPlanCode"
                value={form.requestedPlanCode}
                onChange={updateField('requestedPlanCode')}
                className="input-field"
              >
                <option value="basic">Basic</option>
                <option value="advanced">Advanced</option>
                <option value="premium">Premium</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="billingCycle"
                className="mb-1 block text-xs font-semibold text-slate-700"
              >
                Billing Cycle
              </label>
              <select
                id="billingCycle"
                value={form.billingCycle}
                onChange={updateField('billingCycle')}
                className="input-field"
              >
                <option value="monthly">Monthly</option>
                <option value="yearly">Yearly</option>
              </select>
            </div>
          </div>

          <div>
            <label htmlFor="regNotes" className="mb-1 block text-xs font-semibold text-slate-700">
              Notes (optional)
            </label>
            <textarea
              id="regNotes"
              rows={2}
              maxLength={1000}
              value={form.notes}
              onChange={updateField('notes')}
              className="input-field text-xs"
              placeholder="Tell us about your studio (e.g., weddings, portraits, passport prints)..."
            />
          </div>

          <button type="submit" disabled={submitting} className="btn-primary mt-2 w-full py-2.5">
            {submitting ? 'Submitting request...' : 'Submit Access Request'}
          </button>
        </form>

        <p className="mt-6 border-t border-slate-100 pt-4 text-center text-xs text-slate-600">
          Already approved?{' '}
          <Link to="/login" className="font-semibold text-brand-600 hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
