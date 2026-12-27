# PhotoStudio ERP — MVP Build Roadmap & Acceptance Criteria

| Field | Value |
| :--- | :--- |
| **Product** | PhotoStudio ERP (Studio Admin Portal) |
| **Document** | `05-mvp-roadmap.md` |
| **Version** | 1.1 (Tech Stack Locked — India-First MVP Baseline) |
| **Scope** | 12 MVP Priorities Only (Zero Phase 2+ Modules) |
| **Locked Stack** | Python 3.12+ / FastAPI / Sync SQLAlchemy 2.0 / PostgreSQL 15+ RLS + React (JS) / Vite / Tailwind |
| **Companion Docs** | [01-product-prd.md](01-product-prd.md), [02-multi-tenant-architecture.md](02-multi-tenant-architecture.md), [03-subscription-entitlements.md](03-subscription-entitlements.md), [04-security-compliance.md](04-security-compliance.md), [06-folder-structure-and-conventions.md](06-folder-structure-and-conventions.md) |

> **Roadmap Assumption Notice:** Because the original numbered list of "12 MVP priorities" was not stored in the workspace, this roadmap sequences the 12 core MVP priorities inferred directly from the PRD scope rules. Reorder or rename items if your existing spreadsheet uses a slightly different order before coding begins.

---

## 1. Rules of Engagement (Do Not Skip)

1. **Vertical Slice Rule:** A priority is **not done** until its DB schema + `FORCE RLS` + composite FKs + backend guard + API + UI + automated tests (including negative cross-tenant & entitlement tests) are merged.
2. **Zero Phase 2+ Creep:** Do not build Projects, Quotations, Expenses, Employees, Inventory, Multi-Branch, Marketing & Leads, AI Business Features, Shopify integration, staff logins, or customer portal logins during P1–P12.
3. **Resolve Open Decisions First:** Lock tech stack, target tax regime/currency, SaaS gateway, PDF engine, and Basic/Advanced/Premium matrix before starting Priority 1.

### Definition of Done (Every Priority)
- [ ] Migrations run cleanly forward on empty DB and include `FORCE ROW LEVEL SECURITY` where tenant-scoped.
- [ ] Every new route has explicit role + subscription write guard + entitlement policy + DTO strict validation.
- [ ] Audit log events emitted for sensitive/financial mutations.
- [ ] Cross-tenant A-vs-B negative test passes.
- [ ] Mobile-responsive (`≥ 375px`) and keyboard-usable UI (where UI applies).
- [ ] Zero secrets committed; CI lint, typecheck, secret scan, and unit/integration tests pass.

---

## 2. Dependency Flow & Release Gates

```mermaid
flowchart LR
    subgraph GA["Gate A: Multi-Tenant Foundation"]
        P1["P1: Foundation, Auth & RLS Core"]
        P2["P2: Plans, Entitlements & SaaS Billing"]
        P3["P3: Super Admin Console"]
    end

    subgraph GB["Gate B: Studio Masters"]
        P4["P4: Studio Profile, Branding & Settings"]
        P5["P5: Customer Directory (CRM-Lite)"]
        P6["P6: Services & Packages Catalog"]
    end

    subgraph GC["Gate C: Core Revenue Loop"]
        P7["P7: Bookings & Shoot Calendar"]
        P8["P8: Orders & Production Workflow"]
        P9["P9: Studio Invoicing"]
        P10["P10: A4 & Thermal Print Engine"]
        P11["P11: Customer Payments & Dues"]
    end

    subgraph GD["Gate D: Launch Ready"]
        P12["P12: Dashboard, Reports & Hardening"]
    end

    P1 --> P2 --> P3
    P2 --> P4
    P2 --> P5
    P2 --> P6
    P4 --> P7
    P5 --> P7
    P6 --> P7
    P5 --> P8
    P6 --> P8
    P7 --> P8
    P7 --> P9
    P8 --> P9
    P4 --> P9
    P9 --> P10
    P9 --> P11
    P10 --> P12
    P11 --> P12
    P3 --> P12
```

