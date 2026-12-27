# PhotoStudio ERP — Subscription Plans, Entitlements & SaaS Billing

| Field | Value |
| :--- | :--- |
| **Product** | PhotoStudio ERP (Studio Admin Portal) |
| **Document** | `03-subscription-entitlements.md` |
| **Version** | 1.1 (Tech Stack Locked — India-First MVP Baseline) |
| **Status** | Pilot Mode Locked (Manual Bank Transfer + Razorpay-Ready) |
| **Rule** | **100% Backend-Enforced; Studio Billing ≠ SaaS Billing** |

> **Commercial Baseline Notice:** **India-first** currency (`INR`, integer paise), **April–March FY** numbering, and **Pilot Billing Mode** (manual NEFT/IMPS/UPI activation + Razorpay-ready webhook interface) are locked. Exact plan pricing, monthly caps, trial days, and grace durations remain configurable database values pending sign-off in [Section 8](#8-open-commercial--billing-decisions). **No Phase 2+ modules** are included in any tier below.

---

## 1. Fundamental Separation: SaaS Billing vs. Studio Billing

| Attribute | SaaS Billing (Platform → Studio Owner) | Studio Billing (Studio Owner → End Customer) |
| :--- | :--- | :--- |
| **Parties** | Platform Owner collects from Studio Owner | Studio Owner collects from Customer |
| **Purpose** | Access rights, plan tier, usage quotas, platform revenue | Photography shoots, albums, prints, studio revenue |
| **Tables** | `plans`, `plan_entitlements`, `subscriptions`, `tenant_entitlement_overrides`, `tenant_usage_counters`, `saas_invoices`, `saas_payments`, `saas_webhook_events` | `invoices`, `invoice_items`, `payments`, `payment_allocations`, `credit_notes`, `print_snapshots` |
| **Numbering Series** | Platform-global (e.g., `SAAS-2026-0001`) | Per-tenant isolated (e.g., `INV/2026-27/0001`) |
| **Payment Collection** | Pilot: Manual NEFT/IMPS/UPI activation by Super Admin; Gateway-ready (Razorpay) | Offline/external capture logged manually by owner (Cash, UPI, Card, Bank) |
| **Tax Identity** | SaaS Platform legal entity & tax ID | Each Studio's own legal entity & tax ID |
| **API Prefix** | `/api/v1/billing/*`, `/api/v1/admin/*`, `/api/v1/webhooks/saas/*` | `/api/v1/invoices/*`, `/api/v1/payments/*` |
| **Effect on Login/Access** | Directly controls subscription state & backend entitlements | Never affects SaaS subscription access |

---

## 2. Proposed MVP Plan Tiers (Basic, Advanced, Premium)

Only **MVP modules** map to plans. Every tier gets core security, tenant isolation, single `STUDIO_OWNER` login, and full access to historical invoice reads/SaaS billing self-service.

| Feature / Quota Key | Type | Basic (Starter) | Advanced (Growth) | Premium (Pro Studio) | Enforcement Point |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `dashboard_basic` | boolean | Yes | Yes | Yes | `/dashboard/summary` |
| `customers` | boolean | Yes | Yes | Yes | `/customers/*` |
| `max_customers` | limit | `300` | `2,500` | `25,000` (soft unlimited fair-use) | `POST /customers` |
| `services_catalog` | boolean | Yes | Yes | Yes | `/api/v1/services/*` |
| `max_catalog_items` | limit | `50` | `250` | `1,000` | `POST /api/v1/services` |
| `bookings` | boolean | Yes | Yes | Yes | `/bookings/*` |
| `max_monthly_bookings` | limit | `50 / mo` | `300 / mo` | `Unlimited (-1)` | `POST /bookings` |
| `orders` | boolean | Yes | Yes | Yes | `/orders/*` |
| `max_monthly_orders` | limit | `75 / mo` | `500 / mo` | `Unlimited (-1)` | `POST /orders` |
| `invoices` | boolean | Yes | Yes | Yes | `/invoices/*` |
| `max_monthly_invoices` | limit | `75 / mo` | `500 / mo` | `Unlimited (-1)` | `POST /invoices/:id/issue` |
| `payments` | boolean | Yes | Yes | Yes | `/payments/*` |
| `print_a4` | boolean | Yes (browser print) | Yes | Yes | `/invoices/:id/print?format=a4` |
| `print_thermal` | boolean | No *(or Yes — confirm)* | Yes (`58mm` & `80mm`) | Yes (`58mm` & `80mm`) | `/invoices/:id/print?format=thermal*` |
| `pdf_download` | boolean | No *(browser print-to-PDF)* | Yes (server PDF) | Yes (server PDF) | `/invoices/:id/pdf` |
| `custom_branding` | boolean | Basic (studio name only) | Yes (logo + custom terms) | Yes (logo + UPI QR + custom header/footer + prefix control) | `PATCH /studio/profile` + print renderer |
| `reports_basic` | boolean | Yes (daily cash + pending dues) | Yes | Yes | `/reports/basic/*` |
| `reports_advanced` | boolean | No | Yes (date-range tax/service summary) | Yes (+ overdue aging & YoY trends) | `/reports/advanced/*` |
| `export_csv` | boolean | No | Yes | Yes | `/reports/*?export=csv` |
| `audit_view_self` | boolean | No | No | Yes (own tenant audit history) | `/studio/audit-logs` |
| `max_storage_mb` | limit | `100 MB` | `500 MB` | `2,048 MB` | `POST /files/upload` |
| `priority_support` | boolean | No | Standard Email | Priority Support | Metadata/ops badge |

> **Important Note on `-1` (Unlimited):** Still apply global anti-abuse API rate limits and sanity caps (e.g., max `50,000` invoices/day) even on Premium plans so automated loops cannot exhaust DB storage.

> **Important Note on Historical Data:** If a studio downgrades (e.g., from Advanced to Basic) and already has `800` customers or past thermal-printed invoices:
> - Existing records are **never deleted** and remain **readable**.
> - Creating **new** customers is blocked (`QUOTA_EXCEEDED`) until total drops below `300` or the studio upgrades.
> - Historical issued invoices remain viewable and A4-printable so the studio stays legally tax-compliant!

---

## 3. Entitlement Data Model & Resolution Order

### 3.1 Tables
- **`plans`**: `id`, `code` (`basic`, `advanced`, `premium`), `name`, `billing_interval` (`monthly`, `yearly`), `price_minor`, `currency`, `plan_version` (`INT`), `is_active`, `is_public`.
- **`plan_entitlements`**: `plan_id`, `feature_key`, `value_type` (`boolean`, `integer_limit`, `enum`), `bool_value`, `int_value` (`-1` = unlimited), `text_value`. Unique on `(plan_id, feature_key)`.
- **`subscriptions`**: `id`, `tenant_id`, `plan_id`, `plan_version`, `status`, `trial_ends_at`, `current_period_start`, `current_period_end`, `grace_ends_at`, `read_only_ends_at`, `cancel_at_period_end`, `external_customer_id`, `external_subscription_id`, `version`.
- **`tenant_entitlement_overrides`**: `id`, `tenant_id`, `feature_key`, `override_value`, `reason`, `expires_at` (required non-null for MVP!), `created_by_admin_id`.
- **`tenant_usage_counters`**: `tenant_id`, `metric_key` (`customers_total`, `catalog_total`, `bookings_monthly`, `orders_monthly`, `invoices_monthly`, `storage_bytes`), `period_key` (`'total'` for lifetime caps, `'YYYY-MM'` in tenant timezone for monthly caps), `current_value`, `updated_at`.

### 3.2 Precedence Resolution Order (Highest Wins)

```text
1. Platform Global Kill Switch   (incident/maintenance emergency off)
2. Tenant Hard Status            (suspended / archived -> block immediately)
3. Subscription Lifecycle Gate   (expired -> read-only; billing & auth still open)
4. Active Tenant Override        (unexpired, audited Super Admin override)
5. Assigned Plan Entitlement     (bound to subscription.plan_id + plan_version)
6. Default Deny                  (missing feature_key ALWAYS evaluates to FALSE / 0)
```

### 3.3 Plan Versioning & Grandfathering
Never mutate an active plan's live limits silently in-place without deciding how existing paying subscribers are affected. Increment `plan_version` (or create a new `plans` row with `is_public = true` and mark old row `is_public = false`) so existing annual subscribers keep promised entitlements until renewal unless intentionally migrated.

### 3.4 Caching & Immediate Invalidation
- Resolved entitlements object per `tenant_id` may be cached for **60 seconds** (Redis/memory) under key `entitlements:{tenant_id}`.
- **Mandatory Synchronous Invalidation:** Immediately delete `entitlements:{tenant_id}` whenever:
  - SaaS webhook changes subscription status or plan
  - Super Admin suspends tenant, changes plan, or adds/removes an override
  - Owner completes upgrade checkout
- Fail-closed rule: if cache is unavailable, load directly from PostgreSQL (never default-allow!).

---

## 4. Backend Guard & Middleware Design

### 4.1 Execution Pipeline (Every Tenant API Request)

```mermaid
flowchart LR
    A["1. Auth Guard (Verify JWT, Session)"] --> B["2. Tenant Status Guard (Not Suspended/Archived)"]
    B --> C["3. Subscription Write Guard (If Mutating: Block Read-Only/Expired)"]
    C --> D["4. Feature Entitlement Guard (requireEntitlement)"]
    D --> E["5. Quota Guard (Atomic Check in DB Tx)"]
    E --> F["6. Domain Service + PostgreSQL RLS"]
```

### 4.2 Declarative Guard Interface (Framework-Agnostic Pseudocode)

```text
// Route metadata — every non-public tenant endpoint MUST declare its policy.
// CI startup check fails build if any route lacks an explicit policy decorator!

@Route("POST /api/v1/bookings")
@RequireRole("STUDIO_OWNER")
@RequireWritableSubscription()
@RequireEntitlement("bookings")
@ConsumeQuota(metric = "bookings_monthly", delta = 1, limitKey = "max_monthly_bookings")
function createBooking(ctx, dto):
    ...

@Route("GET /api/v1/invoices/:id/print")
@RequireRole("STUDIO_OWNER")
@AllowInReadOnly() // Historical tax compliance
@RequireDynamicPrintEntitlement(query.format) // thermal -> print_thermal (or bypass if historical reprint)
function printInvoice(ctx, id, format):
    ...

@Route("POST /api/v1/billing/checkout")
@RequireRole("STUDIO_OWNER")
@BypassSubscriptionWriteGuard() // Expired owners MUST be able to pay & renew!
function startSaasCheckout(ctx, dto):
    ...
```

### 4.3 Preventing Concurrent Quota Bypass (Race Condition Safe)
Checking `SELECT COUNT(*) < limit` outside a lock allows 10 parallel requests to bypass a cap of `75` invoices! Always enforce quotas inside the domain write transaction:

```sql
-- Inside withTenantTx(tenantId):
INSERT INTO tenant_usage_counters (tenant_id, metric_key, period_key, current_value)
VALUES ($1, 'invoices_monthly', '2026-12', 0)
ON CONFLICT (tenant_id, metric_key, period_key) DO NOTHING;

-- Serialize concurrent mutations for this tenant + metric only
SELECT current_value
FROM tenant_usage_counters
WHERE tenant_id = $1 AND metric_key = 'invoices_monthly' AND period_key = '2026-12'
FOR UPDATE;

-- In service: if limit != -1 AND current_value + delta > limit -> ROLLBACK & throw 403 QUOTA_EXCEEDED
-- Otherwise update counter + execute domain INSERT/issue in the SAME transaction -> COMMIT
```

### 4.4 Monthly Quota Period Semantics
- Monthly quota metrics (`bookings_monthly`, `orders_monthly`, `invoices_monthly` with `period_key = 'YYYY-MM'`) reset on the **1st of each calendar month in the tenant's configured timezone** (simpler, predictable, and avoids confusion with mid-month upgrades — document exact choice vs. billing-cycle reset in Section 8).
- **Draft invoices do NOT consume `max_monthly_invoices`**; issuing (`Draft → Issued`) consumes 1 unit. Voiding an issued invoice does **not** refund the quota unit (prevents issue-print-void abuse).
- **Storage quota (`max_storage_mb`):** Incremented on file upload, decremented when file is deleted from object storage.

### 4.5 HTTP Error Contract for Gated Access
Use **`403 Forbidden`** consistently with structured machine-readable codes (widely handled by proxies/SDKs, unlike inconsistent `402 Payment Required` handling):

```json
{
  "success": false,
  "error": {
    "code": "QUOTA_EXCEEDED",
    "message": "You have reached your monthly limit of 75 issued invoices on the Basic plan.",
    "details": {
      "metric": "invoices_monthly",
      "limit": 75,
      "used": 75,
      "period": "2026-12",
      "upgradeUrl": "/billing/plans"
    },
    "requestId": "req_01J..."
  }
}
```

| Code | When Returned | Frontend UX Action |
| :--- | :--- | :--- |
| `ENTITLEMENT_NOT_IN_PLAN` | Boolean feature is `false` for tenant plan | Show contextual upgrade prompt (never silently fail) |
| `QUOTA_EXCEEDED` | Action would exceed numeric plan cap | Show usage bar (`75/75`) + Upgrade CTA |
| `SUBSCRIPTION_READ_ONLY` | `grace_period` subscription attempting create/update/delete studio mutations | Show persistent banner + Renew button |
| `SUBSCRIPTION_INACTIVE` | `expired` or `cancelled` subscription hitting non-billing routes | Redirect to Renewal / Billing screen |
| `TENANT_SUSPENDED` | `suspended` tenant or subscription hitting non-billing routes | Redirect to Account Suspended / Contact Support screen |

### 4.6 Frontend Hydration Rule
`GET /api/v1/subscriptions/current` (and `GET /api/v1/auth/me`) returns the tenant's effective `{ status, planCode, entitlements, usage, trialEndsAt, currentPeriodEnd, graceEndsAt }` so the UI can show clean badges, lock icons, usage meters, and upgrade prompts. **The client never sends plan/feature flags back to the API, and hiding a button never substitutes for a backend guard.**

---

## 5. Subscription Lifecycle, Grace Period & Expiry Handling

### 5.1 State Machine

```mermaid
stateDiagram-v2
    [*] --> Trialing: "Tenant registers (14d default)"
    Trialing --> Active: "First SaaS payment succeeded"
    Trialing --> Expired: "Trial ends unpaid"
    Trialing --> Cancelled: "Owner cancels trial"

    Active --> Active: "Renewal payment succeeded"
    Active --> PastDue: "Renewal charge failed (retry window)"
    Active --> Cancelled: "Cancel at period end reached"

    PastDue --> Active: "Dunning retry / manual payment succeeds"
    PastDue --> GracePeriod: "Retries exhausted / period ended + grace"

    GracePeriod --> Active: "Owner pays or admin extends"
    GracePeriod --> Expired: "Grace ends unpaid (7d default)"

    Expired --> Active: "Owner pays renewal"
    Expired --> Suspended: "Read-only window ends (30d default)"

    Suspended --> Active: "Paid + verified (or admin reactivates)"
    Cancelled --> Active: "Owner resubscribes"

    Active --> Suspended: "Manual Super Admin suspension (policy/abuse)"
```

### 5.2 Access Matrix by Lifecycle State (Aligned with `guards.py`)

| Action | Trialing | Active | Past Due | Grace Period (Read-Only) | Expired | Cancelled | Suspended |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Login / `GET /api/v1/auth/me` | Yes | Yes | Yes | Yes | Yes (billing access) | Yes (billing access) | Limited (login blocked if tenant suspended) |
| Read Studio Data (`GET`/`HEAD`/`OPTIONS`) | Yes | Yes | Yes | **Yes** | **Blocked (`403 SUBSCRIPTION_INACTIVE`)** | **Blocked (`403 SUBSCRIPTION_INACTIVE`)** | **Blocked (`403 TENANT_SUSPENDED`)** |
| Create/Edit/Delete Studio Data | Yes | Yes | Yes | **Blocked (`403 SUBSCRIPTION_READ_ONLY`)** | **Blocked (`403 SUBSCRIPTION_INACTIVE`)** | **Blocked (`403 SUBSCRIPTION_INACTIVE`)** | **Blocked (`403 TENANT_SUSPENDED`)** |
| Access `/api/v1/subscriptions/*` & Renewal Requests | Yes | Yes | Yes | Yes | **Yes** | **Yes** | Admin reactivation required |
| Super Admin Manual Reactivation / Override | Yes | Yes | Yes | Yes | Yes | Yes | Yes |

> **Implementation Alignment Note:** `backend/app/modules/subscriptions/guards.py` strictly enforces this table (`trialing`/`active`/`past_due` writable; `grace_period` read-only with `403 SUBSCRIPTION_READ_ONLY`; `expired`/`cancelled` blocked with `403 SUBSCRIPTION_INACTIVE`; `suspended` blocked with `403 TENANT_SUSPENDED`). Routes explicitly handling historical tax-invoice print compliance can opt in via `allow_when_inactive=True` when implemented in P10.

### 5.3 Proposed Default Durations & Reminder Schedule
*(All values stored in config/`platform_settings`, never hard-coded.)*
- **Free Trial:** `14 days` (no credit card required for MVP frictionless signup; defensive clock check immediately treats lapsed trials as `expired`).
- **Past Due / Auto-Retry Window:** `3 days` (writable while payment gateway retries at Day 0, Day 1, Day 3).
- **Grace Period:** `7 days` after `current_period_end` (**read-only**: existing data readable; mutations return `403 SUBSCRIPTION_READ_ONLY`; persistent renewal banner shown).
- **Expired / Cancelled:** Access to studio operational routes is blocked (`403 SUBSCRIPTION_INACTIVE`) while `/api/v1/subscriptions/*` stays open for renewal; **data is retained safely**.
- **Suspended:** Blocked (`403 TENANT_SUSPENDED`) until Super Admin reactivates or payment is verified; **data is retained safely**.
- **Retention & Archival Policy:** Never silently delete tenant financial data on expiry! Archive inactive tenants after configurable retention (e.g., `180 days`–`1 year` notice series, subject to statutory tax compliance & privacy law).
- **Automated Reminders (Email + In-App Banner):**
  - Trial: `T-7`, `T-3`, `T-1`, `T+0 (Trial Ended)`
  - Active Renewal: `T-7`, `T-1`
  - Grace Period: `T+0 (Grace Started)`, `T+3`, `T+6 (Final Warning)`
  - Expired: `T+0 (Read-Only Started)`, `T+15`, `T+28`

---

## 6. SaaS Billing Lifecycle

### 6.1 Gateway-Agnostic Adapter Pattern (Pilot: Manual + Razorpay-Ready)
Wrap payment gateway integration behind a Python protocol/ABC (`SaasBillingProvider`: `create_customer`, `create_checkout_session`, `verify_webhook_signature`, `parse_webhook_event`, `cancel_subscription`, `issue_refund`).
- **Pilot Mode (Locked — Launch First):** **Manual NEFT/IMPS/UPI bank-transfer activation.** Super Admin records an offline SaaS payment (`payment_mode = 'bank_transfer'`, mandatory bank UTR ref, date, INR paise amount) which atomically marks `saas_invoice` paid, extends `current_period_end`, writes `audit_logs`, and invalidates the entitlement cache.
- **Automated Gateway Target (Razorpay-Ready):** Adapter slot (`razorpay_adapter`) targets **Razorpay** Subscriptions / Payment Links (UPI Autopay, Cards, Netbanking) once pilot transitions to self-service online checkout. Webhook route `/api/v1/webhooks/saas/razorpay` implements raw-body HMAC-SHA256 verification and idempotent event persistence from day one.
- **Future Global Option:** Alternative adapters (e.g., Stripe) can plug into the same `SaasBillingProvider` interface without modifying domain code.

### 6.2 Webhook Reliability & Security Rules
1. Verify HMAC signature against the **raw HTTP request body** before JSON parsing.
2. Enforce timestamp tolerance window (where gateway provides it) to prevent replay attacks.
3. Persist every event in `saas_webhook_events(provider, provider_event_id UNIQUE, event_type, payload_json, signature_valid, processed_at, status)`.
4. Duplicate `provider_event_id` returns `200 OK` immediately without double-extending subscription periods!
5. Guard against **out-of-order events** (e.g., delayed `payment.failed` arriving after `payment.succeeded`) using `provider_event_created_at` / monotonic state checks.
6. Acknowledge quickly (`< 5s`) and process heavy steps (SaaS PDF generation, emails) asynchronously.

### 6.3 Upgrades, Downgrades, Cancellations & Refunds
- **Upgrade (e.g., Basic → Advanced mid-cycle):** Take effect **immediately** upon payment confirmation; invalidate cache immediately. Proration options:
  - *Option A (Simple MVP):* Charge prorated difference for remaining days, keep same billing anchor date.
  - *Option B (Even Simpler):* Charge full new plan for a new 30-day/365-day cycle after crediting unused value of old cycle. *(Confirm in Section 8.)*
- **Downgrade (e.g., Premium → Basic):** Scheduled at **`current_period_end`** (no confusing mid-month cash refunds). Pre-flight UI displays current usage vs. target caps so the owner knows if they are over quota.
- **Cancellation:** Sets `cancel_at_period_end = true`; owner keeps paid access until `current_period_end`, then transitions cleanly to `Cancelled` (with 30-day read-only export window).
- **Payment Refund / Chargeback:** Handled explicitly by Super Admin / webhook. Chargeback disputes auto-flag tenant for manual review (and optional suspension pending resolution).
- **SaaS Invoices (Platform → Studio):** Issued on every captured SaaS payment with platform legal info, GST/tax breakdown (if platform is tax-registered), sequential global `SAAS-YYYY-XXXX` number, downloadable solely from `/api/v1/billing/invoices/:id/pdf` (never mixed with `/api/v1/invoices`).

---

## 7. Mandatory Entitlement & Billing Test Matrix

Before launching Priority 2, automated tests must verify:
1. **Direct API Bypass:** Basic tenant calls `GET /api/v1/reports/collections?export=csv` or `POST /api/v1/files/upload` beyond 100 MB directly via `curl` (bypassing UI) → `403 ENTITLEMENT_NOT_IN_PLAN` / `403 QUOTA_EXCEEDED`.
2. **Concurrent Quota Race:** 10 simultaneous `POST /api/v1/invoices/:id/issue` calls when quota has `1` slot left → **exactly 1 succeeds**, 9 fail with `403 QUOTA_EXCEEDED`.
3. **Expired Read-Only Compliance:** Expired tenant tries `POST /api/v1/bookings` → `403 SUBSCRIPTION_READ_ONLY`, tries `GET /api/v1/invoices/:id/print?format=a4` → `200 OK`, tries `POST /api/v1/billing/checkout` → `200 OK`.
4. **Duplicate Webhook Replay:** Replaying identical `payment.succeeded` webhook 5 times extends `current_period_end` **exactly once**.
5. **Out-of-Order Webhook:** Delivering older `payment.failed` after newer `payment.succeeded` does **not** revert tenant to `PastDue`.
6. **Spoofed Subscription Fields:** Tenant sends `PATCH /api/v1/studio/profile` with `{ "planCode": "premium", "subscriptionStatus": "active" }` → ignored/rejected `400 VALIDATION_ERROR`.
7. **Downgrade Over-Quota:** Tenant with 400 customers downgrades to Basic (`300` cap) → all 400 remain readable/editable/billable; creating customer #401 returns `403 QUOTA_EXCEEDED`.
8. **Cache Invalidation:** Upgrading or suspending tenant takes effect on the **very next API call** (zero 60s lag).
9. **Studio vs. SaaS Ledger Isolation:** Recording a Studio Customer Payment never alters `subscriptions` or `saas_invoices`, and vice versa.

---

## 8. Open Commercial & Billing Decisions

**Locked (v1.1):**
- **Currency & FY:** India-first (`INR` / paise), platform SaaS invoices use April–March FY numbering (e.g., `SAAS/2026-27/0001`).
- **Pilot Mode:** Manual NEFT/IMPS/UPI bank-transfer activation + webhook-ready **Razorpay** adapter interface.

**Remaining Open Decisions:**
1. **Exact Pricing & Annual Discount:** Confirm monthly/yearly INR prices for Basic, Advanced, and Premium (e.g., 2 months free on yearly).
2. **Trial Tier Selection:** Should the 14-day free trial grant **Advanced** features (higher conversion via "aha moment" with thermal/PDF) or **Basic** features (simpler expectations)? *Recommendation: Trial on Advanced caps or limited-volume Advanced, clearly showing what Basic drops.*
3. **Thermal Print & PDF Tier Placement:** Confirm whether **58mm/80mm Thermal Print** belongs in **Basic** (if targeting small passport/print shops as Basic customers) or **Advanced** (as proposed above to drive upgrades).
4. **Monthly Quota Reset Basis:** Calendar month in `Asia/Kolkata` / tenant timezone (proposed) vs. subscription billing anniversary cycle.
5. **Proration Approach for Mid-Cycle Upgrades:** Prorated difference via gateway vs. full new cycle minus unused credit.
6. **Auto-Renewal vs. Prepaid Invoice (Post-Pilot Razorpay):** Prepaid UPI renewal links vs. UPI Autopay recurring e-mandates.
