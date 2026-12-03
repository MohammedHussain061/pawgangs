# Pawgangs — Google Maps Implementation Report

**Project:** Pawgangs (internal identifiers: Furrever / Furever)  
**Branch:** `auth-checkout`  
**Target Frontend:** `D:\Furrever\frontend-upstream`

## 1. Summary

Implemented privacy-safe last-scan location display on the Pawgangs owner dashboard using **Google Maps JavaScript API only** (`roadmap` 2D view). No Street View, Satellite, 3D/tilt, Places, Geocoding, Directions, or third-party mapping providers are used.

## 2. Files Created & Modified

### Created
- [LastScanMap.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/LastScanMap.tsx):
  - Loads the Google Maps JavaScript API (`https://maps.googleapis.com/maps/api/js?key=...&v=weekly`) lazily with singleton script management and `gm_authFailure` / script-error handling.
  - Enforces strict 2D Roadmap rendering (`mapTypeId: "roadmap"`, `mapTypeControl: false`, `streetViewControl: false`, `rotateControl: false`, `tilt: 0`).
  - Places a `google.maps.Marker` at `generalized_latitude` / `generalized_longitude` and a `google.maps.Circle` with `Math.max(uncertainty_radius_meters ?? 5000, 5000)` metres, centering and fitting bounds to the 5 km privacy zone.
  - Implements loading, unavailable-location, and API-error / missing-key states with `coarse_area` text fallback.
  - Uses responsive container sizing (`w-full`, `h-48 sm:h-56`).
- [LastScanMap.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/LastScanMap.test.tsx):
  - 5 Vitest + React Testing Library unit/component tests covering 2D Roadmap options, marker coordinates, 5,000 m circle, minimum 5,000 m enforcement, unavailable-location state, missing API key error fallback, loading state, and responsive classes.
- [maps.ts](file:///D:/Furrever/frontend-upstream/src/lib/api/maps.ts):
  - Exports `FrontendMapsConfig`, `getMapsConfig()` (`GET /api/v1/config/maps`), and `resolveGoogleMapsBrowserKey()`.
- [.env.example](file:///D:/Furrever/frontend-upstream/.env.example):
  - Documents `VITE_GOOGLE_MAPS_BROWSER_API_KEY=` placeholder without any committed secret.

### Modified
- [index.ts](file:///D:/Furrever/frontend-upstream/src/lib/api/index.ts): Re-exports `./maps`.
- [dashboard.tsx](file:///D:/Furrever/frontend-upstream/src/routes/dashboard.tsx):
  - `PetCard` now fetches `getPetLastScan(pet.id)` and renders `<LastScanMap />`.
  - `ScanHistoryTab` now allows expanding `<LastScanMap />` on scan rows that contain generalized coordinates (`View map` / `Hide map`).

## 3. Privacy & Security Guarantees

1. **No Raw GPS Exposure:** Backend `get_pet_last_scan_detail` ([services.py](file:///D:/Furrever/backend/app/modules/pets/services.py#L316-L368)) and finder scan storage ([geospatial.py](file:///D:/Furrever/backend/app/modules/finder/geospatial.py#L20)) enforce `MIN_UNCERTAINTY_RADIUS_METERS = 5000` and return only `generalized_latitude`, `generalized_longitude`, `uncertainty_radius_meters`, and `coarse_area`.
2. **Minimum 5,000 m Privacy Circle:** `LastScanMap` enforces a minimum radius of `5000` metres even if a smaller value were passed.
3. **No Hardcoded Keys or Committed Secrets:** Key resolution checks `import.meta.env.VITE_GOOGLE_MAPS_BROWSER_API_KEY` first, then falls back to `GET /api/v1/config/maps` (`settings.GOOGLE_MAPS_BROWSER_API_KEY` from [config_router.py](file:///D:/Furrever/backend/app/api/v1/config_router.py#L21-L32)). No `.env` file with secrets was created or committed.

## 4. Configuration Instructions

For Google Cloud project `furever-maps-515112` and browser key `pawgangs-web-maps-key` (restricted to **Maps JavaScript API** + allowed HTTP referrers):

- **Frontend local dev:** Create `D:\Furrever\frontend-upstream\.env.local` (Git-ignored by `*.local`) and set:
  ```env
  VITE_GOOGLE_MAPS_BROWSER_API_KEY=<your-restricted-browser-key>
  ```
- **Backend / server-provided fallback:** Set `GOOGLE_MAPS_BROWSER_API_KEY=<your-restricted-browser-key>` in the backend environment so `GET /api/v1/config/maps` serves it.

## 5. Verification Results

Executed in `D:\Furrever\frontend-upstream` after final edits:
- `npx tsc --noEmit`: Passed (exit code 0).
- `npm run test -- --maxWorkers=1`: **9 test files passed, 66 tests passed** (including all 5 tests in `src/components/maps/LastScanMap.test.tsx`).
- `npm run build`: Passed (`vite build`, exit code 0).