---

## 3. MVP Priorities Overview Table

| # | Priority | Depends On | Primary Docs | Gate |
| :--- | :--- | :--- | :--- | :--- |
| **P1** | Foundation, Auth & Multi-Tenant Core | Stack decision | 02, 04 | Gate A |
| **P2** | Subscription Plans, Entitlements & SaaS Billing | P1 | 03, 04 | Gate A |
| **P3** | Super Admin Platform Console | P1, P2 | 02, 03, 04 | Gate A |
| **P4** | Studio Profile, Branding & Settings | P1, P2 | 01, 04 | Gate B |
| **P5** | Customer Directory (CRM-Lite) | P1, P2 | 01, 02 | Gate B |
| **P6** | Services & Packages Catalog | P1, P2 | 01, 02 | Gate B |
| **P7** | Bookings & Shoot Calendar | P4, P5, P6 | 01, 02 | Gate C |
| **P8** | Orders & Production Workflow | P5, P6 (optional P7) | 01, 02 | Gate C |
| **P9** | Studio Invoicing (Customer Billing) | P4, P7, P8 | 01, 02, 04 | Gate C |
| **P10** | A4 & Thermal Print Engine | P4, P9 | 01, 04 | Gate C |
| **P11** | Customer Payments & Due Tracking | P9 | 01, 02, 04 | Gate C |
| **P12** | Dashboard, Basic Reports & Production Hardening | P3, P10, P11 | 01, 03, 04 | Gate D |

---

## 4. Detailed Build Checklist & Acceptance Criteria

### P1 — Foundation, Auth & Multi-Tenant Core
**Objective:** Stand up repo structure, PostgreSQL RLS baseline, CI security gates, structured logging, atomic tenant signup, single-owner auth, and separate Super Admin auth with MFA.

**Build Checklist:**
- [ ] Initialize repo, formatter/linter, env config validation (`.env.example` only), structured logger with `requestId` & `tenantId`.
- [ ] Provision PostgreSQL roles (`migration_owner` vs. `app_runtime` non-superuser, `NOBYPASSRLS`).
- [ ] Create base schema: `tenants`, `users` (with partial unique index enforcing single active `STUDIO_OWNER` per tenant), `refresh_tokens`, `mfa_factors`, `audit_logs` (append-only grants).
- [ ] Implement `withTenantTx(ctx, fn)` wrapper using transaction-local `SET LOCAL app.current_tenant_id`.
- [ ] Implement JWT (`EdDSA` Ed25519 via `PyJWT[crypto]`, `kid` rotation, 15m studio / 10m admin, separate `aud`) + SHA-256 hashed opaque refresh token HttpOnly cookie rotation + reuse family revocation.
- [ ] Implement CSRF Origin + header guard on cookie auth endpoints; Argon2id hashing; generic auth errors; rate limits on `/auth/*`.
- [ ] Implement atomic `POST /api/v1/auth/register` (tenant + owner + default settings + sequences + audit log), email verification, forgot/reset password, logout, logout-all.
- [ ] Implement separate `/api/v1/admin/auth/login` with mandatory TOTP MFA enrollment/verify.
- [ ] Configure CI gates: lockfile check, secret scan, SAST, dependency audit, test runner.
- [ ] Build basic Auth UI pages (Register, Login, Verify Email, Forgot/Reset Password, App shell).

**Acceptance Criteria:**
- Unset `app.current_tenant_id` query using `app_runtime` returns `0` rows (fail-closed verified).
- Attempting to insert a second active `STUDIO_OWNER` user for the same tenant fails at the DB constraint level.
- Replaying an already-rotated refresh token revokes the entire session family and writes an `auth.refresh_reuse_detected` audit log.
- A valid `STUDIO_OWNER` JWT is rejected (`401`/`403`) on `/api/v1/admin/*` due to audience & role mismatch.
- `tenant_id` injected in body/query/header is ignored or rejected.

