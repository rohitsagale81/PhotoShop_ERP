# PhotoStudio ERP — Product Requirements Document (MVP)

| Field | Value |
| :--- | :--- |
| **Product** | PhotoStudio ERP (Studio Admin Portal) |
| **Document** | `01-product-prd.md` |
| **Version** | 1.1 (Tech Stack Locked — India-First MVP Baseline) |
| **Status** | Stack Locked — Ready for Prompt 3 (DB Schema & RLS) |
| **Scope** | MVP Only (Phase 2+ Explicitly Deferred) |
| **Target Market** | India-First (INR, GST, April–March FY, UPI QR) with Configurable Tax |
| **Last Updated** | 2026-12-26 |

> **Locked Baseline Notice:** The technology stack, **India-first** default market (`INR`, integer paise, GST `CGST`/`SGST`/`IGST` + HSN/SAC, April–March FY invoice numbering, UPI QR field ready, `Asia/Kolkata` timezone), and **Pilot Billing Mode** (manual NEFT/IMPS/UPI bank-transfer activation + webhook-ready Razorpay adapter) are **locked** — see [06-folder-structure-and-conventions.md](06-folder-structure-and-conventions.md). Remaining commercial/policy items (exact pricing, tier split, advance/conflict edge cases) are tracked in [Section 9](#9-open-product-decisions--assumptions).

---

## 1. Product Overview

### 1.1 Vision
PhotoStudio ERP is a multi-tenant, subscription-based SaaS platform that helps independent photography studios replace paper registers, spreadsheets, and ad-hoc WhatsApp billing with a clean, fast Studio Admin Portal. Each studio subscribes to a SaaS plan and operates in an isolated workspace covering customer records, service catalogs, shoot bookings, print/production orders, GST/tax-ready invoicing (A4 and thermal receipts), customer payment tracking, and core owner dashboards.

### 1.2 Problem Statement
Small and mid-sized photography studios frequently struggle with:
- **Double-booked shoots & lost inquiries:** Dates and advance tokens tracked in notebooks or chats.
- **Blurred bookings vs. production orders:** No clear handoff from a scheduled shoot to post-shoot album/print fulfillment.
- **Unprofessional or inconsistent billing:** Manual numbering, missing tax breakdowns, no fast 58mm/80mm counter receipt printing.
- **Revenue leakage on partial payments:** Difficulty tracking who paid an advance, who owes a balance before album delivery, and how much was collected today.
- **Fragmented SaaS delivery (for Platform Owner):** No automated way to onboard studios, enforce plan tiers, handle overdue subscriptions, or separate platform revenue from studio revenue.

### 1.3 MVP Goals & Success Metrics

| Goal | Primary Metric | Target (First 90 Days Post-Launch) |
| :--- | :--- | :--- |
| Fast studio onboarding | Time from signup to first issued invoice | `< 15 minutes` |
| Reliable core workflow | Percentage of completed bookings converted to invoice | `≥ 80%` |
| Counter-speed billing | Time to create and print a walk-in thermal receipt | `< 45 seconds` |
| Zero tenant leakage | Cross-tenant data exposure incidents | `0` |
| Clean subscription control | Backend entitlement enforcement coverage on gated APIs | `100%` |
| Billing separation | Studio invoices mixed with SaaS invoices | `0` (physically separate tables/series) |

---

## 2. Non-Negotiable Core System Rules

1. **MVP-Only Discipline:** Only the 12 MVP priorities defined in this PRD and [05-mvp-roadmap.md](05-mvp-roadmap.md) are built in Release 1. No Phase 2+ modules may be partially exposed in navigation, APIs, or live database migrations unless strictly documented as harmless schema hooks.
2. **Single Studio Owner Login per Tenant:** In MVP, every studio tenant has **exactly one** `STUDIO_OWNER` login credential. There are **no** separate staff/employee logins, receptionist logins, editor logins, or customer/client portal logins.
3. **Strict Billing Separation:**
   - **Studio Billing** = Studio Owner → End Customer (invoices for shoots/prints, advance tokens, partial payments, refunds, A4/thermal receipts).
   - **SaaS Billing** = Platform Owner (Super Admin) → Studio Owner (subscription plans, trials, renewals, grace periods, SaaS tax invoices).
   - Both domains use separate database tables, separate invoice numbering sequences, separate payment ledgers, separate PDF templates, and separate UI sections.
4. **Backend-Enforced Entitlements:** Subscription plan restrictions (Basic / Advanced / Premium) and usage quotas are **always** enforced on the backend API and service layer. Frontend menu hiding or disabled buttons are strictly UX conveniences, never security boundaries.
5. **Immutable Financial Records:** Issued studio invoices and recorded payments are never hard-deleted or silently overwritten. Corrections use explicit void, credit note, or reversal entries with audit trails.

---

## 3. User Personas

### 3.1 Super Admin (Platform Owner)
- **Who:** The SaaS founder/operator managing the PhotoStudio ERP platform.
- **Goals:** Onboard and manage studio tenants, configure subscription plans/pricing/entitlements, monitor platform health and MRR/subscription status, handle manual bank-transfer activations or support escalations, and maintain tenant compliance/security.
- **Primary Context:** Desktop web browser, dedicated admin route (`/admin`), MFA-protected login.
- **Key Capabilities:**
  - Create, inspect (metadata level), activate, suspend, or archive studio tenants.
  - Manage Basic, Advanced, and Premium plan definitions, feature flags, and quota limits.
  - Grant time-bound plan overrides or grace-period extensions with mandatory audit reasons.
  - View SaaS subscription ledger, renewal pipeline, failed payments, and SaaS invoices.
  - View platform-level audit logs and aggregate operational metrics (active tenants, trial conversions, storage usage).
- **Explicit Boundaries:** Does **not** routinely browse tenant end-customer PII or edit a studio's customer invoices/payments. Any future break-glass support access requires audited justification (see [02-multi-tenant-architecture.md](02-multi-tenant-architecture.md)).

### 3.2 Studio Owner (Tenant Admin)
- **Who:** The owner-operator of an independent photography studio (portrait, wedding, passport/ID print, event, framing, or photo lab shop).
- **Goals:** Manage customer contacts, maintain a service/package price list, schedule shoots without conflicts, track album/print orders through delivery, issue accurate A4 or thermal invoices, collect advances and final balances, and see daily cash flow and pending dues at a glance.
- **Primary Context:** Desktop/laptop at the front desk (with 58mm/80mm thermal printer and/or A4 printer) and mobile/tablet browser on the go.
- **Key Capabilities:** Full CRUD and reporting within their single tenant workspace, subject to their active SaaS plan entitlements and subscription lifecycle state (see [03-subscription-entitlements.md](03-subscription-entitlements.md)).
- **Explicit Boundaries:** Cannot access any other tenant's data, cannot invite staff logins or grant customer logins in MVP, and cannot modify their own subscription status or entitlements except through SaaS billing checkout/plan-change flows.

### 3.3 Non-Personas (Explicitly Excluded in MVP)
- **Studio Staff / Employees / Photographers / Editors:** No login credentials, no role assignment, no attendance/payroll.
- **End Customers (Brides/Grooms/Clients):** No login, no self-service booking portal, no online gallery proofing/selection. Customers interact with the studio offline/via printed or exported invoices shared manually by the Studio Owner.

---

## 4. MVP Scope — 12 Priority Modules

| # | Module / Priority | Core User Value | Primary Artifacts / Capabilities |
| :--- | :--- | :--- | :--- |
| P1 | **Foundation, Auth & Multi-Tenant Core** | Secure, isolated workspace per studio | Signup, single-owner login, JWT + refresh rotation, Super Admin auth, PostgreSQL `tenant_id` + RLS |
| P2 | **Subscription Plans, Entitlements & SaaS Billing** | Monetizable SaaS access control | Basic/Advanced/Premium plans, backend entitlement & quota guards, trial/grace/expiry lifecycle, SaaS ledger |
| P3 | **Super Admin Platform Console** | Operate the SaaS business safely | Tenant directory, suspend/reactivate, plan/override management, SaaS invoice view, audit viewer |
| P4 | **Studio Profile, Branding & Settings** | Print-ready, localized studio identity | Studio name/address/logo, tax ID & tax toggle, currency/timezone, invoice prefixes, A4/Thermal defaults |
| P5 | **Customer Directory (CRM-Lite)** | Fast repeat-customer lookup | Create/edit/search customers, phone/email duplicate warning, booking/order/due summary (no customer login) |
| P6 | **Services & Packages Catalog** | Standardized pricing & faster billing | Photography services, shoot packages, print products, base price, tax rate, optional duration/notes (no stock count) |
| P7 | **Bookings & Shoot Calendar** | Never miss or double-book a shoot | Event/shoot date-time slots, venue/notes, package link, conflict warning, booking token reference, convert to Order/Invoice |
| P8 | **Orders & Production Workflow** | Track post-shoot/print deliverables | Line items, due date, linear status (`Pending → In Progress → Ready → Delivered`), optional link to Booking |
| P9 | **Studio Invoicing (Customer Billing)** | Accurate, compliant customer bills | Standalone or converted from Booking/Order, tax & discounts, draft vs issued immutability, sequential numbering, void/credit note |
| P10 | **A4 & Thermal Print Engine** | Instant desk & client-ready prints | A4 Tax Invoice/Receipt + downloadable PDF, 58mm & 80mm Thermal POS Receipt CSS templates, reprint watermark/indicator |
| P11 | **Customer Payments & Due Tracking** | Close every pending balance | Advance/partial/full payments, Cash/UPI/Card/Bank modes, balance/overdue tracking, payment receipt, refund/reversal |
| P12 | **Dashboard, Basic Reports & Hardening** | Daily clarity & launch readiness | Owner KPI cards, daily collection, pending dues, upcoming shoots, order board, gated CSV export, rate limits & launch checks |

---

## 5. Core Product Workflows

### 5.1 Booking vs. Order Workflow

A core distinction in PhotoStudio ERP is separating **time/event reservations** (**Bookings**) from **deliverable/production fulfillment** (**Orders**), while allowing flexible paths to invoicing for both wedding studios and walk-in print shops.

#### Booking vs. Order Comparison

| Dimension | Booking | Order |
| :--- | :--- | :--- |
| **Primary Purpose** | Reserve a date, time slot, and service/package for a future shoot or event | Track tangible deliverables/jobs (prints, frames, albums, edits, passport photos) |
| **Typical Example** | Wedding shoot on 14 Feb, 6:00 PM–11:00 PM | 1 Wedding Album (40 sheets) + 2 Framed Prints (12x18) + Edited Pen Drive |
| **Time Anchor** | `event_start_at`, `event_end_at`, `venue` | `order_date`, `due_date`, `delivered_at` |
| **Conflict Check** | Warns on overlapping confirmed shoots (non-blocking override allowed for multi-crew owners) | No calendar conflict check; sorted by due date / urgency |
| **Financial Trigger** | Optional booking advance/token linked via invoice or advance payment | Full or partial billing on creation, readiness, or delivery |
| **Prerequisite** | Requires Customer | Requires Customer; **Booking link is optional** (supports walk-in orders) |

#### Unified Commercial Flow

```mermaid
flowchart LR
    C["Customer (CRM-Lite)"] --> B["Booking (Scheduled Shoot)"]
    C --> O["Order (Walk-in / Print / Deliverable)"]
    C --> I["Invoice (Standalone Walk-in Bill)"]
    B -->|"Convert after / before shoot"| O
    B -->|"Bill shoot package or advance"| I
    O -->|"Generate invoice"| I
    I --> P["Payment Ledger (Advance / Partial / Full)"]
    I --> PR["Print Engine (A4 / 58mm / 80mm Thermal)"]
    P --> R["Payment Receipt (A4 / Thermal)"]
```

#### Booking State Machine

```mermaid
stateDiagram-v2
    [*] --> Inquiry
    Inquiry --> Confirmed: "Schedule & confirm (optional advance)"
    Inquiry --> Cancelled: "Owner cancels"
    Confirmed --> Completed: "Shoot finished"
    Confirmed --> Rescheduled: "Update date/time"
    Rescheduled --> Confirmed: "New slot saved"
    Confirmed --> NoShow: "Client did not arrive"
    Confirmed --> Cancelled: "Cancel (handle advance refund/forfeit)"
    Completed --> [*]
    NoShow --> [*]
    Cancelled --> [*]
```

#### Order State Machine

```mermaid
stateDiagram-v2
    [*] --> Pending
    Pending --> InProgress: "Start editing / printing / lab work"
    InProgress --> Ready: "Deliverables ready for pickup"
    Ready --> Delivered: "Handed over to customer"
    Pending --> Cancelled: "Cancel before work starts"
    InProgress --> Cancelled: "Cancel with reason"
    Ready --> InProgress: "Rework requested"
    Delivered --> [*]
    Cancelled --> [*]
```

**Key Edge Cases & Rules:**
- **Optional Conversion:** One Booking can spawn **zero, one, or multiple Orders** (e.g., main wedding album + extra parent albums ordered later). One Booking or Order can link to **one or multiple Invoices** (e.g., advance/milestone invoice + final balance invoice), preventing duplicate line-item billing by tracking billed quantities/references.
- **Walk-in Fast Path:** A passport-photo or quick-print customer skips Booking completely — Studio Owner creates a direct Invoice (optionally creating a quick Customer inline) and prints a thermal receipt in `< 45s`.
- **Reschedule History:** Rescheduling updates `event_start_at`/`event_end_at` and appends a history note so the original date is preserved in the timeline.
- **Delivery Warning on Unpaid Balance:** Moving an Order to `Delivered` when linked invoice(s) have `balance_due > 0` shows a non-blocking warning (`"₹X balance still pending — Deliver anyway?"`) requiring owner confirmation.

---

### 5.2 Invoice Creation & A4 / Thermal Print Workflow

#### Invoice Lifecycle & Immutability

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Issued: "Assign sequential number & lock snapshot"
    Draft --> Discarded: "Delete allowed only in Draft"
    Issued --> PartiallyPaid: "Payment < Grand Total"
    Issued --> Paid: "Payment == Grand Total"
    PartiallyPaid --> Paid: "Remaining balance cleared"
    Issued --> Void: "Void before delivery (reason required)"
    PartiallyPaid --> CreditNote: "Issue adjustment / refund note"
    Paid --> CreditNote: "Partial or full refund via credit note"
    Void --> [*]
    Discarded --> [*]
```

#### Calculation & Numbering Rules
- **Deterministic Calculation Order (Integer Minor Units, e.g., paise/cents):**
  1. `line_subtotal = quantity × unit_price_minor` (supports decimal qty such as `1.5` hours or integer prints, rounded half-up to minor unit)
  2. `line_discount` (flat amount or percentage, capped at `line_subtotal`)
  3. `line_taxable = line_subtotal − line_discount`
  4. `invoice_level_discount` (allocated proportionally across taxable lines so tax stays mathematically accurate)
  5. `line_tax = round_half_up(taxable_after_alloc × tax_rate_bps / 10000)` (supports tax-inclusive or tax-exclusive mode per studio setting)
  6. `round_off_minor` (optional nearest-unit rounding, e.g., nearest ₹1 / $1, tracked explicitly as a line figure — never hidden)
  7. `grand_total_minor = sum(taxable) + sum(tax) + round_off_minor`
- **Immutable Snapshots on Issue:** On transition `Draft → Issued`, the server freezes **studio legal name, address, tax ID, customer name/phone/address/tax ID, line item descriptions, unit prices, tax rates, and totals**. Later changes to the customer profile or service catalog **never** alter historical issued invoices.
- **Sequential Per-Tenant Numbering:** Assigned strictly inside a DB transaction using a row-locked `document_sequences` record **only upon Issue** (never on Draft), preventing accidental gaps from discarded drafts. Format configurable per studio (e.g., `INV/2026-27/0001`, `RCPT-0001`, `CN-0001`).
- **No Hard Delete on Issued Invoices:** Issued invoices can only be `Void` (if unpaid and permitted by policy, with mandatory reason) or adjusted via a **Credit Note** referencing `original_invoice_id`.

#### A4 vs. Thermal Print Specification

| Aspect | A4 Print / PDF | Thermal POS Receipt (`58mm` / `80mm`) |
| :--- | :--- | :--- |
| **Primary Use Case** | Wedding/event tax invoices, formal B2B/family copies, WhatsApp/email PDF attachment | Walk-in counter receipts, passport/print slips, quick payment acknowledgements |
| **Paper Dimensions** | ISO A4 (`210mm × 297mm`), portrait, safe `12mm` margins | Continuous roll: `58mm` (approx. `48mm` printable) or `80mm` (approx. `72mm` printable), dynamic height |
| **Content Density** | Full studio branding/logo, legal address, tax ID, customer address/tax ID, SKU/description, HSN/SAC (optional), qty, rate, discount, tax breakup (e.g., CGST/SGST or IGST or VAT), grand total in words, payment history table, balance due, bank/UPI QR image (optional), terms & authorized signatory | Studio name & phone (optional compact monochrome logo & tax ID), invoice #, date/time, customer name & phone, compact 2-line items (`Name / Qty x Rate = Total`), subtotal/discount/tax/total, paid & balance due, payment mode, short footer thank-you note |
| **Rendering Mechanism** | Clean print-specific HTML/CSS (`@media print` + `@page { size: A4; }`) **plus** server-generated downloadable PDF for Advanced/Premium (or all plans — confirm in [03-subscription-entitlements.md](03-subscription-entitlements.md)) | Clean `@media print` thermal HTML/CSS with `@page { size: 80mm auto; margin: 2mm; }` (and `58mm` variant), high-contrast crisp black/white typography, zero gradients/shading |
| **Status Indicators** | Diagonal subtle watermark for `DRAFT`, `VOID`, or `DUPLICATE COPY` (on reprint) | Bold header banner: `*** DRAFT ***`, `*** VOID ***`, or `** REPRINT **` |
| **Security / Integrity** | Renders solely from frozen immutable snapshot (never client-supplied totals) | Same server snapshot source; all text HTML-escaped |

> **Print Note:** MVP targets **browser print dialog** (works reliably across Windows/Mac USB & Wi-Fi thermal printers using vendor OS drivers). Direct WebUSB / ESC-POS raw byte printing and silent kiosk printing are deferred to Phase 2+ due to browser/driver fragmentation.

---

### 5.3 Customer Payment Tracking Workflow (Studio Billing)

```mermaid
sequenceDiagram
    actor Owner as Studio Owner
    participant UI as Studio Admin Portal
    participant API as Backend API
    participant DB as Studio Billing Tables (RLS)

    Owner->>UI: Record Payment (Invoice or Advance, Amount, Mode, Ref #)
    UI->>API: POST /api/v1/payments (Idempotency-Key)
    API->>DB: Verify tenant, active subscription & invoice ownership
    API->>DB: Validate amount > 0 & remaining balance (unless advance)
    DB-->>DB: Insert payment + allocation; recompute invoice paid/balance status
    DB-->>DB: Append audit log entry
    API-->>UI: 201 Created (Payment Receipt + updated Invoice status)
    Owner->>UI: Print Receipt (A4 or Thermal)
```

#### Payment Scenarios Supported in MVP
1. **Advance / Token Payment:** Received when a Booking or Order is confirmed, before final delivery. Recorded as either an **Advance Payment** allocated to a milestone/proforma-free issued invoice **or** an **Unallocated Customer Advance** (`customer_id`, optional `booking_id` / `order_id`) that can be applied against an invoice when issued.
2. **Partial Payment:** Multiple installment payments against one `Issued` invoice (e.g., 30% booking, 50% shoot day, 20% album delivery). `balance_due = grand_total − net_allocated_payments − credit_notes`.
3. **Full Settlement:** Single payment clearing `balance_due` to `0`, transitioning invoice to `Paid`.
4. **Payment Modes:** `cash`, `upi`, `card`, `bank_transfer`, `cheque`, `other` — with optional `reference_number` (UTR / last 4 digits / cheque #) and `received_at` date.
5. **Reversal / Refund:** Issued payments are never deleted. Corrections create a linked `refund` or `reversal` entry (negative cash-flow ledger record with mandatory reason), automatically reopening the invoice's `balance_due` and moving status from `Paid` back to `PartiallyPaid` or `Issued`.
6. **Overdue Tracking:** Any `Issued` or `PartiallyPaid` invoice with `due_date < today (studio timezone)` and `balance_due > 0` surfaces automatically in the **Overdue / Pending Dues** view and dashboard KPI.

#### Strict Separation Reminder: Studio Billing vs. SaaS Billing
- Studio Payments **never** trigger SaaS subscription changes and **never** use payment gateway webhook tables meant for SaaS plans.
- Studio Owners collect directly from customers offline (or via their own external UPI/POS machine) and **record** the payment in PhotoStudio ERP. Online payment links / gateway collection on behalf of studios are **out of scope for MVP**.

---

## 6. Out-of-Scope Items (Deferred to Phase 2+)

The following modules and capabilities are **strictly excluded** from MVP implementation. Do not add UI routes, dead menu placeholders, or unrequested tables for them in MVP.

| Deferred Module / Capability | Why Deferred in MVP | Lightweight Future Hook (Design Awareness Only) |
| :--- | :--- | :--- |
| **Projects** | Complex multi-milestone shoots & task boards add heavy UX before core Booking→Order→Invoice flow is validated | Keep `order.booking_id` nullable and use UUID primary keys so `project_id` can be added as nullable FK later |
| **Quotations / Estimates** | Separate quote versioning, expiry & approval flow slows MVP launch; owners can use Booking notes or Draft invoices early on | Keep `document_sequences.doc_type` extensible enum (`invoice`, `credit_note`, `receipt`) for future `quotation` |
| **Expenses** | Full P&L expense tracking, categories, and receipt OCR are secondary to revenue collection | Dashboard clearly labels figures as **Collections / Revenue**, not Net Profit |
| **Employees / Staff Management** | Prompt mandates single Studio Owner login; payroll, commissions, and shift assignment are Phase 2+ | Keep `permissions[]` vocabulary defined in architecture docs and `created_by_user_id` on domain rows |
| **Inventory** | Stock counts, frame/paper SKU deductions, vendor POs, and low-stock alerts are a distinct ERP domain | `service_catalog.item_type` (`service`, `package`, `product`) allows future stock tracking opt-in |
| **Multi-Branch** | Branch-scoped data isolation, transfers, and per-branch numbering multiply tenant complexity | Use `tenant_id` cleanly; future `branch_id` can sit underneath `tenant_id` as a nullable/default scope |
| **Marketing & Leads** | Lead pipelines, campaign attribution, coupons, and automated follow-ups belong after core retention | Keep Customer `source` as an optional free-text/tag field only if needed — no lead funnel module |
| **AI Business Features** | AI pricing suggestions, forecasting, auto-captioning, or chatbot require baseline historical data first | Clean structured analytics events and normalized financial rows make future ML/AI trivial |
| **Shopify Integration** | Two-way product/order sync, OAuth app review, and webhook reconciliation are enterprise Phase 2+ | Clean service catalog codes and modular REST API layer |
| **Staff & Customer Login Portals** | Violates MVP single-owner login rule | Auth model isolates `users` role field (`STUDIO_OWNER`, `SUPER_ADMIN`) |
| **Client Photo Proofing / Galleries** | Heavy S3/CDN bandwidth, watermarking, and large-file ingestion pipelines | File storage bucket prefix pattern supports future asset categories |
| **Online Payment Gateway for Studio→Customer** | Requires KYC/sub-merchant onboarding (Razorpay Route / Stripe Connect) and regulatory overhead | `payments.mode` + `reference_number` handle manual UPI/Card/Bank capture cleanly |
| **Direct ESC/POS / Raw Thermal Printing** | OS/USB driver variance across browsers | Browser CSS 58mm/80mm covers MVP; print payload JSON stays structured for future native agent |
| **Automated WhatsApp / SMS Reminders** | Requires DLT/Meta template approval & per-message billing | Manual click-to-share / downloadable PDF covers MVP; optional notification log hook only |

---

## 7. Non-Functional Requirements (MVP Baseline)

| Category | Requirement |
| :--- | :--- |
| **Availability** | `99.5%` monthly target during MVP pilot (planned maintenance windows communicated in advance) |
| **Performance** | `p95 < 300ms` for standard CRUD APIs; `p95 < 2s` for A4 PDF generation; customer search responsive `< 200ms` up to 50k records/tenant |
| **Browser & Device Support** | Latest 2 versions of Chrome, Edge, Safari, Firefox; responsive down to `375px` mobile viewport for quick lookups & bookings |
| **Data Accuracy** | All money stored in integer minor units (`BIGINT`) with zero floating-point arithmetic; timestamps stored in UTC, rendered in tenant IANA timezone |
| **Localization Readiness** | UTF-8 throughout; configurable currency code (`INR`, `USD`, etc.), date format, and tax label (`GST`, `VAT`, `Tax`, or `None`) per tenant |
| **Data Durability** | Automated daily encrypted DB backups + PITR (target `RPO ≤ 15 min`, `RTO ≤ 2 hours`) |
| **Security & Privacy** | Strict cross-tenant isolation, backend entitlement enforcement, immutable audit logs — detailed in [04-security-compliance.md](04-security-compliance.md) |
| **Accessibility** | Keyboard-navigable forms, high-contrast status badges (never color-only), printable legible fonts |

---

## 8. Cross-Document Map

- **[02-multi-tenant-architecture.md](02-multi-tenant-architecture.md):** Tenant isolation (`tenant_id` + RLS), schema boundaries, auth flow, Super Admin control plane, API conventions.
- **[03-subscription-entitlements.md](03-subscription-entitlements.md):** Basic / Advanced / Premium entitlement matrix, backend guards, grace period & expiry state machine, SaaS billing lifecycle.
- **[04-security-compliance.md](04-security-compliance.md):** JWT/refresh rotation, tenant-spoofing defense, RBAC, rate limiting, audit logs, PII/file upload security, secrets rules.
- **[05-mvp-roadmap.md](05-mvp-roadmap.md):** Step-by-step build checklist, dependencies, acceptance criteria for all 12 MVP priorities, and launch gates.
- **[06-folder-structure-and-conventions.md](06-folder-structure-and-conventions.md):** Locked tech stack, monorepo folder tree, coding/naming rules, API envelope, SQLAlchemy/Alembic & frontend conventions.

---

## 9. Open Product Decisions & Assumptions

**Locked Product Decisions (v1.1):**
- **Launch Market & Tax Regime:** **India-first** (`INR` / integer paise, GST `CGST`/`SGST`/`IGST` + HSN/SAC codes, April–March FY numbering e.g. `INV/2026-27/0001`, UPI QR field ready, `Asia/Kolkata` default timezone), with per-tenant configurable tax toggle so non-GST or future international studios remain supported.
- **Pilot Billing Mode:** Manual NEFT/IMPS/UPI bank-transfer activation by Super Admin first, with webhook-ready `SaasBillingProvider` (Razorpay-ready).

**Remaining Open Decisions (Confirm Before Feature Coding):**

1. **Default Print Formats per Plan:** Should **58mm/80mm Thermal Print** and **A4 PDF Download** be included in **Basic**, or gated to **Advanced/Premium**? (See proposed split in [03-subscription-entitlements.md](03-subscription-entitlements.md).)
2. **Advance Payments Without an Invoice:** Confirm whether Studio Owners may record an **unallocated advance** at Booking time (applied later to an Invoice) *or* if every advance must immediately create a receipt/invoice. *Baseline supports unallocated advances linked to `customer_id` + optional `booking_id`/`order_id`.*
3. **Booking Conflict Behavior:** Should overlapping shoots be a **soft warning** (owner can override, since one owner may hire freelancers) or a **hard block**? *Baseline assumes soft warning.*
4. **Overpayment Handling:** Should recording a payment larger than `balance_due` be blocked (`422`), or allowed as customer credit? *Baseline blocks invoice over-allocation and records excess only via explicit unallocated advance.*
5. **Void vs. Credit Note Policy:** For GST-registered Indian studios, verify CA preference on allowing `Void` on same-day unpaid invoices vs. always issuing a `Credit Note`.
6. **WhatsApp Sharing in MVP:** Confirm whether MVP includes only a downloadable PDF + `wa.me` manual share link (zero API approval required) vs. paid WhatsApp Business API integration (deferred recommended).
