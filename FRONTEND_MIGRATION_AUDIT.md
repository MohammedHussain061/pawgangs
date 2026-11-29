# Pawgangs Frontend Migration Audit Report

**Project root:** `D:\Furrever`  
**Target production frontend:** `D:\Furrever\frontend-upstream` (NEW - to be built out)  
**Reference implementation:** `D:\Furrever\frontend` (EXISTING - has all production features)  
**Backend:** `D:\Furrever\backend`  
**Date:** 2026-11-28

---

## Executive Summary

The `frontend-upstream` repository contains a beautiful new UI/UX design but **only demo/placeholder implementations**. The existing `frontend` has **full production-grade implementations** of all authentication, API integration, security controls, and application behavior.

**Goal**: Build out `frontend-upstream` into the new production frontend by implementing all production features from the reference implementation, using the new design system and components.

---

## 1. Framework & Dependency Compatibility Report

### Version Comparison

| Category | Reference (`frontend`) | Target (`frontend-upstream`) | Action Required |
|----------|----------------------|----------------------------|-----------------|
| **React** | 19.2.0 | 19.2.0 | ✅ Compatible |
| **TanStack Router** | 1.170.41 | 1.170.41 | ✅ Compatible |
| **TanStack React Start** | 1.168.60 | 1.168.60 | ✅ Compatible |
| **TanStack React Query** | 5.101.1 | 5.101.1 | ✅ Compatible |
| **Router Plugin** | 1.168.42 | 1.168.42 | ✅ Compatible |
| **TypeScript** | 5.8.3 | 5.8.3 | ✅ Compatible |
| **Vite** | 8.4.0 | 8.1.5 | ⬆️ Upgrade target to 8.4.0 |
| **Nitro** | 3.0.260603-beta | 3.0.260603-beta | ✅ Compatible |
| **Tailwind CSS** | 4.2.1 | 4.2.1 | ✅ Compatible |
| **Radix UI** | Various (latest) | Various (latest) | ✅ Compatible |
| **Zod** | **4.6.7** | **3.25.76** | 🔴 **UPGRADE TARGET TO v4** |
| **Lucide React** | 0.575.0 | 0.575.0 | ✅ Compatible |
| **Testing** | Vitest + **Playwright** | Vitest only | ➕ **Add Playwright to target** |

### Required Dependency Changes for Target

```json
// frontend-upstream/package.json changes needed:
{
  "dependencies": {
    "zod": "^4.6.7",                    // UPGRADE from 3.25.76
    "vite": "8.4.0"                     // UPGRADE from 8.1.5
  },
  "devDependencies": {
    "@playwright/test": "^1.65.1",      // ADD
    "@axe-core/playwright": "^4.14.1",  // ADD
    "openapi-typescript": "^7.13.0"     // ADD
  },
  "scripts": {
    "test:e2e": "playwright test",      // ADD
    "test:e2e:headed": "playwright test --headed",
    "generate:api-types": "openapi-typescript http://localhost:8000/openapi.json -o src/lib/api/types.ts"
  }
}
```

---

## 2. Route Coverage Analysis

| Route | Reference Has | Target Has | Implementation Status in Target |
|-------|--------------|------------|--------------------------------|
| `/` | ✅ Full marketing | ✅ Full marketing | **UI ready** - needs API integration for dynamic content |
| `/about` | ✅ | ✅ | **UI ready** |
| `/collars` | ✅ Catalog + prices | ✅ Catalog (hardcoded) | **UI ready** - replace hardcoded data with `/commerce/products` API |
| `/collars/:slug` | ✅ Detail + checkout | ✅ Detail (demo) | **UI ready** - integrate product API, preserve disabled checkout |
| `/checkout` | ✅ Stripe (disabled) | ✅ Fake order | **REPLACE** - implement real Stripe flow (disabled) |
| `/sign-in` | ✅ **Full auth** | ❌ **Demo only** | 🔴 **BUILD FROM REFERENCE** - register, login, verify, forgot, reset, OAuth |
| `/sign-in?mode=register` | ✅ | ❌ | 🔴 Build |
| `/sign-in?mode=verify` | ✅ | ❌ | 🔴 Build |
| `/sign-in?mode=forgot` | ✅ | ❌ | 🔴 Build |
| `/sign-in?mode=reset` | ✅ | ❌ | 🔴 Build |
| `/dashboard` | ✅ Full pet mgmt | ✅ Layout + hardcoded | **UI ready** - connect all pet/tag/scan/notification APIs |
| `/find` | ✅ Finder + scan | ✅ Layout (demo) | **UI ready** - connect `/finder/{serial}/resolve` + scan API |
| `/tag/:serial` | ✅ Public profile | ❌ Missing | 🔴 **ADD ROUTE** - public finder profile page |
| `/orders/:orderId` | ✅ Order detail | ❌ Missing | 🔴 **ADD ROUTE** - order history |
| `/terms` | ✅ | ❌ Missing | 🔴 **ADD ROUTE** |
| `/privacy` | ✅ | ❌ Missing | 🔴 **ADD ROUTE** |