---

### P2 — Subscription Plans, Entitlements & SaaS Billing
**Objective:** Implement Basic, Advanced, and Premium tiers mapped to MVP features, backend policy/quota guards, subscription lifecycle state machine, and SaaS billing completely isolated from Studio Billing.

**Build Checklist:**
- [ ] Create tables: `plans`, `plan_entitlements`, `subscriptions`, `tenant_entitlement_overrides`, `tenant_usage_counters`, `saas_invoices`, `saas_payments`, `saas_webhook_events`, `platform_settings`.
- [ ] Seed Basic, Advanced, Premium plan rows (configurable `plan_version` & limits per confirmed decisions).
- [ ] Auto-create `trialing` subscription (default 14 days) inside `POST /api/v1/auth/register`.
- [ ] Build entitlement resolver (`Kill Switch > Tenant Status > Lifecycle > Override > Plan > Default Deny`) + 60s cache with synchronous invalidation.
- [ ] Implement declarative route guards: `RequireRole`, `RequireWritableSubscription`, `RequireEntitlement`, `ConsumeQuota` (with `SELECT ... FOR UPDATE` row lock).
- [ ] Add startup CI check verifying every non-public API route declares an explicit policy.
- [ ] Implement SaaS billing adapter (`SaasBillingProvider`) + HMAC-verified idempotent webhook endpoint `/api/v1/webhooks/saas/:provider` + out-of-order guard.
- [ ] Build `GET /api/v1/billing/entitlements`, `GET /api/v1/billing/plans`, `POST /api/v1/billing/checkout`, `GET /api/v1/billing/invoices/:id/pdf` (separate `SAAS-YYYY-XXXX` series).
- [ ] Implement hourly/daily subscription sweep worker (`trialing → expired`, `past_due → grace_period → expired → suspended`) + idempotent email reminders.
- [ ] Build Studio Owner Billing UI (current plan, usage meters, upgrade/downgrade modal, SaaS invoice history, expired read-only banner).

**Acceptance Criteria:**
- Calling any gated endpoint directly via API client without entitlement returns `403 ENTITLEMENT_NOT_IN_PLAN`.
- 10 concurrent requests competing for the final quota slot result in **exactly 1 success** and `9` `403 QUOTA_EXCEEDED`.
- Expired tenant cannot mutate studio records (`403 SUBSCRIPTION_READ_ONLY`), **can** read/print historical invoices, and **can** reach `/billing/checkout` to renew.
- Replaying the same SaaS webhook 5 times extends `current_period_end` exactly once.
- Changing plan/override/suspension invalidates cache immediately on the next request.
- Zero Studio Billing tables are touched by any SaaS Billing operation.

---

### P3 — Super Admin Platform Console
**Objective:** Give the Platform Owner a secure, MFA-protected console to manage tenants, plans, overrides, manual offline SaaS activations, and platform audit logs without silently exposing customer PII.

**Build Checklist:**
- [ ] Implement `/api/v1/admin/tenants` (search, filter by status/plan/expiry, view metadata & aggregate usage counts only).
- [ ] Implement suspend/reactivate tenant (mandatory `reason`, immediate session + cache invalidation).
- [ ] Implement manual plan change, grace extension, and time-bound `tenant_entitlement_overrides` (`expires_at` + `reason` required).
- [ ] Implement manual offline SaaS payment recording (`bank_transfer` / UTR ref) → marks `saas_invoice` paid, extends period, generates SaaS invoice, writes audit log.
- [ ] Implement plan/entitlement management endpoints (versioned updates respecting grandfathering).
- [ ] Implement read-only views for `saas_invoices`, `saas_payments`, `saas_webhook_events` (including failed webhook alert view), `audit_logs`, and aggregate platform KPIs.
- [ ] Build separate Super Admin UI shell (MFA login, Tenant directory, Tenant detail drawer, Plans editor, SaaS billing ledger, Audit viewer).

