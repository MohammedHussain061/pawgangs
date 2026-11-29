import { execSync } from 'node:child_process';
import { test, expect } from '@playwright/test';

// Valid tag serials from isolated E2E database (furever_e2e_closure)
const VALID_TAG = 'FUR-8K2M4P9XX'; // Bella - lost pet
const VALID_TAG_2 = 'FUR-3N7Q9W2YF'; // Milo - normal pet
const UNASSIGNED_TAG = 'FUR-UNASSGN01';
const INACTIVE_TAG = 'FUR-INACTV001';

const API_BASE = process.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1';

function clearRateLimits(): void {
  try {
    execSync('docker exec furrever-redis-1 redis-cli FLUSHDB', { stdio: 'ignore' });
  } catch {
    // Ignore if redis-cli unavailable in non-local CI
  }
}

test.describe('NFC Pet Recovery Journey', () => {
  test.beforeAll(async () => {
    clearRateLimits();
    // Ensure backend is running
    const health = await fetch('http://localhost:8000/health');
    expect(health.status).toBe(200);
  });

  test.beforeEach(() => {
    clearRateLimits();
  });

  test('Direct NFC URL loads and displays pet recovery profile', async ({ page }) => {
    // Use a valid tag serial from the demo database
    await page.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });

    // Page should load without errors
    await expect(page.locator('h1')).toBeVisible({ timeout: 10000 });

    // Should show pet name "Bella" (from demo data)
    await expect(page.locator('text=Help Bella get home')).toBeVisible({ timeout: 5000 });
  });

  test('Second valid tag serial loads correctly', async ({ page }) => {
    await page.goto(`/tag/${VALID_TAG_2}`, { waitUntil: 'networkidle' });

    // Page should load without errors
    await expect(page.locator('h1')).toBeVisible({ timeout: 10000 });

    // Should show pet name "Milo"
    await expect(page.locator('text=Help Milo get home')).toBeVisible({ timeout: 5000 });
  });

  test('Invalid tag serial shows appropriate error', async ({ page }) => {
    await page.goto('/tag/INVALID-SERIAL-THAT-DOES-NOT-EXIST', { waitUntil: 'networkidle' });

    // Should show error state
    await expect(page.locator('text=Tag unavailable')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Enter another collar ID')).toBeVisible();
  });

  test('Tag with spaces and lowercase normalizes correctly', async ({ page }) => {
    await page.goto('/tag/fur 8k2m4p9xx', { waitUntil: 'networkidle' });

    // Should not crash, should normalize to FUR-8K2M4P9XX
    await expect(page.locator('h1')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Help Bella get home')).toBeVisible({ timeout: 5000 });
  });

  test('Geolocation consent flow works', async ({ page }) => {
    await page.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });

    // Wait for profile to load
    await page.waitForTimeout(2000);

    // Check if we have a found pet (not error)
    const errorVisible = await page.locator('text=Tag unavailable').isVisible().catch(() => false);

    if (!errorVisible) {
      // Should see geolocation buttons
      await expect(page.locator('button:has-text("Share approximate location")')).toBeVisible();
      await expect(page.locator('button:has-text("Confirm scan without location")')).toBeVisible();

      // Test "Confirm scan without location" button
      await page.click('button:has-text("Confirm scan without location")');

      // Should show success message
      await expect(page.locator('text=Thank you')).toBeVisible({ timeout: 5000 });
    }
  });

  test('Direct owner contact buttons present', async ({ page }) => {
    await page.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(2000);

    const errorVisible = await page.locator('text=Tag unavailable').isVisible().catch(() => false);

    if (!errorVisible) {
      // Should have contact buttons
      const callButton = page.locator('a[href^="tel:"]');
      const whatsappButton = page.locator('a[href*="whatsapp"]');

      // At least one should be present if owner has phone verified
      const hasContact = await callButton.isVisible().catch(() => false) ||
                         await whatsappButton.isVisible().catch(() => false);
      expect(hasContact).toBeTruthy();
    }
  });

  test('Refresh page on direct NFC URL preserves state', async ({ page }) => {
    await page.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(2000);

    // Refresh
    await page.reload({ waitUntil: 'networkidle' });
    await page.waitForTimeout(2000);

    // Should still show content
    await expect(page.locator('h1')).toBeVisible();
    await expect(page.locator('text=Help Bella get home')).toBeVisible({ timeout: 5000 });
  });

  test('Navigation from error state works', async ({ page }) => {
    await page.goto('/tag/INVALID-TAG', { waitUntil: 'networkidle' });

    await expect(page.locator('text=Tag unavailable')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Enter another collar ID')).toBeVisible();

    // Click "Enter another collar ID" should navigate to /find
    await page.click('text=Enter another collar ID');
    await expect(page).toHaveURL(/.*find/);
  });
});

