# PhotoStudio ERP — Multi-Tenant Architecture Specification

| Field | Value |
| :--- | :--- |
| **Product** | PhotoStudio ERP (Studio Admin Portal) |
| **Document** | `02-multi-tenant-architecture.md` |
| **Version** | 1.0 (Draft — Proposed Baseline) |
| **Status** | Ready for Technical Review |
| **Database Baseline** | PostgreSQL 15+ (Required for Native RLS) |
| **Architecture Style** | Modular Monolith REST API + Shared DB (Pooled with RLS) |

> **Stack Assumption:** This document is framework-agnostic at the application tier (e.g., NestJS/Express/Fastify TypeScript, Django, or Laravel all fit cleanly) and recommends **PostgreSQL 15+** because native Row-Level Security (`FORCE ROW LEVEL SECURITY`) provides database-enforced tenant isolation. Final runtime/framework, hosting, and gateway selections are flagged in [Section 10](#10-open-architectural-decisions).

---

## 1. Architectural Principles

1. **Modular Monolith for MVP:** One deployable backend organized into strict domain modules (`auth`, `admin`, `billing`, `settings`, `customers`, `catalog`, `bookings`, `orders`, `invoices`, `payments`, `prints`, `reports`, `files`, `audit`). Avoids premature microservices overhead while preserving clean seams for future extraction.
2. **Control Plane vs. Tenant Data Plane Separation:** Platform operations (`SUPER_ADMIN`, SaaS plans, SaaS billing, global audit) are cleanly isolated at routing, authorization, and database table levels from tenant operations (`STUDIO_OWNER`, studio customers/bookings/orders/invoices/payments).
3. **Defense-in-Depth Tenant Isolation:** Never rely on a single `WHERE tenant_id = ?` convention. Isolation is enforced independently at auth, request context, service layer, composite foreign keys, and PostgreSQL RLS.
4. **Zero Implicit Tenant Trust:** `tenant_id` is **only** derived from the server-verified JWT claim (or internal system job context) — never from request body, query params, path params, or custom headers.
5. **Single Studio Owner per Tenant (MVP Rule):** Database constraints enforce one active `STUDIO_OWNER` user per tenant in MVP (`UNIQUE` partial index), preventing accidental multi-staff credential sprawl.

---

## 2. High-Level System Architecture

```mermaid
flowchart TD
    SA["Super Admin Browser (MFA)"] --> EDGE["HTTPS Edge / Reverse Proxy / WAF"]
    SO["Studio Owner Browser (Desktop / Mobile)"] --> EDGE
    PGW["SaaS Payment Gateway (Webhooks)"] --> EDGE

    EDGE --> API["Modular Monolith API (/api/v1)"]

    subgraph API_LAYERS["API Request Pipeline"]
        AUTH["Auth & JWT Verification"]
        CTX["Tenant Context Binder"]
        ENT["Subscription & Entitlement Guards"]
        MOD["Domain Modules (Bookings / Orders / Invoices / Payments / Admin / SaaS Billing)"]
    end

    API --> AUTH --> CTX --> ENT --> MOD

    MOD --> PG[("PostgreSQL 15+ (Shared DB + FORCE RLS)")]
    MOD --> CACHE[("Redis / Memory Cache (Rate Limits + Entitlement TTL)")]
    MOD --> OBJ[("Private Object Storage (tenants/tenant_id/...)")]
    MOD --> WORKER["Background Worker (PDF, Expiry Sweep, Emails)"]
    WORKER --> PG
    WORKER --> OBJ
    WORKER --> MAIL["Transactional Email Provider"]
```

---

## 3. Tenant Isolation Strategy

### 3.1 Model Selection: Shared DB + `tenant_id` + PostgreSQL RLS

| Option | Cost (100–1000 Studios) | Migration Ops | Isolation Strength | MVP Verdict |
| :--- | :--- | :--- | :--- | :--- |
| **Shared DB + `tenant_id` + RLS** | **Lowest** (single DB cluster, pooled connections) | **Single migration run** | **High** (DB kernel enforces policy even if app forgets `WHERE`) | **Selected for MVP** |
| Schema-per-Tenant | Medium (catalog bloat > 500–1,000 schemas) | Slow loops, partial failures | High (search_path risk if misconfigured) | Rejected |
| Database-per-Tenant | Highest (idle overhead per studio) | Complex fleet orchestration | Highest (physical separation) | Reserved for future Enterprise tier |

### 3.2 Five-Layer Defense-in-Depth Isolation

1. **Layer 1 — Edge & Auth Verification:** Cryptographically validate JWT signature, `iss`, `aud`, `exp`, and `sid` session validity before any controller executes.
2. **Layer 2 — Immutable Request Context:** Bind `{ userId, role, tenantId, sessionId, requestId }` into an immutable request-scoped context (`AsyncLocalStorage` / DI request context). Reject requests that attempt to pass a conflicting `tenantId` in DTOs.
3. **Layer 3 — Service & Repository Layer:** All tenant-scoped repository calls execute inside a DB transaction wrapper (`withTenantTx(ctx, fn)`) and explicitly include `tenant_id` predicates for planner index efficiency.
4. **Layer 4 — PostgreSQL Row-Level Security (RLS):** Every tenant-scoped table has `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` with policies checking `current_setting('app.current_tenant_id', true)::uuid`. Application connects via a **non-superuser, `NOBYPASSRLS` role**.
5. **Layer 5 — Composite Foreign Keys `(tenant_id, id)`:** Foreign keys between tenant-scoped tables include `tenant_id` (e.g., `FOREIGN KEY (tenant_id, customer_id) REFERENCES customers (tenant_id, id)`). This makes cross-tenant row linking physically impossible even if RLS were disabled during a migration mistake.

### 3.3 PostgreSQL RLS Blueprint (Illustrative DDL)

> Note: Illustrative SQL schema contract only — no migration files are created yet.

```sql
-- Dedicated runtime app role (NEVER superuser, NEVER table owner)
CREATE ROLE app_runtime NOINHERIT LOGIN PASSWORD '...';

-- Dedicated migration role (owns tables, used only by CI/CD migrations)
-- app_runtime receives SELECT/INSERT/UPDATE (and DELETE only on non-financial tables)

-- Example tenant-scoped table with composite key
CREATE TABLE customers (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenants(id),
    full_name TEXT NOT NULL,
    phone_e164 TEXT,
    email TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id)
);

ALTER TABLE customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE customers FORCE ROW LEVEL SECURITY;

-- Fail-closed policy: returns zero rows if app.current_tenant_id is unset/empty
CREATE POLICY customers_tenant_isolation ON customers
    USING (
        tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
    )
    WITH CHECK (
        tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
    );
```

### 3.4 Connection Pooling & Background Job Safety Rules
- **PgBouncer Transaction Mode Safe:** Always use `SET LOCAL app.current_tenant_id = $1;` **inside an explicit `BEGIN ... COMMIT` transaction block** — never use session-level `SET` which leaks tenant context across pooled connections!
- **Unset Variable Fail-Closed:** `NULLIF(..., '')` ensures that if a developer forgets `withTenantTx`, `current_setting(..., true)` evaluates to `NULL`, returning **0 rows** on `SELECT` and failing on `INSERT/UPDATE` instead of returning all tenants' data.
- **No Unscoped Bulk Jobs:** Background workers (e.g., subscription expiry sweeps, PDF jobs, reminders) fetch pending tenant IDs through a tightly audited **control-plane query role** or dedicated control-plane table, then open an isolated `withTenantTx(tenantId, ...)` per tenant.
- **Separate Super Admin Read Path:** Routine Super Admin screens query **platform/control-plane tables only** (`tenants`, `subscriptions`, `saas_invoices`, `saas_payments`, `audit_logs`, aggregate counters). They do **not** run unscoped `SELECT * FROM customers` or `SELECT * FROM invoices`.

---

## 4. Table Classification & Logical Data Model

### 4.1 Table Ownership Matrix

| Category | Tables | Has `tenant_id`? | RLS Enabled? | Runtime Access |
| :--- | :--- | :--- | :--- | :--- |
| **Platform / Control Plane** | `plans`, `plan_entitlements`, `platform_settings`, `saas_webhook_events` | No | No (read-only for tenants on catalog) | Super Admin write; Webhook/Worker scoped write |
| **Tenant Registry & Auth** | `tenants`, `users`, `refresh_tokens`, `mfa_factors` | `users` has nullable `tenant_id` (`NULL` only for `SUPER_ADMIN`) | Strict policy on `users`/sessions | Auth service + Super Admin (on `tenants`) |
| **SaaS Billing Plane** | `subscriptions`, `tenant_entitlement_overrides`, `tenant_usage_counters`, `saas_invoices`, `saas_payments` | Yes | Yes (tenant can **read own** only; **never write status/amount**) | Billing service / Webhook / Super Admin |
| **Studio Data Plane** | `tenant_settings`, `document_sequences`, `customers`, `service_catalog`, `bookings`, `orders`, `order_items`, `file_assets` | Yes (`NOT NULL`) | Yes (`FORCE RLS`) | `STUDIO_OWNER` within own tenant |
| **Studio Billing Plane** | `invoices`, `invoice_items`, `payments`, `payment_allocations`, `credit_notes`, `print_snapshots` | Yes (`NOT NULL`) | Yes (`FORCE RLS`) | `STUDIO_OWNER` within own tenant; **no hard DELETE on issued records** |
| **Audit Plane** | `audit_logs` | Nullable (`NULL` for platform events) | Yes (tenant reads filtered subset only) | **Append-only** (`INSERT` only for app role) |

### 4.2 High-Level Logical ER Diagram

```mermaid
erDiagram
    TENANTS ||--o| USERS : "has single STUDIO_OWNER (MVP)"
    TENANTS ||--|| TENANT_SETTINGS : configures
    TENANTS ||--o{ SUBSCRIPTIONS : "SaaS Billing"
    PLANS ||--o{ PLAN_ENTITLEMENTS : defines
    PLANS ||--o{ SUBSCRIPTIONS : powers
    SUBSCRIPTIONS ||--o{ SAAS_INVOICES : generates
    SAAS_INVOICES ||--o{ SAAS_PAYMENTS : settles

    TENANTS ||--o{ CUSTOMERS : owns
    TENANTS ||--o{ SERVICE_CATALOG : offers
    CUSTOMERS ||--o{ BOOKINGS : schedules
    CUSTOMERS ||--o{ ORDERS : places
    BOOKINGS ||--o{ ORDERS : "optionally spawns"
    CUSTOMERS ||--o{ INVOICES : "Studio Billing"
    BOOKINGS ||--o{ INVOICES : "optionally billed by"
    ORDERS ||--o{ INVOICES : "optionally billed by"
    INVOICES ||--o{ INVOICE_ITEMS : contains
    CUSTOMERS ||--o{ PAYMENTS : pays
    PAYMENTS ||--o{ PAYMENT_ALLOCATIONS : allocates
    INVOICES ||--o{ PAYMENT_ALLOCATIONS : reduces_due
```

### 4.3 Critical Schema Conventions
- **Primary Keys:** UUIDv7 (time-ordered, unguessable, index-friendly) or UUIDv4. Never expose sequential integer IDs.
- **Single-Owner MVP Constraint:** Enforce with a partial unique index:
  ```sql
  CREATE UNIQUE INDEX uniq_mvp_single_owner_per_tenant
      ON users (tenant_id)
      WHERE role = 'STUDIO_OWNER' AND status <> 'archived';
  ```
- **Money Representation:** All monetary columns end in `_minor` and use `BIGINT` (e.g., `₹1,250.50` → `125050` with `currency = 'INR'`). Tax rates use basis points (`INT`, e.g., `18%` → `1800`). Quantities use `NUMERIC(12, 3)`.
- **Timestamps:** `TIMESTAMPTZ` stored in UTC (`created_at`, `updated_at`). Display & "today / overdue / fiscal year" calculations always use `tenant_settings.timezone` (e.g., `Asia/Kolkata`).
- **Soft Deletes vs. Immutability:**
  - Mutable non-financial masters (`customers`, `service_catalog`): `archived_at` soft delete so historical references stay intact.
  - Draft invoices: hard delete allowed.
  - Issued invoices, credit notes, payments, allocations, SaaS invoices, audit logs: **immutable** (app role has no `DELETE` privilege; updates allowed only on explicit status/snapshot-safe columns or never).
- **Document Sequence Locking:**
  `document_sequences(tenant_id, doc_type, series_prefix, fiscal_year, next_value)` uses `SELECT ... FOR UPDATE` inside the invoice-issue transaction so concurrent requests never generate duplicate invoice numbers.
- **File Storage Isolation:** Object keys follow `tenants/{tenant_id}/{category}/{uuid}.{ext}` in a **private** S3-compatible bucket. Database stores metadata (`id`, `tenant_id`, `object_key`, `mime_type`, `size_bytes`, `sha256`, `category`). Downloads use short-lived signed URLs (`≤ 5 min`).

---

## 5. Authentication & Request Lifecycle Flows

### 5.1 Tenant Self-Service Onboarding (Atomic Provisioning)
On `POST /api/v1/auth/register` (rate-limited, email verification recommended):
1. Validate payload (studio name, owner name, email, phone, password, optional timezone/currency).
2. In **one transaction** (using provisioning function):
   - Create `tenants` row (`status = 'active'`, `slug` normalized & unique).
   - Create `users` row (`role = 'STUDIO_OWNER'`, `tenant_id = newTenant.id`, Argon2id password hash).
   - Create `tenant_settings` row with defaults.
   - Seed default `document_sequences` (`invoice`, `credit_note`, `receipt`).
   - Create `subscriptions` row (`status = 'trialing'`, default plan e.g., Basic or trial tier, `trial_ends_at = now() + 14 days`).
   - Initialize `tenant_usage_counters` row.
   - Write `audit_logs` entry (`tenant.registered`).
3. Send email verification token + issue initial auth session (or require email verification before issuing paid/live invoices — confirm in [Section 10](#10-open-architectural-decisions)).

### 5.2 Login, Token Refresh & Tenant Resolution Flow

```mermaid
sequenceDiagram
    actor Owner as Studio Owner
    participant Web as Studio Web App
    participant API as Auth & Domain API
    participant DB as PostgreSQL (RLS)

    Owner->>Web: Enter email + password
    Web->>API: POST /api/v1/auth/login
    API->>DB: Lookup user by normalized email (auth definer lookup fn)
    API-->>API: Verify Argon2id hash (constant-time) + check tenant active/not hard-banned
    API->>DB: Create refresh_token session family (SHA-256 hashed)
    API-->>Web: 200 OK { accessToken (15m JWT) } + Set-Cookie: rt (HttpOnly, Secure, SameSite=Lax)

    Owner->>Web: Create Booking
    Web->>API: POST /api/v1/bookings (Authorization: Bearer accessToken)
    API-->>API: Verify JWT sig/exp/aud + extract tid, sub, role, sid
    API-->>API: Check tenant writable state + requireEntitlement("bookings") + quota
    API->>DB: BEGIN -> SET LOCAL app.current_tenant_id = tid -> INSERT booking -> COMMIT
    API-->>Web: 201 Created

    Note over Web,API: Access Token Expired
    Web->>API: POST /api/v1/auth/refresh (Cookie: rt)
    API->>DB: Lookup hash, verify unrevoked & unused; rotate rt atomically
    API-->>Web: 200 OK { new accessToken } + Set-Cookie: new rt
```

### 5.3 Super Admin Auth Isolation
- Separate login endpoint (`POST /api/v1/admin/auth/login`) or explicit `audience = "photostudio-admin"` claim so a `STUDIO_OWNER` JWT is **always rejected** on `/api/v1/admin/*` even if role logic had a bug.
- **Mandatory MFA (TOTP/WebAuthn)** before issuing full admin access tokens.
- Shorter token TTL (`10 min` access token, `4h–8h` max absolute session length).
- Optional IP allowlist at WAF/edge for production admin routes.

### 5.4 Public Endpoints Exception
Only a minimal allowlist bypasses JWT auth:
- `/api/v1/auth/register`, `/api/v1/auth/login`, `/api/v1/auth/refresh`, `/api/v1/auth/forgot-password`, `/api/v1/auth/reset-password`, `/api/v1/auth/verify-email`
- `/api/v1/admin/auth/login`, `/api/v1/admin/auth/mfa/verify`
- `/api/v1/public/plans` (non-sensitive marketing pricing catalog)
- `/api/v1/webhooks/saas/{provider}` (HMAC signature verified, raw body)
- `/health/live` & `/health/ready` (no sensitive config exposed)

---

## 6. Super Admin Capabilities (Platform Control Plane)

| Capability | Allowed in MVP? | Audit Required? | Safety Constraint |
| :--- | :--- | :--- | :--- |
| List/search/filter tenants (name, slug, status, plan, expiry, usage counts) | Yes | Read-only (bulk export audited) | Metadata & counters only — no customer lists |
| Create tenant manually (e.g., concierge onboarding) | Yes | Yes | Sets temp password reset link (never emails plaintext password) |
| Suspend / Reactivate tenant | Yes | Yes (`reason` mandatory) | Invalidates active sessions & cache immediately |
| Change tenant plan / trigger offline bank-transfer activation | Yes | Yes (`reason`, invoice ref) | Writes SaaS ledger record; never alters Studio Billing |
| Grant time-bound entitlement/quota override or extend grace period | Yes | Yes (`expires_at` + `reason` mandatory) | Never permanent silent override |
| Create/update Plans & Entitlement defaults | Yes | Yes | Versioned change; respects grandfathering policy |
| View SaaS invoices, SaaS payments, webhook logs, failed renewals | Yes | Read-only / resend audited | Masked gateway tokens only |
| View platform & tenant-scoped `audit_logs` | Yes | Read-only | Redacted secrets/PII |
| View platform aggregate KPIs (active/trial/expired tenants, MRR, storage) | Yes | No | Aggregated counts only |
| Directly browse or edit tenant Customers / Bookings / Orders / Invoices / Payments | **No (MVP)** | N/A | Deferred; if break-glass support is later needed, implement ticketed read-only time-boxed impersonation with banner & full audit |

---

## 7. API Conventions

### 7.1 Base Path & Domain Separation
- All routes prefixed with `/api/v1` (breaking changes introduced only under `/api/v2`).
- Route groups:
  - `/api/v1/auth/*` — Authentication & session lifecycle
  - `/api/v1/studio/*` — Tenant profile, branding, tax settings, sequences, logo upload
  - `/api/v1/customers/*` — Customer CRM-lite
  - `/api/v1/catalog/*` — Services & packages
  - `/api/v1/bookings/*` — Shoot bookings & calendar + convert actions
  - `/api/v1/orders/*` — Production orders & status transitions
  - `/api/v1/invoices/*` — Studio invoices, issue, void, credit notes, print payloads & PDF
  - `/api/v1/payments/*` — Studio customer payments, allocations, refunds/reversals, receipts
  - `/api/v1/dashboard/*` & `/api/v1/reports/*` — Owner KPIs & gated CSV exports
  - `/api/v1/billing/*` — **SaaS Billing** self-service (own plan, entitlements snapshot, usage, checkout, SaaS invoices)
  - `/api/v1/admin/*` — **Super Admin** control plane (`SUPER_ADMIN` audience + MFA)
  - `/api/v1/webhooks/saas/{provider}` — Payment gateway webhooks

### 7.2 Standard Envelopes

**Success (Single Resource):**
```json
{
  "success": true,
  "data": { "id": "0195f2c4-...", "status": "confirmed" },
  "meta": { "requestId": "req_01J..." }
}
```

**Success (Paginated List):**
```json
{
  "success": true,
  "data": [],
  "meta": {
    "requestId": "req_01J...",
    "pagination": {
      "limit": 25,
      "nextCursor": "eyJjcmVhdGVkQXQiOi...",
      "hasMore": true
    }
  }
}
```

**Error Response (Never Leak Stack Traces or SQL Details):**
```json
{
  "success": false,
  "error": {
    "code": "ENTITLEMENT_NOT_IN_PLAN",
    "message": "CSV export is available on Advanced and Premium plans.",
    "details": { "feature": "export_csv", "requiredPlans": ["advanced", "premium"] },
    "requestId": "req_01J..."
  }
}
```

### 7.3 Standard Error Codes & HTTP Status Mapping

| HTTP Status | Error Code | Meaning |
| :--- | :--- | :--- |
| `400` | `VALIDATION_ERROR` | Invalid input schema, malformed UUID, negative money |
| `401` | `UNAUTHENTICATED` / `TOKEN_EXPIRED` | Missing, invalid, or expired access/refresh token |
| `403` | `FORBIDDEN` | Role mismatch (e.g., owner hitting `/admin`) or denied action |
| `403` | `ENTITLEMENT_NOT_IN_PLAN` | Module/feature not included in tenant's current SaaS plan |
| `403` | `QUOTA_EXCEEDED` | Tenant hit plan cap (e.g., monthly invoices or storage) |
| `403` | `SUBSCRIPTION_READ_ONLY` | Subscription expired — write blocked, reads/exports allowed |
| `403` | `TENANT_SUSPENDED` | Tenant suspended by Super Admin or non-payment beyond read-only window |
| `404` | `RESOURCE_NOT_FOUND` | Missing resource **or** belongs to another tenant (never return `403` confirming existence!) |
| `409` | `CONFLICT` / `STALE_VERSION` / `DUPLICATE_KEY` | Optimistic lock mismatch, invalid state transition, or idempotency collision |
| `422` | `BUSINESS_RULE_VIOLATION` | Domain rule failure (e.g., issuing empty invoice, over-allocating payment) |
| `429` | `RATE_LIMITED` | Throttled; includes `Retry-After` header |
| `500` | `INTERNAL_ERROR` | Generic unexpected error logged with `requestId` |

### 7.4 Cross-Cutting API Rules
- **Pagination:** Default `limit=25`, hard max `limit=100`. Cursor pagination for operational lists/audit logs; offset allowed only on bounded admin views with totals.
- **Sorting & Filtering:** Strict allowlist of column names (never raw user string in `ORDER BY`).
- **Idempotency:** `Idempotency-Key` header **required** on `POST /invoices/{id}/issue`, `POST /payments`, `POST /payments/{id}/refund`, `POST /bookings/{id}/convert-to-order`, and `POST /billing/checkout`. Store `(tenant_id, idempotency_key, request_hash, response_body, status)` for 24h; reject key reuse with mismatched body (`409`).
- **Optimistic Concurrency:** Mutable records (`bookings`, `orders`, draft `invoices`, `customers`, `tenant_settings`) include integer `version`. Updates supply `expectedVersion` (or `If-Match` ETag) and return `409 STALE_VERSION` on mismatch.
- **JSON Naming:** `camelCase` keys externally, `snake_case` in PostgreSQL, mapped cleanly at DTO boundary. Strict validation strips/rejects unknown fields (`additionalProperties: false`).

### 7.5 Representative Endpoint Summary

| Method & Path | Role | Entitlement Guard | Idempotent |
| :--- | :--- | :--- | :--- |
| `GET /api/v1/studio/profile` | `STUDIO_OWNER` | Readable (even in expired) | Yes |
| `PATCH /api/v1/studio/profile` | `STUDIO_OWNER` | Writable subscription | No (`version`) |
| `POST /api/v1/customers` | `STUDIO_OWNER` | `customers` + quota `max_customers` | Optional |
| `POST /api/v1/bookings` | `STUDIO_OWNER` | `bookings` + quota `max_monthly_bookings` | Optional |
| `POST /api/v1/bookings/:id/convert-to-order` | `STUDIO_OWNER` | `bookings` + `orders` | **Required** |
| `POST /api/v1/orders` | `STUDIO_OWNER` | `orders` + quota `max_monthly_orders` | Optional |
| `POST /api/v1/invoices/:id/issue` | `STUDIO_OWNER` | `invoices` + quota `max_monthly_invoices` | **Required** |
| `GET /api/v1/invoices/:id/print?format=a4\|thermal80\|thermal58` | `STUDIO_OWNER` | `print_a4` / `print_thermal` (historical always readable) | Yes |
| `GET /api/v1/invoices/:id/pdf` | `STUDIO_OWNER` | `pdf_download` | Yes |
| `POST /api/v1/payments` | `STUDIO_OWNER` | `payments` + writable subscription | **Required** |
| `GET /api/v1/reports/collections?export=csv` | `STUDIO_OWNER` | `reports_basic` / `export_csv` | Yes |
| `GET /api/v1/billing/entitlements` | `STUDIO_OWNER` | Auth only (always readable) | Yes |
| `POST /api/v1/billing/checkout` | `STUDIO_OWNER` | Auth only (allowed even when expired!) | **Required** |
| `POST /api/v1/admin/tenants/:id/suspend` | `SUPER_ADMIN` | Admin audience + MFA | Optional |
| `POST /api/v1/webhooks/saas/:provider` | `SYSTEM_WEBHOOK` | HMAC signature verification | **Required** (event ID) |

---

## 8. Background Workers & Observability

### 8.1 Async Jobs (MVP Scope)
- **Subscription Lifecycle Sweep** (hourly/daily): transitions `trialing → expired`, `past_due → grace_period → expired → suspended`, dispatches reminder emails idempotently using `(subscription_id, milestone_key)` unique tracking.
- **PDF Generation Job / Sync Endpoint:** Short A4 invoices render fast (`< 2s`) synchronously or via cached artifact in private object storage keyed by `(tenant_id, invoice_id, snapshot_hash)`.
- **Transactional Emails:** Signup verification, password reset, SaaS renewal invoice, grace period warnings. Failed sends retry with exponential backoff + dead-letter queue visibility.
- **Usage Counter Reconciliation:** Daily verification job comparing `tenant_usage_counters` against actual rows to heal any edge drift.

### 8.2 Observability Baseline
- **Structured JSON Logs:** Include `timestamp`, `level`, `service`, `requestId`, `tenantId` (never PII/passwords/tokens), `userId`, `route`, `status`, `latencyMs`, `errorCode`.
- **Key Operational Alerts:** Elevated `5xx` rate, failed SaaS webhook verification or backlog, RLS unset/policy error (critical P1!), auth reuse detection spikes, DB pool saturation, backup failure.
- **Tracing:** Propagate `X-Request-Id` from edge → API → worker → email logs.

---

## 9. Scaling & Future Evolution Path

Because MVP enforces `tenant_id`, UUID keys, composite FKs, and modular boundaries:
- **0–500 tenants:** Single PostgreSQL primary + read replica (for heavy reporting/admin) + PgBouncer + 2 stateless API instances.
- **500–5,000 tenants:** Partition high-volume append tables (`audit_logs`, `saas_webhook_events`) by month; offload reports to replica; scale PDF workers horizontally.
- **Enterprise / Phase 2+:** High-compliance tenants can migrate to a dedicated database cell without changing domain code because all DB access goes through `withTenantTx` tenant routing. Future `branch_id` (Multi-Branch) and `permissions[]` (Employees) layer cleanly beneath `tenant_id`.

---

## 10. Open Architectural Decisions

1. **Application Stack Selection:** Choose backend framework (e.g., NestJS/TypeScript, Django, or Laravel), frontend framework (e.g., Next.js/React or Vue), and monorepo vs. split repo before Priority 1 starts.
2. **PDF Engine Choice:** Server-side Playwright/Chromium (pixel-perfect A4 HTML/CSS parity, higher RAM) vs. declarative library (PDFKit/WeasyPrint/React-PDF, lower RAM, fast). *Recommendation: Playwright in a memory-capped sandboxed worker OR WeasyPrint/React-PDF if low-cost single-VPS hosting.*
3. **Cache & Rate-Limit Store:** Redis (recommended for multi-instance deployment) vs. in-process memory (only acceptable for single-instance pilot).
4. **Email Verification Gate:** Can unverified owners explore/create drafts immediately, with `email_verified = true` required before issuing real invoices or starting SaaS checkout? *Recommended.*
5. **Hosting & Object Storage Region:** Choose cloud region matching primary launch market (e.g., `ap-south-1` Mumbai for India DPDP latency/residency) and S3-compatible provider (AWS S3, Cloudflare R2, or MinIO).
6. **Subdomain Routing:** Is MVP single-domain (`app.photostudioerp.com` with tenant resolved solely from JWT), or per-tenant subdomains (`studio.photostudioerp.com`)? *Recommendation: single app domain for MVP — simpler TLS, CORS, and cookie hygiene.*
