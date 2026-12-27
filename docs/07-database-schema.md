# PhotoStudio ERP — Database Schema & Multi-Tenant Isolation (MySQL 8.0+ InnoDB)

| Field | Value |
| :--- | :--- |
| **Product** | PhotoStudio ERP (Studio Admin Portal) |
| **Document** | `07-database-schema.md` |
| **Version** | 1.0 (Initial Schema & Migration Baseline) |
| **Database Engine** | **MySQL 8.0+ (InnoDB, `utf8mb4_unicode_ci`)** *(also verified against MySQL 9.5)* |
| **ORM & Migrations** | SQLAlchemy 2.0 (Clean Sync + `PyMySQL`) + Alembic |
| **Total MVP Tables** | **23** (11 Control-Plane + 12 Tenant-Plane) |
| **Scope** | MVP Only — Zero Phase 2+ Tables |

> **Security Reminder:** Never commit local database passwords into docs, `.env.example`, code, or Git. Local dev uses gitignored `backend/.env`. Production MUST use a dedicated least-privilege MySQL user (`app_runtime`), never `root`.

---

## 1. Global Schema Standards

| Standard | Rule | Reason |
| :--- | :--- | :--- |
| **Storage Engine** | `InnoDB` | ACID transactions, row-level locking (`SELECT ... FOR UPDATE`), composite FKs, `CHECK` constraints |
| **Charset & Collation** | `utf8mb4` / `utf8mb4_unicode_ci` | Full Unicode (regional Indian scripts, ₹ symbol, emoji notes safe) |
| **UUID Keys** | `CHAR(36) CHARACTER SET ascii COLLATE ascii_bin` | Human-readable UUIDv4/v7 strings, unguessable, exact case-sensitive 36-byte index width, matching charset across all PK/FKs |
| **Money Columns** | `BIGINT` ending in `_minor` | Integer paise (`₹1,250.50` → `125050`), **zero `FLOAT`/`DOUBLE` drift** |
| **Tax Rates** | `INT` ending in `_bps` | Basis points (`18%` GST → `1800`, `2.5%` → `250`, range `0..10000`) |
| **Quantities** | `DECIMAL(12, 3)` | Supports whole prints (`10.000`) and fractional hours (`1.500`) |
| **Timestamps** | `DATETIME(6)` stored strictly in **UTC** | Sub-second precision for audit/token ordering; converted to `tenant_settings.timezone` (`Asia/Kolkata`) on display & FY logic |
| **Business Dates** | `DATE` | Calendar dates (`issue_date`, `due_date`, `order_date`) free from UTC-shift bugs |
| **Optimistic Locking** | `version INT NOT NULL DEFAULT 1` | Prevents lost updates on mutable records (`expectedVersion` check) |
| **Strict SQL Mode** | `STRICT_TRANS_TABLES,NO_ZERO_DATE,ERROR_FOR_DIVISION_BY_ZERO,ONLY_FULL_GROUP_BY` | Rejects invalid dates, truncation, and ambiguous grouping |

---

## 2. Multi-Tenant Isolation Strategy (No Native RLS in MySQL)

Because MySQL 8.0+ / 9.x does **not** implement PostgreSQL's `FORCE ROW LEVEL SECURITY`, isolation is enforced across **six independent defense-in-depth layers**:

1. **JWT-Derived Context (`ContextVar`):** FastAPI binds `tenant_id` solely from the verified `EdDSA` JWT `tid` claim (`photostudio-studio` audience). Client headers/body/query params attempting to override `tenant_id` are ignored or rejected (`400` via Pydantic `extra="forbid"`).
2. **Fail-Closed `Session` Factories (`backend/app/db/session.py`):**
   - `tenant_session(tenant_id)` binds `session.info["tenant_id"]` and sets the `ContextVar` for the block's lifetime.
   - `control_plane_session()` sets `session.info["allow_cross_tenant"] = True` and is **strictly restricted** to auth, onboarding, SaaS billing webhooks, scheduled sweeps, and `super_admin` control-plane services.
   - Default/bare `SessionLocal()` has **neither** flag set — any query or write touching a `TenantScopedMixin` model raises **`TenantContextMissingError`** immediately!
3. **SQLAlchemy `do_orm_execute` Global Read/Bulk-Write Guard:**
   - **ORM `SELECT`:** Injects `with_loader_criteria(TenantScopedMixin, lambda cls: cls.tenant_id == tid, include_aliases=True)` automatically — protecting top-level queries, subqueries, joins, and relationship loads.
   - **ORM Bulk `UPDATE` / `DELETE`:** Appends `WHERE table.tenant_id = :tid` onto statements targeting any `TenantScopedMixin` table so a forgotten `.where(Model.tenant_id == ...)` cannot update or delete another studio's rows.
