# Pawgangs — Google Maps Real-Data Integration & Privacy Audit

**Date:** 2026-12-04  
**Branch:** `auth-checkout`  
**Frontend:** `D:\Furrever\frontend-upstream`  
**Backend:** `D:\Furrever\backend`

---

## 1. Real-Data Backend API Verification (`GET /api/v1/scans`)

Verified against the live local API (`http://localhost:8000/api/v1/scans?limit=10`) using an authenticated owner session with 3 persisted `ScanEvent` records (2 `gps` + `granted` scans and 1 `none` + `denied` scan, all cleaned up after verification):

- **HTTP Status:** `200 OK`
- **Returned Count:** `3`
- **Actual Response Fields (`OwnerScanEventResponse`):**
  `["coarse_area", "created_at", "generalized_latitude", "generalized_longitude", "id", "location_consent_status", "location_provenance", "pet_id", "pet_name", "tag_id", "uncertainty_radius_meters"]`
- **Verified Values:**
  - `consents`: `["denied", "granted", "granted"]`
  - `radii`: `[null, 5000, 5000]`
  - `has_null_coords_for_denied`: `true` (`generalized_latitude: null`, `generalized_longitude: null` when consent is denied).

---

## 2. Live Browser Real-Data & Mode Verification (`http://localhost:8080/dashboard`)

Verified in headless Chromium (Playwright) against the live Vite dev server (`http://localhost:8080/dashboard` → **Scan History**):
- **Live Data Mode (with real backend scans):**
  - `providerBadge`: `"Google Maps"`
  - `demoBadge`: `false` (no Demo Mode badge shown when live scans exist)
  - `hasGmStyle`: `true` (Google Maps rendered)
  - `hasLeaflet`: `false`
  - `headingText`: `"2 locations shared"` (correctly plots the 2 granted scans and excludes the 1 denied scan without inventing coordinates)
  - Real pet name (`MiloRealTest`) and coarse area (`Central Area (approx. 5 km area)`) rendered in the scan history list.
- **Demo Mode & Fallbacks:**
  - Verified in [ScanHistoryMap.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/ScanHistoryMap.test.tsx) and browser checks: Demo Mode renders illustrative demo markers on Google Maps when enabled or when live scans are empty; Leaflet/OpenStreetMap activates only when the Google Maps key is missing or loading fails.

---

## 3. Privacy Audit Findings

- **Server-Side Coordinate Generalization ([geospatial.py](file:///D:/Furrever/backend/app/modules/finder/geospatial.py)):**
  - `generalize_coordinates(raw_lat, raw_lon, device_accuracy_meters)` snaps coordinates to a `0.05` degree grid (`~5.5 km` latitude), calculates `distance_to_center + max(0.0, device_accuracy_meters)` via Haversine distance, and enforces `uncertainty_radius = max(MIN_UNCERTAINTY_RADIUS_METERS, calculated_radius)` where `MIN_UNCERTAINTY_RADIUS_METERS = 5000`.
  - Raw finder GPS coordinates are never stored in `ScanEvent` ([models.py](file:///D:/Furrever/backend/app/modules/finder/models.py)) and never returned in `OwnerScanEventResponse` ([schemas.py](file:///D:/Furrever/backend/app/modules/finder/schemas.py)) or `PetLastScanDetailResponse` ([pets/services.py](file:///D:/Furrever/backend/app/modules/pets/services.py)).
  - Finder identity, phone number, email, and raw IP address are never exposed (`ip_hash` and `user_agent_hash` are keyed HMACs and are omitted from owner responses).
- **Frontend Privacy Enforcement ([scanMapUtils.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/scanMapUtils.ts)):**
  - `extractEligibleScanMarkers()` and `getPrivacyRadiusMeters()` enforce `MIN_PRIVACY_RADIUS_METERS = 5000` (`Math.max(radius, 5000)`), validate finite coordinates (`isValidCoordinatePair`), and never invent coordinates for denied/unavailable scans.

---

## 4. Regression Test Results

- **Backend (`D:\Furrever\backend`):**
  - `pytest tests/unit/test_geospatial.py tests/unit/test_finder_router.py tests/unit/test_finder_schemas.py -v` -> **19 passed** (`0` failed, `0` skipped), including mathematical property tests confirming the `>= 5000m` uncertainty circle strictly covers raw positions and denied scans never expose coordinates.
- **Frontend (`D:\Furrever\frontend-upstream`, verified on unchanged current code):**
  - `npx tsc --noEmit`: **Passed**
  - `npm test -- --maxWorkers=1`: **16 test files passed, 112 tests passed** (`0` failed, `0` skipped)
  - `npm run build`: **Passed** (`vite build`)

---

## 5. Remaining Risks

- **Google Cloud Console Referrer/Billing Configuration:** Live Google Maps rendering in any additional environments (staging/production or non-`8080` local ports) requires those exact origins to be permitted in the `VITE_GOOGLE_MAPS_BROWSER_API_KEY` HTTP referrer restrictions with **Maps JavaScript API** enabled and billing active.
- **Database & Production Safety:** No database schemas, migrations, or production settings were modified during this audit; all ephemeral verification records were deleted after testing.
