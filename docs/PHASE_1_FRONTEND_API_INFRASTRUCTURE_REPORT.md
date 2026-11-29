# Furever — Phase 1: Frontend API Infrastructure Report

**Date:** November 23, 2026  
**Project Root:** `D:\Furrever`  
**Frontend Directory:** `D:\Furrever\frontend`  
**Backend Directory:** `D:\Furrever\backend`  
**Status:** Completed & Verified  

---

## 1. Executive Summary

Phase 1 of the frontend modernisation establishes the shared API infrastructure connecting the modern React 19 / TanStack Start frontend to the running FastAPI backend (`http://localhost:8000/api/v1`).

Prior to this phase, the frontend lacked network integration and operated entirely on mock data fixtures. With Phase 1 complete:
- The complete OpenAPI 3.1 specification was extracted directly from the live FastAPI service (`http://localhost:8000/openapi.json`), verifying **53 registered endpoints**.
- Typed TypeScript contracts (3,979 lines) were compiled via `openapi-typescript` v7.13.0 and placed in [frontend/src/lib/api/types.ts](file:///D:/Furrever/frontend/src/lib/api/types.ts).
- A lightweight, native `fetch`-based HTTP client layer was implemented supporting JSON payloads, `FormData` multipart uploads, automatic query string serialization, RFC 9457 Problem Details error parsing, configurable request timeouts, and request abort signals.
- Secure browser session authentication was configured using `credentials: "include"`, strictly avoiding insecure token storage in `localStorage` or `sessionStorage`.
- A request-scoped SSR API client factory ([frontend/src/lib/api/server.ts](file:///D:/Furrever/frontend/src/lib/api/server.ts)) was built for TanStack Start SSR to forward incoming browser cookie headers without leaking authentication state between concurrent SSR requests.
- TanStack Query was configured with resilient defaults (`createAppQueryClient`), preventing non-idempotent mutation retries and skipping automatic retries on 4xx client errors.
- Vitest unit test suite verified URL resolution, error parsing, FormData handling, network failure mapping, and SSR cookie forwarding with **14/14 tests passing**.
- Frontend production client and Nitro SSR server builds completed with zero errors.

---

## 2. API Architecture Created

The API infrastructure is organized within [frontend/src/lib/api/](file:///D:/Furrever/frontend/src/lib/api/):

```text
frontend/
├── .env.example                            # Safe public environment configuration reference
├── .env.local                              # Local development overrides (ignored by Git)
├── package.json                            # Added openapi-typescript and generate:api-types script
└── src/
    ├── lib/
    │   └── api/
    │       ├── index.ts                    # Central public API exports
    │       ├── config.ts                   # API base URL resolution & startup validation
    │       ├── errors.ts                   # RFC 9457 Problem Details & ApiError class
    │       ├── client.ts                   # Browser ApiClient (native fetch with credentials)
    │       ├── server.ts                   # Request-scoped SSR ApiClient for cookie forwarding
    │       ├── query-client.ts             # App-wide TanStack QueryClient factory
    │       ├── types.ts                    # Generated OpenAPI TypeScript interfaces (3,979 lines)
    │       └── api-client.test.ts          # Vitest suite covering client, errors, config, and SSR
    └── router.tsx                          # Integrated createAppQueryClient() with TanStack Router
```

### Module Responsibilities

1. **`config.ts`**:
   - Resolves `VITE_API_BASE_URL` with priority: `import.meta.env` -> `process.env` -> `http://localhost:8000/api/v1`.
   - Validates that the base URL starts with `http://`, `https://`, or an absolute relative path (e.g. `/api/v1` for reverse-proxied production).
   - Normalizes trailing slashes.

2. **`errors.ts`**:
   - Parses RFC 9457 Problem Details returned by the backend (`type`, `title`, `status`, `detail`, `instance`, `request_id`).
   - Normalizes FastAPI / Pydantic validation error lists (`detail: [{loc, msg}]`) into human-readable field errors.
   - Extracts backend `X-Request-ID` response headers for distributed tracing.
   - Exposes semantic getters: `isClientError`, `isServerError`, `isUnauthorized`, `isForbidden`, `isNotFound`, `isConflict`, `isRateLimited`, `isNetworkError`, `isTimeout`, and `isAbort`.

3. **`client.ts`**:
   - Built on standard Fetch API with zero external HTTP dependencies.
   - Sets `credentials: "include"` by default on all requests to ensure `HttpOnly` session cookies (`access_token`, `refresh_token`) are transmitted.
   - Automatically serializes query parameter records, omitting `undefined` and `null` values.
   - Automatically serializes JSON request bodies while adding `Content-Type: application/json`.
   - For `FormData` and `Blob` payloads, removes `Content-Type` to let the browser set the boundary string automatically.
   - Combines request-level `timeoutMs` with custom `AbortSignal` instances using `AbortController`.
   - Never logs passwords, tokens, cookies, or OTPs.

4. **`server.ts`**:
   - Provides `createServerApiClient(context, config)` for TanStack Start SSR route loaders.
   - Binds the incoming client's `Cookie`, `X-Forwarded-For`, and `X-Request-ID` headers to a fresh, isolated `ApiClient` instance.
   - Guarantees zero cross-request cookie leakage across concurrent server renders.

5. **`query-client.ts`**:
   - Factory function `createAppQueryClient()` instantiating a per-request `QueryClient`.
   - Configures default `staleTime: 60s`, `gcTime: 5m`, and `refetchOnWindowFocus: false`.
   - Intelligent retry rule: never retries 4xx client errors; retries network failures or 5xx server errors up to 2 times.
   - Mutation policy: `retry: false` on all mutations to prevent duplicate non-idempotent operations.

---

## 3. OpenAPI Verification Results

The backend API contract was retrieved live from `http://localhost:8000/openapi.json`.

- **OpenAPI Version:** 3.1.0
- **Application Title:** Furever API
- **Registered Path Count:** **53 paths**

### Verified Registered Paths

| Module | Endpoints |
|---|---|
| **Auth (29)** | `/api/v1/auth/register`, `/api/v1/auth/email/verification-challenges`, `/api/v1/auth/email/verify`, `/api/v1/auth/login`, `/api/v1/auth/web/login`, `/api/v1/auth/refresh`, `/api/v1/auth/web/refresh`, `/api/v1/auth/logout`, `/api/v1/auth/web/logout`, `/api/v1/auth/sessions/logout-all`, `/api/v1/auth/web/logout-all`, `/api/v1/auth/me` (GET/PATCH), `/api/v1/auth/phone/challenge`, `/api/v1/auth/phone/verify`, `/api/v1/auth/phone/resend`, `/api/v1/auth/phone/acknowledge-disclosure`, `/api/v1/auth/oauth/google/authorize`, `/api/v1/auth/oauth/google/callback`, `/api/v1/auth/oauth/google`, `/api/v1/auth/oauth/apple/authorize`, `/api/v1/auth/oauth/apple/callback` (POST/GET), `/api/v1/auth/oauth/apple`, `/api/v1/auth/oauth/{provider}/link`, `/api/v1/auth/oauth/identities`, `/api/v1/auth/oauth/{provider}` (DELETE), `/api/v1/auth/password/forgot`, `/api/v1/auth/password/reset-challenges`, `/api/v1/auth/password/reset`, `/api/v1/auth/password/change` |
| **Config (1)** | `/api/v1/config/maps` |
| **Finder (4)** | `/api/v1/finder/{serial}`, `/api/v1/finder/{serial}/resolve`, `/api/v1/finder/{serial}/scan`, `/api/v1/scans` |
| **Notifications (3)** | `/api/v1/notifications`, `/api/v1/notifications/unread-count`, `/api/v1/notifications/{notification_id}/read` (PATCH/POST) |
| **Pets (7)** | `/api/v1/pets` (GET/POST), `/api/v1/pets/{pet_id}` (GET/PATCH), `/api/v1/pets/{pet_id}/last-scan`, `/api/v1/pets/{pet_id}/lost-mode`, `/api/v1/pets/{pet_id}/photo`, `/api/v1/pets/{pet_id}/photo/presigned-url`, `/api/v1/pets/{pet_id}/visibility` (GET/PUT) |
| **Tags (4)** | `/api/v1/tags`, `/api/v1/tags/claim`, `/api/v1/tags/{tag_id}/assignments`, `/api/v1/tags/{tag_id}/assignments/current` (DELETE) |
| **Webhooks (1)**| `/api/v1/webhooks/twilio/message-status` |
| **System (4)** | `/health`, `/metrics`, `/ready`, `/uploads/{file_path}` |

### Endpoints Excluded from OpenAPI (Static Legacy Routes)
In [backend/app/main.py](file:///D:/Furrever/backend/app/main.py#L199-L242), the following legacy HTML routes are explicitly marked `include_in_schema=False`:
- `/favicon.ico`
- `/`, `/login`, `/login.html`, `/forgot-password`, `/forgot-password.html`, `/reset-password`, `/reset-password.html`, `/found`, `/found.html`, `/dashboard`, `/dashboard.html`, `/settings`, `/settings.html`

---

## 4. Generated TypeScript Contract Details

The TypeScript contract was generated using `openapi-typescript` v7.13.0 and placed in [frontend/src/lib/api/types.ts](file:///D:/Furrever/frontend/src/lib/api/types.ts).

### Regeneration Command
A reproducible script was added to [frontend/package.json](file:///D:/Furrever/frontend/package.json):
```sh
npm run generate:api-types
```
This executes:
```sh
openapi-typescript http://localhost:8000/openapi.json -o src/lib/api/types.ts
```

### Key Generated Type Interfaces
- **`operations`**: Strongly typed map of all 53 operation IDs.
- **`components["schemas"]`**:
  - `RegisterRequest`, `RegisterResponse`
  - `LoginRequest`, `WebLoginRequest`, `TokenResponse`
  - `UserStatusResponse`, `UpdateAccountSettingsRequest`
  - `PhoneChallengeRequest`, `PhoneVerifyRequest`, `PhoneVerifyResponse`
  - `PetCreateRequest`, `PetUpdateRequest`, `PetResponse`, `PetLostModeRequest`
  - `PetVisibilityResponse`, `PetVisibilityUpdateRequest`, `PetLastScanDetailResponse`
  - `TagClaimRequest`, `TagAssignRequest`, `TagResponse`
  - `FinderPublicProfileResponse`, `FinderScanRecordRequest`, `FinderScanRecordResponse`
  - `OwnerScanEventResponse`
  - `NotificationResponse`, `NotificationUnreadCountResponse`, `NotificationReadResponse`
  - `FrontendMapsConfig`

---

## 5. Environment Configuration

### Files Created
- **`frontend/.env.example`**:
  ```env
  # Frontend API Base URL (FastAPI endpoints mounted under /api/v1)
  # Local development default:
  VITE_API_BASE_URL=http://localhost:8000/api/v1
  ```
- **`frontend/.env.local`**: Local development configuration containing `VITE_API_BASE_URL=http://localhost:8000/api/v1`.

### Git Safety Verification
- Git tracking status was verified with `git status --ignored --short frontend/.env.local`:
  ```text
  !! frontend/.env.local
  ```
  The file is properly ignored by Git via the `*.local` and `.env.*` rules.
- **Zero Secrets Rule:** Only the public API base URL is exposed to Vite. No database credentials, JWT secrets, Twilio auth tokens, or SendGrid keys exist in the frontend workspace.

---

## 6. Browser Authentication Transport Design

The backend uses a cookie-based web session architecture:
1. `POST /api/v1/auth/web/login` sets:
   - `access_token`: 15-minute lifespan, `HttpOnly`, `SameSite=Lax`, `Path=/`, `Secure` (in production).
   - `refresh_token`: 30-day lifespan (if `remember_me=true`), `HttpOnly`, `SameSite=Lax`, `Path=/api/v1/auth`.
2. All browser requests initiated by `apiClient` include `credentials: "include"`, ensuring these cookies are automatically transmitted on cross-origin calls to `http://localhost:8000`.
3. In accordance with security best practices, **zero tokens are stored in `localStorage` or `sessionStorage`**, fully eliminating token exfiltration via XSS.

---

## 7. SSR Cookie Handling Design

In TanStack Start SSR, route loaders execute server-side within the Nitro SSR process before HTML is delivered to the browser.
- If a route loader needs authenticated data (e.g., verifying user session on `/dashboard`), it cannot rely on the browser's automatic cookie injection.
- [frontend/src/lib/api/server.ts](file:///D:/Furrever/frontend/src/lib/api/server.ts) provides `createServerApiClient(context)`:
  - Takes `context.cookieHeader` (read from the incoming request in a TanStack Start server function or loader) and injects it into the server-to-server HTTP request to FastAPI.
  - Injects `X-Forwarded-For` with the finder/owner client IP to preserve rate-limiting and audit tracking.
  - Injects `X-Request-ID` to maintain request tracing across frontend and backend logs.
  - **Concurrency Safety:** A new `ApiClient` instance is constructed per request, guaranteeing that user A's authentication headers cannot be reused or leaked to user B during concurrent SSR renders.

---

## 8. CORS and CSRF Compatibility

### Backend Verification
- In [backend/app/main.py](file:///D:/Furrever/backend/app/main.py#L98-L111):
  ```python
  app.add_middleware(
      CORSMiddleware,
      allow_origins=[
          "http://localhost:3000",
          "http://localhost:8000",
          "http://127.0.0.1:8000",
          "http://127.0.0.1:5500",
          "http://localhost:5500",
      ],
      allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:[0-9]+)?$",
      allow_credentials=True,
      allow_methods=["*"],
      allow_headers=["*"],
  )
  ```
- **Development Port:** Vite runs on port `3000` or `5173`. Both match `allow_origin_regex` and `allow_credentials=True`. Cross-origin cookie exchange is fully operational in local development.
- **CSRF Protection:** In [backend/app/modules/auth/security.py](file:///D:/Furrever/backend/app/modules/auth/security.py#L254-L276), cookie-authenticated mutating requests (`POST`, `PUT`, `PATCH`, `DELETE`) validate `Origin` and reject `Sec-Fetch-Site: cross-site`. Because browser requests from `http://localhost:3000` transmit `Origin: http://localhost:3000`, which is in the backend's allowed host list, CSRF defense-in-depth is satisfied without weakening security policies.

---

## 9. Test and Build Execution Results

### 1. Vitest Unit Test Suite
- Command: `npm run test`
- Results: **14 / 14 passed** across 3 test files:
  - `src/lib/api/api-client.test.ts` (11 tests passed in 23ms)
  - `src/lib/demo-pets.test.ts` (2 tests passed in 6ms)
  - `src/test/app-routing.test.tsx` (1 test passed in 14ms)

### 2. TypeScript Static Typecheck
- Command: `npx tsc --noEmit`
- Result: **0 errors** (fully compliant with strict compiler options including `exactOptionalPropertyTypes: true` and `noUncheckedIndexedAccess: true`).

### 3. Vite & TanStack Start SSR Build
- Command: `npm run build`
- Results:
  - Client bundle: Built in 1.82s (`.output/public`)
  - SSR environment bundle: Built in 969ms (`node_modules/.nitro/vite/services/ssr`)
  - Nitro Cloudflare worker bundle: Built in 828ms (`.output/server`)
  - Status: **Clean production build with zero errors**.

### 4. Contract Regeneration Script
- Command: `npm run generate:api-types`
- Result: Verified live regeneration against `http://localhost:8000/openapi.json` in 460.4ms.

---

## 10. Known Limitations & Next Steps

1. **Screen Integration Deferred:** As mandated by Phase 1 scope, individual routes (`/sign-in`, `/find`, `/dashboard`) continue to use local state and demo fixtures. They will be incrementally connected in Phase 2+.
2. **E-Commerce Endpoints:** The collar storefront (`/collars/$slug`) currently has no backend checkout endpoints (`/api/v1/orders`). This is an acknowledged backend scope gap from previous development phases.
3. **Next Phase (Phase 2):** Connect owner authentication (`/sign-in`) and route protection on `/dashboard` using the new `apiClient` and `POST /api/v1/auth/web/login`.

---

## 11. Instructions for Running Frontend and Backend Independently

### Running Backend (Terminal 1)
```powershell
cd D:\Furrever\backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Verify readiness:
```powershell
curl http://localhost:8000/health
```

### Running Frontend (Terminal 2)
```powershell
cd D:\Furrever\frontend
npm run dev
```
Open `http://localhost:3000` in the browser.

### Regenerating API Types (When Backend Models Change)
Ensure the backend is running on `http://localhost:8000`, then execute:
```powershell
cd D:\Furrever\frontend
npm run generate:api-types
```