4. **SQLAlchemy `before_flush` Write Guard:**
   - On `new`: auto-stamps `tenant_id` when unset; raises **`CrossTenantViolationError`** if caller supplies a mismatched `tenant_id`.
   - On `dirty` / `deleted`: raises **`CrossTenantViolationError`** if the row belongs to another tenant or if `tenant_id` was mutated in memory.
5. **InnoDB Composite Foreign Keys `(tenant_id, id)` & `CHECK` Constraints:**
   - Every tenant-plane parent table declares `UNIQUE KEY uq_<table>_tenant_id_id (tenant_id, id)`.
   - Every child-to-parent reference uses `FOREIGN KEY (tenant_id, <ref>_id) REFERENCES <parent> (tenant_id, id) ON DELETE RESTRICT`. Even raw SQL **cannot** attach Tenant A's invoice/booking/payment to Tenant B's customer, service, booking, or order.
   - InnoDB `CHECK` constraints enforce valid statuses, non-negative amounts, positive quantities, `tax_rate_bps BETWEEN 0 AND 10000`, `event_end_at > event_start_at`, and single-owner / XOR session integrity.
6. **Least-Privilege Production MySQL Grants + Static AST / CI Checks:**
   - Production app connects as `app_runtime` (never `root`).
   - CI/code-review AST check flags: direct `SessionLocal()` outside `app/db/session.py`, unreviewed `control_plane_session()`, raw `sqlalchemy.text()` outside approved `app/db/` helpers, and `DELETE` statements on immutable financial tables.

### Single-Studio-Owner DB Constraint (MySQL Workaround for Partial Unique Index)
MySQL lacks `CREATE UNIQUE INDEX ... WHERE`. To guarantee **at most one active `STUDIO_OWNER` per tenant** at the DB engine level, `users` includes a `STORED` generated column:

```sql
active_owner_tenant_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin
    GENERATED ALWAYS AS (
        CASE WHEN role = 'STUDIO_OWNER' AND status <> 'archived' THEN tenant_id ELSE NULL END
    ) STORED,
UNIQUE KEY uq_users_single_active_owner (active_owner_tenant_id)
```

MySQL allows multiple `NULL` values in a `UNIQUE` index while rejecting any duplicate non-NULL `tenant_id`. The same pattern powers:
- `tenant_subscriptions.current_tenant_id` (at most **one** current subscription per tenant)
- `idempotency_keys.tenant_scope_key` (`COALESCE(tenant_id, 'PLATFORM')` so platform/webhook keys stay unique even when `tenant_id IS NULL`)

> **Important MySQL Caveat:** Composite FKs with a `NOT NULL tenant_id` **cannot** use `ON DELETE SET NULL`. All composite tenant FKs therefore use **`ON DELETE RESTRICT`**, aligning naturally with soft-delete (`archived_at`) and immutable financial records.

---

## 3. High-Level ER Diagram (23 MVP Tables)

```mermaid
erDiagram
    TENANTS ||--o| USERS : "1 active STUDIO_OWNER"
    TENANTS ||--|| TENANT_SETTINGS : has
    TENANTS ||--o{ DOCUMENT_SEQUENCES : numbers
    TENANTS ||--o{ USAGE_COUNTERS : meters
    TENANTS ||--o{ TENANT_SUBSCRIPTIONS : subscribes
    SUBSCRIPTION_PLANS ||--o{ PLAN_ENTITLEMENTS : defines
    SUBSCRIPTION_PLANS ||--o{ TENANT_SUBSCRIPTIONS : billed_on
    TENANT_SUBSCRIPTIONS ||--o{ SUBSCRIPTION_INVOICES : SaaS_invoice
    SUBSCRIPTION_INVOICES ||--o{ SUBSCRIPTION_PAYMENTS : SaaS_payment
    SUPER_ADMINS ||--o{ REFRESH_TOKEN_FAMILIES : admin_sessions
    USERS ||--o{ REFRESH_TOKEN_FAMILIES : owner_sessions

    CUSTOMERS ||--o{ BOOKINGS : schedules
    BOOKINGS ||--o{ BOOKING_ITEMS : contains
    SERVICES ||--o{ BOOKING_ITEMS : prices
    CUSTOMERS ||--o{ ORDERS : places
    BOOKINGS ||--o{ ORDERS : "optional source"
    ORDERS ||--o{ ORDER_ITEMS : contains
    SERVICES ||--o{ ORDER_ITEMS : prices
    CUSTOMERS ||--o{ INVOICES : Studio_invoice
    BOOKINGS ||--o{ INVOICES : "optional source"
    ORDERS ||--o{ INVOICES : "optional source"
    INVOICES ||--o{ INVOICE_ITEMS : contains
    SERVICES ||--o{ INVOICE_ITEMS : prices
    INVOICES ||--o{ INVOICES : credit_note_ref
    CUSTOMERS ||--o{ PAYMENTS : Studio_payment
    INVOICES ||--o{ PAYMENTS : "optional alloc"
    PAYMENTS ||--o{ PAYMENTS : reversal_ref
```

