# Pawgangs — Production-Ready Scan History Map Report

**Working directory:** `D:\Furrever`  
**Frontend:** `D:\Furrever\frontend-upstream`  
**Date:** 2026-12-02

## 1. Existing Implementation Discovered

- [dashboard.tsx](file:///D:/Furrever/frontend-upstream/src/routes/dashboard.tsx) had no remaining static SVG road-line illustration; `ScanHistoryTab` fetched `listOwnerScans({ limit: 50 })` (`OwnerScanEvent[]`) and previously only offered per-row `<LastScanMap />` expansion.
- [LastScanMap.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/LastScanMap.tsx) already implemented single-pet Google Maps JavaScript API rendering (`roadmap` 2D, 5,000 m privacy circle) for `PetCard` (`getPetLastScan`).
- [maps.ts](file:///D:/Furrever/frontend-upstream/src/lib/api/maps.ts) already provided `getMapsConfig()` (`/api/v1/config/maps`) and `resolveGoogleMapsBrowserKey()`.
- `leaflet` was not yet installed in [package.json](file:///D:/Furrever/frontend-upstream/package.json).

## 2. Architecture & Provider Selection

- Extracted shared coordinate validation, privacy radius enforcement, and lazy map provider loaders into:
  - [scanMapUtils.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/scanMapUtils.ts)
  - [mapProviders.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.ts)
- Implemented [ScanHistoryMap.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/ScanHistoryMap.tsx) with dual-provider support:
  1. **Primary provider:** Google Maps JavaScript API (`mapTypeId: "roadmap"`, `mapTypeControl: false`, `streetViewControl: false`, `rotateControl: false`, `tilt: 0`).
  2. **Fallback provider:** Leaflet (`leaflet` + OpenStreetMap tiles `https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png`), lazy-loaded dynamically only when needed.
  3. **Error state:** If both providers fail, renders a non-crashing error card (`scan-history-map-error`) instead of an infinite loader.

## 3. Google Maps Configuration & Leaflet Fallback Behavior

- `resolveGoogleMapsBrowserKey()` checks `VITE_GOOGLE_MAPS_BROWSER_API_KEY` first, then falls back to `GET /api/v1/config/maps` (`maps_browser_key`).
- When the key is absent, `ScanHistoryMap` immediately initializes Leaflet + OpenStreetMap.
- When the key is present but the Google Maps script fails to load or `window.gm_authFailure` fires, `ScanHistoryMap` catches the failure and automatically falls back to Leaflet + OpenStreetMap.

## 4. Scan Response Fields Used

Uses real `OwnerScanEvent` fields from `listOwnerScans`:
- `id` (stable selection key)
- `pet_id`, `pet_name`
- `tag_id`
- `generalized_latitude`, `generalized_longitude`
- `uncertainty_radius_meters`
- `coarse_area`
- `location_provenance`
- `created_at` (formatted via `toLocaleDateString()` in rows and `toLocaleString()` in the selected map detail bar)

Invalid, `NaN`, out-of-range (`|lat| > 90` or `|lng| > 180`), or missing/partial coordinates are filtered out safely via `isValidCoordinatePair()`.

## 5. Privacy Protections Preserved

- Only backend-generalized coordinates (`generalized_latitude`, `generalized_longitude`) are ever read or plotted; no raw GPS endpoints or frontend precision-enhancement logic were added.
- `getPrivacyRadiusMeters()` enforces `MIN_PRIVACY_RADIUS_METERS = 5000` (5 km) even if a smaller value is supplied.
- Every marker renders with its 5,000 m privacy circle (`google.maps.Circle` / `L.circle`).

## 6. Row-to-Marker Synchronization & Bounds

- `ScanHistoryTab` maintains `selectedScanId` using stable `scan.id` values and passes `selectedScanId` + `setSelectedScanId` to `ScanHistoryMap` without extra API calls.
- Clicking a scan row highlights the row (`aria-selected="true"`) and updates the corresponding marker/circle highlight styling + selected scan detail bar.
- Clicking a map marker invokes `onSelectScan(scan.id)` and highlights the corresponding scan row.
- Single eligible scan centers at zoom `12` (or fits its 5 km circle bounds) without excessive zoom; multiple eligible scans fit bounds to include all markers.

## 7. Empty-State Behavior

- `scans.length === 0`: preserves **No scans yet** and renders a neutral map preview (`scan-history-map-empty`) explaining that scan locations appear once a finder scans a tag and shares location.
- `scans.length > 0` with zero valid coordinates: renders scan history rows normally and displays a neutral unavailable-location card (`scan-history-map-no-coords`) with zero invented pins.

## 8. Files Created, Modified, and Deleted

### Created
- [scanMapUtils.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/scanMapUtils.ts)
- [mapProviders.ts](file:///D:/Furrever/frontend-upstream/src/components/maps/mapProviders.ts)
- [ScanHistoryMap.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/ScanHistoryMap.tsx)
- [ScanHistoryMap.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/ScanHistoryMap.test.tsx)
- [SCAN_HISTORY_INTERACTIVE_MAP_REPORT.md](file:///D:/Furrever/docs/SCAN_HISTORY_INTERACTIVE_MAP_REPORT.md)

### Modified
- [package.json](file:///D:/Furrever/frontend-upstream/package.json) & [package-lock.json](file:///D:/Furrever/frontend-upstream/package-lock.json) (`leaflet`, `@types/leaflet`)
- [LastScanMap.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/LastScanMap.tsx) (reuses shared `mapProviders.ts` and `scanMapUtils.ts`)
- [dashboard.tsx](file:///D:/Furrever/frontend-upstream/src/routes/dashboard.tsx) (`ScanHistoryTab` wired with `ScanHistoryMap` and bidirectional row-to-marker selection)

### Deleted
- None.

## 9. Verification Results

Executed from `D:\Furrever\frontend-upstream` after final edits:
- `npx tsc --noEmit`: Passed (exit code `0`).
- `npm test -- --maxWorkers=1`: **10 test files passed, 75 tests passed** (`ScanHistoryMap.test.tsx`: 9/9 passed; `LastScanMap.test.tsx`: 5/5 passed).
- `npm run build`: Passed (`vite build`, exit code `0`).

## 10. Remaining Limitations

- Leaflet fallback tiles load from `https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png`, which requires browser network access to OpenStreetMap when Google Maps is unavailable.
- Automated tests mock Google Maps and Leaflet providers rather than hitting live external map tile servers.
