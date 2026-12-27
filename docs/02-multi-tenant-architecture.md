# PhotoStudio ERP — Multi-Tenant Architecture Specification

| Field | Value |
| :--- | :--- |
| **Product** | PhotoStudio ERP (Studio Admin Portal) |
| **Document** | `02-multi-tenant-architecture.md` |
| **Version** | 1.2 (MySQL 8.0+ InnoDB Migration) |
| **Status** | DB Schema & Initial Migration Complete |
| **Backend Stack** | Python 3.12+, FastAPI, SQLAlchemy 2.0 (Clean Sync + `PyMySQL`), Alembic, Pydantic v2 |
| **Frontend Stack** | React.js (JavaScript, NOT TypeScript), Vite, React Router, Axios, Tailwind CSS |
| **Database Baseline** | MySQL 8.0+ (InnoDB, `utf8mb4_unicode_ci`) |
| **PDF / Print Engine** | WeasyPrint (Jinja2 HTML/CSS → PDF) + Browser `@media print` |
| **Architecture Style** | Modular Monolith REST API + Shared DB (`tenant_id` + Defense-in-Depth Guards) |

> **Locked Stack Decision:** The database tier is locked to **MySQL 8.0+ (InnoDB, `utf8mb4_unicode_ci`)** with **Clean Sync SQLAlchemy 2.0 + `PyMySQL`**. Because MySQL does not provide native `FORCE ROW LEVEL SECURITY`, multi-tenant isolation uses the 6-layer strategy documented in Section 3 and [07-database-schema.md](07-database-schema.md). Default locale is **India-first** (`INR`, paise, GST `CGST`/`SGST`/`IGST`, April–March FY numbering, `Asia/Kolkata`).

---

## 1. Architectural Principles

1. **Modular Monolith for MVP:** One deployable FastAPI backend organized into 13 strict domain modules (`auth`, `tenants`, `super_admin`, `dashboard`, `customers`, `services`, `bookings`, `orders`, `invoices`, `payments`, `reports`, `subscriptions`, `settings`) with shared infrastructure under `app/core`, `app/db`, and `app/middleware`. Avoids premature microservices overhead while preserving clean seams for future extraction.
2. **Control Plane vs. Tenant Data Plane Separation:** Platform operations (`SUPER_ADMIN`, SaaS plans, SaaS billing, global audit) are cleanly isolated at routing, authorization, and database table levels from tenant operations (`STUDIO_OWNER`, studio customers/bookings/orders/invoices/payments).
3. **Defense-in-Depth Tenant Isolation:** Never rely on a single `WHERE tenant_id = ?` convention. Isolation is enforced independently at auth, request context, SQLAlchemy `do_orm_execute` / `before_flush` guards, composite `(tenant_id, id)` foreign keys, InnoDB `CHECK` constraints, least-privilege DB grants, and CI static checks.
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

    MOD --> MYSQL[("MySQL 8.0+ InnoDB (Shared DB + Composite FKs)")]
    MOD --> CACHE[("Redis / Memory Cache (Rate Limits + Entitlement TTL)")]
    MOD --> OBJ[("Private Object Storage (tenants/tenant_id/...)")]
    MOD --> WORKER["Background Worker (PDF, Expiry Sweep, Emails)"]
    WORKER --> MYSQL
    WORKER --> OBJ
    WORKER --> MAIL["Transactional Email Provider"]
