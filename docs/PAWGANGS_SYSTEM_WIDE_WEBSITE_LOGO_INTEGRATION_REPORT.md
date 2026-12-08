# Pawgangs — System-Wide Official Website Logo Integration Report

**Date:** 2026-12-08
**Active Frontend:** `D:\Furrever\frontend-upstream`
**Reference/Rollback Copy (Unmodified):** `D:\Furrever\frontend`
**Git Branch:** `auth-checkout`

---

## 1. Initial Frontend Architecture & Logo Inventory
- **Framework & Build:** TanStack Start (`@tanstack/react-start` `1.168.60`) + TanStack Router (`1.170.41`) + React `19.2.0` + Vite `8.4.0` + Tailwind CSS v4 (`@tailwindcss/vite`). Root shell, `<head>` metadata, favicon links, 404 (`NotFoundComponent`), and error (`ErrorComponent`) boundaries live in `src/routes/__root.tsx` (there is no `index.html`).
- **Pre-existing `frontend-upstream` Git state (preserved untouched):**
  - `M src/routes/sign-in.tsx`
  - `?? src/components/auth/`
  - `?? src/test/sign-in.reset-privacy.test.tsx`
  - `?? src/test/sign-in.verify.test.tsx`
- **Previous Logo & Icon Inventory:**
  - `src/components/site/Logo.tsx`: Rendered `<Logo>` using a peach circular wrapper (`rounded-full bg-accent`) around an inline `<svg>` (`PawMark`) paired with the `pawgangs.` wordmark.
  - `public/favicon.ico`: Legacy `20,373`-byte favicon. No `favicon-16x16.png`, `favicon-32x32.png`, `apple-touch-icon.png`, `icon-192x192.png`, or `manifest.webmanifest` existed.
  - `PawMark` (`<svg viewBox="0 0 32 32">`) was also imported as a monochrome UI icon in `src/routes/dashboard.tsx` (`My pets` sidebar tab), `src/components/home/Hero.tsx` (badge pill), `src/components/auth/SignInPage.tsx` (floating photo accent), `src/components/dashboard/MyPetsView.tsx`, `src/components/dashboard/OverviewView.tsx`, and `src/components/dashboard/PetCard.tsx`.

---

## 2. Official Source Asset & SHA-256 Verification
- **Source:** `D:\Furrever\backend\app\modules\email\assets\pawgangs-official-logo-email-512.png` (`512x512` PNG, `347,312` bytes).
- **Destination:** `D:\Furrever\frontend-upstream\public\pawgangs-official-logo-512.png`.
- **SHA-256 (verified identical):** `de8806d7892b1f424dba5d6f5dbc10469bf96025606cbd0d038fcab5e9922267`.

---

## 3. Generated Derivative Assets & Dimensions
Generated from `public/pawgangs-official-logo-512.png` using `System.Drawing` `HighQualityBicubic` resampling (square `1:1`, uncropped, dark background preserved):

| File | Dimensions | Format | Size (bytes) | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `public/pawgangs-official-logo-512.png` | `512x512` | PNG | `347,312` | Website `<Logo>` & PWA 512px icon |
| `public/favicon-16x16.png` | `16x16` | PNG | `916` | Browser 16px PNG favicon |
| `public/favicon-32x32.png` | `32x32` | PNG | `2,729` | Browser 32px PNG favicon |
| `public/apple-touch-icon.png` | `180x180` | PNG | `55,355` | iOS/Safari Apple touch icon |
| `public/icon-192x192.png` | `192x192` | PNG | `62,023` | PWA 192px manifest icon |
| `public/favicon.ico` | `16x16` + `32x32` | ICO (PNG frames) | `3,683` | Multi-resolution browser ICO favicon |

---

## 4. Exact Files Created, Modified, and Removed
- **Created:**
  - `frontend-upstream/public/pawgangs-official-logo-512.png`
  - `frontend-upstream/public/favicon-16x16.png`
  - `frontend-upstream/public/favicon-32x32.png`
  - `frontend-upstream/public/apple-touch-icon.png`
  - `frontend-upstream/public/icon-192x192.png`
  - `frontend-upstream/public/manifest.webmanifest`
  - `docs/PAWGANGS_SYSTEM_WIDE_WEBSITE_LOGO_INTEGRATION_REPORT.md`
