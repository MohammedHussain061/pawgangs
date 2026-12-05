# Pawgangs — Google Maps Root-Cause and Fix Report

**Date:** 2026-12-04  
**Branch:** `auth-checkout`  
**Active Frontend:** `D:\Furrever\frontend-upstream`

---

## 1. Exact Root Cause

Two compounding runtime issues caused `ScanHistoryMap` to fall back to Leaflet/OpenStreetMap on initial load:

1. **Stale Vite Process & Missing `frontend-upstream/.env.local`:**
   - The existing `VITE_GOOGLE_MAPS_BROWSER_API_KEY` was stored in `D:\Furrever\.env.local`, while the running Vite dev server (`http://localhost:8080/`, PID `30624`) had `D:\Furrever\frontend-upstream` as its root/envDir where `.env.local` was missing. Vite only reads `.env*` from its effective `envDir` at startup.
2. **Async `loading=async` Callback Race Condition in `mapProviders.ts`:**
   - After syncing `VITE_GOOGLE_MAPS_BROWSER_API_KEY` into `D:\Furrever\frontend-upstream\.env.local` and restarting Vite, real browser testing revealed that on initial load of Dashboard → Scan History:
     - `script.onload` fired while `window.google.maps` was partially populated (before `window.google.maps.Map` was initialized by Google's `loading=async` loader).
     - `loadGoogleMapsScript()` treated `window.google?.maps` as ready on `script.onload`, resolved early, and **deleted** `window.__pawgangsGoogleMapsInit`.
     - Moments later, Google's async script threw `[pageerror] __pawgangsGoogleMapsInit is not a function`, and `new maps.Map(...)` failed inside `ScanHistoryMap`, causing `ScanHistoryMap` to fall back to `OpenStreetMap` on first mount (while succeeding only after switching tabs once `window.google.maps.Map` had finished loading).

---

## 2. Actual Vite Root & `envDir`

- **Vite Project Root:** `D:\Furrever\frontend-upstream`
- **Effective `envDir`:** `D:\Furrever\frontend-upstream` (default, since `vite.config.ts` does not override `envDir`)
- **Active Vite Mode & Origin:** `development` (`vite dev` at `http://localhost:8080/`)

---

## 3. Environment File Supplying the Key

- **Source Key Location:** `D:\Furrever\.env.local`
- **Active Frontend Env File:** `D:\Furrever\frontend-upstream\.env.local` (gitignored via `.gitignore`)
- **Key Available at Runtime:** `true` (value never printed or logged)

---

## 4. Exact Code-Level Fix

1. **[mapProviders.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.ts):**
   - Added `isGoogleMapsReady()` checking `typeof window.google?.maps?.Map === "function"` (not merely `window.google?.maps`).
   - Kept `window.__pawgangsGoogleMapsInit` as the primary resolution path for `loading=async`, and replaced `delete window.__pawgangsGoogleMapsInit` with a safe no-op `() => {}` so late async callbacks never throw `__pawgangsGoogleMapsInit is not a function`.
   - Added a `15000ms` loader timeout, whitespace/empty-key rejection, `gm_authFailure` handling, and script cleanup on failure so retries recover cleanly.
2. **[ScanHistoryMap.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/ScanHistoryMap.tsx):**
   - Preserved automatic Leaflet/OpenStreetMap fallback when Google Maps genuinely fails or the key is missing, and added an explicit fallback notice (`data-testid="scan-history-map-fallback-notice"`) explaining why OpenStreetMap fallback is active instead of failing silently.
3. **[mapProviders.test.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.test.ts):**
   - Added regression test verifying `loadGoogleMapsScript()` waits for `__pawgangsGoogleMapsInit` when `script.onload` fires before `google.maps.Map` is ready.

---

## 5. Files Modified

- [frontend-upstream/src/components/maps/mapProviders.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.ts)
- [frontend-upstream/src/components/maps/ScanHistoryMap.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/ScanHistoryMap.tsx)
- [frontend-upstream/src/components/maps/mapProviders.test.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.test.ts)
- `frontend-upstream/.env.local` (gitignored local environment file)
- [docs/google-maps-root-cause-and-fix-report.md](file:///D:/Furrever/docs/google-maps-root-cause-and-fix-report.md)

---

## 6. Google Maps Loader Behaviour

- Injects a single `<script id="pawgangs-google-maps-js" async defer src="https://maps.googleapis.com/maps/api/js?key=...&v=weekly&loading=async&callback=__pawgangsGoogleMapsInit">`.
- Deduplicates concurrent requests via `mapsScriptPromise` and reuses `window.google.maps` across dashboard tab switches.
- Rejects cleanly on empty keys, network errors, timeouts, or `gm_authFailure` and cleans up failed script nodes.

---

## 7. Real Browser Console & Network Results (`http://localhost:8080/dashboard`)

Verified in headless Chromium (Playwright) against the restarted Vite dev server (`http://localhost:8080/`):
- **Initial Load (Dashboard → Scan History):**
  - `providerBadge`: `"Google Maps"`
  - `fallbackNotice`: `null`
  - `scriptCount`: `1` (`#pawgangs-google-maps-js`)
  - `hasGoogleMapsMap`: `true`
  - `hasGmStyle`: `true` (`61` `.gm-style img` tiles rendered)
  - `hasLeaflet`: `false`
  - `demoBadge`: `true`
- **After Switching Tabs (`My Orders` → `Scan History`):**
  - `providerBadge`: `"Google Maps"`
  - `scriptCount`: `1` (no duplicate script injected)
  - `hasGmStyle`: `true`, `hasLeaflet`: `false`
- **Console / Page Errors:** `0` console errors, `0` page errors.
- **Network Requests:** `29` `200 OK` requests to `maps.googleapis.com` / `maps.gstatic.com` (including `maps/api/js?...&v=weekly&loading=async&callback=__pawgangsGoogleMapsInit` and tile/module scripts).

---

## 8. Actual Provider Rendered in the Browser

- **Google Maps** (`data-testid="scan-history-map-provider"` = `"Google Maps"`, `.gm-style` active, Leaflet not loaded).

---

## 9. Automated Test Results

Executed in `D:\Furrever\frontend-upstream`:
- `npx tsc --noEmit`: **Passed** (exit code `0`)
- `npm test -- --maxWorkers=1`: **16 test files passed, 112 tests passed** (`0` failed, `0` skipped), including:
  - [mapProviders.test.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.test.ts) (7 tests)
  - [ScanHistoryMap.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/ScanHistoryMap.test.tsx) (10 tests)
  - [LastScanMap.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/LastScanMap.test.tsx) (5 tests)
- `npm run build`: **Passed** (`vite build`, exit code `0`)

---

## 10. Privacy Verification

- Raw finder GPS coordinates are never exposed or requested by the frontend.
- `extractEligibleScanMarkers()` and `getPrivacyRadiusMeters()` in [scanMapUtils.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/scanMapUtils.ts) enforce `MIN_PRIVACY_RADIUS_METERS = 5000` (`Math.max(radius, 5000)`) and render only backend-approved generalized coordinates.

---

## 11. Google Cloud Action & Remaining Blockers

- **Google Cloud Action:** None blocking local `http://localhost:8080/` right now (Google Maps tiles and JS API loaded `200 OK` without `RefererNotAllowedMapError` or `BillingNotEnabledMapError`). For other dev ports or production domains, ensure HTTP referrer restrictions on `VITE_GOOGLE_MAPS_BROWSER_API_KEY` include those exact origins.
- **Remaining Blockers:** None.
