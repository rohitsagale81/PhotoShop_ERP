# 08 — Launch, Operations & Recovery Runbook (MVP)

This runbook covers first-time deployment, Super Admin bootstrap, production security hardening, manual pilot SaaS subscription activation, MySQL `Studio_Erp` backup/restore procedures, and known local/production caveats for **PhotoStudio ERP (MVP)**.

> **Scope reminder:** MVP only. Zero Phase 2+ modules, single `STUDIO_OWNER` login per tenant, strictly separate Studio Billing vs. SaaS Billing, and 100% backend-enforced entitlements/quotas.

---

## 1. Pre-Launch Production Environment Checklist

Fail-fast validation in `backend/app/core/config.py` blocks startup when critical production rules are violated. Verify every item before starting containers:

| Setting | Production Requirement |
| --- | --- |
| `APP_ENV` | `production` (blocks `APP_DEBUG=true`, insecure cookies, `*` CORS, and MySQL `root`) |
| `APP_DEBUG` | `false` (disables `/docs`, `/redoc`, and `/openapi.json`) |
| `DATABASE_URL` | Dedicated least-privilege MySQL user (`app_runtime`), **never** `root`. URL-encode special chars (`@` → `%40`, `#` → `%23`). |
| `MIGRATION_DATABASE_URL` | Separate schema-owner user (`migration_owner`) used **only** by the one-shot `migrate` container / CI step. |
| `JWT_ALGORITHM` | Locked to `EdDSA` (Ed25519 asymmetric key pair). |
| `JWT_PRIVATE_KEY_PEM` / `JWT_PUBLIC_KEY_PEM` | Fresh production key pair generated outside Git and injected via secret manager. Rotate `JWT_KEY_ID` on key rotation. |
| `JWT_ISSUER` | Public HTTPS origin (e.g., `https://app.yourdomain.in`). |
| `JWT_AUDIENCE_STUDIO` / `JWT_AUDIENCE_ADMIN` | Must remain distinct (`photostudio-studio` / `photostudio-admin`). |
| `FRONTEND_ORIGIN` / `CORS_ALLOWED_ORIGINS` | Exact HTTPS origin allowlist (comma-separated, **no** `*` wildcard). |
| `REFRESH_COOKIE_SECURE` | `true` (mandatory in `production`). |
| `REFRESH_COOKIE_SAMESITE` | `lax` (same-origin Nginx `/api` proxy) or `strict`. If cross-site `none`, TLS is mandatory. |
| TLS Termination | Terminate HTTPS at reverse proxy / load balancer (Caddy, Traefik, Cloudflare, or ALB) in front of Nginx `:8080`. Ensure `X-Forwarded-Proto: https` is forwarded. |
| `SAAS_BILLING_PROVIDER` | `manual` for pilot bank-transfer mode. Switch to `razorpay` only after setting `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET`. |
| `STORAGE_BACKEND` | Private S3/R2 bucket in production (never public read; keep `local` for dev/staging only). |

### Generate Production Ed25519 Key Pair (outside Git)

```bash
python3 - <<'EOF'
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

priv = Ed25519PrivateKey.generate()
priv_pem = priv.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode()
pub_pem = priv.public_key().public_bytes(
    serialization.Encoding.PEM,
    serialization.PublicFormat.SubjectPublicKeyInfo,
).decode()
print("JWT_PRIVATE_KEY_PEM=", repr(priv_pem))
print("JWT_PUBLIC_KEY_PEM=", repr(pub_pem))
EOF
```

### Create Least-Privilege MySQL Users

Run once on the target MySQL 8.0+ server as an administrator (replace placeholders with strong generated passwords):

```sql
CREATE DATABASE IF NOT EXISTS Studio_Erp
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

-- Schema owner for Alembic migrations ONLY
CREATE USER 'migration_owner'@'%' IDENTIFIED BY '<STRONG_MIGRATION_PASSWORD>';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES
  ON Studio_Erp.* TO 'migration_owner'@'%';

-- Runtime app user (no DDL privileges; append-only audit logs recommended)
CREATE USER 'app_runtime'@'%' IDENTIFIED BY '<STRONG_RUNTIME_PASSWORD>';
GRANT SELECT, INSERT, UPDATE, DELETE ON Studio_Erp.* TO 'app_runtime'@'%';

FLUSH PRIVILEGES;
```

---

## 2. Containerized Deployment Steps (Docker Compose)