---

## 4. Control-Plane Tables (11)

| # | Table | Primary Purpose | Key Constraints & Notes |
| :--- | :--- | :--- | :--- |
| 1 | `tenants` | SaaS studio registry | `slug` UNIQUE; `status IN ('active','suspended','archived')`; India defaults (`IN`, `INR`, `Asia/Kolkata`); `version`, `archived_at` |
| 2 | `users` | `STUDIO_OWNER` accounts **only** | Physically separate from `super_admins`; `email` UNIQUE; `role = 'STUDIO_OWNER'` CHECK; `active_owner_tenant_id` generated UNIQUE enforces 1 active owner/tenant; `token_version` for instant revocation; `UNIQUE(tenant_id, id)` |
| 3 | `super_admins` | Platform operators **only** | Zero `tenant_id`; `email` UNIQUE; MFA secret + recovery codes; `token_version` |
| 4 | `subscription_plans` | Basic / Advanced / Premium catalog | `UNIQUE(code, billing_interval, plan_version)`; `price_minor >= 0` (paise); `tax_rate_bps` default `1800` (18% GST) |
| 5 | `plan_entitlements` | Feature flags & numeric caps per plan | `UNIQUE(plan_id, feature_key)`; `value_type IN ('boolean','integer_limit','text')`; `int_value = -1` denotes unlimited |
| 6 | `tenant_subscriptions` | Tenant lifecycle & current plan | `status` CHECK (`trialing`, `active`, `past_due`, `grace_period`, `expired`, `suspended`, `cancelled`); `billing_provider IN ('manual','razorpay')`; `current_tenant_id` generated UNIQUE; time-bound `entitlement_overrides_json` + `override_reason` + `override_expires_at` |
| 7 | `subscription_invoices` | **SaaS Billing ONLY** (Platform → Studio) | `invoice_number` UNIQUE (`SAAS/2026-27/0001`); `fiscal_year`; GST split (`cgst`, `sgst`, `igst`); frozen `billing_snapshot_json`; non-negative CHECKs |
| 8 | `subscription_payments` | **SaaS Billing ONLY** | `amount_minor > 0`; `payment_provider IN ('manual','razorpay')`; `payment_mode` (`bank_transfer`, `neft`, `imps`, `upi`, `card`, `netbanking`, `refund`); `reference_number` (UTR); `provider_event_id` UNIQUE (webhook idempotency!) |
| 9 | `audit_logs` | Append-only immutable trail | No `updated_at`; `actor_type IN ('STUDIO_OWNER','SUPER_ADMIN','SYSTEM','WEBHOOK')`; nullable `tenant_id` for platform events; redacted JSON diffs; indexed on `(tenant_id, occurred_at)` and `(action, occurred_at)` |
| 10 | `refresh_token_families` | Rotated HttpOnly refresh token store | SHA-256 `current_token_hash` UNIQUE + `previous_token_hash` for reuse breach detection; `CHECK` enforces strict XOR between `STUDIO_OWNER` (`user_id`, `tenant_id`) and `SUPER_ADMIN` (`super_admin_id`, `tenant_id IS NULL`) |
| 11 | `idempotency_keys` | 24h replay protection | Generated `tenant_scope_key = COALESCE(tenant_id, 'PLATFORM')`; `UNIQUE(scope, tenant_scope_key, idempotency_key)`; stores `request_hash` SHA-256 + cached status/JSON response |

---

## 5. Tenant-Plane Tables (12)

Every table below inherits `TenantScopedMixin`, declares `tenant_id CHAR(36) NOT NULL` referencing `tenants(id)`, declares `UNIQUE(tenant_id, id)`, and enforces composite `(tenant_id, <ref>_id)` FKs (`ON DELETE RESTRICT`).