**Acceptance Criteria:**
- Super Admin routes return zero tenant `customers`/`invoices` PII rows.
- Every mutating admin action fails `400` without a `reason` (where required) and creates an immutable `audit_logs` entry.
- Suspending a tenant immediately revokes access on the tenant's next API call.
- Recording an offline bank-transfer activation updates subscription state to `active` and creates a `SAAS-` invoice cleanly separated from studio billing.

---

### P4 — Studio Profile, Branding & Settings
**Objective:** Configure tenant legal identity, logo/UPI QR uploads securely, tax regime, currency/timezone, sequential document prefixes, and A4/Thermal print preferences.

**Build Checklist:**
- [ ] Create `tenant_settings`, `document_sequences` (`invoice`, `credit_note`, `receipt`), and `file_assets` tables with `FORCE RLS` + composite FKs.
- [ ] Implement secure file upload pipeline (PNG/JPEG/WebP only — block SVG, magic-byte check, size/dimension cap, image re-encode/EXIF strip, random UUID key under `tenants/{tid}/branding/`, private storage, signed URLs, `max_storage_mb` quota enforcement).
- [ ] Implement profile/tax/currency/timezone/bank-UPI/terms/print-default endpoints (`GET` readable in expired; `PATCH` requires writable subscription + `version` optimistic lock).
- [ ] Gate `custom_branding` fields (logo, UPI QR, custom header/footer/prefixes) per plan matrix on backend.
- [ ] Build Settings UI (Studio Profile, Logo & QR Upload, Tax Settings, Numbering Prefixes, Print Defaults `A4`/`58mm`/`80mm`).

**Acceptance Criteria:**
- Uploading an `.svg` file or spoofed `.php` renamed to `.png` is rejected (`400`/`415`).
- Uploading beyond `max_storage_mb` returns `403 QUOTA_EXCEEDED`.
- Signed URL for Tenant A's logo cannot be requested through Tenant B's API (`404`).
- Updating tax settings or studio name logs an audit event and **does not** mutate any previously issued invoice snapshot.

---

### P5 — Customer Directory (CRM-Lite)
**Objective:** Fast, searchable customer contact book with duplicate warnings and historical summaries (strictly no customer login credentials).

**Build Checklist:**
- [ ] Create `customers` table (`tenant_id`, `id`, `full_name`, `phone_e164`, `email`, `address`, `tax_id`, `notes`, `archived_at`, `version`, trigram search index, `FORCE RLS`, composite UK `(tenant_id, id)`).
- [ ] Implement CRUD + soft archive + quick inline create modal endpoint + duplicate phone/email detection warning (non-blocking or confirm).
- [ ] Enforce `customers` entitlement + atomic `max_customers` quota on create.
- [ ] Customer detail endpoint returning summary counts (total bookings, active orders, total billed, pending balance) once P7–P11 land.
- [ ] Build Customer List (search `< 200ms`, pagination), Add/Edit Drawer, Customer Profile Summary UI.

**Acceptance Criteria:**
- Creating customer #301 on Basic (`300` cap) returns `403 QUOTA_EXCEEDED`; existing 300 remain searchable/editable.
- Archived customers remain attached to historical bookings/orders/invoices without broken FKs.
- Duplicate phone number warns owner before creating duplicate record.
- Zero login/password columns exist on `customers`.

---

### P6 — Services & Packages Catalog
**Objective:** Reusable photography services, shoot packages, and print products for consistent pricing and fast billing (no inventory/stock tracking).