### Routes to ADD in Target (missing entirely)
1. `/sign-in` with all modes (register, verify, forgot, reset)
2. `/tag/:serial` - public finder profile
3. `/orders/:orderId` - order detail
4. `/terms` - terms of service
5. `/privacy` - privacy policy

---

## 3. Complete Backend Endpoint Mapping & Implementation Status

### Authentication — 🔴 HIGH PRIORITY (Target has NONE)

| Feature | Backend Endpoint | Reference Implementation | Target Status | Implementation Notes |
|---------|------------------|-------------------------|---------------|---------------------|
| Register | `POST /auth/register` | ✅ Full (15-128 char pw, adult confirm, consent) | ❌ Missing | Build form with validation, error handling, 429 handling |
| Login (cookie) | `POST /auth/web/login` | ✅ HttpOnly cookies, remember_me | ❌ Missing | Implement cookie-based auth, credential storage |
| Logout | `POST /auth/web/logout` | ✅ Revoke session, clear cookies | ❌ Missing | |
| Refresh | `POST /auth/web/refresh` | ✅ In-flight deduplication | ❌ Missing | Critical for session continuity |
| Email verify challenge | `POST /auth/email/verification-challenges` | ✅ Rate limited, cooldown | ❌ Missing | |
| Email verify OTP | `POST /auth/email/verify` | ✅ 6-digit OTP, 10/IP/15min limit | ❌ Missing | |
| Resend verify | `POST /auth/email/verification-challenges` | ✅ 60s cooldown | ❌ Missing | |
| **Forgot password** | `POST /auth/password/forgot` | ✅ **429 + Retry-After handling** | ❌ Missing | **Use fixed implementation from reference** |
| **Reset password** | `POST /auth/password/reset` | ✅ Token consume, session revoke | ❌ Missing | |
| Google OAuth | `POST /auth/oauth/google/credential` | ✅ GIS + nonce, consent flow | ❌ Missing | Load GSI script, handle credential callback |
| Google OAuth redirect | `GET /auth/oauth/google/authorize` | ✅ PKCE + state | ❌ Missing | Fallback when GIS unavailable |
| Apple OAuth | Coming Soon | ❌ Disabled correctly | ❌ Missing | Keep disabled, show "Coming Soon" |
| Password policy | 15-128 chars, no whitespace | ✅ Enforced client + server | ❌ Missing | Update placeholder "8 chars" → "15-128 chars, no spaces" |
| 429 handling | All auth endpoints | ✅ **Retry-After header parsing, human-readable** | ❌ Missing | **Port exact implementation from reference** |

### Pet Management — 🟡 MEDIUM PRIORITY

| Feature | Backend Endpoint | Reference | Target | Notes |
|---------|------------------|-----------|--------|-------|
| List pets | `GET /pets` | ✅ | ✅ Layout | Connect `listPets()` API |
| Create pet | `POST /pets` | ✅ | ❌ | Build "Add pet" flow |
| Get pet | `GET /pets/:id` | ✅ | ❌ | Connect pet detail |
| Update pet | `PATCH /pets/:id` | ✅ | ❌ | Edit profile form |
| Delete pet | `DELETE /pets/:id` | ✅ | ❌ | Confirm deletion |
| Upload photo | `POST /pets/:id/photo` | ✅ | ❌ | File upload with validation |
| Presigned URL | `POST /pets/:id/photo/presigned-url` | ✅ | ❌ | For direct uploads |
| Lost mode | `PATCH /pets/:id/lost-mode` | ✅ | ✅ UI only | **Connect Switch to API** |
| Visibility GET | `GET /pets/:id/visibility` | ✅ | ✅ UI only | **Connect Switches to API** |
| Visibility PUT | `PUT /pets/:id/visibility` | ✅ | ✅ UI only | **Connect Switches to API** |
| Last scan | `GET /pets/:id/last-scan` | ✅ | ✅ Static SVG | **Connect to real map data** |

