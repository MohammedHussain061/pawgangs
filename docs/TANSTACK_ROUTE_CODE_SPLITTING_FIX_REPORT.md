# Pawgangs — TanStack Router Code-Splitting Fix Report

**Date:** 2026-12-06
**Repository:** `D:\Furrever`
**Frontend:** `D:\Furrever\frontend-upstream`
**Branch:** `auth-checkout`

## 1. Root Cause

`src/routes/sign-in.tsx` previously exported `SignInPage` as a named export alongside `Route = createFileRoute("/sign-in")(...)` so unit tests could import and render `SignInPage`. TanStack Router's Vite code-splitting plugin flagged `SignInPage` with:

```text
[tanstack-router] These exports from src/routes/sign-in.tsx will not be code-split and will increase your bundle size:
- SignInPage
```

## 2. Component Relocation & Files Modified

- **[SignInPage.tsx](file:///D:/Furrever/frontend-upstream/src/components/auth/SignInPage.tsx)** *(created)*: Relocated the `SignInPage` component and its helpers here, reading route search parameters via `useSearch({ from: "/sign-in" })` from `@tanstack/react-router` (zero circular dependency with `src/routes/sign-in.tsx`).
- **[sign-in.tsx](file:///D:/Furrever/frontend-upstream/src/routes/sign-in.tsx)**: Now imports `SignInPage` from `@/components/auth/SignInPage` and exports only `Route`.
- **[sign-in.verify.test.tsx](file:///D:/Furrever/frontend-upstream/src/test/sign-in.verify.test.tsx)** & **[sign-in.reset-privacy.test.tsx](file:///D:/Furrever/frontend-upstream/src/test/sign-in.reset-privacy.test.tsx)**: Updated imports to `@/components/auth/SignInPage` and mocked `useSearch: () => mockSearch`.

## 3. Verification Results

Executed in `D:\Furrever\frontend-upstream` after all edits:
- `npx tsc --noEmit`: **PASS** (exit code `0`)
- `npm test -- --maxWorkers=1`: **PASS** — **19 test files passed, 126 tests passed, 0 failed, 0 skipped** (`43.92s`)
- `npm run build`: **PASS** (`vite build` + Nitro build, exit code `0`, `1.41s`)
- **TanStack Router warning check:** Confirmed `0` occurrences of `[tanstack-router]` / `SignInPage` code-splitting warnings and no new route-export warnings (`sign-in-DbKrJGhe.mjs` was emitted as a dedicated route chunk).
- **Remaining unrelated warnings:**
  - Vitest config warning (`__dirname` in `vitest.config.ts:14:32` with `configLoader: 'native'`).
  - Vite/Nitro build warnings (`chunkSizeWarningLimit` and `inlineDynamicImports option is ignored because the codeSplitting option is specified`).
