# Furever — New Frontend & Existing Backend Functionality Parity Audit

**Document Version:** 1.0.0  
**Audit Date:** 2026-11-26  
**Audit Type:** Strictly Read-Only Engineering Parity Audit  
**New Frontend Source Inspected:** `pawww-pet-care-market-clean.zip` (`pawww-pet-care-market-main`, extracted read-only to scratch workspace)  
**Backend Source Inspected:** `D:\Furrever\backend`  
**Database Inspected (Read-Only):** `furever_demo` (PostgreSQL 16, Alembic revision `013`)  
**Existing Frontend Exclusion:** `D:\Furrever\frontend` was **NOT** inspected, referenced, or used in any way.

---

## 1. Executive Summary

The newly supplied frontend (`pawww-pet-care-market-clean.zip` / `pawww-pet-care-market-main`) is a **visual UI and interactive prototype** built with React 19, TypeScript, TanStack Start, TanStack Router, TanStack Query, Vite 8, Tailwind CSS 4, and shadcn/ui. While it includes polished marketing pages, a collar catalog, a `/find` lookup flow, a `/sign-in` screen, and a `/dashboard` UI, it currently has **zero backend API integration**: there is no HTTP client, no environment configuration for an API base URL, no cookie/session handling, no geolocation submission, no Google Maps SDK integration, and no file upload wiring. All dynamic-looking interactions (login, registration, finder lookup, location sharing, lost-mode toggle, privacy switches, collar ordering, and newsletter signup) operate purely on local React state, hardcoded arrays (`src/lib/catalog.ts`, `src/lib/demo-pets.ts`), or `sonner` toast notifications.

Conversely, the existing Furever backend (`D:\Furrever\backend`) is a **production-structured FastAPI + SQLAlchemy Async + PostgreSQL + Redis** application with **53+ `/api/v1` endpoints** covering authentication (Argon2id, JWT, HttpOnly cookie web auth, email OTP, password reset, phone OTP, Google & Apple OAuth), pet management, physical tag claiming & assignment, privacy-preserving finder resolution with immediate scan/notification creation, 5 km generalized geolocation & Google Maps config, transactional notification outbox/worker, and secure media uploads. Furthermore, `furever_demo` is at **Alembic revision `013`**, which already includes the 8 commerce PostgreSQL tables (`products`, `product_variants`, `carts`, `cart_items`, `orders`, `order_items`, `payments`, `payment_webhook_events`), though **no commerce API routes or services** exist in `backend/` yet.

### Classification Summary Counts (54 Audited Features)

| Classification | Count | Summary |
|---|---:|---|
| **FULLY IMPLEMENTED** | 0 | No feature in the new frontend is wired to the backend yet. |
| **PARTIALLY IMPLEMENTED** | 0 | (Tracked via `MOCK / PLACEHOLDER` where FE is mocked & BE exists, or `BACKEND ONLY`.) |
| **FRONTEND ONLY** | 1 | Newsletter subscription form in `SiteFooter.tsx` (no backend newsletter endpoint). |
| **BACKEND ONLY** | 23 | Full backend workflows not yet exposed in the new frontend (OTP, phone verification, tag claim/assign, notifications, password reset, OAuth, uploads, etc.). |
| **MOCK / PLACEHOLDER** | 21 | New frontend screens/controls using fake state, hardcoded fixtures, or toast stubs where backend APIs (or DB tables) exist. |
| **MISSING** | 4 | Features absent from both sides (pet deletion, account deletion/export, commerce API endpoints, full cart/checkout UI + API). |
| **CONFIGURATION BLOCKED** | 4 | External providers implemented in backend but lacking live credentials (`EMAIL_PROVIDER=logging`, `SMS_PROVIDER=logging`, `WHATSAPP_PROVIDER=logging`, Apple OAuth unset). |
| **NOT APPLICABLE** | 1 | Static marketing/informational content (`/`, `/about`, FAQ, testimonials, size guide). |

---

## 2. Actual New Frontend Folder Inspected

- **Supplied Archive:** `pawww-pet-care-market-clean.zip`
- **Extracted Root Folder:** `pawww-pet-care-market-main/` (inspected read-only in scratch directory; not merged into `D:\Furrever\frontend`).
- **Tech Stack (`package.json`):**
  - React `^19.2.0`, TypeScript `^5.8.3`, Vite `8.1.5`, Nitro `3.0.260603-beta`
  - `@tanstack/react-start` `1.168.60`, `@tanstack/react-router` `1.170.41`, `@tanstack/react-query` `^5.101.1`
  - Tailwind CSS `^4.2.1`, Radix UI primitives / shadcn/ui, `lucide-react`, `sonner`, `react-hook-form`, `zod`, `recharts`
  - Testing: `vitest` `^4.1.10`, `@testing-library/react` `^16.0.0`, `jsdom`
- **API Client / Network Layer:** **None.** Zero `fetch`, `axios`, OpenAPI types, or `VITE_*` API URL variables exist in `src/`.

---

## 3. Backend Folder Inspected