| # | Table | Primary Purpose | Key Constraints & Notes |
| :--- | :--- | :--- | :--- |
| 1 | `tenant_settings` | Studio identity, GST, FY prefixes, branding & print defaults | `tenant_id` UNIQUE (1:1); `state_code` (2-digit GST), `gst_enabled`, `gstin`, `fy_start_month` (`1..12`, default `4`), `default_print_format IN ('a4','thermal80','thermal58')`, `upi_id`, logo & UPI QR private object keys |
| 2 | `document_sequences` | Gap-free-per-series FY numbering | `UNIQUE(tenant_id, doc_type, fiscal_year)`; `doc_type IN ('invoice','credit_note','receipt','booking','order')`; `next_value >= 1`; `padding_width BETWEEN 1 AND 8`; locked with `SELECT ... FOR UPDATE` |
| 3 | `usage_counters` | Atomic plan quota metering | `UNIQUE(tenant_id, metric_key, period_key)`; `period_key` = `'total'` or `'YYYY-MM'`; `current_value >= 0`; locked with `SELECT ... FOR UPDATE` |
| 4 | `customers` | CRM-lite directory (**no login cols!**) | Indexed `(tenant_id, phone_e164)` & `(tenant_id, full_name)`; `archived_at` soft delete; `gstin` optional for B2B clients |
| 5 | `services` | Services, packages & print products (**no stock cols!**) | `item_type IN ('service','package','product')`; `default_price_minor >= 0`; `hsn_sac_code`, `tax_rate_bps (0..10000)`; `archived_at` soft delete |
| 6 | `bookings` | Scheduled shoot reservations | `UNIQUE(tenant_id, booking_number)`; composite FK `customer_id`; `CHECK (event_end_at > event_start_at)`; `status IN ('inquiry','confirmed','completed','cancelled','no_show')`; `reschedule_history_json` |
| 7 | `booking_items` | Shoot package/service line items | Composite FKs `booking_id`, nullable `service_id`; `item_name_snapshot`, `quantity > 0`, `unit_price_minor >= 0`, `discount_minor >= 0`, `tax_rate_bps (0..10000)` |
| 8 | `orders` | Post-shoot / print / album deliverables | `UNIQUE(tenant_id, order_number)`; composite FK `customer_id`, nullable `booking_id` (walk-ins allowed!); `status IN ('pending','in_progress','ready','delivered','cancelled')` |
| 9 | `order_items` | Order deliverable lines | Composite FKs `order_id`, nullable `service_id`; snapshot name/rate/HSN/SAC/tax; `quantity > 0` |
| 10 | `invoices` | **Studio Billing ONLY** (Owner → Customer; incl. Credit Notes) | `UNIQUE(tenant_id, invoice_number)` (nullable for Drafts!); `invoice_type IN ('tax_invoice','bill_of_supply','receipt','credit_note')`; self-ref composite FK `original_invoice_id`; `status IN ('draft','issued','partially_paid','paid','void')`; GST `cgst`/`sgst`/`igst` + signed `round_off_minor` (`-99..99` or business bound); frozen immutable `print_snapshot_json`; **no `archived_at`** |
| 11 | `invoice_items` | Immutable line items on studio invoice | Composite FKs `invoice_id`, nullable `service_id`; full tax breakdown per line (`subtotal`, `discount`, `taxable`, `cgst`, `sgst`, `igst`, `tax`, `line_total`) |
| 12 | `payments` | **Studio Billing ONLY** ledger (Payment, Advance, Refund, Reversal) | `UNIQUE(tenant_id, receipt_number)`; composite FK `customer_id`, nullable `invoice_id` (null = unallocated advance), nullable `booking_id`/`order_id`, self-ref `reverses_payment_id`; `amount_minor > 0`; `mode IN ('cash','upi','card','bank_transfer','cheque','other')` |

---

## 6. Key Financial, Numbering & Immutability Rules

### 6.1 April–March Financial Year Numbering (India Default)
- Given `now_utc` converted to `tenant_settings.timezone` (`Asia/Kolkata`) and `fy_start_month = 4`:
  - `2026-03-31 23:59 IST` → FY `2025-26` → `INV/2025-26/0142`
  - `2026-04-01 00:00 IST` → FY `2026-27` → `INV/2026-27/0001`
- Row-level lock inside invoice-issue transaction:
  1. Ensure row exists in `document_sequences` for `(tenant_id, doc_type, fiscal_year)`.
  2. `SELECT next_value, series_prefix, padding_width FROM document_sequences ... FOR UPDATE`.
  3. Format `<prefix>/<fy>/<zero-padded next_value>`, increment `next_value = next_value + 1`, freeze `print_snapshot_json`, transition `draft → issued`, commit.