### Tag Management — 🟡 MEDIUM PRIORITY

| Feature | Backend Endpoint | Reference | Target | Notes |
|---------|------------------|-----------|--------|-------|
| List tags | `GET /tags` | ✅ | ❌ | Tag inventory page |
| Claim tag | `POST /tags/claim` | ✅ | ❌ | Serial + PIN form, 5 attempt lockout |
| Assign tag | `POST /tags/:id/assignments` | ✅ | ❌ | Select pet dropdown |
| Unassign tag | `DELETE /tags/:id/assignments/current` | ✅ | ❌ | |

### Finder / Public Tag Lookup — 🟡 MEDIUM PRIORITY

| Feature | Backend Endpoint | Reference | Target | Notes |
|---------|------------------|-----------|--------|-------|
| Resolve (mutative) | `POST /finder/{serial}/resolve` | ✅ | ❌ | **Main finder flow** - records scan, notifies owner |
| Profile (read) | `GET /finder/{serial}` | ✅ | ❌ | Fallback read-only |
| Record scan | `POST /finder/{serial}/scan` | ✅ | ❌ | Location consent flow |
| Owner scans | `GET /scans` | ✅ | ✅ Hardcoded | Connect to activity feed |

### Notifications — 🟡 MEDIUM PRIORITY

| Feature | Backend Endpoint | Reference | Target | Notes |
|---------|------------------|-----------|--------|-------|
| List notifications | `GET /notifications` | ✅ | ❌ | Bell icon + dropdown |
| Unread count | `GET /notifications/unread-count` | ✅ | ❌ | Badge on bell |
| Mark read | `PATCH /notifications/:id/read` | ✅ | ❌ | Click to dismiss |

### Commerce — 🟢 LOW PRIORITY (Checkout disabled)

| Feature | Backend Endpoint | Reference | Target | Notes |
|---------|------------------|-----------|--------|-------|
| List products | `GET /commerce/products` | ✅ | ✅ Hardcoded | Replace catalog.ts with API |
| Get product | `GET /commerce/products/:slug` | ✅ | ✅ Hardcoded | Replace with API |
| Create order | `POST /commerce/orders` | ✅ Disabled | ✅ Fake | **Keep disabled** - don't enable payments |
| Stripe webhook | `POST /commerce/webhook` | ✅ | ❌ | Backend only |

---

## 4. Critical Security Features to Implement in Target

### From Reference Implementation (Must Replicate Exactly)

1. **HttpOnly Cookie Auth** - Zero token storage in localStorage/sessionStorage
2. **In-flight Refresh Deduplication** - Single refresh request for concurrent 401s
3. **Auto-refresh on 401** - Skip for auth endpoints (in `SKIP_AUTO_REFRESH_PREFIXES`)
4. **429 Rate Limit Handling** - Parse `Retry-After` header, show human-readable cooldown
5. **Open Redirect Protection** - `sanitizeRedirectUrl()` validator
6. **Google GIS Integration** - Load script dynamically, handle credential callback
7. **Password Policy Enforcement** - 15-128 chars, no whitespace, client-side validation
8. **OAuth State/Nonce** - PKCE for redirect flow, nonce for GIS
9. **Account Enumeration Resistance** - Generic responses for forgot/reset/verify
10. **OAuth-only Account Protection** - Never send reset emails to `hashed_password IS NULL` accounts

### Reference Implementation Files to Port/Adapt