**Build Checklist:**
- [ ] Create `service_catalog` table (`tenant_id`, `id`, `item_type` (`service`|`package`|`product`), `name`, `code`, `description`, `default_price_minor`, `unit_label`, `tax_rate_bps`, `tax_code`, `default_duration_min`, `is_active`, `archived_at`, `version`, `FORCE RLS`).
- [ ] Implement CRUD + archive + search/filter by `item_type` + active toggle.
- [ ] Enforce `services_catalog` entitlement + `max_catalog_items` quota.
- [ ] Build Catalog Management UI (table + quick-add/edit modal + integer-to-currency safe formatting).

**Acceptance Criteria:**
- Prices stored strictly as `BIGINT` minor units (`₹1,250.50` → `125050`), zero floating-point drift.
- Editing a package's price or tax rate never alters existing bookings, orders, or issued invoices.
- No stock-quantity deduction or vendor PO fields exist (Inventory deferred).

---

### P7 — Bookings & Shoot Calendar
**Objective:** Schedule future shoots/events with conflict warnings, state tracking, optional advance reference, and one-click conversion to Order or Invoice.

**Build Checklist:**
- [ ] Create `bookings` table (`tenant_id`, `id`, `booking_number`, `customer_id`, `package_id` nullable, `title`, `event_start_at`, `event_end_at`, `venue`, `agreed_amount_minor`, `status`, `notes`, `reschedule_history_json`, `version`, `FORCE RLS`, composite FKs).
- [ ] Implement booking CRUD, calendar range query (`start`/`end` in tenant timezone), overlap conflict check (soft warning flag returned with conflicting booking titles), valid state transitions (`Inquiry → Confirmed → Completed / Cancelled / NoShow`), reschedule history logging.
- [ ] Implement idempotent `POST /api/v1/bookings/:id/convert-to-order` (once P8 exists) and link helper for invoicing.
- [ ] Enforce `bookings` entitlement + atomic `max_monthly_bookings` quota.
- [ ] Build Bookings Calendar (Month/Week/List toggle) + Quick Create Drawer + Conflict Warning Banner + Detail View.

**Acceptance Criteria:**
- Overlapping confirmed shoots return a clear soft warning; owner can explicitly confirm override.
- Rescheduling preserves previous date/time in booking history.
- Booking creation respects timezone boundaries (`Asia/Kolkata` vs. UTC midnight edge case!).
- Quota increments atomically on create and blocks at plan limit (`403 QUOTA_EXCEEDED`).
- Foreign `customer_id` / `package_id` fails `404` and composite FK.

---

### P8 — Orders & Production Workflow
**Objective:** Track album, print, framing, and post-shoot deliverables from pending through delivery, whether spawned from a Booking or created directly as a walk-in.

**Build Checklist:**
- [ ] Create `orders` (`tenant_id`, `id`, `order_number`, `customer_id`, `booking_id` nullable, `order_date`, `due_date`, `delivered_at`, `status`, `notes`, `version`, `FORCE RLS`, composite FKs) and `order_items` (`service_catalog_id` nullable, snapshot description, qty `NUMERIC(12,3)`, `unit_price_minor`, `tax_rate_bps`, `notes`).
- [ ] Implement CRUD + validated state transitions (`Pending → InProgress → Ready → Delivered`, `Cancelled`, `Ready → InProgress` rework).
- [ ] Return unpaid-balance warning flag when moving `Ready → Delivered` if linked invoices have `balance_due_minor > 0` (owner confirm override).
- [ ] Enforce `orders` entitlement + atomic `max_monthly_orders` quota.
- [ ] Build Orders Pipeline UI (Status filter tabs / simple Kanban board + Due-Today/Overdue indicators + Walk-in Quick Order + Convert-from-Booking).

**Acceptance Criteria:**
- Orders can be created both **with** a `booking_id` and **without** (walk-in print job).
- One Booking can spawn multiple Orders cleanly.
- Invalid state jump (e.g., `Delivered → Pending`) fails `409`/`422`.
- Marking an Order `Delivered` with pending invoice balance prompts confirmation warning.

---