1. Create a gitignored `.env` file beside `docker-compose.yml` containing:
   - `MYSQL_DATABASE=Studio_Erp`
   - `MYSQL_APP_USER=app_runtime`
   - `MYSQL_APP_PASSWORD` & URL-encoded `MYSQL_APP_PASSWORD_URLENCODED`
   - `MYSQL_ROOT_PASSWORD`
   - `MYSQL_MIGRATION_USER=migration_owner`
   - `MYSQL_MIGRATION_PASSWORD_URLENCODED`
   - `JWT_PRIVATE_KEY_PEM`, `JWT_PUBLIC_KEY_PEM`, `JWT_KEY_ID`
   - `APP_ENV`, `APP_DEBUG=false`, `FRONTEND_ORIGIN`, `CORS_ALLOWED_ORIGINS`, `JWT_ISSUER`, `REFRESH_COOKIE_SECURE`
2. Build and start MySQL, then apply migrations explicitly with the `ops` profile:
   ```bash
   docker compose up -d mysql
   docker compose --profile ops run --rm migrate
   ```
3. Build and launch backend and frontend:
   ```bash
   docker compose up --build -d backend frontend
   ```
4. Smoke-check health endpoints:
   ```bash
   curl -fsS http://127.0.0.1:8080/nginx-health
   curl -fsS http://127.0.0.1:8080/api/v1/health
   ```
   Expected JSON: `{"success":true,"data":{"status":"ok","database":"ok"},...}`.

> **Note:** `frontend/nginx.conf` proxies `/api/` to `http://backend:8000/api/`, keeps cookies same-origin, sets OWASP security headers for the SPA, and lets FastAPI set its own strict CSP (including safe inline styles on `/api/v1/invoices/{id}/print`).

---

## 3. First-Time Super Admin Bootstrap

There is **no** public Super Admin signup endpoint by design. Seed the initial platform operator directly via a one-off Python command inside the `backend` container (using interactive input so the password never lands in shell history or logs):

```bash
docker compose exec backend python - <<'EOF'
import getpass
from app.core.security import hash_password
from app.db.base import new_uuid
from app.db.models import SuperAdmin
from app.db.session import control_plane_session

full_name = input("Super Admin full name: ").strip()
email = input("Super Admin email: ").strip().lower()
password = getpass.getpass("Super Admin password (min 12 chars): ")
if len(password) < 12:
    raise SystemExit("Password must be at least 12 characters.")

with control_plane_session(reason="initial_super_admin_bootstrap", auto_commit=True) as s:
    admin = SuperAdmin(
        id=new_uuid(),
        full_name=full_name,
        email=email,
        password_hash=hash_password(password),
        status="active",
        token_version=1,
    )
    s.add(admin)
print(f"Created SuperAdmin {email}")
EOF
```

Then sign in at `https://<your-domain>/admin/login`. Use **Sign Out Admin** when finished — this calls `POST /api/v1/admin/auth/logout` (CSRF-verified) to revoke the refresh token family server-side and clear the HttpOnly `ps_admin_rt` cookie.

---

## 4. Manual SaaS Subscription Activation Runbook (Pilot Mode)

During pilot mode (`SAAS_BILLING_PROVIDER=manual`), plans never auto-activate upon a Studio Owner clicking **Request Upgrade / Renewal**.

