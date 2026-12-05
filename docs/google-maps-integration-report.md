# Pawgangs — Google Maps Integration Report

**Date:** 2026-12-04  
**Branch:** `auth-checkout`  
**Active Frontend:** `D:\Furrever\frontend-upstream`

---

## 1. Existing Implementation Audit

Inspection of `D:\Furrever\frontend-upstream` and `D:\Furrever\backend` showed that Google Maps integration was already partially implemented:
- **Key Resolution ([maps.ts](file:///D:/Furrever/frontend-upstream/src/lib/api/maps.ts)):** `resolveGoogleMapsBrowserKey()` prioritizes `import.meta.env.VITE_GOOGLE_MAPS_BROWSER_API_KEY` and falls back to `GET /api/v1/config/maps` (`maps_browser_key`).
- **Singleton Loader ([mapProviders.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.ts)):** `loadGoogleMapsScript(apiKey)` already existed with `GOOGLE_MAPS_SCRIPT_ID = "pawgangs-google-maps-js"` and a module-level `mapsScriptPromise` singleton, plus a dynamic `loadLeaflet()` fallback.
- **Dashboard Map Components:**
  - [ScanHistoryMap.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/ScanHistoryMap.tsx) renders real backend scans (`GET /api/v1/finder/scans`) and Demo Mode scans, supports multiple historical markers, automatically fits bounds (`fitBounds`), shows loading/empty/no-coords/error states, and falls back to OpenStreetMap/Leaflet when Google Maps is unavailable.
  - [LastScanMap.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/LastScanMap.tsx) renders the latest pet scan with Google Maps and a clear error/coarse-area fallback if unavailable.
- **Environment Variable Gap Identified:**
  - `VITE_GOOGLE_MAPS_BROWSER_API_KEY` was present in `D:\Furrever\.env.local`, while `D:\Furrever\frontend-upstream\.env.local` did not exist. Because Vite in `frontend-upstream` reads `.env.local` from the `frontend-upstream` directory, `import.meta.env.VITE_GOOGLE_MAPS_BROWSER_API_KEY` was not populated for local `vite dev` / `vite build`.

---

## 2. Files Modified & Created

- **Modified:** [frontend-upstream/src/components/maps/mapProviders.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.ts)
  - Added empty/whitespace API key guard (`reject` with `"Google Maps browser API key is missing"` without injecting a `<script>` tag).
  - Updated script URL to Google's supported async loading pattern (`&v=weekly&loading=async&callback=__pawgangsGoogleMapsInit`) while preserving `script.onload` resolution when `window.google.maps` is already populated (e.g., cached or test mocks).
  - Cleaned up global callback and reset singleton promise/key + removed failed `<script>` tag on `onerror` or `gm_authFailure` so subsequent retries can recover.
- **Synced Local Env:** `frontend-upstream/.env.local` (gitignored) — copied existing `VITE_GOOGLE_MAPS_BROWSER_API_KEY` from `D:\Furrever\.env.local` without creating a new key, renaming it, or exposing its value.
- **Created:** [frontend-upstream/src/components/maps/mapProviders.test.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.test.ts) — 6 unit tests covering singleton behavior across concurrent/tab-switch calls, `loading=async` + callback loading, empty key rejection, `onerror` recovery, `gm_authFailure`, and `resolveGoogleMapsBrowserKey()`.

---

## 3. Loader Architecture

- `resolveGoogleMapsBrowserKey()` checks `import.meta.env.VITE_GOOGLE_MAPS_BROWSER_API_KEY` first, then `GET /api/v1/config/maps`.
- `loadGoogleMapsScript(apiKey)` trims and validates the key, returns `window.google.maps` immediately if already loaded (preventing duplicate loads when switching dashboard tabs), deduplicates concurrent calls via `mapsScriptPromise`, injects a single `<script id="pawgangs-google-maps-js" async defer src="...&v=weekly&loading=async&callback=__pawgangsGoogleMapsInit">`, and falls back to OpenStreetMap/Leaflet in `ScanHistoryMap` if the key is missing or script/auth loading fails.

---

## 4. Environment Variable Handling

- `VITE_GOOGLE_MAPS_BROWSER_API_KEY` is read via `import.meta.env.VITE_GOOGLE_MAPS_BROWSER_API_KEY`.
- Confirmed `.env.local` is ignored by `.gitignore`.
- No API key values were printed, logged, or embedded in source files or this report.

---

## 5. Privacy Verification

Verified across [backend/app/modules/finder/geospatial.py](file:///D:/Furrever/backend/app/modules/finder/geospatial.py), [backend/app/modules/finder/services.py](file:///D:/Furrever/backend/app/modules/finder/services.py), and [frontend-upstream/src/components/maps/scanMapUtils.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/scanMapUtils.ts):
- Backend `MIN_UNCERTAINTY_RADIUS_METERS = 5000` generalizes coordinates server-side before persistence/return (`generalized_latitude`, `generalized_longitude`, `uncertainty_radius_meters`, `coarse_area`).
- Frontend `extractEligibleScanMarkers()` and `getPrivacyRadiusMeters()` enforce `MIN_PRIVACY_RADIUS_METERS = 5000` (`Math.max(radius, 5000)`), validate finite coordinates (`isValidCoordinatePair`), and ignore scans without backend-approved coordinates without ever inventing coordinates or exposing finder identity/phone/raw GPS.

---

## 6. Tests & Verification Results

Executed in `D:\Furrever\frontend-upstream`:
- `npx tsc --noEmit`: **Passed** (exit code `0`)
- `npm test -- --maxWorkers=1`: **16 test files passed, 111 tests passed** (`0` failed, `0` skipped), including:
  - [mapProviders.test.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.test.ts) (6 tests: missing key, singleton/tab-switch reuse, `loading=async` + callback, `onerror` recovery, `gm_authFailure`, key resolution)
  - [ScanHistoryMap.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/ScanHistoryMap.test.tsx) (10 tests: Google Maps 2D Roadmap, missing-key Leaflet fallback, script-error Leaflet fallback, both-fail error state, empty/Demo Mode, no-coords state, invalid-coord filtering, bidirectional marker/row selection, 5000m privacy radius)
  - [LastScanMap.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/LastScanMap.test.tsx) (5 tests)
- `npm run build`: **Passed** (`vite build`, exit code `0`).
- **Playwright E2E:** No existing Playwright map E2E tests were found under `frontend-upstream/e2e` (not executed).

---

## 7. Remaining Issues & Required Google Cloud Configuration

- **Interactive Browser Verification:** Live Google Maps tile rendering in a browser requires running `frontend-upstream` (`npm run dev`) with the Google Cloud key's **HTTP referrer restrictions** allowing local dev origins (e.g. `http://localhost:8787/*`, `http://localhost:5173/*`, `http://localhost:3000/*`) and production origins.
- **Required Google Cloud Console Settings for `VITE_GOOGLE_MAPS_BROWSER_API_KEY`:**
  1. **API Restriction:** Restrict to **Maps JavaScript API** only.
  2. **Application Restriction:** **HTTP referrers (web sites)** matching your local dev and production Pawgangs domains.
  3. **Billing:** Ensure an active billing account is linked to the Google Cloud project so Maps JavaScript API does not trigger `gm_authFailure`.