### P9 — Studio Invoicing (Customer Billing)
**Objective:** Accurate, tax-ready customer invoicing with Draft vs. Issued immutability, row-locked sequential numbering, Void/Credit Note workflows, and strict separation from SaaS Billing.

**Build Checklist:**
- [ ] Create `invoices`, `invoice_items`, `credit_notes`, and `print_snapshots` tables (`FORCE RLS`, composite FKs, `app_runtime` denied `DELETE` on issued records).
- [ ] Implement deterministic server-side calculation engine in integer minor units (line subtotal → line discount → proportional invoice discount → tax exclusive/inclusive → explicit round-off → grand total). Ignore any client-sent totals!
- [ ] Support invoice creation standalone, from `booking_id`, or from `order_id` (tracking billed reference to warn against accidental double-billing).
- [ ] Implement `POST /api/v1/invoices/:id/issue` (`Idempotency-Key` required): lock `document_sequences` (`FOR UPDATE`), assign gap-free-per-series sequential number, freeze `print_snapshots` JSON (studio legal info, customer snapshot, line snapshots), increment `invoices_monthly` quota atomically, emit `invoice.issued` audit log.
- [ ] Implement `Void` (unpaid only, mandatory reason, audited) and `Credit Note` (partial/full adjustment referencing original invoice, sequential `CN-` number, audited).
- [ ] Build Invoices List + Builder UI (add items from catalog or custom line, live preview matching server calc, Draft save, Issue confirmation modal, Void/Credit Note modal).

**Acceptance Criteria:**
- Discarding a Draft **does not** consume an invoice sequence number or monthly quota unit.
- 10 concurrent `issue` calls yield 10 strictly sequential unique invoice numbers with zero duplicates or deadlocks.
- Modifying client-side `grandTotalMinor` in payload is ignored; totals are computed exclusively server-side.
- Editing customer name or catalog price after issue **does not** change the issued invoice or `print_snapshot`.
- Attempting `DELETE` on an issued invoice via API or `app_runtime` DB role fails!
- Issued `invoices` never touch `saas_invoices`.

---

### P10 — A4 & Thermal Print Engine
**Objective:** Crisp, reliable A4 tax invoice printing + downloadable PDF and fast 58mm/80mm thermal POS counter receipts sourced strictly from frozen `print_snapshots`.

**Build Checklist:**
- [ ] Implement `GET /api/v1/invoices/:id/print?format=a4|thermal80|thermal58` returning sanitized, snapshot-backed print payload / HTML view (check entitlement; historical issued A4 always printable for tax compliance).
- [ ] Design `@media print` A4 portrait template (`210mm × 297mm`, branding/logo, tax breakup, payment summary, balance due, UPI QR if configured, terms, watermark for `DRAFT`/`VOID`/`REPRINT`).
- [ ] Design `@media print` `80mm` and `58mm` thermal templates (high-contrast monochrome, dynamic height, compact lines, crisp wrapping, `DRAFT`/`VOID`/`REPRINT` banner).
- [ ] Implement `GET /api/v1/invoices/:id/pdf` (gated by `pdf_download` plan entitlement, sandboxed SSRF-safe renderer, strict HTML escaping, cached in object storage by snapshot hash, streamed with `Content-Disposition: attachment`).
- [ ] Track reprint flag / count cleanly (optional print audit).
- [ ] Add `wa.me` manual share helper text/button (links zero-cost WhatsApp app — no Business API dependency in MVP).
- [ ] Build Print Preview modal with one-click format toggle (`A4` / `80mm` / `58mm`) and `Print` / `Download PDF` actions.

**Acceptance Criteria:**
- Customer name containing `<script>alert(1)</script>` renders safely as literal text on A4, Thermal 58mm/80mm, and PDF.
- Thermal 58mm and 80mm layouts produce clean single-column pages with no horizontal clipping in Chrome/Edge print preview.
- A4 layout fits typical 1–12 line invoices cleanly on 1 page and paginates multi-page invoices cleanly without cutting totals in half.
- PDF endpoint blocks SSRF attempts and finishes typical invoice in `p95 < 2s`.
- Direct API call to `/pdf` on a Basic plan (if gated) returns `403 ENTITLEMENT_NOT_IN_PLAN`.

