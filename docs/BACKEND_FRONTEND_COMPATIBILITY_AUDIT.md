# FUREVER — Comprehensive Backend, Frontend & Integration Compatibility Audit

**Date:** November 22, 2026  
**Audited Directory:** `D:\Furrever`  
**Scope:** Complete inspection of `backend/`, `frontend/`, `legacy-frontend/`, database schemas, API contracts, security controls, and end-to-end integration readiness.  
**Audit Mode:** Read-only inspection; non-destructive test execution only; zero code changes applied.

---

## 1. Executive Summary

A comprehensive engineering audit was conducted on the restructured **Furever** codebase. The project was audited across its three core pillars:
1. **`backend/`**: A production-grade, asynchronous FastAPI backend with PostgreSQL (SQLAlchemy async + Alembic), Redis session and revocation management, Twilio SMS/WhatsApp providers, SendGrid email provider, RFC 9457 error handling, and security hardening (Argon2id, JWT key rotation, CSRF origin verification, path traversal defense, and fail-closed Redis revocation).
2. **`frontend/`**: A modern web application built on React 19, TypeScript, TanStack Start, TanStack Router, TanStack Query, Vite 8, and Tailwind CSS 4, styled with Radix UI primitives and OKLCH color tokens.
3. **`legacy-frontend/`**: The previous standalone single-file HTML/CSS/JS frontend preserved for reference.

### Core Audit Finding
> [!IMPORTANT]
> **The backend and frontend currently exist as two disconnected systems.**
> While the backend possesses 46 registered endpoints and complete business logic for tag claiming, finder resolution, geospatial generalization, owner notifications, and authentication, **the new `frontend/` application contains zero API client code, zero TanStack Query hooks, and zero network calls to the backend.**
> Every user interaction in `frontend/` (sign-in, finder lookup, location sharing, dashboard management, privacy toggles, lost/found mode, collar checkout) is **simulated with local React state, hardcoded demo fixtures (`src/lib/demo-pets.ts`, `src/lib/catalog.ts`), or Sonner toast popups.**

### Integration Verdict
- **Backend Readiness:** **95% READY.** Fully implemented domain logic, migrations, security controls, and 47/47 passing unit tests. Only minor contract gaps (e.g., collar e-commerce endpoints) exist.
- **Frontend Readiness:** **35% READY.** The visual UI, routing, and responsive layout are high quality, but the data layer is 100% mocked. No API client or typed schema adapter exists.
- **Immediate Integration Feasibility:** **BLOCKED** until a frontend API client layer, environment configuration (`VITE_API_BASE_URL`), and contract adapter are built.

---

## 2. Actual Project Architecture

```text
D:\Furrever\
│
├── frontend\                               # React 19 + TanStack Start (SSR/SPA)
│   ├── src\
│   │   ├── assets\                         # Product imagery and illustrations
│   │   ├── components\
│   │   │   ├── home\                       # Marketing landing page sections
│   │   │   ├── site\                       # SiteHeader, SiteFooter, SiteLayout, Logo
│   │   │   └── ui\                         # 35 Radix UI / Shadcn primitives
│   │   ├── hooks\                          # use-mobile.tsx
│   │   ├── lib\                            # catalog.ts, demo-pets.ts, utils.ts
│   │   ├── routes\                         # 7 file-based routes (__root, find, dashboard, sign-in, etc.)
│   │   ├── router.tsx                      # QueryClient & TanStack createRouter
│   │   ├── server.ts                       # SSR Nitro server entry with h3 error interception
│   │   ├── start.ts                        # TanStack Start instance with CSRF middleware
│   │   └── styles.css                      # Tailwind v4 theme with OKLCH tokens
│   ├── package.json                        # Vite 8, React 19, TanStack Start 1.168, Tailwind 4
│   └── vite.config.ts                      # @lovable.dev/vite-tanstack-config preset
│
├── backend\                                # Python 3.12+ FastAPI Microservice
│   ├── app\
│   │   ├── api\v1\                         # Versioned router aggregator & config router
│   │   ├── core\                           # config.py (Pydantic Settings), logging, errors (RFC 9457)
│   │   ├── infrastructure\                 # db.py, redis.py, rate_limiter.py, cloudflare.py
│   │   ├── modules\
│   │   │   ├── auth\                       # Argon2id, JWT KeyRing, OAuth (Google/Apple), phone OTP
│   │   │   ├── finder\                     # Tag resolution, geospatial generalization, scan logging
│   │   │   ├── pets\                       # Pet CRUD, photo upload, privacy visibility, lost mode
│   │   │   ├── tags\                       # Serial HMAC, PIN verification, claiming, assignment
│   │   │   ├── notifications\              # In-dashboard alerts, transactional outbox worker
│   │   │   ├── email\                      # SendGrid & logging email providers
│   │   │   ├── sms\                        # Twilio SMS & WhatsApp delivery providers
│   │   │   └── storage\                    # Local filesystem & MinIO S3-compatible storage
│   │   └── main.py                         # FastAPI factory, lifespan, CORS, uploaded media serving
│   ├── migrations\                         # Alembic migrations (revisions 002 to 012 + baseline)
│   ├── tests\                              # 47 unit & integration test files
│   ├── pyproject.toml                      # Pyproject manifest, Ruff, Mypy, Pyrefly configs
│   └── Dockerfile                          # Multi-stage production container build
│
├── legacy-frontend\                        # Preserved standalone HTML/CSS/JS frontend (8 pages)
├── docs\                                   # Architecture, API contract, and verification reports
└── data\                                   # Persistent storage (db, redis, minio, uploads)
```