```

---

## 3. Tenant Isolation Strategy (MySQL 8.0+ InnoDB)

### 3.1 Model Selection: Shared DB + `tenant_id` + 6-Layer Isolation

| Option | Cost (100–1000 Studios) | Migration Ops | Isolation Strength | MVP Verdict |
| :--- | :--- | :--- | :--- | :--- |
| **Shared DB + `tenant_id` + Guards + Composite FKs** | **Lowest** (single DB cluster, pooled connections) | **Single Alembic run** | **Strong** (ORM execute/flush guards + DB composite FKs + CI AST checks) | **Selected for MVP** |
| Schema-per-Tenant | Medium (metadata bloat > 500–1,000 schemas) | Slow loops, partial failures | High (DB selection risk if misconfigured) | Rejected |
| Database-per-Tenant | Highest (idle overhead per studio) | Complex fleet orchestration | Highest (physical separation) | Reserved for future Enterprise tier |

### 3.2 Six-Layer Defense-in-Depth Isolation (Replacing PostgreSQL RLS)

MySQL 8.0+ / 9.x does **not** have native `FORCE ROW LEVEL SECURITY`. We compensate with six enforced layers:

1. **Layer 1 — Edge & Auth Verification:** Cryptographically validate EdDSA JWT signature, `iss`, `aud` (`photostudio-studio` vs. `photostudio-admin`), `exp`, and `token_version` before any route executes.
2. **Layer 2 — Immutable Request Context (`ContextVar`):** Bind `{ user_id, role, tenant_id, session_id, request_id }` from the verified JWT into a request-scoped `ContextVar`. Reject conflicting `tenantId` in request DTOs (`extra="forbid"`).
3. **Layer 3 — SQLAlchemy 2.0 `do_orm_execute` & `before_flush` Guards:** Every tenant-scoped DB call enters `tenant_session(tenant_id)`. Missing `tenant_id` raises `TenantContextMissingError` (fail-closed!). ORM `SELECT`s inject `with_loader_criteria(TenantScopedMixin, ...)` automatically; ORM `UPDATE`/`DELETE` inject `.where(tenant_id == tid)`; `before_flush` stamps/validates every new/dirty/deleted row and blocks `tenant_id` mutation.
4. **Layer 4 — InnoDB Composite Foreign Keys `(tenant_id, id)`:** Every tenant-plane parent declares `UNIQUE (tenant_id, id)`, and every child FK uses `(tenant_id, <ref>_id) REFERENCES <parent>(tenant_id, id) ON DELETE RESTRICT`. Cross-tenant row linking is physically rejected by MySQL even in raw SQL.
5. **Layer 5 — InnoDB `CHECK` Constraints & Generated Unique Columns:** Non-negative money (`>= 0`), valid GST bps (`0..10000`), positive quantities (`> 0`), XOR owner/admin session checks, and a stored generated column `active_owner_tenant_id` enforcing **single active `STUDIO_OWNER` per tenant** at the DB engine level.
6. **Layer 6 — Least-Privilege DB User & Static CI/AST Checks:** Production runs as a restricted MySQL user (`app_runtime`, never `root` — no `DROP`/`ALTER`/`GRANT`, and no `DELETE` on issued invoices, payments, subscription ledger, or `audit_logs`). CI static checks ban unscoped raw `text()` queries and unreviewed `control_plane_session()` calls.

### 3.3 MySQL Composite FK & Single-Owner Blueprint (Illustrative DDL)

See full 23-table schema and exact DDL in [07-database-schema.md](07-database-schema.md).

```sql
CREATE TABLE customers (
    id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    tenant_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    full_name VARCHAR(200) NOT NULL,
    phone_e164 VARCHAR(20) NULL,
    email VARCHAR(255) NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_customers_tenant_id_id (tenant_id, id),
    CONSTRAINT fk_customers_tenant_id_tenants FOREIGN KEY (tenant_id) REFERENCES tenants (id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
```

### 3.4 Connection Pooling & Background Job Safety Rules
- **No Ambient Session State Leakage:** Tenant ID lives solely in SQLAlchemy `session.info["tenant_id"]` per transaction/session — never in MySQL session user variables (`@tenant_id`) that could leak across pooled connections.
- **Fail-Closed Default:** Any query on a `TenantScopedMixin` model without `tenant_session(tenant_id)` or explicit audited `control_plane_session()` raises `TenantContextMissingError` immediately before hitting MySQL.
- **Per-Tenant Background Workers:** Expiry sweeps and reminders read pending `tenant_id`s through `control_plane_session()` (control-plane tables only), then open an isolated `tenant_session(tenant_id)` for each tenant's work.
- **Separate Super Admin Read Path:** Routine Super Admin screens query **control-plane tables only** (`tenants`, `users`, `super_admins`, `subscription_plans`, `plan_entitlements`, `tenant_subscriptions`, `subscription_invoices`, `subscription_payments`, `audit_logs`). They do **not** run unscoped reads against `customers` or `invoices`.

---

## 4. Table Classification & Logical Data Model (23 MVP Tables)

### 4.1 Table Ownership Matrix

| Category | Tables | Has `tenant_id`? | Isolation Mechanism | Runtime Access |
| :--- | :--- | :--- | :--- | :--- |
| **Control Plane (11)** | `tenants`, `users`, `super_admins`, `subscription_plans`, `plan_entitlements`, `tenant_subscriptions`, `subscription_invoices`, `subscription_payments`, `audit_logs`, `refresh_token_families`, `idempotency_keys` | Nullable on `super_admins`/`plans`/`audit_logs`/`idempotency_keys`; `NOT NULL` on `users`/`tenant_subscriptions`/`subscription_invoices`/`subscription_payments` | `control_plane_session()` restricted to auth, billing & `super_admin` services; tenant reads own billing only | `super_admin` / auth / billing services (`audit_logs` append-only) |
| **Tenant Plane — Studio Ops (10)** | `tenant_settings`, `document_sequences`, `usage_counters`, `customers`, `services`, `bookings`, `booking_items`, `orders`, `order_items`, `invoice_items` | Yes (`NOT NULL`) | `TenantScopedMixin` guards + composite `(tenant_id, id)` FKs + InnoDB `CHECK` | `STUDIO_OWNER` within own tenant |
| **Tenant Plane — Studio Billing (2)** | `invoices` (incl. `credit_note` type & `print_snapshot_json`), `payments` (incl. `advance`/`refund`/`reversal`) | Yes (`NOT NULL`) | Same guards + composite FKs + **no `DELETE` grant** on issued financial rows | `STUDIO_OWNER` within own tenant |

### 4.2 High-Level Logical ER Diagram

```mermaid
erDiagram
    TENANTS ||--o| USERS : "single active STUDIO_OWNER (MVP)"
    TENANTS ||--|| TENANT_SETTINGS : configures
    TENANTS ||--o{ TENANT_SUBSCRIPTIONS : "SaaS Billing"
    SUBSCRIPTION_PLANS ||--o{ PLAN_ENTITLEMENTS : defines
    SUBSCRIPTION_PLANS ||--o{ TENANT_SUBSCRIPTIONS : powers
    TENANT_SUBSCRIPTIONS ||--o{ SUBSCRIPTION_INVOICES : generates
    SUBSCRIPTION_INVOICES ||--o{ SUBSCRIPTION_PAYMENTS : settles

    TENANTS ||--o{ CUSTOMERS : owns
    TENANTS ||--o{ SERVICES : offers
    CUSTOMERS ||--o{ BOOKINGS : schedules
    BOOKINGS ||--o{ BOOKING_ITEMS : contains
    CUSTOMERS ||--o{ ORDERS : places
    ORDERS ||--o{ ORDER_ITEMS : contains
    BOOKINGS ||--o{ ORDERS : "optionally spawns"
    CUSTOMERS ||--o{ INVOICES : "Studio Billing"
    BOOKINGS ||--o{ INVOICES : "optionally billed by"
    ORDERS ||--o{ INVOICES : "optionally billed by"
    INVOICES ||--o{ INVOICE_ITEMS : contains
    CUSTOMERS ||--o{ PAYMENTS : pays
    INVOICES ||--o{ PAYMENTS : "optionally allocates"
```

### 4.3 Critical Schema Conventions
- **Primary Keys:** Canonical lowercase UUIDv4/UUIDv7 strings stored as `CHAR(36) CHARACTER SET ascii COLLATE ascii_bin` (human-readable, unguessable, fixed 36-byte index width). Never expose sequential integer IDs.
- **Single-Owner MVP Constraint:** MySQL lacks partial unique indexes, so `users` uses a `STORED` generated column + `UNIQUE` index:
  ```sql
  active_owner_tenant_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin
      GENERATED ALWAYS AS (
          CASE WHEN role = 'STUDIO_OWNER' AND status <> 'archived' THEN tenant_id ELSE NULL END
      ) STORED,
  UNIQUE KEY uq_users_single_active_owner (active_owner_tenant_id)
  ```
- **Money Representation:** All monetary columns end in `_minor` and use `BIGINT` (e.g., `₹1,250.50` → `125050` paise, `currency = 'INR'`). Tax rates use basis points (`INT`, e.g., `18%` → `1800`). Quantities use `DECIMAL(12, 3)`.
- **Timestamps:** `DATETIME(6)` stored strictly in **UTC** (`created_at`, `updated_at`). Display & "today / overdue / April–March fiscal year" calculations always use `tenant_settings.timezone` (default `Asia/Kolkata`).
- **Soft Deletes vs. Immutability:**
  - Mutable non-financial masters (`customers`, `services`, `bookings`, `orders`): `archived_at` soft delete so historical references stay intact.
  - Draft invoices: hard delete allowed.
  - Issued invoices, credit notes, payments, subscription invoices/payments, `audit_logs`: **immutable** (app DB user lacks `DELETE` privilege; corrections via `void`, `credit_note`, or `refund`/`reversal`).
- **Document Sequence Locking:** `document_sequences(tenant_id, doc_type, series_prefix, fiscal_year, next_value)` uses `SELECT ... FOR UPDATE` inside the invoice-issue transaction so concurrent requests never generate duplicate April–March FY numbers.
- **File Storage Isolation:** Studio logo & UPI QR object keys live in `tenant_settings` (`tenants/{tenant_id}/branding/{uuid}.{ext}`) backed by a **private** bucket / local dev dir with short-lived signed URLs (`≤ 5 min`).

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
    participant DB as MySQL 8.0+ (Guarded Session)

    Owner->>Web: Enter email + password
    Web->>API: POST /api/v1/auth/login
    API->>DB: Lookup user by normalized email (control_plane_session)
    API-->>API: Verify Argon2id hash (constant-time) + check tenant active/not hard-banned
    API->>DB: Create refresh_token_families row (SHA-256 hashed)
    API-->>Web: 200 OK { accessToken (15m JWT) } + Set-Cookie: rt (HttpOnly, Secure, SameSite=Lax)

    Owner->>Web: Create Booking
    Web->>API: POST /api/v1/bookings (Authorization: Bearer accessToken)
    API-->>API: Verify JWT sig/exp/aud + extract tid, sub, role, sid
    API-->>API: Check tenant writable state + requireEntitlement("bookings") + quota
    API->>DB: tenant_session(tid) -> do_orm_execute + before_flush stamp -> INSERT booking -> COMMIT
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
  - `/api/v1/auth/*` — Authentication & session lifecycle (`auth`)
  - `/api/v1/tenants/*` — Tenant metadata & onboarding hooks (`tenants`)
  - `/api/v1/settings/*` — Studio profile, branding, GST/tax settings, sequences, logo & UPI QR upload (`settings`)
  - `/api/v1/customers/*` — Customer CRM-lite (`customers`)
  - `/api/v1/services/*` — Services, packages & print products (`services`)
  - `/api/v1/bookings/*` — Shoot bookings & calendar + convert actions (`bookings`)
  - `/api/v1/orders/*` — Production orders & status transitions (`orders`)
  - `/api/v1/invoices/*` — Studio invoices, issue, void, credit notes, A4/Thermal print & WeasyPrint PDF (`invoices`)
  - `/api/v1/payments/*` — Studio customer payments, allocations, refunds/reversals, receipts (`payments`)
  - `/api/v1/dashboard/*` — Owner KPI widgets (`dashboard`)
  - `/api/v1/reports/*` — Reports & gated CSV exports (`reports`)
  - `/api/v1/billing/*` — **SaaS Billing** self-service: plan, entitlements, usage, checkout, SaaS invoices (`subscriptions`)
  - `/api/v1/admin/*` — **Super Admin** control plane, `SUPER_ADMIN` audience + MFA (`super_admin`)
  - `/api/v1/webhooks/saas/{provider}` — Payment gateway webhooks, Razorpay-ready (`subscriptions`)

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
- **Key Operational Alerts:** Elevated `5xx` rate, failed SaaS webhook verification or backlog, `TenantContextMissingError` / `CrossTenantViolationError` (critical P1!), auth reuse detection spikes, DB pool saturation, backup failure.
- **Tracing:** Propagate `X-Request-Id` from edge → API → worker → email logs.

---

## 9. Scaling & Future Evolution Path

Because MVP enforces `tenant_id`, UUID keys, composite FKs, and modular boundaries:
- **0–500 tenants:** Single MySQL 8.0+ primary + read replica (for heavy reporting/admin) + 2 stateless API instances.
- **500–5,000 tenants:** Partition high-volume append tables (`audit_logs`) by month/range; offload reports to replica; scale PDF workers horizontally.
- **Enterprise / Phase 2+:** High-compliance tenants can migrate to a dedicated DB instance without changing domain code because all DB access goes through `tenant_session(tenant_id)` routing. Future `branch_id` (Multi-Branch) and `permissions[]` (Employees) layer cleanly beneath `tenant_id`.

---

## 10. Locked vs. Open Architectural Decisions

**Locked Decisions (v1.1):**
- **Monorepo Stack:** Python 3.12+ / FastAPI / Clean Sync SQLAlchemy 2.0 (`psycopg` v3) / Alembic / Pydantic v2 / PostgreSQL 15+ (`FORCE RLS`) + React.js (JavaScript) / Vite / React Router / Axios / Tailwind CSS.
- **PDF Engine:** **WeasyPrint** (Jinja2 HTML/CSS → PDF, strict custom `url_fetcher` blocking external SSRF) paired with browser `@media print` for fast `58mm`/`80mm` thermal counter receipts.
- **JWT Algorithm:** Asymmetric **`EdDSA` (Ed25519)** via `PyJWT[crypto]` (`kid`-tagged for rotation; separate `aud` for `photostudio-studio` vs `photostudio-admin`).
- **Pilot Billing Mode:** Manual NEFT/IMPS/UPI bank-transfer activation + webhook-ready `SaasBillingProvider` (Razorpay-ready).

**Remaining Open Infrastructure Decisions:**
1. **Cache & Rate-Limit Store:** Redis (recommended for multi-instance production) vs. in-process memory (acceptable only for single-instance closed pilot).
2. **Email Verification Gate:** Allow unverified owners to explore/create drafts immediately, requiring `email_verified = true` before issuing real invoices or SaaS checkout? *Recommended.*
3. **Hosting & Object Storage Region:** Recommended India region (`ap-south-1` Mumbai / equivalent) for low latency and DPDP alignment; choose S3, Cloudflare R2, or MinIO for local/pilot.
4. **Subdomain Routing:** Single domain (`app.photostudioerp.com`, tenant derived solely from JWT — *recommended for MVP*) vs. per-tenant subdomains.