---

### P11 — Customer Payments & Due Tracking
**Objective:** Complete Studio Billing payment ledger supporting advance/token, partial, and full settlements across offline/external modes, receipts, overdue tracking, and safe refunds/reversals.

**Build Checklist:**
- [ ] Create `payments` (`tenant_id`, `id`, `receipt_number`, `customer_id`, `booking_id` nullable, `order_id` nullable, `payment_type` (`payment`|`advance`|`refund`|`reversal`), `mode` (`cash`|`upi`|`card`|`bank_transfer`|`cheque`|`other`), `amount_minor`, `reference_number`, `received_at`, `notes`, `reverses_payment_id` nullable, `FORCE RLS`, no `DELETE`) and `payment_allocations` (`payment_id`, `invoice_id`, `amount_minor`).
- [ ] Implement `POST /api/v1/payments` (`Idempotency-Key` required): lock target invoice row, verify allocation `≤ balance_due_minor` (block accidental over-allocation), recompute `paid_minor` / `balance_due_minor` / invoice status (`Issued` / `PartiallyPaid` / `Paid`), emit `payment.recorded` audit log.
- [ ] Implement apply-unallocated-advance endpoint (`POST /api/v1/payments/:id/allocate`) when a booking invoice is issued later.
- [ ] Implement `POST /api/v1/payments/:id/refund` (creates immutable negative ledger record + mandatory reason + reopens invoice balance).
- [ ] Implement Payment Receipt print view (A4 & Thermal 58/80mm reusing P10 templates) and Pending Dues / Overdue list (`due_date < today (tenant TZ)` AND `balance_due_minor > 0`).
- [ ] Build Record Payment modal (inline on Invoice, Booking, Order, and Customer views), Payment Ledger page, Overdue Dues page.

**Acceptance Criteria:**
- Recording duplicate payment with same `Idempotency-Key` creates **only one** payment row and returns cached `201`.
- Partial payments (e.g., 30% + 50% + 20%) transition invoice `Issued → PartiallyPaid → PartiallyPaid → Paid` with exact `0` balance.
- Refunding a paid invoice creates a reversal entry and transitions status back to `PartiallyPaid`/`Issued` with reopened `balance_due_minor` (never deletes original payment).
- Over-allocating past `balance_due_minor` fails `422 BUSINESS_RULE_VIOLATION`.
- Walk-in fast path (quick invoice + full payment + thermal receipt) completes in `< 45 seconds`.

---

### P12 — Dashboard, Basic Reports & Production Hardening
**Objective:** Deliver daily owner visibility, plan-gated reporting/CSV exports, and execute full security, performance, backup, and pilot readiness hardening.