| File | Purpose | Target Location |
|------|---------|-----------------|
| `src/lib/api/client.ts` | Typed HTTP client with cookie credentials, RFC 9457 errors, auto-refresh | `src/lib/api/client.ts` |
| `src/lib/api/errors.ts` | `ApiError` class with `headers` property for Retry-After | `src/lib/api/errors.ts` |
| `src/lib/api/auth.ts` | All auth functions + `sanitizeRedirectUrl`, `formatOAuthErrorMessage` | `src/lib/api/auth.ts` |
| `src/lib/api/config.ts` | `API_BASE_URL` from env | `src/lib/api/config.ts` |
| `src/lib/api/types.ts` | Generated from OpenAPI spec | `src/lib/api/types.ts` |
| `src/routes/sign-in.tsx` | Complete auth page (all modes) | `src/routes/sign-in.tsx` |
| `src/routes/__root.tsx` | Auth provider, query client, providers | `src/routes/__root.tsx` |

---

## 5. Implementation Priority Order

### Phase 1: Foundation (Week 1)
- [ ] Upgrade dependencies (Zod v4, Vite 8.4, add Playwright, openapi-typescript)
- [ ] Generate API types: `npm run generate:api-types`
- [ ] Create `src/lib/api/` layer (client, errors, auth, config, types, pets, tags, finder, notifications, commerce)
- [ ] Set up `__root.tsx` with providers (QueryClient, Auth)
- [ ] Configure environment variables (`.env.example`)

### Phase 2: Authentication (Week 1-2) — **CRITICAL**
- [ ] Build `src/routes/sign-in.tsx` with all modes:
  - `mode=register` - name, email, password (15-128 chars), adult confirm, consent
  - `mode=verify` - challenge_id + 6-digit OTP, resend with 60s cooldown
  - `mode=forgot` - email, 429 + Retry-After handling
  - `mode=reset` - token + new password (15-128 chars), confirm
  - Default - login with remember_me
- [ ] Google OAuth: GIS script load, credential callback, nonce, consent flow
- [ ] Auto-refresh + in-flight deduplication
- [ ] 429 handling with Retry-After parsing (port exact reference implementation)
- [ ] Unit + E2E tests for all auth flows

### Phase 3: Dashboard & Pet Management (Week 2)
- [ ] Connect dashboard layout to pets/tags/scans/notifications APIs
- [ ] Lost mode toggle → `PATCH /pets/:id/lost-mode`
- [ ] Visibility switches → `GET/PUT /pets/:id/visibility`
- [ ] Last scan map → `GET /pets/:id/last-scan` (real data)
- [ ] Add pet flow → `POST /pets`
- [ ] Edit pet profile → `PATCH /pets/:id` + photo upload
- [ ] Tag inventory → `GET /tags`, claim → `POST /tags/claim`, assign → `POST /tags/:id/assignments`

### Phase 4: Finder & Public Pages (Week 2-3)
- [ ] Add `/tag/:serial` route - public finder profile
- [ ] Implement `POST /finder/{serial}/resolve` (mutative scan + notify)
- [ ] Implement `POST /finder/{serial}/scan` (location consent)
- [ ] Owner scan history → `GET /scans`

### Phase 5: Notifications & Commerce (Week 3)
- [ ] Notification bell + dropdown → `GET /notifications`
- [ ] Unread count badge → `GET /notifications/unread-count`
- [ ] Mark read → `PATCH /notifications/:id/read`
- [ ] Collar catalog → replace `catalog.ts` with `/commerce/products` API
- [ ] Product detail → `/commerce/products/:slug`
- [ ] Checkout → keep disabled (preserve reference implementation)

### Phase 6: Missing Routes & Polish (Week 3)
- [ ] Add `/orders/:orderId` route
- [ ] Add `/terms` route
- [ ] Add `/privacy` route
- [ ] Asset optimization (convert .jpg → .webp where appropriate)
- [ ] Color token audit (unify oklch values)
- [ ] Responsive testing

### Phase 7: Testing & Verification (Week 3-4)
- [ ] TypeScript: `npx tsc --noEmit`
- [ ] ESLint: `npm run lint`
- [ ] Unit tests: `npm test`
- [ ] E2E tests: `npm run test:e2e` (port Playwright tests from reference)
- [ ] Production build: `npm run build`
- [ ] Auth flow E2E (register → verify → login → logout)
- [ ] Forgot/reset password E2E
- [ ] Google OAuth configuration test
- [ ] Dashboard integration tests
- [ ] Public tag lookup tests
- [ ] Lost-pet recovery tests
- [ ] Notification tests
- [ ] Responsive browser tests