- Draft invoices hold `invoice_number = NULL` and consume **neither** a sequence number nor a monthly quota unit.

### 6.2 Idempotency & Row Locking
- Mutating financial routes (`issue`, `payment`, `refund`, `convert-to-order`, SaaS webhook/checkout) persist `(scope, tenant_scope_key, idempotency_key, request_hash)` inside `idempotency_keys` before applying changes.
- Same key + same `request_hash` returns cached response; same key + different `request_hash` returns `409 CONFLICT`.
- Quota checks lock `usage_counters` via `SELECT current_value ... FOR UPDATE` inside the same transaction as the domain insert/issue.
- Payment recording locks target `invoices` row via `SELECT ... FOR UPDATE` so concurrent payments cannot over-allocate past `balance_due_minor`.

### 6.3 Soft Delete vs. Tax Immutability
- **Soft-deletable (`archived_at`):** `customers`, `services`, `bookings`, `orders`, `tenants`, `users` (never hard-deleted when referenced by historical bills).
- **Hard-deletable:** `draft` studio invoices only (plus expired `idempotency_keys`).
- **Strictly Immutable (no `DELETE` grant in prod):** Issued `invoices` / `invoice_items`, `payments`, `subscription_invoices`, `subscription_payments`, `audit_logs`. Adjustments happen exclusively via `void` (unpaid), `credit_note` (`invoice_type = 'credit_note'`), or `refund`/`reversal` rows.

---

## 7. Initial Seed Data (Basic, Advanced, Premium)

Initial Alembic migration seeds **6 active `subscription_plans` rows** (`basic`, `advanced`, `premium` × `monthly`/`yearly`, `plan_version = 1`, `INR` paise placeholder prices — editable later by Super Admin) plus **132 `plan_entitlements` rows** (22 feature/quota keys per plan row matching [03-subscription-entitlements.md](03-subscription-entitlements.md)):

| Plan Code | Monthly Seed (INR) | Yearly Seed (INR — ~2 mo free) | Highlights |
| :--- | :--- | :--- | :--- |
| `basic` | ₹499 (`49900` paise) | ₹4,990 (`499000` paise) | 300 customers, 50 services, 50 bookings/mo, 75 orders/mo, 75 invoices/mo, A4 browser print, 100 MB |
| `advanced` | ₹999 (`99900` paise) | ₹9,990 (`999000` paise) | 2,500 customers, 250 services, 300 bookings/mo, 500 orders/mo, 500 invoices/mo, Thermal 58/80mm, PDF download, logo/branding, CSV export, 500 MB |
| `premium` | ₹1,999 (`199900` paise) | ₹19,990 (`1999000` paise) | 25,000 customers, 1,000 services, unlimited (`-1`) monthly bookings/orders/invoices, custom QR/headers, advanced reports, self audit log, 2 GB |

> Placeholder seed pricing is clearly marked as configurable — adjust before commercial launch.

---

## 8. Production MySQL Least-Privilege Grants Blueprint

Apply in staging/production (never run the app as `root`!):

```sql
CREATE USER 'migration_owner'@'%' IDENTIFIED BY '<secret-manager-value>';
GRANT ALL PRIVILEGES ON studio_erp.* TO 'migration_owner'@'%';

CREATE USER 'app_runtime'@'%' IDENTIFIED BY '<secret-manager-value>';
-- Default runtime CRUD on operational tables
GRANT SELECT, INSERT, UPDATE, DELETE ON studio_erp.* TO 'app_runtime'@'%';

-- Revoke DELETE on immutable financial & audit tables
REVOKE DELETE ON studio_erp.invoices FROM 'app_runtime'@'%';
REVOKE DELETE ON studio_erp.invoice_items FROM 'app_runtime'@'%';
REVOKE DELETE ON studio_erp.payments FROM 'app_runtime'@'%';
REVOKE DELETE ON studio_erp.subscription_invoices FROM 'app_runtime'@'%';
REVOKE DELETE ON studio_erp.subscription_payments FROM 'app_runtime'@'%';
REVOKE UPDATE, DELETE ON studio_erp.audit_logs FROM 'app_runtime'@'%';

-- Note: draft-invoice discard is handled via a narrow status='draft' stored procedure
-- or dedicated cleanup privilege when hardening for production.
FLUSH PRIVILEGES;
```

---

## 9. Phase 2+ Explicit Exclusions Check
Verified **zero** tables or columns exist for: Projects, Quotations, Expenses, Employees/Staff logins, Inventory stock counts, Multi-Branch, Marketing & Leads, AI Business Features, Shopify integration, or Customer portal login credentials.
