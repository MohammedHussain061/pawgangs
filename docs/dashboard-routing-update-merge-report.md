# Pawgangs — Safe Dashboard Routing Update Merge Report

**Date:** 2026-12-05  
**Branch:** `auth-checkout`  
**Active Frontend:** `D:\Furrever\frontend-upstream`  
**Archive:** `pawgangs-dashboard-routing-update.zip`

---

## 1. Archive Audit & Current-Project Baseline

- **Backup Created:** Full copy of `D:\Furrever\frontend-upstream\src` saved to `C:\Users\Rida\AppData\Local\Temp\pawgangs-frontend-backup-20261205`.
- **Archive Contents:** 24 files introducing a persistent `/dashboard` sidebar layout route (`routes/dashboard.tsx`) and 8 child routes (`/dashboard`, `/dashboard/pets`, `/dashboard/tags`, `/dashboard/orders`, `/dashboard/scans`, `/dashboard/notifications`, `/dashboard/settings`, `/dashboard/profile`).
- **Baseline Preserved:** Existing Google Maps (`ScanHistoryMap`, `LastScanMap`, `mapProviders`, `scanMapUtils`), My Orders (`MyOrdersPanel.tsx`), guest + authenticated order details (`orders.$orderId.tsx`), international checkout (`checkout.tsx`), and all backend/DB code.

---

## 2. Files Added, Modified & Intentionally Not Copied