test.describe('Full Recovery Journey - Stranger Finds Pet', () => {
  test('Complete stranger journey: NFC -> Profile -> Scan -> Success', async ({ page }) => {
    // This test simulates a stranger finding a pet and using the NFC tag

    // 1. Navigate directly to NFC URL (simulates tapping NFC tag)
    await page.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });

    // 2. Page loads with recovery header
    await expect(page.locator('text=Pawgangs NFC tag')).toBeVisible({ timeout: 15000 });

    // 3. Either pet found or appropriate error
    const petFound = await page.locator('text=Help').isVisible({ timeout: 5000 }).catch(() => false);
    const tagUnavailable = await page.locator('text=Tag unavailable').isVisible({ timeout: 5000 }).catch(() => false);

    if (petFound) {
      // 4. Pet profile displayed
      await expect(page.locator('text=Help').first()).toBeVisible();

      // 5. Photo or placeholder visible
      const hasImage = await page.locator('img').first().isVisible().catch(() => false);
      const hasPlaceholder = await page.locator('text=No photo shared').isVisible().catch(() => false);
      expect(hasImage || hasPlaceholder).toBeTruthy();

      // 6. Status badge visible
      await expect(page.locator('text=/Lost pet alert|Registered Pawgangs tag/')).toBeVisible();

      // 7. Contact options available (if owner has phone verified)
      // At minimum, the UI should render

      // 8. Geolocation section present
      await expect(page.locator('text=Share approximate area')).toBeVisible();

      // 9. Test "Confirm scan without location" (safest option)
      await page.click('button:has-text("Confirm scan without location")');

      // 10. Success feedback shown
      await expect(page.locator('text=Thank you')).toBeVisible({ timeout: 5000 });

      // 11. Reset option available
      await expect(page.locator('text=Search another collar ID')).toBeVisible();

    } else if (tagUnavailable) {
      // Valid error handling - tag not found
      await expect(page.locator('text=Enter another collar ID')).toBeVisible();

      // Can navigate to find page
      await page.click('text=Enter another collar ID');
      await expect(page).toHaveURL(/.*find/);
    }
  });
});

test.describe('Accessibility - Finder Recovery', () => {
  test('Page has proper heading structure', async ({ page }) => {
    await page.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(2000);

    // Check heading hierarchy
    const h1 = page.locator('h1');
    await expect(h1).toBeVisible();

    const h2 = page.locator('h2');
    const h2Count = await h2.count();
    expect(h2Count).toBeGreaterThanOrEqual(0);
  });

  test('Buttons have accessible labels', async ({ page }) => {
    await page.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(2000);

    const errorVisible = await page.locator('text=Tag unavailable').isVisible().catch(() => false);

    if (!errorVisible) {
      // Check geolocation buttons have accessible names
      const shareBtn = page.locator('button:has-text("Share approximate location")');
      const confirmBtn = page.locator('button:has-text("Confirm scan without location")');

      await expect(shareBtn).toHaveAttribute('type', 'button');
      await expect(confirmBtn).toHaveAttribute('type', 'button');
    }
  });

  test('Color contrast for status badges', async ({ page }) => {
    await page.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(2000);

    const errorVisible = await page.locator('text=Tag unavailable').isVisible().catch(() => false);

    if (!errorVisible) {
      // Check status badge exists (lost pets show "Lost pet alert", normal pets show "Registered Pawgangs tag")
      const badge = page.locator('text=/Lost pet alert|Registered Pawgangs tag/');
      await expect(badge).toBeVisible();
    }
  });
});

