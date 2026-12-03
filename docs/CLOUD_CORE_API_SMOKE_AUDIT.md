# Pawgangs — Cloud Core API Read-Only Smoke Audit

**Date:** 2026-12-01  
**Target:** `pawgangs-cloud-api-1` (`http://127.0.0.1:8001`)  
**Mode:** Strictly Read-Only (0 inserts/updates/deletes, 0 migrations, 0 external messages)

---

## 1. Runtime Identity & Schema Confirmation

Verified inside `SET TRANSACTION READ ONLY` (`SHOW transaction_read_only = on`) on `pawgangs-cloud-api-1`:
- **Database Role (`current_user`):** `furrever_app`
- **Alembic Revision (`alembic_version`):** `018`
- **Health & Readiness:**
  - `GET /health` -> `200` `{"status":"ok"}`
  - `GET /ready` -> `200` `{"status":"ready"}`

---

## 2. Core Application Flow Audit (6 Flows)

| Flow | OpenAPI Routes Verified | Read-Only HTTP & DB Privilege Check | Status & Blockers |
|---|---|---|---|
| **1. Registration & Login** | `/api/v1/auth/register`, `/api/v1/auth/email/verify`, `/api/v1/auth/web/login` | `users` (`S,I,U,D`), `consent_records` (`S,I`), `email_verification_challenges` (`S,I,U,D`), `refresh_sessions` (`S,I,U,D`); `rows=0`. `GET /api/v1/config/oauth` -> `200` (`google_enabled: false`). | **Implemented & DB-ready**; **Blocker for live E2E:** `EMAIL_PROVIDER=smtp` (`mailpit:1025`, local dev inbox) + `FRONTEND_BASE_URL=http://localhost:8787` (must match active frontend URL / production email provider), and Google OAuth credentials are disabled. |
| **2. Authentication & Session Handling** | `/api/v1/auth/web/refresh`, `/api/v1/auth/web/logout`, `/api/v1/auth/me` | `GET /api/v1/auth/me` (unauth) -> `401` RFC 9457 `Unauthorized`. `refresh_sessions` (`S,I,U,D`). | **Implemented & working** (unauth guard verified; full token issuance/rotation not tested because writes are prohibited). |
| **3. Pet Creation & Retrieval** | `/api/v1/pets`, `/api/v1/pets/{pet_id}` | `GET /api/v1/pets` (unauth) -> `401`. `pets` & `pet_field_visibility` (`S,I,U,D`), `rows=0`. | **Implemented & DB-ready** (unauth guard verified; write path not executed in read-only audit). |
| **4. Tag Claiming & Assignment** | `/api/v1/tags`, `/api/v1/tags/claim`, `/api/v1/tags/{tag_id}/assignments`, `/api/v1/tags/{tag_id}/assignments/current` | `GET /api/v1/tags` (unauth) -> `401`. `tags`, `tag_claims`, `tag_assignments` (`S,I,U,D`), `rows=0`. | **Implemented**; **Blocker for live claiming:** `tags` has `0` seeded/manufactured tag rows in the cloud database. |
| **5. Public QR Tag Finder** | `/api/v1/finder/{serial}`, `/api/v1/finder/{serial}/resolve`, `/api/v1/finder/{serial}/scan` | `GET /api/v1/finder/PL-00000` -> `200` (`{"valid":false,"serial":"PL-00000","message":"This tag is not active or could not be found."}`). `scan_events` (`S,I,U,D`), `rows=0`. | **Implemented & working** (verified live read-only DB query via `furrever_app`; `0` active tags seeded yet). |
| **6. In-App Notifications** | `/api/v1/notifications`, `/api/v1/notifications/unread-count`, `/api/v1/notifications/{notification_id}/read` | `GET /api/v1/notifications` & `/unread-count` (unauth) -> `401`. `notifications` & `notification_outbox` (`S,I,U,D`), `rows=0`. | **Implemented & DB-ready** for in-app reads/writes; **Blocker for async outbox delivery:** cloud worker is stopped, `ENABLE_IN_PROCESS_OUTBOX_WORKER=False`, and `WHATSAPP_PROVIDER=logging`. |

---

## 3. Safeguards Confirmed

- Zero rows inserted, updated, or deleted across all `public` tables (`rows=0` on all 12 audited tables).
- Zero migrations run; no source, `.env*`, permission, or Compose edits; cloud worker remains stopped; all 6 local containers untouched; zero external messages sent.