### Added (New Routes & Dashboard Views)
- `src/routes/dashboard.index.tsx` (with legacy `#pets`/`#tags`/`#orders`/`#scans`/`#notifications`/`#settings`/`#profile` hash redirects)
- `src/routes/dashboard.pets.tsx`
- `src/routes/dashboard.tags.tsx`
- `src/routes/dashboard.orders.tsx` (renders existing `MyOrdersPanel`, not archive's `OrdersView`)
- `src/routes/dashboard.scans.tsx`
- `src/routes/dashboard.notifications.tsx`
- `src/routes/dashboard.settings.tsx`
- `src/routes/dashboard.profile.tsx`
- `src/components/dashboard/use-dashboard-user.ts`
- `src/components/dashboard/OverviewView.tsx`
- `src/components/dashboard/MyPetsView.tsx`
- `src/components/dashboard/PetCard.tsx`
- `src/components/dashboard/PetFormDialog.tsx`
- `src/components/dashboard/ScanHistoryView.tsx`
- `src/components/dashboard/NotificationsView.tsx`
- `src/components/dashboard/TagsView.tsx`
- `src/components/dashboard/ProfileView.tsx`
- `src/components/dashboard/SettingsView.tsx`

### Modified
- `src/routes/dashboard.tsx` — converted to TanStack Router layout route with persistent desktop sidebar, mobile navigation + mobile `Sign out` button, auth guard (`getCurrentUser()` -> `/sign-in`), and compatibility re-export `ScanHistoryTab`.
- `src/components/dashboard/TagManagerPanel.tsx` — made `onGoToSettings` optional (defaults to `<Link to="/dashboard/settings">` when omitted).
- `src/routeTree.gen.ts` — regenerated via `@tanstack/router-plugin` during `npm run build`.
- `src/test/app-routing.test.tsx` — updated with route resolution assertions for all 8 dashboard routes + `/orders/$orderId`.

### Intentionally Not Copied (Regressions Avoided)
- **Archive `components/dashboard/OrdersView.tsx`:** Omitted server-side strict `AND` filtering, `Order date` (`[local midnight, next local midnight)`), pagination, and reorder; kept our existing [MyOrdersPanel.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.tsx).
- **Archive `routes/orders.$orderId.tsx`:** Redirected unauthenticated guests to `/sign-in` and dropped guest order token/cookie support, tax-inclusive Order Summary, item icon centering, and live tracking; kept our existing [orders.$orderId.tsx](file:///D:/Furrever/frontend-upstream/src/routes/orders.$orderId.tsx) untouched.
- **Archive `routeTree.gen.ts`:** Never copied blindly; regenerated cleanly via `npm run build`.

---

## 3. Regressions Found in the Archive & Fixes Applied During Merge

1. **Missing Google Maps in `ScanHistoryView.tsx`:** Replaced archive's plain list with our full `ScanHistoryMap` + Demo/Live Mode toggle + bidirectional marker/row selection + error/retry state + `scan-row-${id}` / `aria-selected` accessibility attributes.
2. **Missing `LastScanMap`, Edit, and Delete in `PetCard.tsx` & `MyPetsView.tsx`:** Restored `LastScanMap` (with strict `>= 5000m` privacy radius, denied-consent timestamp, and retry), wired `Edit profile` to `PetFormDialog` (`updatePet` + `uploadPetPhoto`), wired `Delete` to `deletePet`, and added `loadPets()` + `PETS_QUERY_KEY` query invalidation after saves/deletes.
3. **Silent API Failure States:** Added explicit error + Retry UI to `OverviewView.tsx`, `MyPetsView.tsx`, `ScanHistoryView.tsx`, and `NotificationsView.tsx` so failed API requests never masquerade as empty states.
4. **Missing Mobile Sign-Out:** Added an accessible `Sign out` button to the mobile header in `routes/dashboard.tsx`.

---

## 4. Backend & Database Changes

- **None.** Zero changes to `D:\Furrever\backend`, `D:\Furrever\frontend`, database schemas, Alembic migrations, Docker config, or `.env*` files.

---

## 5. Tests & Build Results (`D:\Furrever\frontend-upstream`)

- `npx tsc --noEmit`: **Passed** (exit code `0`)
- `npm test -- --maxWorkers=1`: **16 test files passed, 118 tests passed** (`0` failed, `0` skipped), including:
  - `src/test/app-routing.test.tsx` (2 tests: `/` + all 8 `/dashboard/*` routes + `/orders/$orderId`)
  - `src/components/maps/ScanHistoryMap.test.tsx` (10 tests)
  - `src/components/maps/LastScanMap.test.tsx` (10 tests)
  - `src/components/maps/mapProviders.test.ts` (7 tests)
  - `src/components/dashboard/MyOrdersPanel.test.tsx` (6 tests)
  - `src/test/order-status.test.tsx` (10 tests)
  - `src/components/dashboard/TagManagerPanel.test.tsx` (3 tests)
- `npm run build`: **Passed** (`vite build`, regenerated `routeTree.gen.ts`).

---

## 6. Browser Verification (`http://localhost:8080/`)

Executed in headless Chromium (Playwright) against the running `vite dev` server (`http://localhost:8080/`). Because Docker Desktop was stopped during this step, `/api/v1/**` responses were fulfilled via Playwright route interception while Vite, TanStack Router, and Google Maps JS API ran live:
- **Overview & Sidebar Navigation:** `/dashboard` rendered (`Welcome back, owner.`), and clicking each sidebar link navigated cleanly to `/dashboard/pets`, `/dashboard/tags`, `/dashboard/orders`, `/dashboard/scans`, `/dashboard/notifications`, `/dashboard/settings`, and `/dashboard/profile` with `aria-current="page"`.
- **Child Route Refresh & Google Maps:** Direct navigation + `page.reload()` on `/dashboard/scans` rendered `Google Maps` (`.gm-style` active, `.leaflet-container` absent).
- **LastScanMap & Pet Edit:** `/dashboard/pets` rendered `LastScanMap` with `Google Maps` (`.gm-style` active); editing a pet via `PetFormDialog` saved and updated the UI (`MiloMergeEdited`).
- **My Orders:** `/dashboard/orders` rendered `#filter-order-status`, `#filter-payment-status`, and `#filter-order-date`.
- **Mobile Navigation & Sign Out:** At `375x812`, mobile `Sign out` button was visible and navigated to `/sign-in` on click.

---

## 7. Remaining Limitations

- Full live-Docker browser sign-in/logout redirect verification was not re-run because Docker Desktop was stopped during the final browser pass (verified in unit/router tests and Playwright route-intercepted browser flow).