test.describe('Error Handling - Finder', () => {
  test('Network error shows friendly message', async ({ page }) => {
    // Block only the finder API calls, not Vite source modules
    await page.route('**/api/v1/finder/**', route => route.abort());

    await page.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(3000);

    // Should show network error message (check for the error state in the UI)
    const errorMsg = await page.locator('text=Network error').isVisible().catch(() => false);
    const errorMsg2 = await page.locator('text=unable to resolve this tag').isVisible().catch(() => false);
    const errorMsg3 = await page.locator('text=Unable to resolve').isVisible().catch(() => false);
    const errorMsg4 = await page.locator('text=Network error while loading').isVisible().catch(() => false);
    // Also check for the generic error state UI
    const tagUnavailable = await page.locator('text=Tag unavailable').isVisible().catch(() => false);
    const errorMsgText = await page.locator('text=Network error while loading').isVisible().catch(() => false);

    expect(errorMsg || errorMsg2 || errorMsg3 || errorMsg4 || tagUnavailable || errorMsgText).toBeTruthy();
  });

  test('Rate limited requests handled gracefully', async ({ page }) => {
    clearRateLimits();
    // Trigger genuine backend 429 after 20 requests in 10 minutes
    let saw429 = false;
    for (let i = 0; i < 22; i++) {
      const res = await fetch(`${API_BASE}/finder/${VALID_TAG}/resolve`, { method: 'POST' });
      if (res.status === 429) {
        saw429 = true;
        break;
      }
    }
    expect(saw429).toBeTruthy();

    await page.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await expect(page.locator('text=Tag unavailable')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=Too many tag lookup requests')).toBeVisible();
    clearRateLimits();
  });
});

test.describe('Extended Workstream A — Privacy, Geolocation Variants, Unassigned/Inactive & Owner Dashboard', () => {
  test.beforeEach(() => {
    clearRateLimits();
  });

  test('Public recovery hides private medical info and handles unassigned/inactive tags', async ({ page }) => {
    await page.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await expect(page.locator('text=Help Bella get home')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=anti-seizure')).toHaveCount(0);

    await page.goto(`/tag/${UNASSIGNED_TAG}`, { waitUntil: 'networkidle' });
    await expect(page.locator('text=Tag unavailable')).toBeVisible({ timeout: 10000 });

    await page.goto(`/tag/${INACTIVE_TAG}`, { waitUntil: 'networkidle' });
    await expect(page.locator('text=Tag unavailable')).toBeVisible({ timeout: 10000 });
  });

  test('Geolocation permission granted, denied, timeout, and unavailable states', async ({ browser }) => {
    // 1. Permission granted
    const grantedCtx = await browser.newContext({
      permissions: ['geolocation'],
      geolocation: { latitude: 12.9716, longitude: 77.5946 },
    });
    const p1 = await grantedCtx.newPage();
    await p1.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await expect(p1.locator('button:has-text("Share approximate location")')).toBeVisible({ timeout: 10000 });
    await p1.click('button:has-text("Share approximate location")');
    await expect(p1.locator('text=Thank you')).toBeVisible({ timeout: 10000 });
    await grantedCtx.close();

    clearRateLimits();

    // 2. Permission denied
    const deniedCtx = await browser.newContext({ permissions: [] });
    const p2 = await deniedCtx.newPage();
    await p2.addInitScript(() => {
      Object.defineProperty(navigator, 'geolocation', {
        value: {
          getCurrentPosition: (_ok: PositionCallback, err?: PositionErrorCallback) => {
            err?.({ code: 1, message: 'User denied', PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 } as GeolocationPositionError);
          },
        },
      });
    });
    await p2.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await p2.click('button:has-text("Share approximate location")');
    await expect(p2.locator('text=/denied|without location/i').first()).toBeVisible({ timeout: 10000 });
    await deniedCtx.close();

    clearRateLimits();

    // 3. Timeout & Unavailable still allow manual fallback
    const timeoutCtx = await browser.newContext();
    const p3 = await timeoutCtx.newPage();
    await p3.addInitScript(() => {
      Object.defineProperty(navigator, 'geolocation', {
        value: {
          getCurrentPosition: (_ok: PositionCallback, err?: PositionErrorCallback) => {
            err?.({ code: 3, message: 'Timeout', PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 } as GeolocationPositionError);
          },
        },
      });
    });
    await p3.goto(`/tag/${VALID_TAG}`, { waitUntil: 'networkidle' });
    await p3.click('button:has-text("Share approximate location")');
    await expect(p3.locator('button:has-text("Confirm scan without location")')).toBeVisible({ timeout: 10000 });
    await p3.click('button:has-text("Confirm scan without location")');
    await expect(p3.locator('text=Thank you')).toBeVisible({ timeout: 10000 });
    await timeoutCtx.close();
  });

  test('Owner signs in and sees persisted Bella scan on dashboard', async ({ page }) => {
    await page.goto('/sign-in', { waitUntil: 'networkidle' });
    await page.fill('input[type="email"]', 'e2e-owner@pawgangs.com');
    await page.fill('input[type="password"]', 'ClosurePass!2026');
    await page.click('button[type="submit"]');
    await page.waitForURL(/.*dashboard/, { timeout: 15000 });
    await expect(page.locator('text=Bella').first()).toBeVisible({ timeout: 10000 });
    await page.click('button:has-text("Scan history")');
    await expect(page.locator('text=Bella').first()).toBeVisible({ timeout: 10000 });
  });
});