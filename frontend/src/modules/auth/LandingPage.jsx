import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BarChart3,
  Briefcase,
  CalendarDays,
  Check,
  Cookie,
  Database,
  FileText,
  Hash,
  History,
  KeyRound,
  LayoutDashboard,
  LifeBuoy,
  Lock,
  Menu,
  Minus,
  Package,
  Printer,
  Receipt,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Users,
  Wallet,
  X,
} from 'lucide-react';
import { LandingChatbot } from '../../components/LandingChatbot.jsx';
import { RequestAccessModal } from '../../components/RequestAccessModal.jsx';
import { useAuth } from './AuthContext.jsx';

const REQUEST_MODAL_SESSION_KEY = 'photostudio_request_modal_seen';
const AUTO_OPEN_DELAY_MS = 20000;

const MOCKUP_TABS = [
  { key: 'dashboard', label: 'Dashboard' },
  { key: 'bookings', label: 'Bookings' },
  { key: 'invoice', label: 'GST Invoice' },
];

const WORKFLOW_STEPS = [
  {
    step: '01',
    title: 'Request & Verify',
    detail:
      'Submit your studio signup request in under a minute. Workspaces stay pending until approved before first login.',
  },
  {
    step: '02',
    title: 'Book Shoots & Deliver Orders',
    detail:
      'Separate future wedding/portrait bookings (with soft overlap flags) from counter delivery orders like passport photos and frames.',
  },
  {
    step: '03',
    title: 'Print, Settle & Reconcile',
    detail:
      'Issue locked April–March FY GST invoices in A4 or thermal formats, record Cash/UPI/Bank receipts, track expenses, and balance the daily cashbook.',
  },
];

const MVP_MODULES = [
  {
    num: '01',
    icon: LayoutDashboard,
    title: 'Dashboard',
    description:
      'Today, Yesterday, and Last 7 Days sales selector, MTD expenses, estimated profit, pending dues, and 7-day shoot follow-ups.',
  },
  {
    num: '02',
    icon: Users,
    title: 'Customers',
    description:
      'Client directory with duplicate checks, linked booking/order/invoice ledger, and one-click WhatsApp reminder links.',
  },
  {
    num: '03',
    icon: Briefcase,
    title: 'Services',
    description:
      'Portrait, wedding, print, and framing packages with exact integer-paise pricing, HSN/SAC codes, and GST rates.',
  },
  {
    num: '04',
    icon: CalendarDays,
    title: 'Bookings',
    description:
      'Multi-item future shoot scheduling, advance vs balance tracking, reschedule flows, and non-blocking overlap warnings.',
  },
  {
    num: '05',
    icon: Package,
    title: 'Orders',
    description:
      'Counter execution separate from event bookings — progress from New through In Progress, Ready, and Delivered.',
  },
  {
    num: '06',
    icon: FileText,
    title: 'Invoices & Thermal Print',
    description:
      'CGST/SGST/IGST math, locked April–March FY numbers, voids, credit notes, A4/80mm/58mm preview, and safe PDF export.',
  },
  {
    num: '07',
    icon: Wallet,
    title: 'Payments',
    description:
      'Log advances, partial, and full settlements across Cash/UPI/Card/Bank with daily cashbook reconciliation and refunds.',
  },
  {
    num: '08',
    icon: Receipt,
    title: 'Expenses',
    description:
      'Track gear purchases, album printing, rent, power, and travel with safe non-SVG bill metadata and profit estimates.',
  },
  {
    num: '09',
    icon: LifeBuoy,
    title: 'Support Tickets',
    description:
      'In-app issue desk allowing approved Studio Owners to raise tickets, reply in threads, and track resolution status.',
  },
  {
    num: '10',
    icon: History,
    title: 'Audit Activity',
    description:
      'Tenant-scoped, redacted activity timeline across bookings, orders, invoices, payments, settings, and auth events.',
  },
  {
    num: '11',
    icon: BarChart3,
    title: 'Reports',
    description:
      'Revenue series, overdue reports, daily cashbook register, tier-gated customer/service reports, and formula-safe CSV export.',
  },
  {
    num: '12',
    icon: Sparkles,
    title: 'Subscriptions',
    description:
      'Current plan, monthly quota usage, grace-period transparency, renewal requests, and SaaS billing separate from studio billing.',
  },
];

const SECURITY_PILLARS = [
  {
    icon: Database,
    title: 'MySQL Tenant Isolation',
    detail:
      'tenant_id on every studio table, composite (tenant_id, id) InnoDB FKs, and fail-closed ORM query guards.',
  },
  {
    icon: KeyRound,
    title: 'Argon2id + EdDSA JWT',
    detail:
      'Memory-hard Argon2id hashes paired with asymmetric Ed25519 JWTs separated across studio and admin audiences.',
  },
  {
    icon: Cookie,
    title: 'Rotated HttpOnly Cookies',
    detail:
      'In-memory access tokens backed by HttpOnly refresh cookies, CSRF double-submit headers, and reuse revocation.',
  },
  {
    icon: ShieldAlert,
    title: '3-Strike Lockout & Alerts',
    detail:
      'Atomic 3-attempt login lockout (423 LOCKED) with progressive backoff, tiered rate limiting, and admin security alerts.',
  },
  {
    icon: Lock,
    title: 'Backend Entitlements',
    detail:
      'Plan features, atomic monthly quotas (SELECT ... FOR UPDATE), and read-only grace periods enforced server-side.',
  },
];