---

## 6. Reference Implementation Code to Port

### Key Functions from `frontend/src/lib/api/auth.ts`
```typescript
// PORT THESE EXACTLY:
- sanitizeRedirectUrl()          // Open redirect protection
- formatOAuthErrorMessage()      // User-friendly OAuth errors
- registerUser()                 // POST /auth/register
- verifyEmailOtp()               // POST /auth/email/verify
- requestEmailVerificationChallenge() // POST /auth/email/verification-challenges
- loginUser()                    // POST /auth/web/login (cookies)
- refreshSession()               // POST /auth/web/refresh (deduplicated)
- getCurrentUser()               // GET /auth/me (with auto-refresh)
- logoutUser()                   // POST /auth/web/logout
- forgotPassword()               // POST /auth/password/forgot (WITH 429 HANDLING)
- resetPassword()                // POST /auth/password/reset
- changePassword()               // POST /auth/password/change
- loginWithGoogleCredential()    // POST /auth/oauth/google/credential
- getOAuthConfig()               // GET /config/oauth
- initiateOAuthLogin()           // Redirect flow fallback
```

### Key Functions from `frontend/src/lib/api/errors.ts`
```typescript
// PORT EXACTLY - ApiError with headers property for Retry-After
class ApiError extends Error {
  readonly headers: Record<string, string>;  // CRITICAL for 429 handling
}
```

### Key Component from `frontend/src/routes/sign-in.tsx`
```tsx
// PORT THE COMPLETE IMPLEMENTATION INCLUDING:
- inFlightRef (useRef) for duplicate submission prevention
- isLoading + inFlightRef for button disabling
- Retry-After header parsing on 429
- Human-readable cooldown display (minutes/seconds)
- Accessible amber alert with aria-live="polite"
- All 5 modes (register, verify, forgot, reset, login)
- Enter key handling via form onSubmit
- Google GIS integration with nonce
- Password policy validation (15-128, no whitespace)
```

---

## 7. Risk Mitigation

| Risk | Mitigation |
|------|------------|
| **Zod v3→v4 breaking changes** | Upgrade first, run `npx tsc --noEmit` to catch all type errors before building features |
| **Missing API layer** | Generate types first, then port entire `src/lib/api/` from reference before building UI |
| **Auth complexity** | Build sign-in page mode by mode, test each independently with Playwright |
| **429 handling regression** | Port exact reference implementation; add unit test for Retry-After parsing |
| **Google GIS loading** | Test in incognito, with/without third-party cookies, with blocked popups |
| **Cookie auth in SSR** | Use `createServerApiClient` pattern from reference for SSR pages |
| **Route tree conflicts** | Don't manually edit `routeTree.gen.ts`; let TanStack Router generate |
| **Asset format mismatch** | Convert new repo .jpg assets to .webp using existing pipeline |

---

## 8. Rollback Strategy

Since we're building OUT the new frontend (not migrating TO it), rollback means:
1. **Git**: All work on feature branch `feat/production-buildout`
2. **If blocked**: Reference implementation in `frontend/` remains untouched and deployable
3. **No shared state**: Backend, database, Docker unchanged

---

## Summary

| Aspect | Action |
|--------|--------|
| **Target** | `frontend-upstream` becomes new production frontend |
| **Reference** | `frontend` provides exact implementation specifications |
| **Auth** | Build complete from reference (all modes, 429 handling, OAuth) |
| **API Layer** | Port entire `src/lib/api/` from reference |
| **Dashboard** | New UI + connect all pet/tag/scan/notification APIs |
| **Finder** | Add `/tag/:serial` route + implement resolve/scan APIs |
| **Commerce** | Replace hardcoded catalog with API; keep checkout disabled |
| **Testing** | Port Playwright E2E tests; full suite must pass |
| **Dependencies** | Upgrade to Zod v4, Vite 8.4, add Playwright |

**Estimated Timeline**: 3-4 weeks for production-ready buildout with full test coverage.

**The new frontend gets the new design; the reference frontend provides the production implementation.**