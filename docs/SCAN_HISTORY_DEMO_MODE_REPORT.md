# Pawgangs — Safe Demo Mode for Scan History Map Report

**Working directory:** `D:\Furrever`  
**Frontend:** `D:\Furrever\frontend-upstream`  
**Date:** 2026-12-02

## 1. Files Created and Modified

### Created
- [demo-scans.ts](file:///D:/Furrever/frontend-upstream/src/lib/demo-scans.ts): Frontend-only illustrative scan records around Chennai, India (`DEMO_SCAN_EVENTS`, `DEMO_BANNER_TEXT`, `DemoOwnerScanEvent`, `isDemoScan`).
- [SCAN_HISTORY_DEMO_MODE_REPORT.md](file:///D:/Furrever/docs/SCAN_HISTORY_DEMO_MODE_REPORT.md): This report.

### Modified
- [ScanHistoryMap.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/ScanHistoryMap.tsx): Added optional `isDemoMode` prop rendering a clear `DEMO DATA — ILLUSTRATIVE ONLY` badge in the map header when demo records are active.
- [dashboard.tsx](file:///D:/Furrever/frontend-upstream/src/routes/dashboard.tsx): Added `Demo Mode` / `Live Mode` segmented control, `DEMO DATA — ILLUSTRATIVE ONLY` banner, `DEMO` row badges, and automatic Demo/Live switching rules in `ScanHistoryTab`.
- [ScanHistoryMap.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/maps/ScanHistoryMap.test.tsx): Added tests covering Demo Mode default on empty real scans, Live Mode empty state, real scan priority, bidirectional demo row/marker synchronization, 5 km privacy radius, zero browser geolocation usage, and zero API mutations.

## 2. Demo Data Architecture

- [demo-scans.ts](file:///D:/Furrever/frontend-upstream/src/lib/demo-scans.ts) defines 6 fictional `DemoOwnerScanEvent` records (`demo-scan-chennai-01` through `demo-scan-chennai-06`) with:
  - Distinct sample pet names (`Bruno`, `Snowy`, `Milo`, `Koko`, `Luna`, `Simba`)
  - Fictional tag IDs (`DEMO-PG-101` through `DEMO-PG-106`)
  - Explicit `is_demo: true` and `demo_label: "DEMO DATA — ILLUSTRATIVE ONLY"` fields
  - Approximate Chennai area names (`Adyar`, `Besant Nagar`, `Anna Nagar`, `T. Nagar`, `Velachery`, and `Mylapore` with `finder_denied` / `null` coordinates)
  - 5,000 m `uncertainty_radius_meters` on shared-location records

## 3. Demo vs. Live Mode Behaviour

- **Default when real scans exist (`scans.length > 0`):** Displays real scan records (`Live Mode` active); newly loaded real scans reset `modePreference` to `"auto"` so real records always take priority.
- **Default when no real scans exist (`scans.length === 0`):** Displays `DEMO_SCAN_EVENTS` (`Demo Mode` active) with the `DEMO DATA — ILLUSTRATIVE ONLY` banner, map badge, and `DEMO` row pills.
- **Manual switching:** Users can toggle between `Demo Mode` (`scan-mode-demo`) and `Live Mode` (`scan-mode-live`) at any time. Switching to `Live Mode` when `scans.length === 0` displays the genuine `No scans yet` empty state and neutral map preview.
- **Synchronization:** Demo records reuse `ScanHistoryMap` (Google Maps primary + Leaflet/OpenStreetMap fallback) and `selectedScanId` row-to-marker / marker-to-row synchronization identically to real records.

## 4. Privacy Safeguards

- Every demo marker enforces the minimum `5,000`-metre privacy circle via `getPrivacyRadiusMeters()` (`MIN_PRIVACY_RADIUS_METERS = 5000`).
- Demo mode uses fictional generalized coordinates around Chennai and never requests `navigator.geolocation` or uses the user's current location.
- Existing backend geolocation privacy protections and API contracts remain completely untouched.

## 5. Backend & Database Mutation Confirmation

- Zero backend files, API endpoints, database schemas, Alembic migrations, Docker configs, or environment files were modified.
- No PostgreSQL rows or API mutation calls (`POST`/`PUT`/`PATCH`/`DELETE`) are executed by Demo Mode.

## 6. Verification Results

Executed from `D:\Furrever\frontend-upstream` after final edits:
- `npx tsc --noEmit`: Passed (exit code `0`).
- `npm test -- --maxWorkers=1`: **10 test files passed, 76 tests passed** (`ScanHistoryMap.test.tsx`: 10/10 passed; `LastScanMap.test.tsx`: 5/5 passed).
- `npm run build`: Passed (`vite build`, exit code `0`).

## 7. Remaining Limitations

- Demo Mode state is intentionally kept in component memory (non-persistent across full page reloads), resetting automatically based on live scan availability.
- External map tiles (Google Maps or OpenStreetMap fallback) still require browser network connectivity in live usage; automated tests mock external map providers.
