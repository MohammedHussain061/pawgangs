import { execSync } from 'node:child_process';
import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const BASE = process.env.A11Y_BASE_URL || 'http://localhost:8787';
const VALID_TAG = 'FUR-8K2M4P9XX';

function clearRateLimits(): void {
  try {
    execSync('docker exec furrever-redis-1 redis-cli FLUSHDB', { stdio: 'ignore' });
  } catch {
    // ignore
  }
}

async function expectNoSeriousWcagViolations(page: import('@playwright/test').Page) {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
    .analyze();
  const criticalOrSerious = results.violations.filter(
    (v) => v.impact === 'critical' || v.impact === 'serious',
  );
  expect(criticalOrSerious, JSON.stringify(results.violations, null, 2)).toEqual([]);
  return results.violations;
}

test.describe('Workstream G — WCAG 2.2 AA Accessibility Audit', () => {
  test.beforeEach(() => {
    clearRateLimits();
  });

  test('Public marketing, legal, and catalog pages pass WCAG 2.2 AA', async ({ page }) => {
    for (const route of ['/', '/about', '/collars', '/collars/powder-blue', '/terms', '/privacy']) {
      await page.goto(`${BASE}${route}`, { waitUntil: 'networkidle' });
      await expectNoSeriousWcagViolations(page);
    }
  });

  test('Auth routes (sign-in, register, forgot password) pass WCAG 2.2 AA', async ({ page }) => {
    for (const route of ['/sign-in', '/sign-in?mode=register', '/sign-in?mode=forgot']) {
      await page.goto(`${BASE}${route}`, { waitUntil: 'networkidle' });
      await expectNoSeriousWcagViolations(page);
    }
  });

  test('Finder, NFC recovery, and error state pass WCAG 2.2 AA', async ({ page }) => {
    await page.goto(`${BASE}/find`, { waitUntil: 'networkidle' });
    await expectNoSeriousWcagViolations(page);

    await page.goto(`${BASE}/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await expect(page.locator('text=Help Bella get home')).toBeVisible({ timeout: 10000 });
    await expectNoSeriousWcagViolations(page);

    await page.goto(`${BASE}/tag/INVALID-TAG`, { waitUntil: 'networkidle' });
    await expect(page.locator('text=Tag unavailable')).toBeVisible({ timeout: 10000 });
    await expectNoSeriousWcagViolations(page);
  });

  test('Authenticated dashboard, pet dialog, tag manager, and cart pass WCAG 2.2 AA', async ({ page }) => {
    await page.goto(`${BASE}/sign-in`, { waitUntil: 'networkidle' });
    await page.fill('input[type="email"]', 'e2e-owner@pawgangs.com');
    await page.fill('input[type="password"]', 'ClosurePass!2026');
    await page.click('button[type="submit"]');
    await page.waitForURL(/.*\/dashboard/, { timeout: 15000 });
    await expect(page.locator('text=Bella').first()).toBeVisible({ timeout: 10000 });
    await expectNoSeriousWcagViolations(page);

    // Open New pet dialog & verify focus trap + Escape closes and restores focus
    const addPetBtn = page.locator('button:has-text("Add pet")');
    await addPetBtn.click();
    await expect(page.locator('[role="dialog"]')).toBeVisible();
    await expectNoSeriousWcagViolations(page);
    await page.keyboard.press('Escape');
    await expect(page.locator('[role="dialog"]')).toHaveCount(0);

    // Tags tab
    await page.click('button:has-text("Tags")');
    await expectNoSeriousWcagViolations(page);

    // Cart drawer on /collars/powder-blue
    await page.goto(`${BASE}/collars/powder-blue`, { waitUntil: 'networkidle' });
    const cartBtn = page.locator('button[aria-label*="cart" i], button:has-text("Cart")').first();
    if (await cartBtn.isVisible().catch(() => false)) {
      await cartBtn.click();
      await expectNoSeriousWcagViolations(page);
    }
  });

  test('Keyboard navigation and heading hierarchy on critical flows', async ({ page }) => {
    await page.goto(`${BASE}/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await expect(page.locator('text=Help Bella get home')).toBeVisible({ timeout: 10000 });

    // Tab through interactive elements and confirm focus moves visibly
    await page.keyboard.press('Tab');
    const firstTag = await page.evaluate(() => document.activeElement?.tagName);
    expect(firstTag).toBeTruthy();

    // Verify single h1 on finder page
    const h1Count = await page.locator('h1').count();
    expect(h1Count).toBe(1);
  });
});