const PLAN_OPTIONS = [
  {
    code: 'basic',
    name: 'Basic',
    subtitle: 'Starter',
    description: 'Core billing, bookings, orders, expenses, and support desk for solo studios.',
    monthlyPrice: '₹499',
    yearlyPrice: '₹4,990',
    featured: false,
    quotas: [
      { label: 'Single Studio Owner login', value: 'Included' },
      { label: 'Expenses & Support Desk', value: true },
      { label: 'A4 tax invoice preview', value: true },
      { label: '58mm & 80mm thermal receipts', value: false },
      { label: 'PDF download', value: false },
      { label: 'Customer & service reports', value: false },
      { label: 'CSV export & custom branding', value: false },
    ],
  },
  {
    code: 'advanced',
    name: 'Advanced',
    subtitle: 'Growth',
    description: 'Thermal counter slips, PDF invoices, and deeper studio analytics.',
    monthlyPrice: '₹999',
    yearlyPrice: '₹9,990',
    featured: true,
    quotas: [
      { label: 'Single Studio Owner login', value: 'Included' },
      { label: 'Expenses & Support Desk', value: true },
      { label: 'A4 tax invoice preview', value: true },
      { label: '58mm & 80mm thermal receipts', value: true },
      { label: 'PDF download', value: true },
      { label: 'Customer & service reports', value: true },
      { label: 'CSV export & custom branding', value: false },
    ],
  },
  {
    code: 'premium',
    name: 'Premium',
    subtitle: 'Pro Studio',
    description: 'Full print suite, CSV exports, and logo / UPI QR branding metadata.',
    monthlyPrice: '₹1,999',
    yearlyPrice: '₹19,990',
    featured: false,
    quotas: [
      { label: 'Single Studio Owner login', value: 'Included' },
      { label: 'Expenses & Support Desk', value: true },
      { label: 'A4 tax invoice preview', value: true },
      { label: '58mm & 80mm thermal receipts', value: true },
      { label: 'PDF download', value: true },
      { label: 'Customer & service reports', value: true },
      { label: 'CSV export & custom branding', value: true },
    ],
  },
];

function hasSeenRequestModal() {
  try {
    return window.sessionStorage.getItem(REQUEST_MODAL_SESSION_KEY) === '1';
  } catch {
    return false;
  }
}

function markRequestModalSeen() {
  try {
    window.sessionStorage.setItem(REQUEST_MODAL_SESSION_KEY, '1');
  } catch {
    // Ignore storage errors safely.
  }
}