- **Modified:**
  - `frontend-upstream/public/favicon.ico` *(replaced legacy 20,373-byte ICO with official 16x16 + 32x32 multi-res ICO)*
  - `frontend-upstream/src/components/site/Logo.tsx` *(replaced legacy peach-circle `<PawMark />` brand mark with uncropped `<img src="/pawgangs-official-logo-512.png" alt="Pawgangs official logo" width={36} height={36} className="size-8 shrink-0 object-contain sm:size-9" />`)*
  - `frontend-upstream/src/routes/__root.tsx` *(added `<Logo />` to `NotFoundComponent` & `ErrorComponent`; updated `<head>` links for `favicon.ico`, `favicon-32x32.png`, `favicon-16x16.png`, `apple-touch-icon.png`, and `manifest.webmanifest`)*
  - `frontend-upstream/src/components/site/SiteHeader.test.tsx` *(added 3 unit tests covering official logo rendering, `SiteHeader`/`SiteFooter` branding, and `public/` icon/manifest asset integrity)*
- **Removed:** None *(all obsolete brand logo references were replaced in-place; no unused files remained)*.

---

## 5. Shared Components Updated
- `src/components/site/Logo.tsx` (`Logo` component): Used directly by `SiteHeader` (desktop sticky bar + mobile navigation drawer), `SiteFooter`, `DashboardLayout` (`src/routes/dashboard.tsx`), `SignInPage` (`src/components/auth/SignInPage.tsx`), `NotFoundComponent`, and `ErrorComponent` (`src/routes/__root.tsx`).

---

## 6. Every Actual Route Inspected & Branding Status

| Route | Layout / Component | Branding Status | Verification Method |
| :--- | :--- | :--- | :--- |
| `/` | `SiteLayout` (`SiteHeader` + `SiteFooter`) | Updated (`Logo` in header & footer) | Playwright Chromium (desktop & mobile) + Vitest |
| `/about` | `SiteLayout` | Updated (`Logo` in header & footer) | Playwright Chromium (desktop & mobile) |
| `/collars` | `SiteLayout` | Updated (`Logo` in header & footer) | Playwright Chromium (desktop & mobile) |
| `/collars/$slug` | `SiteLayout` | Updated (`Logo` in header & footer) | Playwright Chromium (`/collars/powder-blue`) |
| `/checkout` | `SiteLayout` | Updated (`Logo` in header & footer) | Playwright Chromium (desktop & mobile) |
| `/find` | `SiteLayout` | Updated (`Logo` in header & footer) | Playwright Chromium (desktop & mobile) |
| `/tag/$serial` | `SiteLayout` | Updated (`Logo` in header & footer) | Code audit + `vite build` |
| `/sign-in` | `SignInPage` (`<Logo />`) | Updated (`Logo` in auth header) | Playwright Chromium (desktop & mobile) + Vitest |
| `/dashboard` & `/dashboard/{pets,tags,orders,scans,notifications,settings,profile}` | `DashboardLayout` (`<Logo tone="light" />`) | Updated (`Logo` in sidebar/mobile top bar) | Code audit + Vitest + `vite build` *(auth-gated in live browser)* |
| `/orders` & `/orders/$orderId` | `SiteLayout` | Updated (`Logo` in header & footer) | Code audit + Vitest (`order-status.test.tsx`) + `vite build` |
| `/order-placed`, `/order-failed`, `/order-cancelled` | `SiteLayout` | Updated (`Logo` in header & footer) | Code audit + Vitest (`order-status.test.tsx`) + `vite build` |
| `/privacy`, `/terms` | `SiteLayout` | Updated (`Logo` in header & footer) | Code audit + `vite build` |
| 404 & Error boundaries | `__root.tsx` (`NotFoundComponent`, `ErrorComponent`) | Updated (`<Logo />` added above heading) | Playwright Chromium (`/nonexistent-404-check`) + `vite build` |

---

## 7. Favicon, Manifest & Metadata Changes
- Updated `src/routes/__root.tsx` `head().links`:
  - `icon`: `/favicon.ico` (`sizes="any"`), `/favicon-32x32.png`, `/favicon-16x16.png`
  - `apple-touch-icon`: `/apple-touch-icon.png` (`sizes="180x180"`)
  - `manifest`: `/manifest.webmanifest`
