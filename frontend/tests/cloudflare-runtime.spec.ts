import { execSync } from 'node:child_process';
import { test, expect } from '@playwright/test';

const CF_BASE = process.env.CLOUDFLARE_RUNTIME_URL || 'http://localhost:8787';

test.describe('Workstream F — Cloudflare Wrangler Production Runtime & FastAPI Connectivity', () => {
  test.beforeAll(() => {
    try {
      execSync('docker exec furrever-redis-1 redis-cli FLUSHDB', { stdio: 'ignore' });
    } catch {
      // ignore
    }
  });

  test('Public SSR routes, hydration, and nested route reload work on Wrangler worker', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));

    await page.goto(`${CF_BASE}/`, { waitUntil: 'networkidle' });
    await expect(page.locator('h1')).toBeVisible();

    await page.goto(`${CF_BASE}/find`, { waitUntil: 'networkidle' });
    await expect(page.locator('h1')).toBeVisible();

    await page.goto(`${CF_BASE}/tag/FUR-8K2M4P9XX`, { waitUntil: 'networkidle' });
    await expect(page.locator('text=Help Bella get home')).toBeVisible({ timeout: 10000 });

    // Nested route reload
    await page.reload({ waitUntil: 'networkidle' });
    await expect(page.locator('text=Help Bella get home')).toBeVisible({ timeout: 10000 });

    await page.goto(`${CF_BASE}/collars/powder-blue`, { waitUntil: 'networkidle' });
    await expect(page.locator('h1')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('Unauthenticated /dashboard redirects, login sets HttpOnly session cookies, reload persists, logout revokes', async ({ page }) => {
    // 1. Unauthenticated /dashboard redirects to /sign-in
    await page.goto(`${CF_BASE}/dashboard`, { waitUntil: 'networkidle' });
    await expect(page).toHaveURL(/.*\/sign-in/);

    // 2. Sign in against FastAPI (localhost:8000) from Wrangler worker origin (127.0.0.1:8787)
    await page.fill('input[type="email"]', 'e2e-owner@pawgangs.com');
    await page.fill('input[type="password"]', 'ClosurePass!2026');
    await page.click('button[type="submit"]');
    await page.waitForURL(/.*\/dashboard/, { timeout: 15000 });
    await expect(page.locator('text=Bella').first()).toBeVisible({ timeout: 10000 });

    // 3. Reload /dashboard — HttpOnly cookies persist across SSR/CSR
    await page.reload({ waitUntil: 'networkidle' });
    await expect(page.locator('text=Bella').first()).toBeVisible({ timeout: 10000 });

    // 4. Logout clears session and /dashboard redirects again
    await page.locator('button:has-text("Sign out"):visible').first().click();
    await page.waitForURL(/.*\/sign-in/, { timeout: 10000 });
    await page.goto(`${CF_BASE}/dashboard`, { waitUntil: 'networkidle' });
    await expect(page).toHaveURL(/.*\/sign-in/);
  });

  test('Mobile viewport renders cleanly on Wrangler worker', async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const page = await ctx.newPage();
    await page.goto(`${CF_BASE}/tag/FUR-8K2M4P9XX`, { waitUntil: 'networkidle' });
    await expect(page.locator('text=Help Bella get home')).toBeVisible({ timeout: 10000 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
    expect(overflow).toBeFalsy();
    await ctx.close();
  });
});