function ApertureMark({ className = 'h-4 w-4' }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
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

function LaptopShowcase() {
  const [tab, setTab] = useState('dashboard');

  return (
    <div className="relative mx-auto mt-14 w-full max-w-4xl">
      {/* Subtle radial electric royal blue glow behind laptop */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -inset-x-6 -top-10 bottom-2 rounded-full opacity-90"
        style={{
          background:
            'radial-gradient(58% 52% at 50% 50%, rgba(37, 99, 235, 0.34), rgba(29, 78, 216, 0.14) 48%, transparent 78%)',
        }}
      />

      {/* Floating Callout Card 1 — Left (Desktop) */}
      <div
        className="lp-shutter-reveal lp-frame-delay-2 absolute -left-8 top-12 z-20 hidden w-56 rounded-xl border border-slate-200 bg-white p-3.5 text-left shadow-[0_20px_45px_-18px_rgba(11,16,32,0.45)] lg:block"
      >
        <div className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-full" style={{ backgroundColor: 'var(--lp-proof)' }} />
          <span className="text-[11px] font-bold text-slate-900">GST Invoice · A4 &amp; 80mm</span>
        </div>
        <p className="mt-1.5 font-mono text-[11px] font-semibold text-slate-800">
          INV/2026-27/0042
        </p>
        <p className="mt-0.5 text-[10px] text-slate-500">
          CGST/SGST locked · ₹45,000.00
        </p>
      </div>

      {/* Floating Callout Card 2 — Right Top (Desktop) */}
      <div
        className="lp-shutter-reveal lp-frame-delay-3 absolute -right-8 top-24 z-20 hidden w-56 rounded-xl border border-slate-200 bg-white p-3.5 text-left shadow-[0_20px_45px_-18px_rgba(11,16,32,0.45)] lg:block"
      >
        <div className="flex items-center gap-2">
          <span className="h-2 w-2 rounded-full" style={{ backgroundColor: 'var(--lp-amber)' }} />
          <span className="text-[11px] font-bold text-slate-900">Pending Dues &amp; UPI</span>
        </div>
        <p className="mt-1.5 text-sm font-bold tabular-nums text-slate-900">₹16,400.00</p>
        <p className="mt-0.5 text-[10px] text-slate-500">
          3 open · WhatsApp reminder ready
        </p>
      </div>

      {/* Floating Callout Card 3 — Bottom Left (Desktop) */}
      <div
        className="lp-shutter-reveal lp-frame-delay-3 absolute -left-4 bottom-12 z-20 hidden w-60 rounded-xl border border-blue-500/30 bg-[#0E1630] p-3 text-left text-white shadow-[0_20px_45px_-18px_rgba(0,0,0,0.6)] lg:block"
      >
        <div className="flex items-center gap-2.5">
          <span
            className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg"
            style={{ backgroundColor: 'rgba(5, 150, 105, 0.2)', color: '#34D399' }}
          >
            <ShieldCheck className="h-4 w-4" />
          </span>
          <div className="leading-tight">
            <p className="text-[11px] font-bold text-white">Approval-Gated Onboarding</p>
            <p className="text-[10px] text-slate-400">Reviewed before first login</p>
          </div>
        </div>
      </div>

      {/* Realistic Laptop Frame */}
      <div className="lp-shutter-reveal lp-frame-delay-1 relative z-10 mx-auto max-w-3xl">
        {/* Screen Lid / Bezel */}
        <div className="rounded-t-2xl border border-slate-700/80 bg-[#111827] p-2.5 pb-3 shadow-[0_32px_80px_-24px_rgba(0,0,0,0.72)] sm:p-3.5 sm:pb-4">
          {/* Webcam dot */}
          <div className="mb-2 flex justify-center">
            <span className="h-1.5 w-1.5 rounded-full bg-slate-600" />
          </div>

          {/* Inner Crisp Light App Screen */}
          <div className="overflow-hidden rounded-lg border border-slate-200 bg-[#F8FAFC] text-left text-slate-900">
            {/* App Top Bar */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white px-3.5 py-2.5 sm:px-5">
              <div className="flex items-center gap-2">
                <span className="flex h-6 w-6 items-center justify-center rounded-md bg-[#2563EB] text-white">
                  <ApertureMark className="h-3.5 w-3.5" />
                </span>
                <div className="leading-tight">
                  <p className="text-[11px] font-bold text-slate-900">Kala Chitra Studio</p>
                  <p className="text-[9px] text-slate-500">Pune · FY 2026-27</p>
                </div>
              </div>

              <div className="inline-flex rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-[10px]">
                {MOCKUP_TABS.map((t) => (
                  <button
                    key={t.key}
                    type="button"
                    onClick={() => setTab(t.key)}
                    className={`rounded-md px-2.5 py-1 font-semibold transition-colors ${
                      tab === t.key
                        ? 'bg-[#2563EB] text-white shadow-sm'
                        : 'text-slate-600 hover:text-slate-900'
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Mockup Screen Body */}
            <div className="min-h-[250px] p-3.5 sm:min-h-[280px] sm:p-5">
              {tab === 'dashboard' && (
                <div className="space-y-4">
                  <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 sm:gap-3">
                    <div className="rounded-lg border border-slate-200 bg-white p-3">
                      <p className="text-[9px] font-semibold uppercase tracking-wide text-slate-500">
                        MTD Revenue
                      </p>
                      <p className="mt-1 text-sm font-bold tabular-nums text-slate-900 sm:text-base">
                        ₹1,48,500
                      </p>
                      <p className="mt-0.5 text-[9px] font-semibold text-emerald-600">
                        +14.2% vs last mo
                      </p>
                    </div>
                    <div className="rounded-lg border border-slate-200 bg-white p-3">
                      <p className="text-[9px] font-semibold uppercase tracking-wide text-slate-500">
                        Est. Profit
                      </p>
                      <p className="mt-1 text-sm font-bold tabular-nums text-emerald-700 sm:text-base">
                        ₹1,06,200
                      </p>
                      <p className="mt-0.5 text-[9px] text-slate-500">Exp: ₹42,300</p>
                    </div>
                    <div className="rounded-lg border border-slate-200 bg-white p-3">
                      <p className="text-[9px] font-semibold uppercase tracking-wide text-slate-500">
                        Pending Dues
                      </p>
                      <p className="mt-1 text-sm font-bold tabular-nums text-amber-600 sm:text-base">
                        ₹16,400
                      </p>
                      <p className="mt-0.5 text-[9px] text-slate-500">3 invoices open</p>
                    </div>
                    <div className="rounded-lg border border-slate-200 bg-white p-3">
                      <p className="text-[9px] font-semibold uppercase tracking-wide text-slate-500">
                        Active Orders
                      </p>
                      <p className="mt-1 text-sm font-bold tabular-nums text-[#2563EB] sm:text-base">
                        12
                      </p>
                      <p className="mt-0.5 text-[9px] text-slate-500">4 ready for pickup</p>
                    </div>
                  </div>

                  {/* Mini Bar Visualization */}
                  <div className="rounded-lg border border-slate-200 bg-white p-3.5">
                    <div className="mb-3 flex items-center justify-between">
                      <p className="text-[11px] font-bold text-slate-900">
                        7-Day Collections vs Expenses
                      </p>
                      <div className="flex items-center gap-3 text-[9px] text-slate-500">
                        <span className="inline-flex items-center gap-1">
                          <span className="h-2 w-2 rounded-sm bg-[#2563EB]" />
                          Collections
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <span className="h-2 w-2 rounded-sm bg-amber-500" />
                          Expenses
                        </span>
                      </div>
                    </div>
                    <div className="grid h-24 grid-cols-7 items-end gap-2 px-1">
                      {[
                        [62, 22, 'Mon'],
                        [48, 18, 'Tue'],
                        [82, 30, 'Wed'],
                        [58, 25, 'Thu'],
                        [95, 28, 'Fri'],
                        [88, 34, 'Sat'],
                        [70, 20, 'Sun'],
                      ].map(([rev, exp, day]) => (
                        <div key={day} className="flex h-full flex-col items-center justify-end gap-1">
                          <div className="flex h-full w-full items-end justify-center gap-1">
                            <span
                              className="w-2.5 rounded-t bg-[#2563EB] sm:w-3.5"
                              style={{ height: `${rev}%` }}
                            />
                            <span
                              className="w-2.5 rounded-t bg-amber-500/85 sm:w-3.5"
                              style={{ height: `${exp}%` }}
                            />
                          </div>
                          <span className="text-[9px] text-slate-500">{day}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              )}

              {tab === 'bookings' && (
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between">
                    <p className="text-xs font-bold text-slate-900">Upcoming 7-Day Shoots</p>
                    <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                      Overlap checks active
                    </span>
                  </div>
                  {[
                    {
                      title: 'Deshmukh Wedding Coverage',
                      date: '29 Dec · 09:00 AM',
                      advance: '₹25,000 paid',
                      status: 'Confirmed',
                      cls: 'bg-emerald-50 text-emerald-700 border-emerald-200',
                    },
                    {
                      title: 'Kulkarni Pre-Wedding Shoot',
                      date: '31 Dec · 04:30 PM',
                      advance: '₹8,000 paid',
                      status: 'Rescheduled',
                      cls: 'bg-amber-50 text-amber-700 border-amber-200',
                    },
                    {
                      title: 'Patil Family Portrait Session',
                      date: '02 Jan · 11:00 AM',
                      advance: 'Balance ₹3,500',
                      status: 'Pending',
                      cls: 'bg-blue-50 text-[#1D4ED8] border-blue-200',
                    },
                  ].map((item) => (
                    <div
                      key={item.title}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3.5 py-3 text-xs"
                    >
                      <div>
                        <p className="font-semibold text-slate-900">{item.title}</p>
                        <p className="text-[10px] text-slate-500">
                          {item.date} · {item.advance}
                        </p>
                      </div>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${item.cls}`}
                      >
                        {item.status}
                      </span>
                    </div>
                  ))}
                </div>
              )}

              {tab === 'invoice' && (
                <div className="grid gap-3 sm:grid-cols-5">
                  <div className="rounded-lg border border-slate-200 bg-white p-3.5 text-[11px] sm:col-span-3">
                    <div className="flex items-start justify-between border-b border-slate-200 pb-2.5">
                      <div>
                        <p className="font-mono text-[9px] font-bold uppercase text-[#1D4ED8]">
                          Tax Invoice · A4 Preview
                        </p>
                        <p className="text-sm font-bold text-slate-900">Kala Chitra Studio</p>
                        <p className="font-mono text-[9px] text-slate-500">GSTIN: 27ABCDE1234F1Z5</p>
                      </div>
                      <div className="text-right font-mono text-[9px]">
                        <p className="font-bold text-slate-900">INV/2026-27/0042</p>
                        <span className="mt-1 inline-block rounded bg-emerald-50 px-1.5 py-0.5 font-sans font-semibold text-emerald-700">
                          Issued
                        </span>
                      </div>
                    </div>
                    <div className="flex justify-between py-2.5 text-[10px]">
                      <span>Wedding Candid + 40-Sheet Album</span>
                      <span className="font-semibold tabular-nums">₹38,135.59</span>
                    </div>
                    <dl className="space-y-1 border-t border-slate-200 pt-2 text-[10px] tabular-nums">
                      <div className="flex justify-between text-slate-500">
                        <dt>CGST (9%) + SGST (9%)</dt>
                        <dd>₹6,864.41</dd>
                      </div>
                      <div className="flex justify-between text-xs font-bold text-slate-900">
                        <dt>Grand Total</dt>
                        <dd>₹45,000.00</dd>
                      </div>
                    </dl>
                  </div>

                  <div className="rounded-lg border border-dashed border-slate-300 bg-white p-3 font-mono text-[10px] sm:col-span-2">
                    <p className="text-center font-bold text-slate-900">80mm / 58mm SLIP</p>
                    <p className="border-b border-dashed border-slate-300 pb-1.5 text-center text-[9px] text-slate-500">
                      INV/2026-27/0043
                    </p>
                    <div className="space-y-1 py-2 text-[9px] tabular-nums">
                      <div className="flex justify-between">
                        <span>20 Passport</span>
                        <span>₹240.00</span>
                      </div>
                      <div className="flex justify-between">
                        <span>1× 8×10 Frame</span>
                        <span>₹240.00</span>
                      </div>
                    </div>
                    <div className="flex justify-between border-t border-dashed border-slate-300 pt-1.5 font-bold tabular-nums">
                      <span>UPI PAID</span>
                      <span>₹480.00</span>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Laptop Hinge & Aluminum Plinth Base */}
        <div className="mx-auto h-2.5 w-[92%] rounded-b-lg bg-gradient-to-b from-slate-600 to-slate-800 shadow-lg" />
        <div className="mx-auto h-1 w-[98%] rounded-b-full bg-slate-900/90" />
      </div>

      {/* Compact Mobile/Tablet Callout Strip (below laptop on <lg so zero overlap) */}
      <div className="mt-6 grid grid-cols-1 gap-2.5 sm:grid-cols-3 lg:hidden">
        <div className="flex items-center gap-2 rounded-lg border border-blue-500/25 bg-[#0E1630] px-3 py-2 text-left text-[11px] text-slate-100">
          <span className="h-2 w-2 shrink-0 rounded-full bg-emerald-400" />
          <span>GST Invoice · A4 &amp; 80mm</span>
        </div>
        <div className="flex items-center gap-2 rounded-lg border border-blue-500/25 bg-[#0E1630] px-3 py-2 text-left text-[11px] text-slate-100">
          <span className="h-2 w-2 shrink-0 rounded-full bg-amber-400" />
          <span>Pending Dues &amp; UPI</span>
        </div>
        <div className="flex items-center gap-2 rounded-lg border border-blue-500/25 bg-[#0E1630] px-3 py-2 text-left text-[11px] text-slate-100">
          <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
          <span>Approval-Gated Access</span>
        </div>
      </div>
    </div>
  );
}

export function LandingPage() {
  const { isStudioAuthenticated, isAdminAuthenticated } = useAuth();
  const [billingCycle, setBillingCycle] = useState('monthly');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  // 20-second auto-open Request Access modal (once per session via UI-only sessionStorage flag).
  const [requestModalOpen, setRequestModalOpen] = useState(false);
  const [modalPlan, setModalPlan] = useState('basic');
  const [modalCycle, setModalCycle] = useState('monthly');

  const openRequestModal = useCallback((plan = 'basic', cycle = 'monthly') => {
    markRequestModalSeen();
    setModalPlan(plan);
    setModalCycle(cycle);
    setMobileMenuOpen(false);
    setRequestModalOpen(true);
  }, []);

  const closeRequestModal = useCallback(() => {
    markRequestModalSeen();
    setRequestModalOpen(false);
  }, []);

  useEffect(() => {
    if (isStudioAuthenticated || isAdminAuthenticated || hasSeenRequestModal()) return undefined;
    const timer = window.setTimeout(() => {
      if (hasSeenRequestModal()) return;
      markRequestModalSeen();
      setRequestModalOpen(true);
    }, AUTO_OPEN_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [isStudioAuthenticated, isAdminAuthenticated]);

  return (
    <div
      className="lp-root min-h-dvh overflow-x-clip"
      style={{ backgroundColor: 'var(--lp-bg)', color: 'var(--lp-ink)' }}
    >
      {/* Minimal Dark Midnight-Navy Sticky Navbar */}
      <header
        className="sticky top-0 z-30 border-b backdrop-blur-md"
        style={{
          backgroundColor: 'var(--lp-header-bg)',
          borderColor: 'var(--lp-hero-border)',
          paddingTop: 'env(safe-area-inset-top)',
        }}
      >
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <Link to="/" className="flex shrink-0 items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#2563EB] text-white shadow-sm">
              <ApertureMark className="h-4 w-4" />
            </span>
            <span className="text-sm font-bold tracking-tight text-white">PhotoStudio ERP</span>
          </Link>

          <nav
            className="hidden items-center gap-7 text-xs font-semibold text-slate-300 md:flex"
            aria-label="Primary navigation"
          >
            <a href="#features" className="transition-colors hover:text-white">
              Features
            </a>
            <a href="#workflow" className="transition-colors hover:text-white">
              Workflow
            </a>
            <a href="#plans" className="transition-colors hover:text-white">
              Plans
            </a>
          </nav>

          <div className="hidden items-center gap-2.5 md:flex">
            {isAdminAuthenticated ? (
              <Link
                to="/admin/dashboard"
                className="rounded-lg bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8]"
              >
                Admin Console
              </Link>
            ) : isStudioAuthenticated ? (
              <Link
                to="/dashboard"
                className="rounded-lg bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8]"
              >
                Studio Dashboard
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  className="rounded-lg border border-blue-500/30 bg-[#0E1630] px-3.5 py-2 text-xs font-semibold text-slate-100 transition-colors hover:border-blue-400/60 hover:text-white"
                >
                  Studio Login
                </Link>
                <button
                  type="button"
                  onClick={() => openRequestModal('basic', billingCycle)}
                  className="rounded-lg bg-[#2563EB] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#1D4ED8]"
                >
                  Request Access
                </button>
              </>
            )}
          </div>

          <button
            type="button"
            onClick={() => setMobileMenuOpen((prev) => !prev)}
            aria-label={mobileMenuOpen ? 'Close menu' : 'Open menu'}
            aria-expanded={mobileMenuOpen}
            className="flex h-11 w-11 items-center justify-center rounded-lg border border-blue-500/30 bg-[#0E1630] text-slate-100 md:hidden"
          >
            {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>

        {/* Mobile Drawer */}
        {mobileMenuOpen && (
          <div className="border-t border-blue-500/20 bg-[#0E1630] px-4 py-4 md:hidden">
            <nav className="flex flex-col gap-3 text-sm font-semibold text-slate-200">
              <a href="#features" onClick={() => setMobileMenuOpen(false)}>
                Features
              </a>
              <a href="#workflow" onClick={() => setMobileMenuOpen(false)}>
                Workflow
              </a>
              <a href="#plans" onClick={() => setMobileMenuOpen(false)}>
                Plans
              </a>
            </nav>
            <div className="mt-4 grid grid-cols-2 gap-2.5">
              <Link
                to="/login"
                onClick={() => setMobileMenuOpen(false)}
                className="inline-flex min-h-[44px] items-center justify-center rounded-lg border border-blue-500/35 px-3 py-2 text-xs font-semibold text-white"
              >
                Studio Login
              </Link>
              <button
                type="button"
                onClick={() => openRequestModal('basic', billingCycle)}
                className="inline-flex min-h-[44px] items-center justify-center rounded-lg bg-[#2563EB] px-3 py-2 text-xs font-semibold text-white hover:bg-[#1D4ED8]"
              >
                Request Access
              </button>
            </div>
          </div>
        )}
      </header>

      {/* Deep Midnight Navy Hero Section */}
      <section
        className="relative overflow-hidden border-b px-4 pb-16 pt-14 text-center sm:px-6 sm:pb-24 sm:pt-20 lg:px-8"
        style={{
          background:
            'linear-gradient(180deg, #0B1020 0%, #0E1630 100%)',
          borderColor: 'var(--lp-hero-border)',
        }}
      >
        <div className="mx-auto max-w-5xl">
          {/* Compact Social-Proof Pill */}
          <div className="lp-shutter-reveal inline-flex items-center gap-2.5 rounded-full border border-blue-500/30 bg-[#0E1630]/90 px-3 py-1.5 text-xs text-slate-200">
            <span className="flex -space-x-1.5">
              {['KC', 'LR', 'PS'].map((init, idx) => (
                <span
                  key={init}
                  className={`flex h-5 w-5 items-center justify-center rounded-full border border-[#0B1020] text-[9px] font-bold text-white ${
                    idx === 0 ? 'bg-[#2563EB]' : idx === 1 ? 'bg-emerald-600' : 'bg-amber-600'
                  }`}
                >
                  {init}
                </span>
              ))}
            </span>
            <span className="font-medium">
              Indian Studio ERP · GST, FY &amp; Thermal Print Ready
            </span>
          </div>

          {/* Centered Bold Headline */}
          <h1 className="lp-shutter-reveal mx-auto mt-6 max-w-3xl text-4xl font-extrabold leading-[1.08] tracking-tight text-white sm:text-5xl lg:text-[56px]">
            All-in-one Studio Suite for{' '}
            <span className="text-[#3B82F6]">Photography Work</span>
          </h1>

          <p className="lp-shutter-reveal lp-frame-delay-1 mx-auto mt-5 max-w-2xl text-sm leading-relaxed text-slate-300 sm:text-base">
            Built for Indian studios with INR paise math, GST (CGST/SGST/IGST), April–March FY
            numbering, A4 &amp; 58mm/80mm thermal invoicing, studio expenses, and approval-gated
            onboarding.
          </p>

          {/* Hero CTAs */}
          <div className="lp-shutter-reveal lp-frame-delay-1 mt-8 flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              onClick={() => openRequestModal('basic', billingCycle)}
              className="inline-flex min-h-[44px] items-center gap-2 rounded-lg bg-[#2563EB] px-6 py-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-[#1D4ED8]"
            >
              Request Access
              <ArrowRight className="h-4 w-4" />
            </button>
            <a
              href="#features"
              className="inline-flex min-h-[44px] items-center gap-2 rounded-lg border border-blue-500/35 bg-[#0E1630]/80 px-6 py-3 text-sm font-semibold text-slate-100 transition-colors hover:border-blue-400/60 hover:text-white"
            >
              Explore Modules
            </a>
          </div>

          {/* Centered Laptop Mockup Showcase */}
          <LaptopShowcase />
        </div>
      </section>

      {/* Two Clean Callout Blocks on Light Canvas (No Loud Gradients) */}
      <section className="mx-auto max-w-6xl px-4 py-12 sm:px-6 lg:px-8">
        <div className="grid gap-4 md:grid-cols-2">
          <div
            className="rounded-xl border border-l-4 p-5"
            style={{
              backgroundColor: 'var(--lp-surface)',
              borderColor: 'var(--lp-rule)',
              borderLeftColor: 'var(--lp-proof)',
            }}
          >
            <div className="flex items-start gap-3">
              <span
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border"
                style={{
                  backgroundColor: 'var(--lp-proof-soft)',
                  borderColor: 'var(--lp-proof-border)',
                  color: 'var(--lp-proof)',
                }}
              >
                <Hash className="h-4 w-4" />
              </span>
              <div>
                <h2 className="text-sm font-bold text-slate-900">
                  Built for Indian Photography Studios (INR, GST &amp; April–March FY)
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">
                  Exact integer-paise money math, automatic CGST/SGST vs IGST calculation, locked
                  April–March FY numbering, and A4/80mm/58mm print-ready tax invoices.
                </p>
              </div>
            </div>
          </div>

          <div
            className="rounded-xl border border-l-4 p-5"
            style={{
              backgroundColor: 'var(--lp-surface)',
              borderColor: 'var(--lp-rule)',
              borderLeftColor: 'var(--lp-accent)',
            }}
          >
            <div className="flex items-start gap-3">
              <span
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border"
                style={{
                  backgroundColor: 'var(--lp-accent-soft)',
                  borderColor: 'var(--lp-accent-soft-border)',
                  color: 'var(--lp-accent-text)',
                }}
              >
                <ShieldCheck className="h-4 w-4" />
              </span>
              <div>
                <h2 className="text-sm font-bold text-slate-900">Approval-Gated Onboarding</h2>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">
                  Every studio request is reviewed and approved by the Platform Owner before first
                  login. Zero JWT tokens or sessions are issued until approval.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Core MVP Modules Grid */}
      <section id="features" className="mx-auto max-w-6xl px-4 pb-20 pt-8 sm:px-6 lg:px-8">
        <div className="mx-auto max-w-2xl text-center">
          <p className="font-mono text-[11px] font-bold uppercase tracking-[0.14em] text-[#2563EB]">
            Core MVP Modules
          </p>
          <h2 className="mt-2 text-3xl font-extrabold tracking-tight text-slate-900 sm:text-4xl">
            Everything a working studio runs daily.
          </h2>
          <p className="mt-3 text-sm leading-relaxed text-slate-600">
            Twelve practical modules in one clean portal — keeping customer billing strictly
            separate from SaaS platform subscriptions.
          </p>
        </div>

        <div className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {MVP_MODULES.map(({ num, icon: Icon, title, description }) => (
            <div
              key={num}
              className="flex flex-col rounded-xl border border-slate-200 bg-white p-5 transition-colors hover:border-blue-300"
            >
              <div className="flex items-center justify-between">
                <span className="flex h-9 w-9 items-center justify-center rounded-lg border border-blue-100 bg-blue-50 text-[#2563EB]">
                  <Icon className="h-4 w-4" />
                </span>
                <span className="font-mono text-[11px] text-slate-400">{num}</span>
              </div>
              <h3 className="mt-4 text-sm font-bold text-slate-900">{title}</h3>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-600">{description}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Workflow Strip */}
      <section id="workflow" className="border-y border-slate-200 bg-white py-16">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-xl">
            <p className="font-mono text-[11px] font-bold uppercase tracking-[0.14em] text-[#2563EB]">
              Studio Workflow
            </p>
            <h2 className="mt-2 text-3xl font-extrabold tracking-tight text-slate-900">
              From inquiry to settled receipt in three clear steps.
            </h2>
          </div>

          <div className="mt-10 grid gap-5 md:grid-cols-3">
            {WORKFLOW_STEPS.map(({ step, title, detail }) => (
              <div
                key={step}
                className="rounded-xl border border-slate-200 bg-slate-50 p-6"
              >
                <span className="inline-flex rounded-md bg-blue-50 px-2 py-0.5 font-mono text-[11px] font-bold text-[#1D4ED8]">
                  STEP {step}
                </span>
                <h3 className="mt-3 text-lg font-bold text-slate-900">{title}</h3>
                <p className="mt-2 text-xs leading-relaxed text-slate-600">{detail}</p>
              </div>
            ))}
          </div>

          <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-slate-600">
            <span className="inline-flex items-center gap-1.5">
              <Printer className="h-3.5 w-3.5 text-[#2563EB]" />
              A4, 80mm &amp; 58mm print presets
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Users className="h-3.5 w-3.5 text-emerald-600" />
              Single Studio Owner login per tenant
            </span>
          </div>
        </div>
      </section>

      {/* Plan Comparison Matrix */}
      <section id="plans" className="mx-auto max-w-6xl px-4 py-20 sm:px-6 lg:px-8">
        <div className="flex flex-col justify-between gap-6 md:flex-row md:items-end">
          <div className="max-w-xl">
            <p className="font-mono text-[11px] font-bold uppercase tracking-[0.14em] text-[#2563EB]">
              Plans &amp; Pricing
            </p>
            <h2 className="mt-2 text-3xl font-extrabold tracking-tight text-slate-900">
              Transparent tiers enforced on the backend.
            </h2>
            <p className="mt-2 text-sm text-slate-600">
              Prices exclude 18% GST. Yearly plans save two months. Pilot subscriptions activate
              via verified bank transfer / UPI.
            </p>
          </div>

          <div className="relative inline-grid grid-cols-2 self-start rounded-lg border border-slate-200 bg-white p-1">
            <span
              className="pointer-events-none absolute inset-y-1 left-1 w-[calc(50%-4px)] rounded-md bg-[#2563EB] transition-transform duration-200 ease-out"
              style={{
                transform:
                  billingCycle === 'yearly' ? 'translate3d(100%, 0, 0)' : 'translate3d(0, 0, 0)',
              }}
            />
            {[
              { key: 'monthly', label: 'Monthly' },
              { key: 'yearly', label: 'Yearly (2 mo free)' },
            ].map((opt) => (
              <button
                key={opt.key}
                type="button"
                onClick={() => setBillingCycle(opt.key)}
                className={`relative z-10 rounded-md px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                  billingCycle === opt.key ? 'text-white' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-10 grid gap-6 lg:grid-cols-3">
          {PLAN_OPTIONS.map((plan) => (
            <div
              key={plan.code}
              className={`flex flex-col rounded-xl border bg-white p-6 transition-colors ${
                plan.featured
                  ? 'border-[#2563EB] ring-1 ring-blue-500/20 shadow-md'
                  : 'border-slate-200'
              }`}
            >
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="text-xl font-extrabold text-slate-900">{plan.name}</h3>
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    {plan.subtitle}
                  </p>
                </div>
                {plan.featured && (
                  <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[10px] font-semibold text-emerald-700">
                    Recommended
                  </span>
                )}
              </div>

              <p className="mt-3 text-xs leading-relaxed text-slate-600">{plan.description}</p>

              <div className="mt-5 flex items-baseline gap-1.5 border-y border-slate-200 py-4">
                <span className="text-3xl font-extrabold tabular-nums text-slate-900">
                  {billingCycle === 'yearly' ? plan.yearlyPrice : plan.monthlyPrice}
                </span>
                <span className="text-xs text-slate-500">
                  / {billingCycle === 'yearly' ? 'year' : 'month'} + GST
                </span>
              </div>

              <ul className="mt-5 flex-1 space-y-2.5 text-xs">
                {plan.quotas.map((row) => (
                  <li key={row.label} className="flex items-center justify-between gap-2">
                    <span className={row.value === false ? 'text-slate-400' : 'text-slate-600'}>
                      {row.label}
                    </span>
                    {typeof row.value === 'string' ? (
                      <span className="font-semibold text-slate-900">{row.value}</span>
                    ) : row.value ? (
                      <Check className="h-4 w-4 shrink-0 text-emerald-600" />
                    ) : (
                      <Minus className="h-4 w-4 shrink-0 text-slate-300" />
                    )}
                  </li>
                ))}
              </ul>

              <button
                type="button"
                onClick={() => openRequestModal(plan.code, billingCycle)}
                className={`mt-6 inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-xs font-semibold transition-colors ${
                  plan.featured
                    ? 'bg-[#2563EB] text-white hover:bg-[#1D4ED8]'
                    : 'border border-slate-300 bg-white text-slate-900 hover:bg-slate-50'
                }`}
              >
                Request {plan.name}
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
              <Link
                to={`/register?plan=${plan.code}&cycle=${billingCycle}`}
                className="mt-2 text-center text-[11px] font-medium text-slate-500 hover:text-[#1D4ED8]"
              >
                Or open full registration page
              </Link>
            </div>
          ))}
        </div>
      </section>

      {/* Midnight Navy Security & Isolation Strip */}
      <section
        id="security"
        className="py-16"
        style={{ backgroundColor: 'var(--lp-band-bg)', color: 'var(--lp-band-ink)' }}
      >
        <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-xl">
            <p className="font-mono text-[11px] font-bold uppercase tracking-[0.14em] text-[#3B82F6]">
              Security &amp; Isolation
            </p>
            <h2 className="mt-2 text-2xl font-extrabold tracking-tight text-white sm:text-3xl">
              Data separation enforced in MySQL and the API — never just the UI.
            </h2>
          </div>

          <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {SECURITY_PILLARS.map(({ icon: Icon, title, detail }) => (
              <div
                key={title}
                className="rounded-xl border border-blue-500/20 bg-[#0E1630] p-4"
              >
                <Icon className="h-4 w-4 text-[#3B82F6]" />
                <h3 className="mt-3 text-xs font-bold text-white">{title}</h3>
                <p className="mt-1.5 text-[11px] leading-relaxed text-slate-400">{detail}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Multi-Column Footer (Discreet dot link to /admin/login — NO explicit Platform Owner text) */}
      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto max-w-6xl px-4 py-14 sm:px-6 lg:px-8">
          <div className="grid gap-10 md:grid-cols-12">
            <div className="md:col-span-5">
              <Link to="/" className="inline-flex items-center gap-2.5">
                <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#2563EB] text-white">
                  <ApertureMark className="h-4 w-4" />
                </span>
                <span className="leading-tight">
                  <span className="block text-sm font-bold tracking-tight text-slate-900">
                    PhotoStudio ERP
                  </span>
                  <span className="block text-[11px] text-slate-500">
                    Studio Suite &amp; Admin Portal
                  </span>
                </span>
              </Link>
              <p className="mt-4 max-w-sm text-xs leading-relaxed text-slate-600">
                Multi-tenant SaaS suite for Indian photography studios — bookings, orders, GST
                invoicing, A4/thermal print, collections, expenses, and cashbook reconciliation.
              </p>
              <div className="mt-4 inline-flex items-center gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-[11px] font-medium text-emerald-700">
                <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
                <span>INR paise math, CGST/SGST/IGST &amp; April–March FY</span>
              </div>
            </div>

            <div className="md:col-span-3" aria-label="Product and modules">
              <h3 className="font-mono text-[11px] font-bold uppercase tracking-[0.08em] text-[#1D4ED8]">
                Product &amp; Modules
              </h3>
              <ul className="mt-4 space-y-2.5 text-xs text-slate-600">
                {['Dashboard', 'Bookings & Orders', 'Invoices & Print', 'Expenses', 'Reports'].map(
                  (label) => (
                    <li key={label}>
                      <a href="#features" className="transition-colors hover:text-slate-900">
                        {label}
                      </a>
                    </li>
                  )
                )}
              </ul>
            </div>

            <div className="md:col-span-4" aria-label="Access and support">
              <h3 className="font-mono text-[11px] font-bold uppercase tracking-[0.08em] text-[#1D4ED8]">
                Access &amp; Support
              </h3>
              <ul className="mt-4 space-y-2.5 text-xs text-slate-600">
                <li>
                  <button
                    type="button"
                    onClick={() => openRequestModal('basic', billingCycle)}
                    className="transition-colors hover:text-slate-900"
                  >
                    Request Access
                  </button>
                </li>
                <li>
                  <Link to="/register" className="transition-colors hover:text-slate-900">
                    Full Registration Page
                  </Link>
                </li>
                <li>
                  <Link to="/login" className="transition-colors hover:text-slate-900">
                    Studio Owner Login
                  </Link>
                </li>
                <li>
                  <a href="#plans" className="transition-colors hover:text-slate-900">
                    Subscription Plans
                  </a>
                </li>
              </ul>
              <p className="mt-4 text-[11px] leading-relaxed text-slate-500">
                Approved studio owners can raise tickets directly inside the in-app Support Desk.
              </p>
            </div>
          </div>

          <div className="mt-10 flex flex-col gap-3 border-t border-slate-200 pt-6 text-[11px] text-slate-500 md:flex-row md:items-center md:justify-between">
            <p className="font-medium text-slate-900">
              © {new Date().getFullYear()} PhotoStudio ERP. All rights reserved.
            </p>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span>Tenant-isolated · Argon2id &amp; EdDSA JWT · 3-strike lockout</span>
              <span className="hidden text-slate-300 sm:inline">•</span>
              <span>MVP Scope · Single owner login</span>
              <Link
                to="/admin/login"
                aria-label="Console"
                title="Console"
                className="inline-flex h-4 w-4 items-center justify-center rounded-full text-[11px] leading-none text-slate-300 transition-colors hover:text-slate-600 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-slate-500"
              >
                •
              </Link>
            </div>
          </div>
        </div>
      </footer>

      {/* 20-Second Auto-Open Request Access Modal */}
      <RequestAccessModal
        open={requestModalOpen}
        initialPlan={modalPlan}
        initialCycle={modalCycle}
        onClose={closeRequestModal}
        onSubmitted={markRequestModalSeen}
      />

      {/* Grounded RAG Chatbot (quietly tucked while Request Access modal owns focus) */}
      <LandingChatbot suppressed={requestModalOpen} />
    </div>
  );
}