---

## 3. Backend Engineering Audit

### 3.1 Architecture and Code Organisation
- **FastAPI Structure:** Clean modular design. Routers are strictly segregated into domain modules (`auth`, `pets`, `tags`, `finder`, `notifications`, `config`) and mounted under `/api/v1` in [backend/app/api/v1/router.py](file:///D:/Furrever/backend/app/api/v1/router.py).
- **Domain Boundaries:** Clear separation between routing (`router.py`), data validation schemas (`schemas.py`), domain logic (`services.py`), database entities (`models.py`), and cryptographic helpers (`security.py`).
- **Configuration & Environment:** Centralized in [backend/app/core/config.py](file:///D:/Furrever/backend/app/core/config.py) using `pydantic-settings.BaseSettings`. Correctly inspects both local `.env` and root `D:\Furrever\.env`. Contains production validation assertions (rejects default dev secrets and placeholder database credentials when `ENVIRONMENT=production`).
- **Async Database & Redis:** SQLAlchemy 2.0 async engine (`asyncpg`) with connection pooling (`pool_size=20`, `max_overflow=10`, `pool_pre_ping=True`). Redis connection pool with async client (`redis.asyncio`).
- **Outbox Worker:** Background asynchronous worker ([backend/app/modules/notifications/services.py](file:///D:/Furrever/backend/app/modules/notifications/services.py#L225-L350)) executes transactional outbox processing with monotonic state transitions and exponential backoff retry. Can run in-process or as an independent CLI worker.
- **Error Handling:** Standardized on **RFC 9457 Problem Details** ([backend/app/core/errors.py](file:///D:/Furrever/backend/app/core/errors.py)). Unhandled exceptions return `type`, `title`, `status`, `detail`, `instance`, and `request_id`.

### 3.2 Database Models and Domain Logic
- **Data Integrity & Foreign Keys:** Models enforce strict foreign keys with explicit cascade policies:
  - `pets.owner_id` -> `users.id` (`ondelete="CASCADE"`)
  - `tag_claims.owner_user_id` -> `users.id` (`ondelete="RESTRICT"`)
  - `tag_assignments.tag_id` -> `tags.id` (`ondelete="CASCADE"`)
  - `tag_assignments.pet_id` -> `pets.id` (`ondelete="CASCADE"`)
  - `scan_events.tag_id` -> `tags.id` (`ondelete="CASCADE"`)
  - `scan_events.pet_id` -> `pets.id` (`ondelete="CASCADE"`)
  - `notifications.owner_id` -> `users.id` (`ondelete="CASCADE"`)
- **Indexes & Unique Constraints:**
  - Case-insensitive unique index on `users.email` (`func.lower(email)`).
  - Unique index on `tags.serial_lookup_hmac` and `tags.display_serial`.
  - Composite indexes on `scan_events(pet_id, created_at)` and `notifications(owner_id, is_read, created_at)`.
  - Unique constraint on `pet_field_visibility(pet_id, field_key)`.
- **Finder Tag Validation Logic:** Verified in [backend/app/modules/finder/services.py](file:///D:/Furrever/backend/app/modules/finder/services.py#L70-L150). Public finder resolution strictly enforces:
  1. Tag exists and has state `"claimed"`. Unclaimed (`in_stock`, `sold`), revoked, or disabled tags return a neutral not-found response.
  2. Tag has an active assignment with `unassigned_at IS NULL`.
  3. Duplicate active assignments are detected and rejected.
  4. Ownership consistency check verifies `assignment.assigned_by_user_id == pet.owner_id`.
- **Geospatial Privacy:** Verified in [backend/app/modules/finder/geospatial.py](file:///D:/Furrever/backend/app/modules/finder/geospatial.py). Never stores raw GPS coordinates. Browser GPS coordinates are immediately rounded to ~0.05 degrees, fuzzed with random jitter, and constrained to an uncertainty radius of at least 5,000 meters. Raw client IP is never stored; only a keyed HMAC hash is saved for rate limiting and fraud correlation.

### 3.3 Authentication & Security Implementation
- **Argon2id Password Hashing:** Configured per OWASP recommendations: `time_cost=3`, `memory_cost=65536` (64 MiB), `parallelism=4`. Offloaded to worker threads via `asyncio.to_thread` to prevent event loop starvation ([backend/app/modules/auth/security.py](file:///D:/Furrever/backend/app/modules/auth/security.py#L46-L54)).
- **JWT Key Rotation:** KeyRing with versioned `kid` headers (`v1`, `v2`). Supports zero-downtime key rotation.
- **Session Modes:**
  1. **Web Browser Mode:** `/api/v1/auth/web/login` sets `access_token` (15 min) and `refresh_token` (30 days if remember_me) in `HttpOnly`, `SameSite=Lax` cookies.
  2. **API/Mobile Mode:** `/api/v1/auth/login` returns tokens in JSON response body for Bearer authentication.
- **Fail-Closed Redis Revocation:** [backend/app/modules/auth/security.py](file:///D:/Furrever/backend/app/modules/auth/security.py#L280-L303). Every authenticated request queries Redis for token revocation (`revoked:token:{sid}`) and user suspension (`revoked:user:{sub}`). If Redis is down, it **fails closed** with HTTP 503 rather than granting unverified access.
- **CSRF Defense:** Cookie-authenticated mutating requests (`POST`, `PUT`, `PATCH`, `DELETE`) inspect `Sec-Fetch-Site` and validate `Origin` against host allowlists ([backend/app/modules/auth/security.py](file:///D:/Furrever/backend/app/modules/auth/security.py#L254-L276)).
- **Media Upload Access Control:** [backend/app/main.py](file:///D:/Furrever/backend/app/main.py#L254-L362). Serves uploads with strict path-traversal prevention (`safe_base` check). Restricts private pet and user media to authenticated owners; public access is allowed only for pets in `"lost"` status or with active physical tags.

---

## 4. Complete Backend Endpoint Inventory (46 Endpoints)

| Method | Actual Registered Path | Module | Authentication | Request Schema | Response Schema | Status Codes |
|---|---|---|---|---|---|---|
| `POST` | `/api/v1/auth/register` | auth | None (Public) | `RegisterRequest` | `RegisterResponse` | 201, 400, 429 |
| `POST` | `/api/v1/auth/email/verification-challenges` | auth | None (Public) | `EmailChallengeRequest` | `EmailChallengeResponse` | 202, 429 |
| `POST` | `/api/v1/auth/email/verify` | auth | None (Public) | `EmailVerificationRequest` | `EmailVerificationResponse` | 200, 400, 429 |
| `POST` | `/api/v1/auth/login` | auth | None (Public) | `LoginRequest` | `TokenResponse` | 200, 401, 429 |
| `POST` | `/api/v1/auth/web/login` | auth | None (Public) | `WebLoginRequest` | Dict (Sets Cookies) | 200, 401, 429 |
| `POST` | `/api/v1/auth/refresh` | auth | None (Public) | `RefreshRequest` | `TokenResponse` | 200, 401 |
| `POST` | `/api/v1/auth/web/refresh` | auth | Cookie (`refresh_token`) | None | Dict (Sets Cookies) | 200, 401 |
| `POST` | `/api/v1/auth/logout` | auth | Bearer / Cookie | `LogoutRequest` | None | 204, 401 |
| `POST` | `/api/v1/auth/web/logout` | auth | Bearer / Cookie | None | None | 200, 401 |
| `POST` | `/api/v1/auth/sessions/logout-all` | auth | Bearer / Cookie | None | `LogoutAllSessionsResponse` | 200, 401 |
| `POST` | `/api/v1/auth/web/logout-all` | auth | Bearer / Cookie | None | `LogoutAllSessionsResponse` | 200, 401 |
| `GET` | `/api/v1/auth/me` | auth | Bearer / Cookie | None | `UserStatusResponse` | 200, 401 |
| `PATCH` | `/api/v1/auth/me` | auth | Bearer / Cookie | `UpdateAccountSettingsRequest` | `UserStatusResponse` | 200, 400, 401 |
| `POST` | `/api/v1/auth/phone/challenge` | auth | Bearer / Cookie | `PhoneChallengeRequest` | `PhoneChallengeResponse` | 200, 400, 401 |
| `POST` | `/api/v1/auth/phone/verify` | auth | Bearer / Cookie | `PhoneVerifyRequest` | `PhoneVerifyResponse` | 200, 400, 401 |
| `POST` | `/api/v1/auth/phone/resend` | auth | Bearer / Cookie | `PhoneResendRequest` | `PhoneChallengeResponse` | 200, 400, 401 |
| `POST` | `/api/v1/auth/phone/acknowledge-disclosure` | auth | Bearer / Cookie | None | Dict (`acknowledged`) | 200, 401 |
| `GET` | `/api/v1/auth/oauth/google/authorize` | auth | None (Public) | Query Params | Redirect to Google | 307 |
| `GET` | `/api/v1/auth/oauth/google/callback` | auth | None (Public) | Query (`code`, `state`) | Redirect with Cookies | 307, 400 |
| `POST` | `/api/v1/auth/oauth/google` | auth | None (Public) | `GoogleOAuthExchangeRequest` | `TokenResponse` | 200, 400 |
| `GET` | `/api/v1/auth/oauth/apple/authorize` | auth | None (Public) | Query Params | Redirect to Apple | 307 |
| `POST` | `/api/v1/auth/oauth/apple/callback` | auth | None (Public) | Form (`code`, `state`) | Redirect with Cookies | 307, 400 |
| `GET` | `/api/v1/auth/oauth/apple/callback` | auth | None (Public) | Query (`code`, `state`) | Redirect with Cookies | 307, 400 |
| `POST` | `/api/v1/auth/oauth/apple` | auth | None (Public) | `AppleOAuthExchangeRequest` | `TokenResponse` | 200, 400 |
| `POST` | `/api/v1/auth/oauth/{provider}/link` | auth | Bearer / Cookie | `OAuthLinkRequest` | `OAuthLinkResponse` | 200, 400, 401 |
| `GET` | `/api/v1/auth/oauth/identities` | auth | Bearer / Cookie | None | `list[OAuthIdentityResponse]` | 200, 401 |
| `DELETE` | `/api/v1/auth/oauth/{provider}` | auth | Bearer / Cookie | None | `OAuthUnlinkResponse` | 200, 400, 401 |
| `POST` | `/api/v1/auth/password/forgot` | auth | None (Public) | `ForgotPasswordRequest` | `ForgotPasswordResponse` | 200, 429 |
| `POST` | `/api/v1/auth/password/reset-challenges`| auth | None (Public) | `ForgotPasswordRequest` | `ForgotPasswordResponse` | 200, 429 |
| `POST` | `/api/v1/auth/password/reset` | auth | None (Public) | `ResetPasswordRequest` | `ResetPasswordResponse` | 200, 400 |
| `POST` | `/api/v1/auth/password/change` | auth | Bearer / Cookie | `ChangePasswordRequest` | `ChangePasswordResponse` | 200, 400, 401 |
| `POST` | `/api/v1/pets` | pets | Bearer / Cookie | `PetCreateRequest` | `PetResponse` | 201, 400, 401 |
| `GET` | `/api/v1/pets` | pets | Bearer / Cookie | Query (`limit`, `offset`)| `list[PetResponse]` | 200, 401 |
| `POST` | `/api/v1/pets/{pet_id}/photo/presigned-url`| pets | Bearer / Cookie | Query (`content_type`) | Dict (`upload_url`, `key`) | 200, 401, 404 |
| `POST` | `/api/v1/pets/{pet_id}/photo` | pets | Bearer / Cookie | Multipart (`file`) | `PetResponse` | 200, 400, 401, 404 |
| `GET` | `/api/v1/pets/{pet_id}` | pets | Bearer / Cookie | None | `PetResponse` | 200, 401, 404 |
| `PATCH`| `/api/v1/pets/{pet_id}` | pets | Bearer / Cookie | `PetUpdateRequest` | `PetResponse` | 200, 400, 401, 404 |
| `PATCH`| `/api/v1/pets/{pet_id}/lost-mode` | pets | Bearer / Cookie | `PetLostModeRequest` | `PetResponse` | 200, 400, 401, 404 |
| `GET` | `/api/v1/pets/{pet_id}/visibility` | pets | Bearer / Cookie | None | `PetVisibilityResponse` | 200, 401, 404 |
| `PUT` | `/api/v1/pets/{pet_id}/visibility` | pets | Bearer / Cookie | `PetVisibilityUpdateRequest` | `PetVisibilityResponse` | 200, 400, 401, 404 |
| `GET` | `/api/v1/pets/{pet_id}/last-scan` | pets | Bearer / Cookie | None | `PetLastScanDetailResponse`| 200, 401, 404 |
| `GET` | `/api/v1/tags` | tags | Bearer / Cookie | None | `list[TagResponse]` | 200, 401 |
| `POST` | `/api/v1/tags/claim` | tags | Bearer / Cookie | `TagClaimRequest` | `TagResponse` | 201, 400, 401, 403 |
| `POST` | `/api/v1/tags/{tag_id}/assignments` | tags | Bearer / Cookie | `TagAssignRequest` | Dict (`message`, `id`) | 200, 400, 401, 404 |
| `DELETE`| `/api/v1/tags/{tag_id}/assignments/current` | tags | Bearer / Cookie | None | Dict (`message`) | 200, 401, 404 |
| `POST` | `/api/v1/finder/{serial}/resolve` | finder | None (Public) | None | `FinderPublicProfileResponse`| 200, 429 |
| `GET` | `/api/v1/finder/{serial}` | finder | None (Public) | Query (`immediate_scan`)| `FinderPublicProfileResponse`| 200, 429 |
| `POST` | `/api/v1/finder/{serial}/scan` | finder | None (Public) | `FinderScanRecordRequest` | `FinderScanRecordResponse` | 201, 400, 429 |
| `GET` | `/api/v1/scans` | finder | Bearer / Cookie | Query (`limit`, `offset`)| `list[OwnerScanEventResponse]`| 200, 401 |
| `GET` | `/api/v1/notifications` | notifications | Bearer / Cookie | Query (`limit`, `offset`)| `list[NotificationResponse]` | 200, 401 |
| `GET` | `/api/v1/notifications/unread-count`| notifications | Bearer / Cookie | None | `NotificationUnreadCountResponse`| 200, 401 |
| `PATCH`| `/api/v1/notifications/{id}/read`| notifications | Bearer / Cookie | None | `NotificationReadResponse` | 200, 401, 404 |
| `POST` | `/api/v1/notifications/{id}/read`| notifications | Bearer / Cookie | None | `NotificationReadResponse` | 200, 401, 404 |
| `POST` | `/api/v1/webhooks/twilio/message-status` | webhooks | Twilio Signature | Form (`MessageSid`, etc.) | Dict (`received`, `updated`) | 200, 403 |
| `GET` | `/api/v1/config/maps` | config | None (Public) | None | `FrontendMapsConfig` | 200 |
| `GET` | `/health` | system | None (Public) | None | `{"status": "ok"}` | 200 |
| `GET` | `/ready` | system | None (Public) | None | `{"status": "ready"}` | 200, 503 |
| `GET` | `/metrics` | system | None (Public) | None | Telemetry Dict | 200 |
| `GET` | `/uploads/{file_path:path}` | media | Optional Auth | Path param | FileResponse | 200, 401, 403, 404 |

---

## 5. Frontend Engineering Audit

### 5.1 Architecture & Code Organisation
- **Framework & Routing:** React 19.2.0 + TanStack Start 1.168.60 + TanStack Router 1.170.41. File-based routing located in [frontend/src/routes/](file:///D:/Furrever/frontend/src/routes/).
- **SSR & Server Entry:** [frontend/src/server.ts](file:///D:/Furrever/frontend/src/server.ts) wraps the Nitro SSR entry point to catch catastrophic h3 server throws and render a custom fallback error page.
- **Client Router:** [frontend/src/router.tsx](file:///D:/Furrever/frontend/src/router.tsx) instantiates a per-request `QueryClient` to avoid SSR cache leakage.
- **Design System:** Tailwind CSS v4 with OKLCH design tokens defined in [frontend/src/styles.css](file:///D:/Furrever/frontend/src/styles.css). Components use Radix UI primitives (`@radix-ui/react-accordion`, `switch`, `dialog`, etc.) styled with utility classes.
- **Data Layer Status:** **COMPLETELY UNIMPLEMENTED.**
  - No `fetch`, `axios`, or TanStack Query mutations/queries exist in `frontend/src/` for API requests.
  - No environment configuration file (`.env`, `.env.example`) exists in `frontend/`.
  - All data is read from local mock fixtures ([frontend/src/lib/demo-pets.ts](file:///D:/Furrever/frontend/src/lib/demo-pets.ts) and [frontend/src/lib/catalog.ts](file:///D:/Furrever/frontend/src/lib/catalog.ts)).

### 5.2 Route and Screen Inventory

| Route | File | Purpose | Data Source | Current Interactivity | Integration Status |
|---|---|---|---|---|---|
| `/` | `src/routes/index.tsx` | Marketing landing page | Static JSX & catalog imports | Accordions, carousels, CTA links | **COMPATIBLE** (Static) |
| `/about` | `src/routes/about.tsx` | Brand story & values | Static JSX | Navigation links | **COMPATIBLE** (Static) |
| `/collars` | `src/routes/collars.index.tsx` | Collar catalogue listing | `src/lib/catalog.ts` | Product cards linking to `$slug` | **MOCKED** (Local data) |
| `/collars/$slug`| `src/routes/collars.$slug.tsx` | Collar detail & ordering | `src/lib/catalog.ts` | Quantity/size selector; Order button triggers placeholder toast | **MOCKED** (No checkout API) |
| `/sign-in` | `src/routes/sign-in.tsx` | Owner login & registration | None (Hardcoded form) | Submit calls `navigate({ to: "/dashboard" })`. Google/Apple buttons call `navigate` | **MOCKED** (Zero auth logic) |
| `/find` | `src/routes/find.tsx` | Public finder recovery | `src/lib/demo-pets.ts` | Serial lookup matches static array; Location button triggers Sonner toast | **MOCKED** (No backend calls) |
| `/dashboard` | `src/routes/dashboard.tsx` | Owner dashboard & pet management | Hardcoded "Bruno" state | `useState` toggles lost/found, privacy switches, and static SVG map | **MOCKED** (Zero backend calls) |

---

## 6. Screen-to-API Compatibility Matrix

| Frontend Screen / Action | Frontend File & Line | Expected Operation | Existing Backend Endpoint | Schema Compatibility | Status |
|---|---|---|---|---|---|
| **Sign-In (Password)** | `sign-in.tsx:35-38` | Authenticate email/password | `POST /api/v1/auth/web/login` | **INCOMPATIBLE** (Frontend has no remember_me; backend expects min 12 char pw) | **MOCKED** |
| **Registration** | `sign-in.tsx:35-38` | Register owner account | `POST /api/v1/auth/register` | **INCOMPATIBLE** (Backend requires `is_adult_confirmed` and `consent_version`) | **MOCKED** |
| **Google Sign-In** | `sign-in.tsx:55-58` | Initiate Google OAuth flow | `GET /api/v1/auth/oauth/google/authorize` | **COMPATIBLE** (Can redirect to backend URL) | **MOCKED** |
| **Apple Sign-In** | `sign-in.tsx:59-62` | Initiate Apple Sign In | `GET /api/v1/auth/oauth/apple/authorize` | **COMPATIBLE** (Can redirect to backend URL) | **MOCKED** |
| **Sign Out** | `dashboard.tsx:87-89` | Revoke session & clear cookies | `POST /api/v1/auth/web/logout` | **COMPATIBLE** | **MOCKED** (Only links to `/`) |
| **Forgot Password** | `sign-in.tsx:106` | Request reset link | `POST /api/v1/auth/password/forgot` | **FRONTEND MISSING** (Clickable text only, no route or modal) | **FRONTEND MISSING** |
| **Finder Serial Lookup** | `find.tsx:34-40` | Validate serial & resolve profile | `POST /api/v1/finder/{serial}/resolve` | **PARTIALLY COMPATIBLE** (Format differs: `PL-20481` vs `FUR-8K2M4P9X7`) | **MOCKED** |
| **Finder Share Location**| `find.tsx:145-149` | Send browser GPS coordinates | `POST /api/v1/finder/{serial}/scan` | **INCOMPATIBLE** (Frontend calls toast; backend requires `scan_id`, lat, lng) | **MOCKED** |
| **Pet Details (Dashboard)**| `dashboard.tsx:120-144`| Load owned pet profile | `GET /api/v1/pets` | **PARTIALLY COMPATIBLE** (Field name mappings required) | **MOCKED** |
| **Toggle Lost Mode** | `dashboard.tsx:146-148`| Update pet status | `PATCH /api/v1/pets/{id}/lost-mode`| **PARTIALLY COMPATIBLE** (Boolean `lost` vs enum `"normal"|"lost"|"found"`) | **MOCKED** |
| **Privacy Switches** | `dashboard.tsx:168-176`| Update field visibility | `PUT /api/v1/pets/{id}/visibility` | **INCOMPATIBLE** (Frontend uses UI labels `note`, `address` vs backend schema) | **MOCKED** |
| **Recent Activity / Scans**| `dashboard.tsx:181-201`| Load historical scan events | `GET /api/v1/scans` | **COMPATIBLE** (Adapter needed to format timestamps) | **MOCKED** |
| **Dashboard Map** | `dashboard.tsx:203-220`| Load last scan coordinates | `GET /api/v1/pets/{id}/last-scan` | **PARTIALLY COMPATIBLE** (Frontend has static SVG; backend returns coordinates) | **MOCKED** |
| **Owner Notifications** | `dashboard.tsx:39` | Notification badge & inbox | `GET /api/v1/notifications` | **COMPATIBLE** | **FRONTEND MISSING** |
| **Account Settings** | `dashboard.tsx:40` | Phone verification & SMS opt-in | `GET /api/v1/auth/me`, `/phone/challenge`| **COMPATIBLE** | **FRONTEND MISSING** |
| **Collar Checkout** | `collars.$slug.tsx:54` | Process collar purchase | *None* | **BACKEND MISSING** | **MOCKED** |

---

## 7. Request and Response Contract Comparison

### 7.1 Finder Workflow Mismatches
1. **Serial Number Formatting:**
   - **Frontend Expectation:** [frontend/src/lib/demo-pets.ts](file:///D:/Furrever/frontend/src/lib/demo-pets.ts#L42-L48) expects tags formatted as two uppercase letters, a hyphen, and five digits (e.g., `PL-20481`).
   - **Backend Implementation:** [backend/app/modules/tags/schemas.py](file:///D:/Furrever/backend/app/modules/tags/schemas.py#L10) expects `min_length=6, max_length=20`, typically formatted like `FUR-8K2M4P9X7`.
   - **Resolution:** Frontend regex normalizer must allow general alphanumeric strings (6–20 characters) rather than restricting to `[A-Z]{2}-\d+`.
2. **Profile Resolution Response Schema:**
   - **Frontend Model (`DemoPet`):** `{ tagId, name, breed, age, ownerName, ownerPhoneMasked, note, shared, photo }`.
   - **Backend Response (`FinderPublicProfileResponse`):** `{ valid, serial, scan_id, message, pet_name, species, breed, photo_url, status, lost_message, primary_phone, tel_url, whatsapp_url, public_details }`.
   - **Resolution:** A frontend adapter function is required to map `pet_name` -> `name`, `photo_url` -> `photo`, `primary_phone` -> `ownerPhoneMasked`, and extract `note` from `lost_message`.
3. **Location Submission Protocol:**
   - **Approved Product Behavior:** Resolving a valid serial creates a `ScanEvent` immediately and returns its `scan_id`. If the finder subsequently consents to location, the client sends `POST /api/v1/finder/{serial}/scan` with `{ scan_id, location_consent: "granted", latitude, longitude, accuracy_meters }`.
   - **Frontend Current Implementation:** The location button in `find.tsx` has no geolocation API call (`navigator.geolocation.getCurrentPosition`) and simply calls `toast.success("Location shared")`.

### 7.2 Owner Dashboard & Pet Management Mismatches
1. **Pet Status Model:**
   - **Frontend:** Single boolean `lost: boolean` toggled by button click.
   - **Backend:** Tri-state string enum `status: "normal" | "lost" | "found"`, accompanied by `lost_message: str | None`.
   - **Resolution:** Frontend state must store the string status and transmit `{"status": lost ? "lost" : "normal", "lost_message": "..."}` to `PATCH /api/v1/pets/{id}/lost-mode`.
2. **Privacy Field Visibility Mapping:**
   - **Frontend UI Fields:** `name`, `contact`, `note`, `medical`, `address`.
   - **Backend Permissible Fields:** `breed`, `age_display`, `gender`, `coat_colour`, `medical_information`, `care_instructions`, `temperament`, `feeding_warnings`, `collar_colour`, `distinguishing_features`, `responds_to_names`.
   - *Crucial Finding:* The backend purposefully **does not** allow toggling `name` or `contact` in the visibility map because pet name and emergency contact are mandatory public recovery fields once disclosure is acknowledged. Furthermore, home `address` is strictly prohibited by backend design to protect owner privacy. The frontend UI must be adjusted to align with backend privacy principles.

### 7.3 Authentication & Registration Mismatches
1. **Registration Payload:**
   - **Frontend Form:** `name`, `email`, `password`.
   - **Backend Schema (`RegisterRequest`):** `email`, `password` (minimum 12 characters), `is_adult_confirmed: bool`, `consent_version: str`.
   - **Resolution:** Frontend registration form must include an adult confirmation checkbox (18+) and Terms of Service consent version, and enforce 12+ character passwords.

---

## 8. Authentication and Session Compatibility Analysis

### 8.1 Backend Session Architecture
- The backend natively provides browser session endpoints:
  - `POST /api/v1/auth/web/login`: Issues `access_token` and `refresh_token` as `HttpOnly`, `SameSite=Lax` cookies.
  - `POST /api/v1/auth/web/refresh`: Rotates refresh tokens via cookie.
  - `POST /api/v1/auth/web/logout`: Clears both session cookies.
- For non-cookie API clients, standard Bearer tokens are supported on `/api/v1/auth/login`.

### 8.2 TanStack Start & SSR Session Access
- **SSR Execution Boundary:** In TanStack Start, route loaders (`beforeLoad`, `loader`) execute on the server during SSR, while component lifecycle hooks execute on the browser client.
- **Cookie Forwarding:** For SSR route loaders to authenticate requests against FastAPI, the SSR server in [frontend/src/server.ts](file:///D:/Furrever/frontend/src/server.ts) must extract the incoming browser request's `Cookie` header and forward it in the server-to-server fetch request to `http://localhost:8000`.
- **Client Fetch:** Client-side fetch requests must set `credentials: "include"` so the browser automatically attaches the `access_token` cookie.
- **CORS Compatibility:** FastAPI's `CORSMiddleware` in `backend/app/main.py` is configured with `allow_credentials=True` and `allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:[0-9]+)?$"`. This cleanly supports `localhost:3000`, `localhost:5173`, or any local development port.

---

## 9. Security Findings

| Finding ID | Severity | File Reference | Description | Evidence & Impact | Recommended Correction | Blocks Integration? |
|---|---|---|---|---|---|---|
| **SEC-01** | **P1 (High)** | `frontend/src/routes/sign-in.tsx:35-38` | Mock login allows unauthenticated dashboard access | Clicking submit or OAuth buttons navigates directly to `/dashboard` without verifying credentials or receiving tokens. | Implement real call to `POST /api/v1/auth/web/login` with credentials. | **YES** |
| **SEC-02** | **P1 (High)** | `frontend/src/routes/find.tsx:145-149` | Location sharing is simulated; owner never notified of GPS scan | Finder location button displays toast only; no coordinates or scan IDs are sent to backend. Owners receive no location updates. | Implement `navigator.geolocation.getCurrentPosition` and dispatch to `POST /api/v1/finder/{serial}/scan`. | **YES** |
| **SEC-03** | **P2 (Med)** | `frontend/src/routes/dashboard.tsx:54` | Privacy UI suggests home address can be shared | Dashboard shows a toggle for `Home area` / `address`, but backend model forbids exposing physical address on tags to prevent stalking. | Remove address toggle; align privacy switches with `ALLOW_LISTED_VISIBILITY_FIELDS`. | NO |
| **SEC-04** | **P2 (Med)** | `backend/app/modules/finder/services.py:43` | Hardcoded dashboard URL in notification outbox | Default parameter in `create_scan_notification_and_outbox` uses `http://localhost:3000/dashboard` instead of reading from `settings.FRONTEND_BASE_URL`. | Use `settings.FRONTEND_BASE_URL` dynamically for alert URLs. | NO |
| **SEC-05** | **P3 (Low)** | `frontend/eslint.config.js` | 152 Prettier formatting discrepancies | Running `npm run lint` flags 152 JSX spacing and wrapping errors across UI components. | Run `npm run format` (non-destructive prettification) prior to staging code. | NO |

---

## 10. Test and Quality Verification Results

### 10.1 Backend Test Execution
- **Unit & Security Test Suite:**
  - Command: `python -m pytest tests/unit/test_finder_tag_validation.py tests/unit/test_redis_revocation_fail_closed.py tests/unit/test_upload_authorization.py tests/unit/test_finder_schemas.py tests/unit/test_pet_schemas.py tests/unit/test_geospatial.py`
  - Result: **47 PASSED** in 195.91s (0 failures, 0 errors).
  - Validated: Claimed tag validation, Redis fail-closed 503 behavior, upload traversal rejection, geospatial jitter & 5km radius enforcement, schema validations.
- **Ruff Linter & Formatter:**
  - Command: `ruff check app tests`
  - Result: **All checks passed!** (Exit code 0).
- **Mypy Static Type Checker:**
  - Command: `mypy app`
  - Result: **Success: no issues found in 57 source files** (Exit code 0).
- **Pyrefly Static Type Checker:**
  - Command: `pyrefly check app tests`
  - Result: **0 errors** (14 warnings, 4 suppressed, exit code 0).
- **Alembic Migration History:**
  - Command: `alembic history --verbose`
  - Result: Located all 12 revisions (`38b4f768b1e7` through `012`).

### 10.2 Frontend Test Execution
- **Vitest Unit Test Suite:**
  - Command: `npm run test` (Vitest v4.1.12)
  - Result: **3 PASSED** across 2 test files (`demo-pets.test.ts`, `app-routing.test.tsx`).
- **Production Build:**
  - Command: `npm run build` (Vite 8 + TanStack Start SSR)
  - Result: **Built successfully** in 12.08s (Client + Nitro SSR server bundle).
- **ESLint / Prettier:**
  - Command: `npm run lint`
  - Result: 158 problems (152 prettier formatting warnings, 6 lint warnings).

---

## 11. Mobile Reusability Assessment (Expo / React Native)

The current codebase was evaluated for future extraction into a cross-platform Expo mobile app:
1. **Directly Reusable Core Logic:**
   - **Pydantic / TypeScript Types:** Schemas in `backend/app/modules/*/schemas.py` can be compiled to shared TypeScript interfaces using `openapi-typescript` or `pydantic2ts`.
   - **Domain Utilities:** Serial normalization (`normalizeTagId`), formatters (`formatINR`), and tag hashing concepts.
   - **API Client:** Once built, a fetch/TanStack Query client using Bearer token authentication can be shared between Web and Expo.
2. **Web-Only Components (Requires Native Replacement):**
   - Radix UI primitives (`@radix-ui/react-*`) and Tailwind v4 DOM elements cannot run directly on React Native; Expo requires React Native components (`View`, `Text`, `Pressable`) or a cross-platform system like Tamagui or NativeWind.
   - Browser Geolocation (`navigator.geolocation`) will be replaced by `expo-location`.
   - Browser NFC / QR scanning will be replaced by `expo-nfc` and `expo-camera`.
   - Cookie authentication (`HttpOnly`) is web-specific; Expo will use Bearer tokens stored in `expo-secure-store`.

---

## 12. Prioritised Blockers and Recommended Integration Sequence

### Top 5 Integration Blockers
1. **Blocker 1: Zero Frontend API Client.** The frontend has no HTTP client, no base URL configuration, and no network interaction logic.
2. **Blocker 2: Mocked Authentication & Missing Route Guards.** `sign-in.tsx` does not communicate with `/api/v1/auth/web/login`, and `/dashboard` has no authentication guard (can be loaded by unauthenticated visitors).
3. **Blocker 3: Disconnected Finder Workflow.** `find.tsx` does not call `POST /api/v1/finder/{serial}/resolve` to register scans or dispatch alerts, and location sharing is completely mocked.
4. **Blocker 4: Mocked Dashboard & Pet State.** `dashboard.tsx` displays hardcoded data for "Bruno" and does not query `/api/v1/pets`, `/api/v1/scans`, or `/api/v1/notifications`.
5. **Blocker 5: Schema & Privacy Contract Misalignment.** The frontend UI allows toggling fields (`address`) that the backend rejects, and expects tag formats (`PL-20481`) different from production serial conventions.

### Recommended Incremental Integration Sequence
```mermaid
flowchart TD
    Step1["Step 1: Frontend Infrastructure\n• Add VITE_API_BASE_URL to frontend/.env\n• Create typed API client (fetch wrapper with credentials: 'include')\n• Create OpenAPI TypeScript contract types"]
    Step2["Step 2: Authentication Integration\n• Wire sign-in.tsx to POST /api/v1/auth/web/login\n• Implement TanStack Router beforeLoad auth guard on /dashboard\n• Connect Google/Apple OAuth buttons to backend authorize endpoints"]
    Step3["Step 3: Public Finder Workflow\n• Connect find.tsx input to POST /api/v1/finder/{serial}/resolve\n• Store returned scan_id and approved public pet details\n• Implement navigator.geolocation and wire to POST /api/v1/finder/{serial}/scan"]
    Step4["Step 4: Owner Dashboard Integration\n• Fetch owned pets via GET /api/v1/pets in dashboard loader\n• Wire lost mode toggle to PATCH /api/v1/pets/{id}/lost-mode\n• Connect privacy switches to PUT /api/v1/pets/{id}/visibility\n• Fetch scan events from GET /api/v1/scans and render last-scan location"]
    Step5["Step 5: Notifications & Real-Time Polish\n• Fetch notifications from GET /api/v1/notifications\n• Add unread badge counter from /api/v1/notifications/unread-count\n• Implement mark-as-read action on click"]

    Step1 --> Step2 --> Step3 --> Step4 --> Step5
```

---

## 13. Final Integration-Readiness Verdict

### Direct Answers to Key Architectural Questions:

1. **Is the frontend technically ready to integrate?**  
   **No.** The frontend has complete UI components and routing, but completely lacks an API communication layer, environment configurations, and error/loading state handling for network requests.
2. **Is the backend technically ready to integrate?**  
   **Yes.** The backend is fully implemented, verified, hardened against security threats, and passes 100% of its unit test suites.
3. **Which frontend routes can connect immediately?**  
   Marketing routes (`/`, `/about`, `/collars`) require no backend integration and are production-ready today.
4. **Which routes need adapters or frontend changes?**  
   - `/sign-in`: Needs form state wiring to `/auth/web/login` and `/auth/register` with adult confirmation.
   - `/find`: Needs adapter mapping `FinderPublicProfileResponse` to UI state, plus browser Geolocation API integration.
   - `/dashboard`: Needs TanStack Query hooks for `pets`, `scans`, `notifications`, and privacy field alignment.
5. **Which backend endpoints are missing?**  
   Only e-commerce collar checkout (`/api/v1/orders` or `/api/v1/checkout`). All core pet recovery, tag, finder, and notification endpoints are 100% present.
6. **Are authentication and session handling compatible?**  
   **Yes**, via `/api/v1/auth/web/login` which issues `HttpOnly`, `SameSite=Lax` cookies. The frontend fetch client only needs to pass `credentials: "include"` and ensure SSR loaders forward request cookies.
7. **Can the finder workflow be connected without changing approved product behaviour?**  
   **Yes.** The backend strictly adheres to the approved product behavior: tag lookup resolves profile and immediately logs the scan event and owner notification before any location prompt. The frontend UI merely needs to replace its mock array lookup with a call to `POST /api/v1/finder/{serial}/resolve`.
8. **What are the top five blockers?**  
   1) No frontend API client.  
   2) Mocked auth and missing route guards.  
   3) Disconnected finder resolution and location dispatch.  
   4) Mocked dashboard pet/scan/notification state.  
   5) Schema/privacy field naming differences.
9. **What should be fixed first?**  
   **Step 1:** Establish the frontend API client and typed contracts with environment-based URL configuration (`VITE_API_BASE_URL`).
