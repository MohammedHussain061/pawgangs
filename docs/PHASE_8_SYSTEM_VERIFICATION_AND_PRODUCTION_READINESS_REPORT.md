# Pawgangs — Phase 8: System-Wide Verification & Production Readiness Report

**Date:** 2026-11-27  
**Project:** Pawgangs (internal repository/package/database identifiers remain `Furever`)  
**Phase:** 8 — System-Wide Audit, Remediation, Live Integration Testing & Production Readiness Assessment  
**Test Database:** `furever_test` — Alembic revision `017` (`25` base tables: `24` ORM application tables + `alembic_version`, `0` residual test rows)  
**Demo Database:** `furever_demo` — Alembic revision `015` (unchanged)

---

## A. Executive Verdict & Readiness Decision

**Decision: `CONDITIONAL GO`**

- **Ready Now (Verified Locally):** The full-stack application (FastAPI backend + SQLAlchemy 2.x async + PostgreSQL 15 + Redis 7 + Docker Compose worker + TanStack Start / React 19 / Vite frontend with Nitro `cloudflare-module` SSR output) passed static checks, unit/integration suites (`428` backend tests; `56` frontend Vitest tests), live SSR route checks, production bundle compilation, and all `10` end-to-end customer journeys against a live running API container, PostgreSQL `017`, and Redis.
- **Conditions Blocking Immediate Public Launch (`NOT RUN` / Deferred by Scope):**
  1. Provisioning and migrating managed **Supabase PostgreSQL** (`ENVIRONMENT=production`, non-default credentials, TLS `verify-full`).
  2. Supplying live **Google Maps Platform** keys (`GOOGLE_MAPS_BROWSER_API_KEY`, `GOOGLE_MAPS_GEOCODING_API_KEY`).
  3. Configuring live **Twilio WhatsApp** credentials, approved Meta Content Templates, and HTTPS status webhook callbacks (`WHATSAPP_PROVIDER=twilio`).
  4. Implementing and enabling **Razorpay** payment processing and setting `COMMERCE_CHECKOUT_ENABLED=true` when approved.
  5. Deploying the built Nitro/Cloudflare frontend bundle and production reverse proxy / TLS / `/metrics` access controls (`ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `OAUTH_*_REDIRECT_URL`).

---

## B. Repository & Architecture Integrity

| Layer | Verified Stack & Entrypoints | Status |
|---|---|---|
| **Backend API** | FastAPI (`backend/app/main.py`, `app/api/v1/router.py`), SQLAlchemy 2.x async (`app/infrastructure/db.py`), PostgreSQL 15, Alembic (`backend/migrations/`) | **PASS** |
| **Background Worker & Cache** | Standalone `scripts/notification_worker.py` (`furrever-worker-1`), Redis 7 (`app/infrastructure/redis.py`), `ENABLE_IN_PROCESS_OUTBOX_WORKER=false` in `compose.yaml` | **PASS** |
| **Frontend & SSR** | TanStack Start + TanStack Router + React 19 + Vite `8.1.5` (`frontend/vite.config.ts` via `@lovable.dev/vite-tanstack-config`, Nitro preset `cloudflare-module` generating `.output/server/wrangler.json` and `.output/public/`) | **PASS** |
| **Container Topology** | `compose.yaml` (`api`, `worker`, `db`, `redis`, `minio` LocalStack S3 dev) | **PASS** |

- **Marker Search (`TODO|FIXME|HACK|XXX`):** `0` matches across `frontend/src/` and `backend/app/`.
- **Zero-Byte File Check:** `0` empty files in `frontend/src/`; only the `6` standard Python package `__init__.py` files (`app/`, `app/api/`, `app/api/v1/`, `app/core/`, `app/infrastructure/`, `app/workers/`) are 0 bytes in `backend/app/`.

---

## C. Static & Structural Hygiene

- **Production Dependency Audit (`npm audit --omit=dev` in `frontend/`):** Identified `2` high-severity upstream advisories (`vite 8.0.0–8.1.5` Windows/middleware advisories and `zod <4.6.6` collection memory exhaustion requiring a breaking major upgrade to `zod@4.6.7`). No unapproved major dependency upgrades were applied.
- **Pytest Collection Scope (`backend/pyproject.toml`):** `[tool.pytest.ini_options]` omits `testpaths = ["tests"]`. Running bare `pytest` without passing `tests` collects legacy Phase 2/4 Playwright helper scripts under `backend/scripts/` (e.g., `scripts/test_google_redirect.py` targeting `/login.html`), whereas `pytest tests` executes the `428`-test backend suite cleanly.
- **Windows Nitro Build Threading (`frontend/`):** On Windows hosts, default Rolldown/Tokio parallel thread pools hit an intermittent native access violation (`0xC0000005` / `-1073740791`) during the final Nitro transform pass. Setting `RAYON_NUM_THREADS=1` and `TOKIO_WORKER_THREADS=1` produced a reproducible exit-`0` build.

---

## D. Defect Register (Phase 8 Findings, Fixes & Retests)

| ID | Severity | Component | Finding | Fix | Retest |
|---|---|---|---|---|---|
| **P1-1** | **P1 (Functional)** | `backend/app/modules/commerce/services.py` (`_load_active_cart`) | On a brand-new user with no prior cart, `get_or_create_active_cart()` loaded `Cart.items = []` into the session identity map (`expire_on_commit=False`). After inserting a `CartItem` and committing, `_load_active_cart()` queried `Cart` without `populate_existing=True`, returning `200` with `item_count: 0`, `subtotal_minor_units: 0`, and `items: []` despite committing the item in PostgreSQL. | Added `.execution_options(populate_existing=True)` to `_load_active_cart()` in `backend/app/modules/commerce/services.py`. | **PASS** — Added integration regression `test_fresh_cart_add_item_returns_populated_items_immediately` (`backend/tests/integration/test_commerce_api.py`) and verified live `POST /api/v1/cart/items` in Docker returning `subtotal_minor_units: 499800`. |
| **P1-2** | **P1 (Privacy / UX)** | `frontend/src/components/finder/FinderRecoveryView.tsx` | Technical geolocation failures (`TIMEOUT`, `POSITION_UNAVAILABLE`, and missing `navigator.geolocation`) submitted `location_consent: "denied"`, misreporting technical unavailability as explicit user denial. | Updated `FinderRecoveryView.tsx` so **only** `GeolocationPositionError.PERMISSION_DENIED` submits `location_consent: "denied"`; technical failures surface error feedback and allow retry or manual `"Confirm scan without location"` (`"not_requested"`). | **PASS** — Added 2 Vitest component tests in `frontend/src/components/finder/FinderRecoveryView.test.tsx`; both pass. |
| **P1-3** | **P1 (Misleading Mock UI)** | `frontend/src/components/site/SiteFooter.tsx` | Footer contained a non-persistent newsletter subscription input that discarded the submitted email and displayed a fake `"You're on the list!"` success toast. | Removed the fake newsletter form/toast handler and replaced the footer column with navigation links including `<Link to="/terms">` and `<Link to="/privacy">`. | **PASS** — `tsc --noEmit`, targeted ESLint, and SSR `/` `200` check pass. |
| **P1-4** | **P1 (Auth Navigation UX)** | `frontend/src/components/site/SiteHeader.tsx` | Header always showed unauthenticated `Sign in` + `Register pet` CTAs even when the user already held an active session. | Wired `SiteHeader.tsx` to `AUTH_QUERY_KEY` (`getCurrentUser()`) so authenticated users see `CartSheet` + `Dashboard` (desktop) / `Go to dashboard` (mobile). | **PASS** — `tsc --noEmit`, targeted ESLint, and Vitest suite pass. |
| **P2-1** | **P2 (Lint Defect)** | `frontend/src/lib/api/auth.ts` | `sanitizeRedirectUrl()` used a regex with literal control-character escapes, failing ESLint `no-control-regex`. | Replaced control-character regex with `Array.from(trimmed).some(...)` char-code inspection. | **PASS** — Targeted ESLint exits `0`; existing `auth.test.ts` (23 tests) passes. |
| **P2-2** | **P2 (Lint / Observability)** | `backend/app/modules/auth/router.py` | Three OAuth error-callback `try/except Exception: pass` blocks (lines 909, 1036, 1133) silently swallowed errors and failed Ruff (`S110`, `BLE001`). | Narrowed catches to `(HTTPException, redis.RedisError, ValueError)` and added `logger.warning(...)` diagnostics. | **PASS** — `ruff check app tests` passes (`All checks passed!`); Docker `api` image rebuilt and verified `(healthy)`. |
| **P2-3** | **P2 (Operational / Deferred)** | `backend/app/main.py`, `backend/pyproject.toml`, `frontend/package.json` | (a) `/metrics` exposes pool/outbox/Redis telemetry without authentication; (b) `pyproject.toml` lacks `testpaths = ["tests"]`; (c) `npm audit --omit=dev` shows 2 upstream advisories (`vite`, `zod <4.6.6`). | Documented as operational / non-blocking P2 items for production ingress protection (`metrics` ACL) and scheduled dependency upgrades (`zod` v4 major). | **RECORDED** — Confirmed live `/metrics` returns `status: ok`; `pytest tests` bypasses `scripts/`. |

---

## E. Frontend Completeness & Wiring

- **Live SSR Route Smoke Check (`vite dev --port 4173`):**
  - `GET /` -> `200`
  - `GET /find` -> `200`
  - `GET /tag/FUR-TEST` -> `200`
  - `GET /collars` -> `200`
  - `GET /sign-in` -> `200`
  - `GET /terms` -> `200`
  - `GET /privacy` -> `200`
  - `GET /dashboard` (unauthenticated) -> `307` redirecting to `/sign-in?redirect=%2Fdashboard`
- **TypeScript (`npx tsc --noEmit`):** Exit `0`.
- **Vitest (`npm test -- --run`):** `7 passed (7)` files, `56 passed (56)` tests (`demo-pets.test.ts` 2, `oauth.test.ts` 14, `api-client.test.ts` 11, `auth.test.ts` 23, `commerce.test.ts` 3, `FinderRecoveryView.test.tsx` 2, `app-routing.test.tsx` 1).
- **Production Bundle (`RAYON_NUM_THREADS=1 TOKIO_WORKER_THREADS=1 npm run build`):** Exit `0` (client, SSR, and Nitro `cloudflare-module` outputs generated including `.output/server/wrangler.json` and `.output/public/`).

---

## F. Backend API & Domain Completeness

Verified across live API tests and the `428`-test backend suite:
- **Authentication & Sessions:** `/api/v1/auth/web/login` (`HttpOnly`, `SameSite=Lax`, Redis rate limits `rl:login:ip` `5/900s` and `rl:login:acc` `10/900s`), `/api/v1/auth/web/refresh`, `/api/v1/auth/web/logout-all`, password change/reset session revocation, and `no-store, private` cache headers.
- **Pets & Media:** Multi-pet CRUD, photo upload persistence to `./data/uploads`, authenticated media access (`401` when unauthenticated), and intentional `409 Conflict` safeguard (`backend/app/modules/pets/services.py`) preventing deletion of a pet that still has an actively assigned tag until unassigned.
- **Tags:** Claiming requires verified phone + `public_disclosure_acknowledged: true`; assigning atomically closes prior active assignments (`<= 1` active assignment enforced under locks and partial unique index); unassignment cleanly frees the tag.
- **Finder & Privacy:** Allow-listed response projection omits hidden `medical_information` and `email` by default and reflects owner visibility toggles immediately; IDOR access to another owner's pet/tag is rejected (`403`/`404`).
- **Notifications:** Feed listing, unread count, and idempotent `PATCH /api/v1/notifications/{id}/read`.
- **Commerce (Checkout Disabled):** Product catalog, variant cart add/update/delete/clear verified; checkout (`POST /api/v1/orders`) blocked with `422` when `COMMERCE_CHECKOUT_ENABLED=False` (`PAYMENT_PROVIDER="unconfigured"`).

---

## G. Database Schema, Migrations & Seed State

- **`furever_test`:** Confirmed Alembic revision `017`, `25` public base tables (`24` ORM tables + `alembic_version`), and `0` leftover rows in `users`, `pets`, `tags` after full E2E cleanup and pytest execution.
- **`furever_demo`:** Confirmed Alembic revision `015` (untouched). Demo catalog products (`powder-blue`, `blush-pink`, `charcoal`) exist in intentional draft state (`is_active = true`, `is_published = false`).
- **Schema Integrity:** Zero migrations created or modified during Phase 8. Append-only `consent_records` immutability trigger (`trg_consent_records_immutable`) and `ON DELETE RESTRICT` remain intact.

---

## H. Security & Privacy Verification

- **HTTP Security Headers (Observed live on `http://127.0.0.1:8000/health`):**
  - `x-content-type-options: nosniff`
  - `x-frame-options: DENY`
  - `referrer-policy: strict-origin-when-cross-origin`
  - `x-xss-protection: 0`
  - `x-request-id: <uuid>`
- **Fail-Closed Production Guardrails (`backend/app/core/config.py`):** `validate_production_ready()` rejects `postgres:postgres@`, `/furever_demo`, `redis://localhost`, default/short `JWT_SIGNING_KEY`/`RATE_LIMIT_HMAC_KEY`/`OTP_HMAC_KEY`, and wildcard `ALLOWED_HOSTS == ["*"]` when `ENVIRONMENT=production`. (`redis://redis:` is flagged in `production_readiness_issues()` startup warnings.)
- **Geolocation Privacy:** Live scan verification confirmed `location_shared: true`, `uncertainty_radius_meters >= 5000`, and generalized coordinates differing from raw coordinates (`generalized_latitude != 12.9716`).
- **Operational Observation:** `GET /metrics` (`backend/app/main.py`) currently does not require auth; restrict `/metrics` at the production reverse proxy/load balancer or add bearer protection before exposing public traffic.

---

## I. Live End-to-End Customer Journeys (1–10)

Executed against rebuilt `furrever-api-1` connected to `furever_test` (`017`) and `furrever-redis-1`:

| Journey | Result | Verified Behaviour |
|---|---|---|
| **1 — Auth, Cookies & Refresh** | **PASS** | `/web/login` `HttpOnly` cookies, `/auth/me`, refresh rotation |
| **2 — Pet Creation & Photo Media** | **PASS** | Pet creation, PNG upload, authenticated media fetch, anonymous media `401` |
| **3 — Tag Claim, Assign & Unassign** | **PASS** | Disclosure rejection (`400`), valid claim, atomic reassignment (`1` active row), duplicate claim `400`, unassign & reassign |
| **4–7 — Lost Mode, Finder, Geolocation, Visibility & IDOR** | **PASS** | Lost mode ON, finder scan with `uncertainty_radius_meters >= 5000` & coordinate generalization, private fields hidden then exposed after visibility toggle, cross-user IDOR blocked (`403`/`404`) |
| **8 — Notifications** | **PASS** | Unread notification created on scan, list/unread-count verified, idempotent mark-read decrements unread count |
| **9 — Commerce & Disabled Checkout** | **PASS** | Published catalog listing, fresh-cart `POST /cart/items` (`subtotal_minor_units == 499800`), `PATCH` qty update (`249900`), `POST /orders` blocked (`422`), `DELETE /cart` |
| **10 — Security, Data Export, Soft Delete & Logout** | **PASS** | `/account/data-export`, `409` delete block while tag assigned, unassign -> `204` soft delete, `/web/logout-all` -> subsequent `/pets` returns `401`, full DB/upload cleanup confirmed (`E2E_CLEANUP_COMPLETE`) |

---

## J. Background Worker & Media Storage

- **`furrever-worker-1` (`scripts/notification_worker.py`):** Running in Docker Compose alongside `api` (`ENABLE_IN_PROCESS_OUTBOX_WORKER=false` on `api`), configured with `stop_grace_period: 35s` and verified `(healthy)` via `check_worker_health()`.
- **Media Storage (`./data/uploads` & `furrever-minio-1`):** Local upload storage mounted at `./data/uploads:/app/data/uploads`; LocalStack S3 dev container (`furrever-minio-1`) `(healthy)`.

---

## K. Infrastructure, Configuration & Container Operations

- **Compose Stack Status (`docker compose ps`):** All `5` containers healthy after final backend build and API recreation:
  - `furrever-api-1`: `Up ... (healthy)` (`0.0.0.0:8000->8000/tcp`)
  - `furrever-worker-1`: `Up ... (healthy)`
  - `furrever-db-1`: `Up ... (healthy)` (`127.0.0.1:5432->5432/tcp`)
  - `furrever-redis-1`: `Up ... (healthy)` (`127.0.0.1:6379->6379/tcp`)
  - `furrever-minio-1`: `Up ... (healthy)`
- **Live Health Probes:** `GET /health` -> `{"status":"ok"}`, `GET /ready` -> `{"status":"ready"}`, `GET /metrics` -> `{"status":"ok", ...}`.
- **Configuration Note (`OAUTH_*_REDIRECT_URL`):** `backend/app/core/config.py` defaults `OAUTH_SUCCESS_REDIRECT_URL="/dashboard.html"` and `OAUTH_ERROR_REDIRECT_URL="/login.html"` for legacy HTML test compatibility. Production deployments serving the TanStack Start frontend must explicitly set `OAUTH_SUCCESS_REDIRECT_URL` (`https://<domain>/dashboard`) and `OAUTH_ERROR_REDIRECT_URL` (`https://<domain>/sign-in`).

---

## L. Branding Consistency (`Pawgangs` vs Internal `furrever`)

- Public UI copy, metadata, `<title>`, legal pages (`/terms`, `/privacy`), navigation, and transactional UI messaging consistently use **Pawgangs**.
- Internal Python package (`furever`), database names (`furever_test`, `furever_demo`), API paths, container names, and environment variable names remain intentionally unchanged (`furrever`/`furever`) per project constraint.

---

## M. Automated Test, Lint, Type-Check & Build Summary

All checks below were executed cleanly **after all code edits**:

| Check | Command | Exact Result |
|---|---|---|
| **Backend Ruff** | `ruff check app tests` (`backend/`) | **PASS** — `All checks passed!` (exit `0`) |
| **Backend Mypy** | `mypy app --ignore-missing-imports` (`backend/`) | **PASS** — `Success: no issues found in 68 source files` (exit `0`) |
| **Backend Pytest** | `pytest tests -q --tb=short` (`backend/`) | **PASS** — `428 passed, 2 warnings in 2208.51s (0:36:48)` (exit `0`) *(2 mock `AsyncMock` `delete_cookie` warnings in `test_logout_all_sessions`)* |
| **Frontend TypeScript** | `npx tsc --noEmit` (`frontend/`) | **PASS** — exit `0` |
| **Frontend ESLint (Edited/Phase 8 Scope)** | `npx eslint src/components/finder/FinderRecoveryView.tsx src/components/finder/FinderRecoveryView.test.tsx src/components/site/SiteFooter.tsx src/components/site/SiteHeader.tsx src/lib/api/auth.ts` | **PASS** — exit `0` |
| **Frontend Vitest** | `npm test -- --run` (`frontend/`) | **PASS** — `7 passed (7)` files, `56 passed (56)` tests (5.75s, exit `0`) |
| **Frontend Production Build** | `$env:RAYON_NUM_THREADS="1"; $env:TOKIO_WORKER_THREADS="1"; npm run build` (`frontend/`) | **PASS** — exit `0`, `.output/server/wrangler.json` (`True`) & `.output/public/` generated |
| **Frontend Live SSR** | `vite dev --port 4173` HTTP route probe | **PASS** — `/`, `/find`, `/tag/FUR-TEST`, `/collars`, `/sign-in`, `/terms`, `/privacy` -> `200`; `/dashboard` -> `307 /sign-in?redirect=%2Fdashboard` |

---

## N. Deferred / Out-of-Scope Items (`NOT RUN`)

- Managed **Supabase PostgreSQL** provisioning, `017` remote migration, and cloud DB cutover (`NOT RUN`).
- Live **Google Maps Platform** browser JS / backend Geocoding API credentialed calls (`NOT RUN`).
- Live external **Twilio WhatsApp** message dispatch and public webhook delivery (`NOT RUN`).
- **Razorpay** payment gateway integration and live checkout flows (`NOT RUN`).
- Production **Cloudflare Pages/Workers** deployment (`NOT RUN`).
- Full-repository `npx eslint .` remediation of pre-existing unused vendor/UI template files untouched in Phases 7–8 (`NOT RUN`).

---

## O. Known Residuals & Risks

1. **Frontend npm Advisories:** `npm audit --omit=dev` flags `vite 8.0.0–8.1.5` and `zod <4.6.6` (high severity); upgrading `zod` to `>=4.6.6` is a breaking major change requiring form-schema regression validation.
2. **Windows Native Build Threading:** Building the Nitro/Rolldown bundle on Windows requires `RAYON_NUM_THREADS=1` and `TOKIO_WORKER_THREADS=1` to avoid intermittent `0xC0000005` crashes during the final transform pass.
3. **`/metrics` Endpoint Exposure:** Unauthenticated `GET /metrics` in `backend/app/main.py` must be blocked at the edge/reverse proxy in production.
4. **Pytest Default `testpaths`:** `backend/pyproject.toml` does not pin `testpaths = ["tests"]`, so CI/operators must invoke `pytest tests` explicitly.

---

## P. Production Provisioning & Go-Live Gate Checklist

Before lifting `CONDITIONAL GO` for public production cutover:

1. Provision Supabase PostgreSQL, configure Git-ignored production secrets (`DATABASE_URL`, `DB_POOL_MODE`, `DB_SSL_MODE=verify-full`, `DB_SSL_CA_FILE`), and run `alembic upgrade head` (`017`).
2. Provision production Redis (`rediss://...`), set non-placeholder `JWT_SIGNING_KEY`, `RATE_LIMIT_HMAC_KEY`, and `OTP_HMAC_KEY`, and set `ENVIRONMENT=production`.
3. Configure explicit `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `FRONTEND_BASE_URL=https://pawgangs.com`, `OAUTH_SUCCESS_REDIRECT_URL=https://pawgangs.com/dashboard`, and `OAUTH_ERROR_REDIRECT_URL=https://pawgangs.com/sign-in`.
4. Provision restricted Google Maps keys (`GOOGLE_MAPS_BROWSER_API_KEY`, `GOOGLE_MAPS_GEOCODING_API_KEY`), live SendGrid (`EMAIL_PROVIDER=sendgrid`), live Twilio WhatsApp (`WHATSAPP_PROVIDER=twilio` + approved Content SIDs + HTTPS `TWILIO_STATUS_CALLBACK_URL`), and durable object storage (`STORAGE_PROVIDER=s3` or persistent volume).
5. Restrict `/metrics` at the ingress proxy/WAF, deploy API + standalone worker + Cloudflare frontend bundle, and execute post-deploy live smoke tests against the staging/production endpoints.
6. Implement and verify Razorpay before setting `COMMERCE_CHECKOUT_ENABLED=true` and publishing `products` rows (`is_published=true`).