1. Studio Owner requests a plan under **`/subscriptions`**, which creates an unpaid SaaS invoice (`SAAS/FY/...`) and displays bank-transfer/UPI instructions.
2. Platform operator verifies the incoming **NEFT / IMPS / UPI / Bank Transfer** credit and notes the UTR/reference number.
3. Sign in at **`/admin/login`** → **`/admin/subscriptions`** (**Manual Bank-Transfer Activation**).
4. Select the tenant, target plan, payment mode, exact UTR/reference number, optional `existingInvoiceId` (to settle the owner's pending SaaS invoice), and optional captured amount/discount.
5. Submit **Verify & Activate Subscription**. The frontend attaches an `Idempotency-Key` header so retries cannot double-post revenue.
6. Confirm:
   - SaaS invoice status becomes `paid` (strictly isolated from Studio customer `invoices`).
   - Tenant subscription switches to `active`, entitlement cache evicts synchronously, and Studio Owner immediately regains full write access.
   - An immutable `audit_logs` entry (`admin.subscription_activated`) records the actor, reference number, and period end.
7. To grant temporary access without recording a payment, use **Extend Trial / Active / Grace Period** on the same screen (mandatory audit reason required).

---

## 5. MySQL `Studio_Erp` Backup & Restore Runbook

### Daily Consistent Logical Backup (InnoDB, zero read-locks)

Schedule via cron or managed cloud snapshot:

```bash
BACKUP_DIR=/var/backups/photostudio
mkdir -p "$BACKUP_DIR"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)

mysqldump \
  --single-transaction \
  --quick \
  --routines \
  --triggers \
  --events \
  --set-gtid-purged=OFF \
  --default-character-set=utf8mb4 \
  -h "${DB_HOST}" -P "${DB_PORT:-3306}" -u "${BACKUP_USER}" -p \
  Studio_Erp | gzip -9 > "${BACKUP_DIR}/studio_erp_${STAMP}.sql.gz"
```

Store encrypted backups off-host (e.g., S3/R2 bucket with object versioning and lifecycle retention: 30 daily, 12 monthly). Never commit SQL dumps to Git.

### Restore Verification Drill (test monthly on a disposable DB)

```bash
# 1. Create a clean scratch database (never overwrite prod without approval)
mysql -h "${DB_HOST}" -u "${MIGRATION_USER}" -p -e \
  "CREATE DATABASE Studio_Erp_RestoreTest CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"

# 2. Import compressed backup
gunzip -c "${BACKUP_DIR}/studio_erp_<STAMP>.sql.gz" \
  | mysql -h "${DB_HOST}" -u "${MIGRATION_USER}" -p Studio_Erp_RestoreTest

# 3. Verify critical tables & counts
mysql -h "${DB_HOST}" -u "${MIGRATION_USER}" -p Studio_Erp_RestoreTest -e \
  "SELECT COUNT(*) AS tables_count FROM information_schema.tables WHERE table_schema='Studio_Erp_RestoreTest';
   SELECT COUNT(*) AS tenants FROM tenants;
   SELECT COUNT(*) AS invoices FROM invoices;
   SELECT version_num FROM alembic_version;"

# 4. Drop scratch DB when done
mysql -h "${DB_HOST}" -u "${MIGRATION_USER}" -p -e "DROP DATABASE Studio_Erp_RestoreTest;"
```

### Rollback Procedure

1. Keep the previous Docker image tags pinned (`photostudio-backend:<prev-sha>`, `photostudio-frontend:<prev-sha>`).
2. Always take a `mysqldump` snapshot **before** running `alembic upgrade head` in production.
3. Roll back app containers first; only run `alembic downgrade -1` if a migration itself is faulty and backward-incompatible.

---

## 6. Known Local & Production Caveats

| Area | Details & Operational Guidance |
| --- | --- |
| **WeasyPrint PDF on Windows vs. Linux** | Local Windows dev hosts without GTK/Pango (`libgobject-2.0-0`) return `503 PDF_ENGINE_UNAVAILABLE` on `GET /api/v1/invoices/{id}/pdf`, while Jinja2 HTML print previews (`a4`, `thermal80`, `thermal58`) work natively. `Dockerfile.backend` installs `libcairo2`, `libpango-1.0-0`, `libpangocairo-1.0-0`, `libgdk-pixbuf-2.0-0`, `fonts-dejavu-core`, and `fonts-noto-core` so Linux containers render PDFs and the `₹` Rupee glyph cleanly. |
| **Invoice Print Preview CSP** | `SecurityHeadersMiddleware` uses `setdefault` so `/api/v1/invoices/{id}/print` preserves `style-src 'unsafe-inline'; img-src data:; frame-ancestors 'none'` while all other API routes keep `default-src 'none'; frame-ancestors 'none'`. The SPA always displays previews inside `<iframe sandbox="" srcDoc={html} />` (zero JavaScript execution). |
| **Frontend Bundle Size Warning** | Vite currently emits a single `~509 kB` JS chunk (`~138 kB` gzip), slightly above Rollup's default `500 kB` notice. Optional post-launch improvement: route-level `React.lazy()` code splitting (especially for Super Admin pages). |
| **Multi-Worker Entitlement Cache** | `guards.py` maintains an in-process 60s TTL cache (`_ENTITLEMENT_CACHE`). Plan edits/suspensions evict the calling worker synchronously; across multiple Gunicorn workers or replicas, other workers catch up within 60s (or immediately once Redis pub/sub invalidation is added post-MVP). |
| **Rate Limiting & Background Jobs** | Add edge rate limiting (Nginx `limit_req` or Cloudflare) on `/api/v1/auth/*` and `/api/v1/admin/auth/*` before opening public signup. Also schedule a daily job to transition expired trials/grace windows (defensive clock-based checks already enforce expiry synchronously inside `guards.py`). |
| **Starlette Deprecation Warning** | `pytest` emits one non-blocking `StarletteDeprecationWarning` regarding `httpx` vs `httpx2` in `TestClient`; does not affect FastAPI runtime. |
| **Local MySQL Casing** | Windows MySQL (`lower_case_table_names=1`) treats `Studio_Erp` and `studio_erp` identically; Linux MySQL is case-sensitive (`lower_case_table_names=0`), so keep `MYSQL_DATABASE=Studio_Erp` consistent everywhere. |
