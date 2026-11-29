import { execSync } from "node:child_process";
import { test, expect } from "@playwright/test";

const BASE = process.env.AUTH_E2E_BASE_URL || "http://localhost:8787";
const RUN_ID = Date.now();
const REG_EMAIL_RAW = `User.Name+alias.${RUN_ID}@example.in`;
const REG_EMAIL = `user.name+alias.${RUN_ID}@example.in`;
const LEGACY10_EMAIL = `legacy10.${RUN_ID}@example.org`;
const LEGACY_SPACE_EMAIL = `legacyspace.${RUN_ID}@example.org`;
const PET_NAME = `CookiePersistPup-${RUN_ID}`;

function psqlAuth(sql: string): string {
  return execSync(`docker exec furrever-db-1 psql -U postgres -d furever_local_dev -tAc "${sql}"`, {
    encoding: "utf8",
  }).trim();
}

function clearRateLimits(): void {
  try {
    execSync("docker exec furrever-redis-1 redis-cli FLUSHDB", { stdio: "ignore" });
  } catch {
    // ignore
  }
}

test.describe("Complete Authentication, PostgreSQL Persistence & Restart Verification", () => {
  test.beforeAll(() => {
    clearRateLimits();
  });

  test("Sign Up validation: email formats, 15-char policy, spaces/special chars, live confirm-password & consent", async ({
    page,
  }) => {
    await page.goto(`${BASE}/sign-in?mode=register`, { waitUntil: "networkidle" });

    // 1. Live confirm-password mismatch & auto-clear
    await page.fill("#email", REG_EMAIL_RAW);
    await page.fill("#password", "short14chars!!"); // 14 chars (< 15)
    await page.fill("#confirm-password", "mismatch14char");
    await expect(page.locator("#confirm-password-error")).toBeVisible();
    await page.fill("#confirm-password", "short14chars!!");
    await expect(page.locator("#confirm-password-error")).toHaveCount(0);

    // 2. Password < 15 chars rejected inline
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="alert"]')).toContainText("15");

    // 2b. Password with spaces or tabs rejected inline
    await page.fill("#password", "correct horse !");
    await page.fill("#confirm-password", "correct horse !");
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="alert"]')).toContainText(
      "cannot contain spaces or whitespace",
    );

    // 2c. Google button is enabled (not Coming Soon); Apple button remains disabled Coming Soon
    await expect(page.locator('[data-testid="google-signin-button"]')).toBeEnabled();
    await expect(page.locator('[data-testid="apple-signin-button"]')).toBeDisabled();
    await expect(page.locator('[data-testid="apple-signin-button"]')).toContainText("Coming Soon");

    // 3. Missing adult & terms consent rejected
    const valid15Pw = "correct-horse-!"; // exactly 15 chars, no whitespace, no uppercase/numbers
    await page.fill("#password", valid15Pw);
    await page.fill("#confirm-password", valid15Pw);
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="alert"]')).toContainText("18 years old");

    await page.locator('input[type="checkbox"]').nth(0).check();
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="alert"]')).toContainText("Terms of Service");

    // 4. Valid registration persists to PostgreSQL (Argon2id hashed, not plaintext)
    await page.locator('input[type="checkbox"]').nth(1).check();
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="status"]')).toBeVisible({ timeout: 10000 });

    const userRow = psqlAuth(
      `SELECT status || '|' || left(hashed_password, 10) FROM users WHERE email='${REG_EMAIL}';`,
    );
    expect(userRow).toBe("pending|$argon2id$");

    const consentCnt = psqlAuth(
      `SELECT count(*) FROM consent_records c JOIN users u ON u.id=c.user_id WHERE u.email='${REG_EMAIL}';`,
    );
    expect(consentCnt).toBe("1");

    // 5. Duplicate registration returns indistinguishable success and creates zero duplicate rows
    await page.goto(`${BASE}/sign-in?mode=register`, { waitUntil: "networkidle" });
    await page.fill("#email", REG_EMAIL.toUpperCase());
    await page.fill("#password", "another-valid-15+pw!");
    await page.fill("#confirm-password", "another-valid-15+pw!");
    await page.locator('input[type="checkbox"]').nth(0).check();
    await page.locator('input[type="checkbox"]').nth(1).check();
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="status"]')).toBeVisible({ timeout: 10000 });

    const userCnt = psqlAuth(`SELECT count(*) FROM users WHERE email='${REG_EMAIL}';`);
    expect(userCnt).toBe("1");
  });

  test("Sign In, legacy <15-char password compatibility, generic error, rate limit, backend restart persistence & isolation", async ({
    browser,
  }) => {
    test.setTimeout(90000);
    clearRateLimits();

    // Activate the registered user in furever_local_dev (simulating completed OTP verification)
    psqlAuth(
      `UPDATE users SET status='active', email_verified_at=now() WHERE email='${REG_EMAIL}';`,
    );

    const ctx1 = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx1.newPage();

    // 1. Unknown email & wrong password give generic error and create 0 rows
    await page.goto(`${BASE}/sign-in`, { waitUntil: "networkidle" });
    await page.fill("#email", "nobody@example.in");
    await page.fill("#password", "wrongpass");
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="alert"]')).toContainText("Invalid");
    expect(psqlAuth("SELECT count(*) FROM users WHERE email='nobody@example.in';")).toBe("0");

    // 2. Show/hide password toggle & Forgot Password link work
    await page.click('button[aria-label="Show password"]');
    await expect(page.locator("#password")).toHaveAttribute("type", "text");
    await page.click('button[aria-label="Hide password"]');
    await expect(page.locator("#password")).toHaveAttribute("type", "password");
    await expect(page.locator('a:has-text("Forgot password?")')).toHaveAttribute(
      "href",
      /mode=forgot/,
    );

    // 3. Valid login with the 15-char no-whitespace password -> /dashboard -> create a pet
    await page.fill("#email", REG_EMAIL);
    await page.fill("#password", "correct-horse-!");
    await page.click('button[type="submit"]');
    await page.waitForURL(/.*\/dashboard/, { timeout: 15000 });

    // Create a pet so we prove data survives backend + browser restart
    await page.click('button:has-text("Add pet")');
    await page.fill("#pet-name", PET_NAME);
    await page.click('button:has-text("Register pet")');
    await expect(page.locator(`text=${PET_NAME}`).first()).toBeVisible({ timeout: 10000 });
    const petId = psqlAuth(`SELECT id FROM pets WHERE name='${PET_NAME}' LIMIT 1;`);
    expect(petId.length).toBeGreaterThan(10);
    await ctx1.close();

    // 4. Restart backend API container and reopen fresh browser context
    execSync("docker restart furrever-api-1", { stdio: "ignore" });
    for (let i = 0; i < 40; i++) {
      try {
        const res = await fetch("http://127.0.0.1:8000/ready");
        if (res.ok) break;
      } catch {
        // still restarting
      }
      await new Promise((r) => setTimeout(r, 500));
    }

    const ctx2 = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const page2 = await ctx2.newPage();
    await page2.goto(`${BASE}/sign-in`, { waitUntil: "networkidle" });

    // Check mobile no horizontal overflow
    const overflow = await page2.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 2,
    );
    expect(overflow).toBeFalsy();

    // Log in again after backend restart & verify pet is still associated with this owner
    await page2.fill("#email", REG_EMAIL);
    await page2.fill("#password", "correct-horse-!");
    await page2.click('button[type="submit"]');
    await page2.waitForURL(/.*\/dashboard/, { timeout: 15000 });
    await expect(page2.locator(`text=${PET_NAME}`).first()).toBeVisible({ timeout: 10000 });

    // Reload preserves session
    await page2.reload({ waitUntil: "networkidle" });
    await expect(page2.locator(`text=${PET_NAME}`).first()).toBeVisible({ timeout: 10000 });

    // Logout revokes session and blocks /dashboard
    await page2.locator('button:has-text("Sign out"):visible').first().click();
    await page2.waitForURL(/.*\/sign-in/, { timeout: 10000 });
    await page2.goto(`${BASE}/dashboard`, { waitUntil: "networkidle" });
    await expect(page2).toHaveURL(/.*\/sign-in/);

    // 5. Legacy <15-char AND legacy whitespace password compatibility + cross-user isolation + Google graceful fallback
    const legacyHash = execSync("docker exec -i furrever-api-1 python -", {
      input:
        "from app.modules.auth.security import hash_password\nprint(hash_password('legacy10pw'))\n",
      encoding: "utf8",
    }).trim();
    const legacySpaceHash = execSync("docker exec -i furrever-api-1 python -", {
      input:
        "from app.modules.auth.security import hash_password\nprint(hash_password('legacy pass word'))\n",
      encoding: "utf8",
    }).trim();
    expect(legacyHash.startsWith("$argon2id$")).toBeTruthy();
    expect(legacySpaceHash.startsWith("$argon2id$")).toBeTruthy();
    execSync(
      "docker exec -i furrever-db-1 psql -v ON_ERROR_STOP=1 -U postgres -d furever_local_dev",
      {
        input: `INSERT INTO users (id, email, hashed_password, status, email_verified_at, created_at, updated_at) VALUES (gen_random_uuid(), '${LEGACY10_EMAIL}', '${legacyHash}', 'active', now(), now(), now()), (gen_random_uuid(), '${LEGACY_SPACE_EMAIL}', '${legacySpaceHash}', 'active', now(), now(), now());\n`,
        encoding: "utf8",
      },
    );
    await page2.goto(`${BASE}/sign-in`, { waitUntil: "networkidle" });
    await page2.click('[data-testid="google-signin-button"]');
    await expect(page2.locator('[role="alert"]')).toContainText("not configured");

    await page2.fill("#email", LEGACY10_EMAIL);
    await page2.fill("#password", "legacy10pw");
    await page2.click('button[type="submit"]');
    await page2.waitForURL(/.*\/dashboard/, { timeout: 15000 });
    await expect(page2.locator(`text=${PET_NAME}`)).toHaveCount(0);
    const crossUserStatus = await page2.evaluate(async (pid) => {
      const res = await fetch(`http://localhost:8000/api/v1/pets/${pid}`, {
        credentials: "include",
      });
      return res.status;
    }, petId);
    expect([403, 404]).toContain(crossUserStatus);
    await page2.locator('button:has-text("Sign out"):visible').first().click();
    await page2.waitForURL(/.*\/sign-in/, { timeout: 10000 });

    // Legacy whitespace-containing password must also still work for login
    await page2.fill("#email", LEGACY_SPACE_EMAIL);
    await page2.fill("#password", "legacy pass word");
    await page2.click('button[type="submit"]');
    await page2.waitForURL(/.*\/dashboard/, { timeout: 15000 });
    await page2.locator('button:has-text("Sign out"):visible').first().click();
    await page2.waitForURL(/.*\/sign-in/, { timeout: 10000 });

    // 6. Rate-limit enforcement on repeated failed logins (>5 in 15m -> 429)
    clearRateLimits();
    for (let i = 0; i < 6; i++) {
      await page2.fill("#email", REG_EMAIL);
      await page2.fill("#password", "wrong-attempt");
      await page2.click('button[type="submit"]');
      await expect(page2.locator('[role="alert"]')).toBeVisible({ timeout: 5000 });
    }
    await expect(page2.locator('[role="alert"]')).toContainText(/Too many|wait/i);
    await ctx2.close();
  });
});
