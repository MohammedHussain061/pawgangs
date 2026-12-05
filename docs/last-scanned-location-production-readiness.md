# Pawgangs — Last Scanned Location Production Readiness Report

**Date:** 2026-12-04  
**Branch:** `auth-checkout`  
**Active Frontend:** `D:\Furrever\frontend-upstream`  
**Backend:** `D:\Furrever\backend`

---

## 1. Current Implementation Audit

- **Data Source:** `PetCard` in [dashboard.tsx](file:///D:/Furrever/frontend-upstream/src/routes/dashboard.tsx) calls `getPetLastScan(pet.id)` (`GET /api/v1/pets/{pet_id}/last-scan` in [pets/router.py](file:///D:/Furrever/backend/app/modules/pets/router.py)), which delegates to `get_pet_last_scan_detail()` in [pets/services.py](file:///D:/Furrever/backend/app/modules/pets/services.py).
- **Backend Ownership & Selection:** `get_pet_last_scan_detail()` enforces owner isolation via `get_pet(db, pet_id=pet_id, owner_id=owner_id)` (404 otherwise) and selects the single newest `ScanEvent` ordered by `ScanEvent.created_at.desc().limit(1)`.
- **Gaps Found & Fixed:**
  1. `PetCard.loadLastScan()` previously swallowed API errors (`catch { setLastScan(null); }`) and had no cancellation guard when switching pets or retrying.
  2. `LastScanMap` previously clamped `< 5000m` radii up to `5000` instead of rejecting invalid `< 5000m` or non-finite radii, rounded `Math.round(r / 1000)` km (which could round down larger radii), did not display `scanned_at` when location consent was denied, lacked Leaflet fallback, and did not support `AdvancedMarkerElement` when `VITE_GOOGLE_MAPS_MAP_ID` is configured.

---

## 2. Files Modified

- [frontend-upstream/src/components/maps/scanMapUtils.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/scanMapUtils.ts) — added `isValidUncertaintyRadius()` (`>= 5000` & finite) and `formatUncertaintyRadiusKm()` (ceils to tenths so larger radii never round down below actual value).
- [frontend-upstream/src/components/maps/mapProviders.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.ts) — added optional `mapId` and `importLibrary` typings to `GoogleMapsApi`.
- [frontend-upstream/src/components/maps/LastScanMap.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/LastScanMap.tsx) — implemented strict coordinate & `>= 5000m` radius validation, distinct empty/denied-consent/invalid-data/API-error+retry states, `AdvancedMarkerElement` support with `VITE_GOOGLE_MAPS_MAP_ID` + safe `Marker` fallback, `google.maps.Circle` with actual backend `uncertainty_radius_meters` + `fitBounds`, Leaflet fallback with explicit fallback notice, and accessible location summary below the map.
- [frontend-upstream/src/routes/dashboard.tsx](file:///D:/Furrever/frontend-upstream/src/routes/dashboard.tsx) — added cancellation guard, `lastScanError` state, and `onRetry` prop to `<LastScanMap />`.
- [frontend-upstream/src/components/maps/LastScanMap.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/LastScanMap.test.tsx) — expanded from 5 to 10 tests covering all new states, strict radius validation, `7500m -> approximately 7.5 km`, `AdvancedMarkerElement`, API retry, and Leaflet fallback.

---

## 3. Exact Data Source & API Response Fields (`PetLastScanDetailResponse`)

`GET /api/v1/pets/{pet_id}/last-scan` returns:
- `pet_id`, `scan_id`, `tag_id`, `scanned_at`
- `location_shared`, `location_unavailable`
- `coarse_area`
- `generalized_latitude`, `generalized_longitude`, `uncertainty_radius_meters`
- `location_provenance`

No raw GPS coordinates, finder identity, phone number, email, or raw IP address are ever returned.

---

## 4. Last Scan Selection, Consent & Radius Semantics

- **Newest Scan Selection:** Backend orders `ScanEvent` by `created_at DESC LIMIT 1` per `pet_id` (enforced per authenticated owner).
- **Denied Consent / Null Coordinates:** When `scan_id` exists and `location_shared` is `false` (or `location_unavailable` is `true`), `LastScanMap` displays `"Location not shared for this scan"`, shows `petName` and the newest `scanned_at` timestamp, renders **no** map marker, and never substitutes an older scan's location.
- **Invalid Radius / Coordinates:** If `uncertainty_radius_meters` is missing, non-finite, or `< 5000`, or coordinates are out of range, `LastScanMap` renders `last-scan-map-invalid-data` without manufacturing a location or radius.
- **Radius Formatting & Bounds:** `5000` -> `approximately 5 km`; `7500` -> `approximately 7.5 km`. `google.maps.Circle` uses the exact backend `uncertainty_radius_meters` and fits the circle bounds (`circle.getBounds()` -> `map.fitBounds(bounds)`).

---

## 5. Backend Privacy Verification & Radius Calculation

Verified in [geospatial.py](file:///D:/Furrever/backend/app/modules/finder/geospatial.py):
- `generalize_coordinates(raw_lat, raw_lon, device_accuracy_meters)` snaps to a `0.05°` grid (`~5.5 km` latitude), calculates `distance_to_center = haversine_distance_meters(raw_lat, raw_lon, gen_lat, gen_lon)`, adds `max(0.0, device_accuracy_meters)`, and enforces `max(5000, math.ceil(distance_to_center + acc))`.
- The uncertainty circle strictly covers the original finder position plus device accuracy.

---

## 6. Google Maps Marker & Map ID Configuration

- When `VITE_GOOGLE_MAPS_MAP_ID` (or `mapIdOverride`) is configured and `maps.importLibrary` is available, `LastScanMap` passes `mapId` to `google.maps.Map`, calls `await maps.importLibrary("marker")`, and uses `AdvancedMarkerElement`.
- When `VITE_GOOGLE_MAPS_MAP_ID` is unset, `LastScanMap` safely falls back to `google.maps.Marker` without hardcoding `DEMO_MAP_ID`.

---

## 7. Automated Test Results

- **Frontend (`D:\Furrever\frontend-upstream`):**
  - `npx tsc --noEmit`: **Passed** (exit code `0`)
  - `npm test -- --maxWorkers=1`: **16 test files passed, 117 tests passed** (`0` failed, `0` skipped), including [LastScanMap.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/LastScanMap.test.tsx) (10 tests), [ScanHistoryMap.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/ScanHistoryMap.test.tsx) (10 tests), and [mapProviders.test.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.test.ts) (7 tests).
  - `npm run build`: **Passed** (`vite build`, exit code `0`).
- **Backend (`D:\Furrever\backend`):**
  - `pytest tests/unit/test_last_scan_api.py tests/unit/test_geospatial.py tests/unit/test_finder_router.py tests/unit/test_finder_schemas.py -v` -> **23 passed** (`0` failed, `0` skipped).

---

## 8. Real Browser Verification (`http://localhost:8080/dashboard`)

Verified in headless Chromium (Playwright) with an authenticated owner session and ephemeral `Pet` / `Tag` / `ScanEvent` records (cleaned up afterward):
- **Pet A (`MiloLastScanTest`, older `7500m` scan + newer `5000m` scan):** Rendered newest scan `"Latest Indiranagar Area"`, `provider = "Google Maps"`, `47` `.gm-style img` tiles, `hasLeaflet = false`, summary `"MiloLastScanTest · Latest Indiranagar Area · Uncertainty: approximately 5 km"`. Persisted identically across `page.reload()`.
- **Pet B (`BellaDeniedTest`, older granted scan + newer denied scan):** Rendered `"Location not shared for this scan"` with the newest scan timestamp, zero markers/tiles, and never misrepresented Pet B's older scan or Pet A's location.
- **Newly Registered `7500m` Scan Update:** Inserting a newer `7500m` scan (`"Updated Jayanagar Area"`) updated `LastScanMap` to `"Updated Jayanagar Area"` and `"Uncertainty: approximately 7.5 km"`.
- **Raw GPS Leak Check:** `0` raw coordinates or `raw_latitude`/`raw_longitude` fields across `8` intercepted `/last-scan` payloads.

---

## 9. Remaining Blockers & Production Deployment Requirements

- **Remaining Blockers:** None.
- **Production Deployment Requirements:**
  1. Ensure `VITE_GOOGLE_MAPS_BROWSER_API_KEY` is configured with production HTTP referrer restrictions and Maps JavaScript API + billing enabled.
  2. Optionally configure `VITE_GOOGLE_MAPS_MAP_ID` in production if you want `AdvancedMarkerElement` active instead of the classic `Marker` fallback.