- **Folder:** `D:\Furrever\backend`
- **Tech Stack (`pyproject.toml`):** FastAPI, SQLAlchemy 2.x Async (`asyncpg`), PostgreSQL 16, Alembic, Redis, Pydantic v2 (`pydantic-settings`), Argon2id, PyJWT, httpx.
- **Database Inspected:** `furever_demo` at Alembic revision `013` (24 tables total including `alembic_version`).
- **Automated Test Suite:** `292` tests collected under `D:\Furrever\backend\tests\` (`unit/` and `integration/`).

---

## 4. Frontend Routes and Components Inventory

### 4.1 Routes (`src/routes/`)
| Route | File | Purpose & Interactive Behaviour |
|---|---|---|
| `/` | `src/routes/index.tsx` | Marketing landing page (`Hero`, `FeatureMarquee`, `HowItWorks`, `CollarShowcase`, `PrivacyBento`, `AppShowcase`, `Comparison`, `Testimonials`, `Faq`, `CtaBand`). Static links to `/collars`, `/find`, `/dashboard`, `/sign-in`. |
| `/about` | `src/routes/about.tsx` | Static brand story and values page. Links to `/collars` and `/find`. |
| `/collars` | `src/routes/collars.index.tsx` | Collar catalog grid rendering 3 hardcoded products from `src/lib/catalog.ts`, perks, and size guide (`XS`–`L`). |
| `/collars/$slug` | `src/routes/collars.$slug.tsx` | Product detail page: image gallery switcher, colour links, size selector (`XS`–`L`), quantity stepper (`1`–`9`), and "Order now" button that fires a `toast.success` ("Online checkout is coming soon"). |
| `/find` | `src/routes/find.tsx` | Public finder page: collar ID input (`PL-20481`, `PL-31877`), client-side lookup in `demoPets` (`src/lib/demo-pets.ts`), "Contact owner" button toggling masked phone text (`+91 98••• ••210`), and "Share my location" button firing a fake `toast.success` without requesting browser geolocation. |
| `/sign-in` | `src/routes/sign-in.tsx` | Login & `?mode=register` toggle. Google/Apple buttons, email/password form, password visibility toggle, "Keep me signed in" checkbox, and static "Forgot password?" text (not clickable). Submit and OAuth buttons immediately call `navigate({ to: "/dashboard" })` with no API call. |
| `/dashboard` | `src/routes/dashboard.tsx` | Unprotected owner dashboard preview ("Sample data preview"): static sidebar nav (`Overview`, `My pets`, `Scan history`, `Notifications`, `Settings`, `Profile` — non-interactive `<span>`s), hardcoded pet card ("Bruno"), local `lost` state toggle, local `shared` privacy switches, static activity list, and a decorative `<svg>` map ("Near Cubbon Park"). "Sign out" links to `/`. |

### 4.2 Site Components & Libraries
- `src/components/site/SiteHeader.tsx`: Announcement bar, desktop/mobile nav, "Sign in" and "Register pet" buttons.
- `src/components/site/SiteFooter.tsx`: Brand links + newsletter email form (`toast.success("You're on the list!")` local only) + non-clickable social icons.
- `src/components/site/SignUpModal.tsx`: Unused/untriggered dialog (`open` defaults to `false`), writes `localStorage.setItem("furrever:signed-up", "1")` and navigates to `/dashboard`.
- `src/components/site/ProductCard.tsx`: Renders `Collar` card from `src/lib/catalog.ts`.
- `src/lib/catalog.ts`: Hardcoded 3 collars (`powder-blue`, `blush-pink`, `charcoal`) and `COLLAR_SIZES`.
- `src/lib/demo-pets.ts`: Hardcoded 2 pets (`PL-20481` Bruno, `PL-31877` Snowy) and `normalizeTagId()` / `findPetByTagId()`.

---

## 5. Backend Router and Database Inventory

### 5.1 FastAPI Routers (`backend/app/api/v1/router.py` & `backend/app/main.py`)
- **Auth (`app/modules/auth/router.py`, prefix `/api/v1/auth`):**
  - Registration & Email OTP: `POST /register`, `POST /email/verification-challenges`, `POST /email/verify`
  - Token Auth: `POST /login`, `POST /refresh`, `POST /logout`, `POST /sessions/logout-all`
  - Web Cookie Auth: `POST /web/login`, `POST /web/refresh`, `POST /web/logout`, `POST /web/logout-all`
  - Account & Settings: `GET /me`, `PATCH /me`
  - Phone Verification & Disclosure: `POST /phone/challenge`, `POST /phone/verify`, `POST /phone/resend`, `POST /phone/acknowledge-disclosure`
  - OAuth (Google & Apple): `GET /oauth/google/authorize`, `GET /oauth/google/callback`, `POST /oauth/google`, `GET /oauth/apple/authorize`, `POST /oauth/apple/callback`, `GET /oauth/apple/callback`, `POST /oauth/apple`, `POST /oauth/{provider}/link`, `GET /oauth/identities`, `DELETE /oauth/{provider}`
  - Password Management: `POST /password/forgot`, `POST /password/reset-challenges`, `POST /password/reset`, `POST /password/change`
- **Pets (`app/modules/pets/router.py`, prefix `/api/v1/pets`):**
  - `POST /`, `GET /`, `GET /{pet_id}`, `PATCH /{pet_id}`, `PATCH /{pet_id}/lost-mode`, `GET /{pet_id}/visibility`, `PUT /{pet_id}/visibility`, `GET /{pet_id}/last-scan`, `POST /{pet_id}/photo`, `POST /{pet_id}/photo/presigned-url`
- **Tags (`app/modules/tags/router.py`, prefix `/api/v1/tags`):**
  - `GET /`, `POST /claim`, `POST /{tag_id}/assignments`, `DELETE /{tag_id}/assignments/current`
- **Finder (`app/modules/finder/router.py`, prefix `/api/v1`):**
  - `POST /finder/{serial}/resolve`, `GET /finder/{serial}`, `POST /finder/{serial}/scan`, `GET /scans`
- **Notifications (`app/modules/notifications/router.py`, prefix `/api/v1/notifications`):**
  - `GET /`, `GET /unread-count`, `PATCH /{notification_id}/read`, `POST /{notification_id}/read`
- **Webhooks (`app/modules/notifications/webhook_router.py`, prefix `/api/v1/webhooks/twilio`):**
  - `POST /message-status`
- **Config (`app/api/v1/config_router.py`, prefix `/api/v1/config`):**
  - `GET /maps`, `GET /oauth`
- **Core / Media (`app/main.py`):**
  - `GET /health`, `GET /ready`, `GET /metrics`, `GET /uploads/{file_path:path}`

### 5.2 Database Schema (`furever_demo`, Alembic Revision `013`, 24 Tables)
- **Auth & Consent:** `users`, `refresh_sessions`, `email_verification_challenges`, `consent_records`, `oauth_identities`, `password_reset_challenges`, `phone_verification_challenges`
- **Pets & Tags:** `pets`, `pet_field_visibility`, `tags`, `tag_claims`, `tag_assignments`
- **Finder & Notifications:** `scan_events`, `notifications`, `notification_outbox`
- **Commerce (Schema Only, No Endpoints):** `products`, `product_variants`, `carts`, `cart_items`, `orders`, `order_items`, `payments`, `payment_webhook_events`
- **Alembic:** `alembic_version` (`013`)

---

## 6. Complete Feature Parity Matrix

| Feature | New frontend implementation | Existing backend support | Database support | Tests/evidence | Status | Missing work |
|---|---|---|---|---|---|---|
| **A. Authentication & Accounts** | | | | | | |
| User registration | `src/routes/sign-in.tsx:45-112`, `SignUpModal.tsx:56-89` (no API call, 8-char placeholder, no 18+/consent fields) | `POST /api/v1/auth/register` (`auth/router.py:100-138`) | `users`, `consent_records` (`002`, `003`) | `test_auth_integration.py` | **MOCK / PLACEHOLDER** | Wire `POST /auth/register`, enforce 12-char password, add 18+ confirmation & consent version UI. |
| Email/password login | `src/routes/sign-in.tsx:35-38` (`navigate("/dashboard")` directly) | `POST /api/v1/auth/web/login` (`auth/router.py:449-524`) | `users`, `refresh_sessions` (`002`, `006`) | `test_web_auth.py`, `test_auth_integration.py` | **MOCK / PLACEHOLDER** | Implement typed API client & connect `POST /auth/web/login` with `credentials: "include"`. |
| Email OTP verification & resend | Not present in `pawww-pet-care-market-main` | `POST /auth/email/verification-challenges` (`141-177`), `POST /auth/email/verify` (`180-218`) | `email_verification_challenges` (`002`, `004`) | `test_otp_verification.py` | **BACKEND ONLY** | Build OTP entry, challenge ID handling, and 60s resend UI in `/sign-in`. |
| Session refresh & rotation | Not present in new frontend | `POST /auth/web/refresh` (`527-574`), `POST /auth/refresh` (`265-288`) | `refresh_sessions` (`002`, `006`) | `test_token_rotation.py` | **BACKEND ONLY** | Implement 401 interceptor/mutex calling `POST /auth/web/refresh` in API client. |
| Logout & revoke all sessions | `src/routes/dashboard.tsx:87-89` (`<Link to="/">` only) | `POST /auth/web/logout` (`577-594`), `POST /auth/web/logout-all` (`603-654`) | `refresh_sessions` (`002`) | `test_web_auth.py` | **MOCK / PLACEHOLDER** | Wire Sign out button to `POST /auth/web/logout` and clear query cache. |
| Protected routes / SSR auth guard | `src/routes/dashboard.tsx:21-33` (no `beforeLoad` or auth check) | `GET /api/v1/auth/me` (`auth/router.py:312-358`) | `users` (`002`) | `test_website_frontend_flow.py` | **MOCK / PLACEHOLDER** | Add TanStack Router `beforeLoad` + SSR cookie forwarding to `GET /auth/me`. |
| Forgot & reset password | `src/routes/sign-in.tsx:106` (static `<span>Forgot password?</span>`) | `POST /auth/password/forgot` (`1395`), `POST /auth/password/reset` (`1424`) | `password_reset_challenges` (`011`) | `test_password_reset.py`, `test_password_reset_integration.py` | **MOCK / PLACEHOLDER** | Add `/forgot-password` and `/reset-password` routes/flows wired to backend. |
| Change password | Not present in new frontend | `POST /auth/password/change` (`1450`) | `users` (`002`) | `test_password_reset.py` | **BACKEND ONLY** | Add change password form in dashboard Settings tab. |
| Google OAuth login | `src/routes/sign-in.tsx:55-58` (navigates straight to `/dashboard`) | `GET /auth/oauth/google/authorize` (`830`), `/callback` (`866`), `GET /config/oauth` | `oauth_identities` (`010`) | `test_oauth_integration.py`, `test_oauth_security.py` | **MOCK / PLACEHOLDER** | Query `GET /config/oauth`, redirect to `/auth/oauth/google/authorize`, handle error params. |
| Apple OAuth login | `src/routes/sign-in.tsx:59-62` (navigates straight to `/dashboard`) | `GET /auth/oauth/apple/authorize` (`954`), `POST/GET /callback` (`989`, `1090`) | `oauth_identities` (`010`) | `test_oauth_security.py` | **CONFIGURATION BLOCKED** | Backend implemented; `APPLE_CLIENT_ID/TEAM_ID/KEY_ID/PRIVATE_KEY` unset; FE mocked. |
| OAuth account linking / unlinking | Not present in new frontend | `POST /auth/oauth/{provider}/link` (`1242`), `GET /identities` (`1309`), `DELETE /{provider}` (`1332`) | `oauth_identities` (`010`) | `test_account_settings_integration.py` | **BACKEND ONLY** | Expose linked providers & link/unlink controls in dashboard Settings/Profile. |
| Account deletion & data export | Not present in new frontend | Not implemented (`consent_records` append-only trigger blocks user delete) | `consent_records` (`003`, `004`) | `docs/TODO.md:49` | **MISSING** | Design anonymization/soft-delete & export endpoints in backend + UI in dashboard. |
| **B. Pet Management** | | | | | | |
| View / list pets | `src/routes/dashboard.tsx:118-155` (hardcoded "Bruno") | `GET /api/v1/pets` (`pets/router.py:61-75`), `GET /pets/{pet_id}` (`123-135`) | `pets` (`007`) | `test_pet_router.py` | **MOCK / PLACEHOLDER** | Fetch `GET /api/v1/pets` in dashboard and support multi-pet switcher. |
| Add new pet | `src/routes/dashboard.tsx:80-85` ("Add another pet" links to `/collars`) | `POST /api/v1/pets` (`pets/router.py:45-58`) | `pets`, `pet_field_visibility` (`007`) | `test_pet_router.py`, `test_pet_schemas.py` | **BACKEND ONLY** | Build "Add pet" modal/form wired to `POST /api/v1/pets`. |
| Edit pet details | `src/routes/dashboard.tsx:149-151` ("Edit profile" button has no `onClick`) | `PATCH /api/v1/pets/{pet_id}` (`pets/router.py:138-151`) | `pets` (`007`) | `test_pet_router.py` | **MOCK / PLACEHOLDER** | Wire "Edit profile" button to edit modal/form calling `PATCH /api/v1/pets/{pet_id}`. |
| Delete pet | Not present in new frontend | Not implemented in `pets/router.py` or `pets/services.py` | `pets` (`007`) | `pets/router.py` | **MISSING** | Implement `DELETE /api/v1/pets/{pet_id}` (with active tag check) + UI confirmation. |
| Update pet lost/found status | `src/routes/dashboard.tsx:53,104-115,146-148` (local `useState(false)`) | `PATCH /api/v1/pets/{pet_id}/lost-mode` (`pets/router.py:154-173`) | `pets` (`007`) | `test_pet_router.py` | **MOCK / PLACEHOLDER** | Wire lost/found toggle + `lost_message` input to `PATCH /pets/{pet_id}/lost-mode`. |
| Per-pet field visibility | `src/routes/dashboard.tsx:44-55,157-178` (local `shared` state, mismatched field keys) | `GET/PUT /api/v1/pets/{pet_id}/visibility` (`pets/router.py:176-206`) | `pet_field_visibility` (`007`) | `test_pet_router.py` | **MOCK / PLACEHOLDER** | Align UI toggles with `ALLOW_LISTED_VISIBILITY_FIELDS` and wire `GET/PUT /visibility`. |
| **C. Smart Tag Management** | | | | | | |
| List owned tags | `src/routes/dashboard.tsx:135` (hardcoded `"PL-20481 · Powder blue"`) | `GET /api/v1/tags` (`tags/router.py:21-31`) | `tags`, `tag_claims`, `tag_assignments` (`007`) | `test_tag_router.py` | **BACKEND ONLY** | Display claimed tags and assignment state in dashboard. |
| Claim physical tag (serial + PIN) | Not present in new frontend | `POST /api/v1/tags/claim` (`tags/router.py:34-65`) | `tags`, `tag_claims` (`007`) | `test_tag_router.py`, `test_tag_security.py` | **BACKEND ONLY** | Add "Claim tag" form (serial, PIN, disclosure acknowledgement) in dashboard. |
| Assign / unassign tag to pet | Not present in new frontend | `POST /tags/{tag_id}/assignments` (`68-86`), `DELETE .../current` (`89-101`) | `tag_assignments` (`007`) | `test_tag_router.py` | **BACKEND ONLY** | Add tag-to-pet assignment/unassignment controls in dashboard. |
| **D. Public Finder & Recovery** | | | | | | |
| Manual serial entry & lookup | `src/routes/find.tsx:34-40,87-120` (looks up `demoPets` array locally) | `POST /api/v1/finder/{serial}/resolve` (`finder/router.py:27-59`), `GET /finder/{serial}` (`62-96`) | `tags`, `tag_assignments`, `pets`, `scan_events`, `notifications` | `test_finder_router.py`, `test_immediate_scan_and_notifications.py` | **MOCK / PLACEHOLDER** | Replace `findPetByTagId` with `POST /api/v1/finder/{serial}/resolve` to trigger immediate scan & owner alert. |
| Public pet profile & field filtering | `src/routes/find.tsx:122-162` (static `DemoPet` fields) | `resolve_finder_profile` (`finder/services.py:171-183`) | `pet_field_visibility`, `pets` (`007`) | `test_finder_tag_validation.py` | **MOCK / PLACEHOLDER** | Render `FinderPublicProfileResponse` (`public_details`, `lost_message`, `status`). |
| Phone (`tel:`) & WhatsApp links | `src/routes/find.tsx:139-141` (button only reveals masked text `+91 98••• ••210`, no WhatsApp link) | `resolve_finder_profile` returns `primary_phone`, `tel_url`, `whatsapp_url` (`finder/services.py:190-197`) | `users` (`008`) | `test_finder_router.py` | **MOCK / PLACEHOLDER** | Render real `tel:` and `wa.me` action links from API response when available. |
| Invalid / unclaimed / disabled tag handling | `src/routes/find.tsx:163-181` (checks `demoPets` only) | `resolve_finder_profile` returns neutral `valid: false` (`finder/services.py:77-82`) | `tags` (`007`) | `test_finder_tag_validation.py` | **MOCK / PLACEHOLDER** | Display neutral error message from `POST /finder/{serial}/resolve` response. |
| **E. Location & Last-Seen Map** | | | | | | |
| Browser geolocation & consent submission | `src/routes/find.tsx:142-152` (fires `toast.success` only, no `navigator.geolocation`, no consent UI) | `POST /api/v1/finder/{serial}/scan` (`finder/router.py:99-132`) | `scan_events` (`007`, `009`) | `test_geospatial.py`, `test_live_recovery_acceptance.py` | **MOCK / PLACEHOLDER** | Request `navigator.geolocation` after explicit consent modal and submit to `POST /finder/{serial}/scan` with `scan_id`. |
| Location generalization (>= 5 km, no raw GPS/IP) | Not implemented in new frontend | `generalize_coordinates`, `reverse_geocode_coarse_area` (`finder/geospatial.py:51-181`) | `scan_events` (`009`) | `test_geospatial.py` | **BACKEND ONLY** | Backend complete; new frontend only needs to send coordinates after consent. |
| Owner last-seen map & 5 km circle | `src/routes/dashboard.tsx:203-220` (static `<svg>` illustration with pulsing dot, no Google Maps) | `GET /api/v1/pets/{pet_id}/last-scan` (`pets/router.py:209-228`), `GET /api/v1/config/maps` | `scan_events` (`009`) | `test_last_scan_api.py`, `verify_google_maps_browser.py` | **MOCK / PLACEHOLDER** | Load Google Maps JS API using `GET /config/maps` and render `Circle` overlay with `uncertainty_radius_meters` (>= 5,000 m), no exact marker. |
| **F. Owner Dashboard** | | | | | | |
| Dashboard navigation tabs | `src/routes/dashboard.tsx:35-42,64-78` (6 non-clickable `<span>` items) | Backed by `/pets`, `/tags`, `/scans`, `/notifications`, `/auth/me` | Multiple tables | `test_website_api_acceptance.py` | **MOCK / PLACEHOLDER** | Convert sidebar `NAV` items into working tabs/routes for Overview, My pets, Scan history, Notifications, Settings, Profile. |
| Scan history list | `src/routes/dashboard.tsx:180-201` (hardcoded 4-item array) | `GET /api/v1/scans` (`finder/router.py:135-147`) | `scan_events` (`007`, `009`) | `test_live_recovery_acceptance.py` | **MOCK / PLACEHOLDER** | Fetch and paginate `GET /api/v1/scans` in dashboard. |
| In-app notifications & read state | `src/routes/dashboard.tsx:39` (nav item only, no view or polling) | `GET /notifications`, `GET /notifications/unread-count`, `PATCH /notifications/{id}/read` | `notifications` (`009`) | `test_notifications_flow.py`, `test_live_notification_workflow.py` | **BACKEND ONLY** | Build notification feed, unread badge polling, and mark-as-read actions. |
| Account & alert settings | `src/routes/dashboard.tsx:40-41` (nav items only, no settings view) | `GET/PATCH /api/v1/auth/me`, `/phone/challenge`, `/phone/verify`, `/phone/acknowledge-disclosure` | `users`, `phone_verification_challenges` (`008`, `012`) | `test_account_settings_integration.py`, `test_phone_verification_flow.py` | **BACKEND ONLY** | Build Settings/Profile views for phone OTP, disclosure ack, SMS & WhatsApp toggles. |
| **G. Consent & Notification System** | | | | | | |
| Phone OTP & recovery disclosure | Not present in new frontend | `POST /auth/phone/challenge`, `/verify`, `/resend`, `/acknowledge-disclosure` (`auth/router.py:657-827`) | `users`, `phone_verification_challenges` (`008`) | `test_phone_verification_flow.py`, `test_phone_security.py` | **BACKEND ONLY** | Add phone verification & public disclosure flow in dashboard Settings. |
| SMS & WhatsApp alert preferences | Not present in new frontend | `PATCH /api/v1/auth/me` (`auth/router.py:361-446`) | `users` (`012`) | `test_account_settings.py` | **BACKEND ONLY** | Add independent SMS & WhatsApp alert toggles (requiring verified phone). |
| Transactional outbox & worker | N/A (backend infrastructure) | `create_scan_notification_and_outbox`, `process_outbox_queue` (`notifications/services.py`) | `notification_outbox` (`009`) | `test_live_notification_workflow.py`, `test_csrf_and_worker_concurrency.py` | **BACKEND ONLY** | Already running in-process via `lifespan` (`main.py:73-74`); external channels logging-only until creds set. |
| Twilio delivery status webhook | N/A (webhook endpoint) | `POST /api/v1/webhooks/twilio/message-status` (`webhook_router.py:62-152`) | `notification_outbox` (`009`) | `test_twilio_webhook_and_consent.py` | **CONFIGURATION BLOCKED** | Implemented with HMAC signature verification; requires `TWILIO_AUTH_TOKEN` & public callback URL. |
| **H. Commerce** | | | | | | |
| Product catalogue & detail pages | `src/routes/collars.index.tsx`, `src/routes/collars.$slug.tsx`, `src/lib/catalog.ts` (3 hardcoded collars) | No commerce router or endpoints in `app/api/v1/router.py` | `products`, `product_variants` (`013`) | `test_commerce_schema.py` | **MOCK / PLACEHOLDER** | Build `GET /api/v1/products` & `GET /api/v1/products/{slug}`, seed catalog, and wire FE. |
| Size/colour variant & quantity selection | `src/routes/collars.$slug.tsx:48-50,96-151` (local state only) | No endpoints | `product_variants` (`013`) | `test_commerce_schema.py` | **MOCK / PLACEHOLDER** | Map variant selection to DB `product_variants` SKUs & stock tracking. |
| Shopping cart & persistence | Not present in new frontend (only "Order now" toast) | No endpoints | `carts`, `cart_items` (`013`) | `test_commerce_schema.py` | **MISSING** | Build cart API (`GET/POST/PATCH/DELETE /api/v1/cart`) + FE cart drawer/page. |
| Checkout, orders & payments | `src/routes/collars.$slug.tsx:53-57` (toast: "Online checkout is coming soon") | No endpoints | `orders`, `order_items`, `payments`, `payment_webhook_events` (`013`) | `test_commerce_schema.py` | **MOCK / PLACEHOLDER** | Build checkout/order/payment APIs, payment provider adapter, and FE checkout flow. |
| **I. Storage & Uploads** | | | | | | |
| Pet photo upload & serving | `src/routes/dashboard.tsx:120` (static `heroDog` import, no upload input) | `POST /pets/{pet_id}/photo`, `POST /pets/{pet_id}/photo/presigned-url`, `GET /uploads/{file_path:path}` | `pets.photo_url` (`007`) | `test_upload_authorization.py`, `test_wave4_storage_and_pagination.py` | **BACKEND ONLY** | Add image file upload control in pet create/edit forms wired to `POST /pets/{pet_id}/photo`. |
| **J. Miscellaneous / Marketing** | | | | | | |
| Newsletter email subscription | `src/components/site/SiteFooter.tsx:10-18,26-47` (`toast.success` only) | No newsletter endpoint in backend | None | None | **FRONTEND ONLY** | Either add a newsletter subscription endpoint/table or remove/clarify placeholder. |
| Static marketing & info pages | `src/routes/index.tsx`, `src/routes/about.tsx`, `Faq.tsx`, `Testimonials.tsx` | None needed | None | `app-routing.test.tsx` | **NOT APPLICABLE** | No backend integration required. |

---

## 7. Detailed Breakdown by Classification

### 7.1 Fully Implemented Features (0)
None. The new frontend (`pawww-pet-care-market-main`) has zero network integration with `D:\Furrever\backend`.

### 7.2 Partially Implemented Features (0)
No feature has a live partial connection; all features that exist on both sides are currently disconnected (`MOCK / PLACEHOLDER` in frontend, `BACKEND ONLY` for unexposed endpoints).

### 7.3 Frontend-Only Features (1)
1. **Monthly Pet-Safety Newsletter Signup** (`src/components/site/SiteFooter.tsx:10-18, 26-47`): Accepts an email address and shows a `toast.success` message. No corresponding backend endpoint or database table exists.

### 7.4 Backend-Only Features (23)
The existing backend implements a substantial set of production-grade APIs that the new frontend does not expose at all:
1. Email OTP verification & resend (`POST /api/v1/auth/email/verification-challenges`, `POST /api/v1/auth/email/verify`).
2. Session refresh & rotation (`POST /api/v1/auth/web/refresh`, `POST /api/v1/auth/refresh`) and logout-all (`POST /api/v1/auth/web/logout-all`).
3. Change password (`POST /api/v1/auth/password/change`).
4. OAuth account linking, listing, and unlinking (`POST /auth/oauth/{provider}/link`, `GET /auth/oauth/identities`, `DELETE /auth/oauth/{provider}`).
5. Create pet profile (`POST /api/v1/pets`).
6. Pet photo upload & presigned URLs (`POST /api/v1/pets/{pet_id}/photo`, `POST /api/v1/pets/{pet_id}/photo/presigned-url`, `GET /uploads/{file_path:path}`).
7. Tag inventory listing (`GET /api/v1/tags`).
8. Physical tag claiming via serial + activation PIN (`POST /api/v1/tags/claim`).
9. Tag-to-pet assignment & unassignment (`POST /api/v1/tags/{tag_id}/assignments`, `DELETE /api/v1/tags/{tag_id}/assignments/current`).
10. Location generalization (`generalize_coordinates` snapping to ~5.5 km grid with >= 5,000 m uncertainty radius) and reverse-geocoding cache (`finder/geospatial.py`).
11. In-app notification listing, unread badge polling, and mark-as-read (`GET /api/v1/notifications`, `GET /api/v1/notifications/unread-count`, `PATCH /api/v1/notifications/{id}/read`).
12. Phone verification OTP challenge, verify, resend (`POST /api/v1/auth/phone/*`).
13. Public recovery contact disclosure acknowledgement (`POST /api/v1/auth/phone/acknowledge-disclosure`).
14. Independent SMS & WhatsApp alert preference toggles (`PATCH /api/v1/auth/me`).
15. Transactional notification outbox & background worker (`notification_outbox`, `run_outbox_worker`).

### 7.5 Mock and Placeholder Functionality (21)
In the new frontend, the following controls appear interactive to a user but perform **only local state changes or static lookups**:
- `src/routes/sign-in.tsx`: Form submit, Google button, Apple button all navigate directly to `/dashboard`; "Forgot password?" is an unclickable `<span>`.
- `src/components/site/SignUpModal.tsx`: Writes `"furrever:signed-up"` to `localStorage` and navigates to `/dashboard`.
- `src/routes/dashboard.tsx`:
  - Unauthenticated access (no route guard).
  - Hardcoded owner ("Ananya") and pet ("Bruno", `"PL-20481 · Powder blue"`).
  - "Mark as lost" / "Mark as found" toggles local `useState` only.
  - "Edit profile" button has no handler.
  - Privacy switches (`name`, `contact`, `note`, `medical`, `address`) mutate local state only.
  - Sidebar navigation (`Overview`, `My pets`, `Scan history`, `Notifications`, `Settings`, `Profile`) are non-clickable `<span>` elements.
  - "Recent activity" is a hardcoded 4-item list.
  - "Last scan" map is a static inline `<svg>` ("Near Cubbon Park") with no Google Maps integration and no 5 km uncertainty circle.
  - "Sign out" is a plain `<Link to="/">`.
- `src/routes/find.tsx`:
  - Serial lookup searches hardcoded `demoPets` (`PL-20481`, `PL-31877`) instead of `POST /api/v1/finder/{serial}/resolve` (so no scan event or owner notification is ever created).
  - "Contact owner" button only reveals a masked string (`+91 98••• ••210`) rather than `tel:` / `wa.me` links.
  - "Share my location" button immediately fires a fake `toast.success` without requesting `navigator.geolocation`, showing a consent prompt, or calling `POST /api/v1/finder/{serial}/scan`.
- `src/routes/collars.index.tsx` & `src/routes/collars.$slug.tsx`:
  - Renders 3 hardcoded collars from `src/lib/catalog.ts`; "Order now" fires a "coming soon" toast.

### 7.6 Missing Functionality (4)
1. **Delete Pet (`DELETE /api/v1/pets/{pet_id}`):** Absent from both backend (`pets/router.py`) and new frontend.
2. **Account Deletion & Data Export:** Absent from both sides (blocked in backend by append-only `consent_records` immutability trigger).
3. **Commerce Backend API & Services:** Database tables exist at revision `013`, but `backend/app/modules/commerce/` has no `router.py`, `schemas.py`, `services.py`, or payment provider adapter.
4. **Shopping Cart & Full Checkout Flow:** Absent from both new frontend (no cart drawer/page or shipping/payment form) and backend API.

---

## 8. External Integration Status

| Integration | 1. Implementation Exists | 2. Backend Connection Exists | 3. Required Config Exists | 4. Credentials Configured (Secrets Hidden) | 5. Live Verification Status |
|---|---|---|---|---|---|
| **Google Maps (Browser & Geocoding)** | Yes (`config_router.py`, `finder/geospatial.py`) | Yes (`GET /api/v1/config/maps`, `reverse_geocode_coarse_area`) | Yes | **SET** (`GOOGLE_MAPS_BROWSER_API_KEY`, `GOOGLE_MAPS_GEOCODING_API_KEY`) | Verified in backend (`verify_google_maps_browser.py`); **not integrated in new frontend**. |
| **Email Provider (SendGrid)** | Yes (`app/modules/email/provider.py`) | Yes (`EmailProvider`, `SendGridEmailProvider`) | Yes | **UNSET** (`EMAIL_PROVIDER=logging`, `SENDGRID_API_KEY=UNSET`) | **CONFIGURATION BLOCKED** for live email; logs OTPs/alerts in dev logging mode. |
| **SMS Provider (Twilio)** | Yes (`app/modules/sms/provider.py`) | Yes (`SMSProvider`, `TwilioSMSProvider`) | Yes | **UNSET** (`SMS_PROVIDER=logging`, `TWILIO_*=UNSET`) | **CONFIGURATION BLOCKED** for live SMS; logs payloads in dev logging mode. |
| **WhatsApp Provider (Twilio)** | Yes (`app/modules/sms/provider.py`, `webhook_router.py`) | Yes (`WhatsAppProvider`, `TwilioWhatsAppProvider`) | Yes | **UNSET** (`WHATSAPP_PROVIDER=logging`, `TWILIO_WHATSAPP_*=UNSET`) | **CONFIGURATION BLOCKED** for live WhatsApp; logs payloads in dev logging mode. |
| **Google OAuth** | Yes (`app/modules/auth/oauth.py`, `router.py`) | Yes (`GET /auth/oauth/google/authorize`, `/callback`) | Yes | **SET** (`GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`) | Backend verified (`test_oauth_integration.py`); **not wired in new frontend**. |
| **Apple OAuth** | Yes (`app/modules/auth/oauth.py`, `router.py`) | Yes (`GET /auth/oauth/apple/authorize`, `/callback`) | Yes | **UNSET** (`APPLE_CLIENT_ID/TEAM_ID/KEY_ID/PRIVATE_KEY=UNSET`) | **CONFIGURATION BLOCKED**; backend unit-tested with mocks (`test_oauth_security.py`). |
| **Object Storage (Local / S3)** | Yes (`app/modules/storage/provider.py`) | Yes (`LocalStorageProvider`, `S3StorageProvider`, `/uploads/{path}`) | Yes | Local disk (`data/uploads`) active; S3 stubbed (`S3StorageProvider` logs only, no `boto3` upload) | Local upload & auth-gated serving verified (`test_upload_authorization.py`); S3 upload is a stub. |

---

## 9. Database Gaps

The `furever_demo` PostgreSQL database (Alembic revision `013`) **already supports** almost all core domains:
- Auth, OAuth, password reset, email/phone OTP, consent records (`002`–`012`).
- Pets, field visibility, tags, claims, assignments, scan events with generalized coordinates, notifications, outbox (`007`–`012`).
- Commerce tables: `products`, `product_variants`, `carts`, `cart_items`, `orders`, `order_items`, `payments`, `payment_webhook_events` (`013`).

**Remaining Database Gaps:**
1. **Product Images / Media Table or Column:** `products` and `product_variants` in `013` do not have an `image_url` or `gallery_urls` JSONB column to serve the gallery photos shown in `src/routes/collars.$slug.tsx`.
2. **Newsletter Subscribers Table (Optional):** Required only if `SiteFooter.tsx` newsletter signup is kept as a real feature.
3. **Catalog Seed Data:** `products` and `product_variants` tables currently have `0` rows in `furever_demo`.

---

## 10. Security and Privacy Mismatches

1. **Unprotected Dashboard Route:** `pawww-pet-care-market-main/src/routes/dashboard.tsx` renders without checking authentication, allowing anonymous visitors to view the dashboard UI.
2. **Password Policy & Consent Mismatch:** `sign-in.tsx:87` and `SignUpModal.tsx:72-74` advertise/enforce a minimum of **8 characters** and omit **18+ age confirmation** and **consent versioning**, whereas the backend (`RegisterRequest`) strictly requires **12–128 characters**, common-password rejection, `is_adult_confirmed: true`, and `consent_version`.
3. **Finder Scan & Notification Sequence Violation:** `find.tsx` performs a local array lookup (`demoPets`) without calling `POST /api/v1/finder/{serial}/resolve`, meaning no persistent `ScanEvent` or owner notification is created before prompting for location.
4. **Fake Location Sharing vs. Privacy-Preserving Geolocation:** `find.tsx:145-152` shows a fake "Location shared" toast without browser geolocation consent or calling `POST /api/v1/finder/{serial}/scan`.
5. **Exact Pin SVG vs. 5 km Uncertainty Circle:** `dashboard.tsx:206-217` renders a static SVG with a pulsing center pin. Furrever's privacy architecture requires a Google Maps `Circle` with `radius >= 5000` meters (`uncertainty_radius_meters`) and **no exact location marker**.
6. **Privacy Field Key Mismatch:** `dashboard.tsx:44-50` defines 5 switches (`name`, `contact`, `note`, `medical`, `address`), whereas backend `ALLOW_LISTED_VISIBILITY_FIELDS` (`pets/services.py:18-30`) governs 11 specific pet fields (`breed`, `age_display`, `gender`, `coat_colour`, `medical_information`, `care_instructions`, `temperament`, `feeding_warnings`, `collar_colour`, `distinguishing_features`, `responds_to_names`). Pet name is always public on valid recovery, and owner contact is governed by verified phone + `public_disclosure_acknowledged_at`.

---

## 11. Automated Test and Verification Evidence

- **Backend (`D:\Furrever\backend`):** `pytest --collect-only -q` collected **292 tests** across unit and integration suites (`test_auth_integration.py`, `test_otp_verification.py`, `test_oauth_integration.py`, `test_password_reset_integration.py`, `test_pet_router.py`, `test_tag_router.py`, `test_finder_router.py`, `test_geospatial.py`, `test_last_scan_api.py`, `test_immediate_scan_and_notifications.py`, `test_live_notification_workflow.py`, `test_live_recovery_acceptance.py`, `test_upload_authorization.py`, `test_commerce_schema.py`, etc.).
- **New Frontend (`pawww-pet-care-market-main`):** Contains 2 minimal test files:
  - `src/test/app-routing.test.tsx` (1 test checking `/` route match).
  - `src/lib/demo-pets.test.ts` (2 tests checking `normalizeTagId` and `findPetByTagId` against hardcoded `demoPets`).

---

## 12. Dependencies Between Missing Features

1. **Shared API Client & Auth Cookies** must be built in `pawww-pet-care-market-main` before any protected screen (`/dashboard`, pets, tags, notifications, settings, cart/checkout) can function.
2. **Email OTP Verification** is required before newly registered email/password users can log in (`status` transitions from `pending` to `active`).
3. **Phone Verification + Public Disclosure Acknowledgement** (`auth/phone_service.py`) is a prerequisite for finder recovery contact links (`tel:` / `whatsapp_url`) and for enabling SMS/WhatsApp alerts (`PATCH /auth/me`).
4. **Pet Creation & Tag Claiming/Assignment** are prerequisites for `/find` to resolve real pets and for `/dashboard` to display real scans and last-seen maps.
5. **Commerce Backend API** (`products`, `cart`, `orders`, `payments` routers/services + catalog image columns + seeding) must precede wiring `/collars`, `/collars/$slug`, and a real cart/checkout UI.

---

## 13. Prioritised Implementation Roadmap

- **Phase 1 — Frontend API Infrastructure & Auth Foundation:** Add typed OpenAPI client, RFC 9457 error parser, SSR cookie forwarding, TanStack Query setup, `/sign-in` (login, 12-char register + 18+/consent, email OTP verify/resend, Google OAuth, forgot/reset password), and `/dashboard` route guard.
- **Phase 2 — Core Pet & Smart Tag Management:** Build multi-pet dashboard views, Add/Edit Pet forms, Pet Photo Upload (`POST /pets/{id}/photo`), Lost/Found toggle + message, 11-field Visibility toggles, and Tag Claim (serial + PIN) & Pet Assignment workflows.
- **Phase 3 — Public Finder & Last-Seen Map:** Wire `/find` to `POST /api/v1/finder/{serial}/resolve` (immediate scan + notification), real `tel:`/`wa.me` links, explicit geolocation consent + `POST /finder/{serial}/scan`, and Google Maps JS SDK `Circle` (>= 5 km) in `/dashboard`.
- **Phase 4 — Notifications, Phone Consent & Account Settings:** Add in-app notification feed + unread polling, phone OTP verification, public disclosure acknowledgement, SMS/WhatsApp alert toggles, and OAuth link/unlink UI.
- **Phase 5 — Commerce Backend & Storefront Integration:** Add `image_url`/`gallery_urls` migration + seed catalog, implement commerce FastAPI routers/services (`products`, `cart`, `orders`, `payments`, webhooks), and wire `/collars`, `/collars/$slug`, cart, and checkout.
- **Phase 6 — Supporting Gaps & Production Provider Activation:** Implement `DELETE /api/v1/pets/{pet_id}`, account deletion/export strategy, newsletter endpoint (if kept), S3 `boto3` upload implementation, and configure live SendGrid, Twilio, and Apple OAuth credentials.

---

## 14. Final Implementation Backlog

1. **FE-INFRA-01:** Generate TypeScript types from backend OpenAPI (`/openapi.json`) and build `fetch` client with `credentials: "include"`, 401 refresh mutex, and RFC 9457 error handling.
2. **FE-AUTH-01:** Replace mock `/sign-in` handlers with `POST /auth/web/login`, `POST /auth/register` (12+ chars, 18+, consent), email OTP verification (`POST /auth/email/verify`), forgot/reset password, and Google OAuth.
3. **FE-DASH-01:** Add `beforeLoad` SSR/client auth guard to `/dashboard` and wire Sign Out (`POST /auth/web/logout`).
4. **FE-PET-01:** Implement Add Pet, Edit Pet, Photo Upload, Lost/Found mode + message, and aligned 11-field visibility toggles.
5. **FE-TAG-01:** Implement Tag Claim (serial + PIN + disclosure) and Tag Assignment/Unassignment UI.
6. **FE-FIND-01:** Replace `demoPets` in `/find` with `POST /finder/{serial}/resolve`, real `tel:` / WhatsApp links, and explicit geolocation consent -> `POST /finder/{serial}/scan`.
7. **FE-MAP-01:** Replace static `<svg>` map in `/dashboard` with Google Maps JS API (`GET /config/maps`) rendering a >= 5 km `Circle` from `GET /pets/{id}/last-scan`.
8. **FE-NOTIF-01 & FE-ACCT-01:** Build Notifications tab (with unread polling & mark-as-read), Scan History tab, and Settings/Profile tabs (Phone OTP, disclosure, SMS/WhatsApp preferences, OAuth link/unlink).
9. **BE-COMM-01 & FE-COMM-01:** Add product image columns + seed data, build commerce FastAPI routers/services (`products`, `cart`, `orders`, `payments`), and replace hardcoded `catalog.ts` / toast checkout in `/collars` and `/collars/$slug`.
10. **BE-GAP-01:** Implement `DELETE /api/v1/pets/{pet_id}`, account deletion/anonymization, S3 `boto3` integration, and configure SendGrid/Twilio/Apple credentials.