**Build Checklist:**
- [ ] Build Studio Owner Dashboard (`GET /api/v1/dashboard/summary`): Today's Collections (clearly labeled **Revenue/Collections**, not Net Profit), Pending Dues, Overdue Invoice Count, Upcoming Shoots (next 7 days), Orders by Status (Pending/In Progress/Ready), Plan Usage widget.
- [ ] Build Basic Reports (`reports_basic`: daily collection by mode, pending dues list).
- [ ] Build Advanced Reports (`reports_advanced`: date-range tax summary, revenue by service/package, overdue aging buckets `0-15 / 16-30 / 30+`, YoY trend chart) — strictly backend-gated!
- [ ] Implement streaming CSV exports (`export_csv` gated; **CSV formula injection neutralization** on all text cells; max date range guard; audited).
- [ ] Self-service Tenant Audit Log page (`audit_view_self` gated for Premium).
- [ ] Run full security audit from [04-security-compliance.md §10](04-security-compliance.md#10-pre-launch-security-checklist) (headers, CORS, rate limits, cross-tenant suite, SVG upload test, XSS print test, webhook replay test).
- [ ] Configure uptime monitoring, error tracking, structured log aggregation, alert thresholds, automated DB backups + PITR, and execute **one real staging restore drill**.
- [ ] Load/smoke test key paths (`customer search`, `invoice issue burst`, `PDF export`).
- [ ] Prepare Pilot Onboarding kit (seed demo data script optional for sales demo only, legal ToS/Privacy/DPA published, support email live).

**Acceptance Criteria:**
- Dashboard KPIs accurately match sum of issued invoices and net payments in tenant timezone (`refunds` subtracted properly!).
- CSV cells beginning with `=`, `+`, `-`, `@` are neutralized cleanly.
- Direct API call to `reports_advanced`, `export_csv`, or `audit_view_self` on disallowed plan returns `403 ENTITLEMENT_NOT_IN_PLAN`.
- Staging backup restore drill succeeds end-to-end within `RTO ≤ 2h` target.
- Zero open Critical/High security checklist items prior to pilot launch.

---

## 5. Production Cutover & Pilot Launch Checklist

- [ ] Onboard `3–5` friendly pilot photography studios (mix of wedding/event + walk-in passport/print shops).
- [ ] Verify real USB/Wi-Fi `58mm` and `80mm` thermal printers and an A4 laser/inkjet printer in pilot studios.
- [ ] Validate GST/tax output with a real accountant (if launching India-first).
- [ ] Monitor error logs, `p95` latencies, webhook reliability, and support feedback for 2–4 weeks before general market launch.
- [ ] Confirm SaaS invoice PDFs and manual/gateway renewals run end-to-end cleanly.

---

## 6. Deferred Phase 2+ Backlog (Post-MVP Only)

Do **not** schedule these until MVP achieves stable retention and billing across pilot/early paying studios:
1. **Quotations / Estimates** (versioning, expiry, client approval, 1-click convert to Booking/Invoice)
2. **Employees & Staff Management** (multi-user RBAC logins, assignments, commissions, payroll)
3. **Projects** (multi-event wedding/commercial project workspaces grouping bookings, orders & tasks)
4. **Expenses** (categories, vendor bills, receipt uploads, Net Profit reporting)
5. **Inventory** (frame/paper/album SKUs, stock counts, reorder alerts, auto-deduction from Orders)
6. **Multi-Branch** (branch-level staff scoping, branch numbering series, consolidated owner reports)
7. **Marketing & Leads** (inquiry funnel, follow-up reminders, campaign attribution)
8. **AI Business Features** (pricing insights, demand forecasting, auto follow-up drafts)
9. **Shopify Integration** (catalog/order sync for print/frame e-commerce)
10. **Adjacent Future Enhancements:** Client photo proofing/selection portal, online Studio→Customer payment links, WhatsApp Business API automated reminders, direct ESC/POS silent thermal print agent, accounting/Tally export.

---

## 7. Open Roadmap Decisions

**Locked (v1.1):**
- **Tech Stack & Monorepo Layout:** Locked per [06-folder-structure-and-conventions.md](06-folder-structure-and-conventions.md) (FastAPI + React JS + PostgreSQL 15+ RLS + WeasyPrint).
- **Pilot Launch Mode:** Closed beta with **manual NEFT/IMPS/UPI bank-transfer SaaS activation** first + **Razorpay-ready** webhook interface.

**Remaining Open Decisions:**
1. **Original 12-Priority Mapping:** Confirm whether this P1–P12 ordering matches your internal plan or if any item should be swapped/merged (e.g., bundling P4 Settings with P1, or promoting a standalone Notifications item).
2. **Target Timeline & Team Size:** Solo developer vs. 2–3 person team (determines week-by-week sprint estimates).
