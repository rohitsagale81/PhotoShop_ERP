import React, { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Aperture, ArrowLeft, Ban, Camera, Clock, FileCheck2, Printer, ShieldCheck } from 'lucide-react';
import { parseApiError } from '../../../api/client.js';
import { ApiErrorBanner } from '../../../components/Feedback.jsx';
import { useAuth } from '../AuthContext.jsx';

const STUDIO_HIGHLIGHTS = [
  {
    icon: Camera,
    title: 'Shoots & Delivery Orders',
    detail: 'Keep event bookings separate from passport print & framing execution.',
  },
  {
    icon: Printer,
    title: 'A4, 80mm & 58mm Slips',
    detail: 'Issue locked April–March FY GST invoices and crisp thermal counter slips.',
  },
  {
    icon: FileCheck2,
    title: 'Cashbook & Studio Expenses',
    detail: 'Track Cash/UPI/Bank receipts against printing, album, and gear bills.',
  },
];

export function LoginPage() {
  const { loginStudio } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const destination = location.state?.from?.pathname || '/dashboard';

  async function handleSubmit(e) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await loginStudio({ email: email.trim(), password });
      navigate(destination, { replace: true });
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setSubmitting(false);
    }
  }

  const isPending = error?.code === 'REGISTRATION_PENDING';
  const isRejected = error?.code === 'REGISTRATION_REJECTED';

  return (
    <div className="flex min-h-screen bg-[#F6F5F1] text-[#18181B]">
      {/* Left Warm Editorial Darkroom Panel (Desktop) */}
      <aside className="relative hidden w-[44%] flex-col justify-between overflow-hidden bg-[#18181B] p-12 text-[#F6F5F1] lg:flex">
        <div className="flex items-center justify-between">
          <Link to="/" className="inline-flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#B45309] text-white ring-1 ring-[#F59E0B]/35">
              <Aperture className="h-5 w-5" />
            </span>
            <span className="leading-tight">
              <span className="block text-sm font-bold tracking-tight text-white">
                PhotoStudio ERP
              </span>
              <span className="block text-[11px] text-zinc-400">Studio Owner Desk</span>
            </span>
          </Link>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#2F6F5E]/60 bg-[#2F6F5E]/15 px-3 py-1 text-[11px] font-medium text-[#9ED3C3]">
            <ShieldCheck className="h-3.5 w-3.5" />
            Approval-Gated
          </span>
        </div>

        <div className="max-w-md space-y-6">
          <div>
            <p className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#F59E0B]">
              Photography Studio Operations
            </p>
            <h2 className="mt-3 font-serif text-4xl font-semibold leading-[1.14] tracking-tight text-white">
              From event bookings to counter prints, in one calm desk.
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-zinc-400">
              Sign in with your approved owner account to manage shoots, orders, locked tax
              invoices, studio expenses, and daily collections.
            </p>
          </div>

          <div className="space-y-4 border-t border-zinc-800 pt-6">
            {STUDIO_HIGHLIGHTS.map(({ icon: Icon, title, detail }) => (
              <div key={title} className="flex items-start gap-3">
                <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-zinc-800 bg-zinc-900 text-[#F59E0B]">
                  <Icon className="h-4 w-4" />
                </span>
                <div>
                  <p className="text-xs font-semibold text-zinc-100">{title}</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-zinc-400">{detail}</p>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="flex items-center justify-between border-t border-zinc-800 pt-5 text-[11px] text-zinc-500">
          <span>India-first • INR, GST &amp; April–March FY</span>
          <span>Single owner login</span>
        </div>
      </aside>

      {/* Right Daylight-Paper Sign-In Form */}
      <main className="flex flex-1 flex-col items-center justify-center px-4 py-12 sm:px-8">
        <div className="w-full max-w-md">
          <div className="mb-6 flex items-center justify-between">
            <Link
              to="/"
              className="inline-flex items-center gap-1.5 text-xs font-medium text-[#52525B] transition-colors hover:text-[#18181B]"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Home
            </Link>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#E4E2DC] bg-white px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-[#92400E] lg:hidden">
              Studio Portal
            </span>
          </div>

          <div className="rounded-2xl border border-[#E4E2DC] bg-white p-8 shadow-[0_12px_32px_-20px_rgba(24,24,27,0.16)]">
            <div className="mb-6 flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#B45309] text-white shadow-sm">
                <Camera className="h-5 w-5" />
              </div>
              <div>
                <h1 className="font-serif text-2xl font-semibold tracking-tight text-[#18181B]">
                  Studio Owner Sign In
                </h1>
                <p className="text-xs text-[#52525B]">
                  Access your studio bookings, invoices &amp; cashbook
                </p>
              </div>
            </div>

            {isPending ? (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950"
              >
                <Clock className="mt-0.5 h-4 w-4 shrink-0 text-[#B45309]" />
                <div>
                  <p className="font-semibold">Approval Pending</p>
                  <p className="mt-0.5 text-xs leading-relaxed">{error.message}</p>
                </div>
              </div>
            ) : isRejected ? (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-900"
              >
                <Ban className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" />
                <div>
                  <p className="font-semibold">Registration Request Rejected</p>
                  <p className="mt-0.5 text-xs leading-relaxed">{error.message}</p>
                </div>
              </div>
            ) : (
              <ApiErrorBanner error={error} onDismiss={() => setError(null)} />
            )}

            <form onSubmit={handleSubmit} className="mt-5 space-y-4">
              <div>
                <label htmlFor="email" className="mb-1.5 block text-xs font-semibold text-[#18181B]">
                  Studio Email Address
                </label>
                <input
                  id="email"
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="block w-full rounded-lg border border-[#D4D1C9] bg-[#FAF9F6] px-3.5 py-2.5 text-sm text-[#18181B] placeholder-[#71717A] transition-colors focus:border-[#B45309] focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#B45309]/20"
                  placeholder="owner@yourstudio.in"
                />
              </div>

              <div>
                <label
                  htmlFor="password"
                  className="mb-1.5 block text-xs font-semibold text-[#18181B]"
                >
                  Password
                </label>
                <input
                  id="password"
                  type="password"
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="block w-full rounded-lg border border-[#D4D1C9] bg-[#FAF9F6] px-3.5 py-2.5 text-sm text-[#18181B] placeholder-[#71717A] transition-colors focus:border-[#B45309] focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#B45309]/20"
                  placeholder="Enter password"
                />
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="inline-flex w-full items-center justify-center rounded-lg bg-[#B45309] px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-[#92400E] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#B45309]/40 focus-visible:ring-offset-2 disabled:opacity-50"
              >
                {submitting ? 'Signing in...' : 'Sign In to Studio'}
              </button>
            </form>

            <div className="mt-6 border-t border-[#ECEAE4] pt-4 text-center text-xs text-[#52525B]">
              New photography studio?{' '}
              <Link
                to="/register"
                className="font-semibold text-[#92400E] underline decoration-[#F59E0B]/50 underline-offset-4 hover:text-[#78350F]"
              >
                Request studio access
              </Link>
            </div>
          </div>

          <p className="mt-5 text-center text-[11px] text-[#71717A]">
            Protected by Argon2id hashing, EdDSA JWT &amp; rotated HttpOnly sessions.
          </p>
        </div>
      </main>
    </div>
  );
}