- Added `public/manifest.webmanifest` (`name: "Pawgangs — Smart NFC pet tags & collars"`, `short_name: "Pawgangs"`, `background_color: "#FDF8EE"`, `theme_color: "#4a4a8a"`, icons `/icon-192x192.png` and `/pawgangs-official-logo-512.png`).
- Preserved existing `theme-color` (`#4a4a8a`) and intentionally left `og:image` / `twitter:image` unset per `__root.tsx` architecture notes (no obsolete logo social image existed).

---

## 8. Desktop & Mobile Visual Inspection Results
- **Method:** Headless Playwright Chromium (`chromium-1255`) against `vite dev --host 127.0.0.1 --port 4173` across desktop (`1280x800`) and mobile (`390x844`).
- **Asset HTTP check:** All 7 static URLs (`/pawgangs-official-logo-512.png`, `/favicon.ico`, `/favicon-16x16.png`, `/favicon-32x32.png`, `/apple-touch-icon.png`, `/icon-192x192.png`, `/manifest.webmanifest`) returned HTTP `200`.
- **DOM & Style checks (all passed on `/`, `/collars`, `/collars/powder-blue`, `/checkout`, `/sign-in`, `/find`, `/about`, `/nonexistent-404-check`):**
  - `complete === true`, `naturalWidth === 512`, `naturalHeight === 512`
  - Rendered size: `36x36` on desktop, `32x32` on mobile
  - `borderRadius === "0px"` (no circular cropping), `objectFit === "contain"`
  - Zero broken eager images, zero horizontal overflow (`overflow === false`)
  - Mobile drawer (`Open menu`) opened cleanly with `1` official logo rendered inside `[role="dialog"]`.
- **Visual screenshot inspection:** Verified `website_logo_home_desktop.png`, `website_logo_sign_in_desktop.png`, `website_logo_home_mobile.png`, and `website_logo_mobile_drawer.png` directly — crisp emblem, full dark background, balanced alignment with `pawgangs.` wordmark.

---

## 9. TypeScript, Lint, Tests & Production Build Results
- `npx tsc --noEmit` (in `frontend-upstream`): **Passed** (exit `0`, 0 errors).
- `npx eslint src/components/site/Logo.tsx src/routes/__root.tsx src/components/site/SiteHeader.test.tsx --rule "prettier/prettier: off"`: **Passed** (exit `0`, 0 errors/warnings).
  - *Note:* Repo-wide `npm run lint` (`eslint .`) fails on pre-existing Windows CRLF (`␍`) / Prettier formatting differences across untouched repo files (`13,262` `prettier/prettier` errors, `10` pre-existing warnings).
- `npm test` (`vitest run`): **19 test files passed, 130 tests passed** in `23.81s` (exit `0`).
- `npm run build` (`vite build`): **Passed** (`2,218` modules transformed, built in `1.43s`, exit `0`). Verified all 7 `public/` assets copied into `.output/public/`.

---

## 10. Existing Functionality Regression Results
- Navigation (`SiteHeader.test.tsx`), auth state preservation, sign-in/reset-password/verify tests (`sign-in.reset-privacy.test.tsx`, `sign-in.verify.test.tsx`), checkout/commerce API tests (`commerce.test.ts`, `cart.test.ts`, `address-validation.test.ts`), order status tests (`order-status.test.tsx`), and dashboard component tests (`OverviewView.test.tsx`, `MyOrdersPanel.test.tsx`, `TagManagerPanel.test.tsx`, `ScanHistoryMap.test.tsx`, `LastScanMap.test.tsx`) all passed in `vitest run` (`130/130`).

---

## 11. Unmodified Locations & Reasons
- `D:\Furrever\frontend`: Strictly untouched per Phase 7 safety rules.
- `backend/`, `.env`, `.env.cloud`, Docker containers: Strictly untouched per Phase 7 safety rules (email inline CID implementation untouched).
- `PawMark` (`<svg viewBox="0 0 32 32">` in `Logo.tsx`): Preserved for monochrome UI icons (`My pets` sidebar icon, `Hero` pill, `PetCard` empty state, `OverviewView`, `MyPetsView`, `SignInPage` photo accent) rather than brand logo marks.
- `SignInPage.tsx:913`: Google "G" OAuth SVG icon preserved.

---

## 12. Remaining Issues & Deployment Considerations
- Full Playwright E2E suite (`npm run test:e2e`) was not run (authenticated and public logo/layout QA was completed via Vitest + dedicated Playwright Chromium runs).
- On `/dashboard/scans` against the temporary QA port `4173`, Google Maps JS logged `RefererNotAllowedMapError` (expected because port `4173` is outside the dev Google Maps API key's allowed referrers; unrelated to branding).
- No deployment was performed; frontend changes await your review and deployment approval.

---

## 13. Concise Git Diff Summary (`frontend-upstream/src` & `frontend-upstream/public`)
- `M frontend-upstream/public/favicon.ico` (`20,373` -> `3,683` bytes)
- `M frontend-upstream/src/components/site/Logo.tsx` (`+7/-3`)
- `M frontend-upstream/src/components/site/SiteHeader.test.tsx` (`+52/-0`)
- `M frontend-upstream/src/routes/__root.tsx` (`+12/-1`)
- `?? frontend-upstream/public/{pawgangs-official-logo-512.png,favicon-16x16.png,favicon-32x32.png,apple-touch-icon.png,icon-192x192.png,manifest.webmanifest}`
- *(Pre-existing preserved changes: `M src/routes/sign-in.tsx`, `?? src/components/auth/`, `?? src/test/sign-in.reset-privacy.test.tsx`, `?? src/test/sign-in.verify.test.tsx`)*

---

## 14. Authenticated-Page QA & Git Safety Audit (2026-12-08)

### 14.1 Environment & Test Session
- **Docker & local API:** `furrever-api-1` (`http://localhost:8000/health` -> `200`), `furrever-db-1`, `furrever-redis-1`, `furrever-mailpit-1`, `furrever-minio-1`, and `furrever-worker-1` were healthy and left untouched. No cloud containers or `.env` files were modified, and no users or DB records were created.
- **Authenticated session:** Used an existing active local test account (`pawgangs4@gmail.com`) and existing active `refresh_sessions` row in `furever_local_dev`, with an existing local order (`fbce0579-b618-45ae-8ad6-096ec56ecf30`, `FUR-20261205-10CE41`).

### 14.2 Authenticated Routes Verified (Desktop `1280x800` & Mobile `390x844`)
All 10 authenticated routes loaded cleanly without redirecting to `/sign-in`, with zero page errors, zero broken eager images, zero horizontal overflow (`overflow === false`), and verified official logo dimensions (`naturalWidth: 512`, `naturalHeight: 512`, `borderRadius: "0px"`, `objectFit: "contain"`, rendered `36x36` desktop / `32x32` mobile):
- `/dashboard` (`Overview — Pawgangs`)
- `/dashboard/pets` (`My pets — Pawgangs`)
- `/dashboard/tags` (`Tags — Pawgangs`)
- `/dashboard/orders` (`My orders — Pawgangs`)
- `/dashboard/scans` (`Scan history — Pawgangs`)
- `/dashboard/notifications` (`Notifications — Pawgangs`)
- `/dashboard/settings` (`Settings — Pawgangs`)
- `/dashboard/profile` (`Profile — Pawgangs`)
- `/orders` (`My orders — Pawgangs`)
- `/orders/fbce0579-b618-45ae-8ad6-096ec56ecf30` (`FUR-20261205-10CE41 — Pawgangs`)

### 14.3 Interactive, Visual & Git Safety Results
- **Dashboard navigation:** Desktop sidebar navigation (`/dashboard` -> `/dashboard/pets` -> `/dashboard/orders`) succeeded (`DESKTOP_SIDEBAR_NAV: PASS`).
- **Visual screenshot inspection:** Directly inspected `qa_dashboard_desktop.png`, `qa_dashboard_mobile.png`, and `qa_order_detail_mobile.png`. Official logo aligns cleanly in both the dark indigo desktop sidebar and the mobile dashboard header (`pawgangs.` + `Back to site` + `Sign out`) with no clipping, overlap, or overflow. Monochrome `PawMark` icons on `My pets`, empty states, and `/sign-in` photo badge remain clearly decorative UI elements rather than competing brand logos.
- **Git safety audit:** Verified `D:\Furrever\frontend` has zero changes, and pre-existing `frontend-upstream` changes (`src/routes/sign-in.tsx`, `src/components/auth/`, `src/test/sign-in.reset-privacy.test.tsx`, `src/test/sign-in.verify.test.tsx`) are 100% preserved.
