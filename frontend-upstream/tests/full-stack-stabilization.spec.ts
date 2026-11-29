import { execSync } from "node:child_process";
import { test, expect } from "@playwright/test";

const BASE = process.env.PLAYWRIGHT_BASE_URL || "http://localhost:3000";
const API_BASE = "http://localhost:8000/api/v1";
const MAILPIT_API = "http://127.0.0.1:8025/api/v1";

function clearRateLimits(): void {
  try {
    execSync("docker exec furrever-redis-1 redis-cli FLUSHDB", { stdio: "ignore" });
  } catch {
    // ignore
  }
}

async function waitForOtp(email: string): Promise<{ otpCode: string; verifyUrl: string }> {
  for (let i = 0; i < 30; i++) {
    const res = await fetch(`${MAILPIT_API}/messages`);
    const data = (await res.json()) as {
      messages?: Array<{
        ID: string;
        Subject: string;
        Created: string;
        To: Array<{ Address: string }>;
      }>;
    };
    const match = (data.messages ?? [])
      .filter(
        (m) =>
          m.To.some((t) => t.Address.toLowerCase() === email.toLowerCase()) &&
          m.Subject.includes("Verify your Pawgangs account"),
      )
      .sort((a, b) => new Date(b.Created).getTime() - new Date(a.Created).getTime())[0];
    if (match) {
      const detail = (await (await fetch(`${MAILPIT_API}/message/${match.ID}`)).json()) as {
        Text: string;
      };
      const otpMatch = detail.Text.match(/verification code is:\s*(\d{6})/i);
      const urlMatch = detail.Text.match(
        /http:\/\/localhost:\d+(\/sign-in\?mode=verify&challenge_id=[a-f0-9-]+)/i,
      );
      if (otpMatch?.[1] && urlMatch?.[1]) {
        return { otpCode: otpMatch[1], verifyUrl: `${BASE}${urlMatch[1]}` };
      }
    }
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`Timed out waiting for OTP email to ${email}`);
}

test.describe("Pawgangs Full-Stack Stabilization Verification", () => {
  test.beforeAll(() => {
    clearRateLimits();
  });

  test("Public routes render cleanly and /find navigates to /tag/$serial", async ({ page }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(err.message));

    for (const path of ["/", "/about", "/collars", "/collars/powder-blue", "/checkout", "/terms", "/privacy"]) {
      await page.goto(`${BASE}${path}`, { waitUntil: "networkidle" });
      await expect(page.locator("body")).not.toBeEmpty();
    }

    // /find normalizes collar ID and navigates to /tag/$serial (no demo-pets)
    await page.goto(`${BASE}/find`, { waitUntil: "networkidle" });
    await page.fill("#collar-id", "pl 20481");
    await page.click('button[type="submit"]');
    await page.waitForURL(/\/tag\/PL-20481/, { timeout: 10000 });

    // Unauthenticated /dashboard redirects to /sign-in
    await page.goto(`${BASE}/dashboard`, { waitUntil: "networkidle" });
    await page.waitForURL(/\/sign-in/, { timeout: 10000 });

    expect(pageErrors).toEqual([]);
    // Ignore expected 404/401 API console logs from /tag/PL-20481 or /auth/me check
    const unexpectedConsoleErrors = consoleErrors.filter(
      (e) => !e.includes("404") && !e.includes("401") && !e.includes("Failed to load resource"),
    );
    expect(unexpectedConsoleErrors).toEqual([]);
  });

  test("Authenticated pet lifecycle, tag resolution, notifications, export, and logout", async ({
    browser,
  }) => {
    test.setTimeout(90000);
    const runId = Date.now();
    const email = `fullstack.${runId}@example.in`;
    const password = "FullStackPass2026!";

    const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const page = await ctx.newPage();

    // 1. Validation checks on Sign Up (no #name input, frontend-only #confirmPassword, exact API payload)
    const registerPayloads: Record<string, unknown>[] = [];
    page.on("request", (req) => {
      if (req.method() === "POST" && req.url().endsWith("/auth/register")) {
        const body = req.postDataJSON() as Record<string, unknown> | null;
        if (body) registerPayloads.push(body);
      }
    });

    await page.goto(`${BASE}/sign-in?mode=register`, { waitUntil: "networkidle" });
    await expect(page.locator("#name")).toHaveCount(0);
    await page.fill("#email", email);
    await page.fill("#password", "short");
    await page.fill("#confirmPassword", "short");
    await page.check("#adult-confirm");
    await page.check("#consent");
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="alert"]')).toContainText(/15–128 characters|15 characters/i);

    await page.fill("#password", password);
    await page.fill("#confirmPassword", "MismatchPassword2026!");
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="alert"]')).toContainText(/do not match/i);

    // 2. Register + verify via Mailpit + login
    await page.fill("#confirmPassword", password);
    await page.click('button[type="submit"]');
    await page.waitForURL(/\/sign-in\?mode=verify/, { timeout: 15000 });

    expect(registerPayloads).toHaveLength(1);
    expect(Object.keys(registerPayloads[0]!).sort()).toEqual([
      "consent_version",
      "email",
      "is_adult_confirmed",
      "password",
    ]);

    const { otpCode, verifyUrl } = await waitForOtp(email);
    await page.goto(verifyUrl, { waitUntil: "networkidle" });
    await page.fill("#otp", otpCode);
    await page.click('button[type="submit"]');
    await page.waitForURL(/\/sign-in(?:\?|$)/, { timeout: 10000 });

    await page.fill("#email", email);
    await page.fill("#password", password);
    await page.click('button[type="submit"]');
    await page.waitForURL(/\/dashboard/, { timeout: 15000 });

    // 3. Create Pet via My pets tab and verify persistence across reload
    await page.getByRole("tab", { name: /My pets/i }).click();
    await page.getByRole("button", { name: /Add pet/i }).first().click();
    await page.fill("#pet-name", "Milo");
    await page.fill("#pet-breed", "Beagle");
    await page.fill("#pet-age", "3 years");
    await page.getByRole("button", { name: /Register pet/i }).click();
    await expect(page.getByText("Milo")).toBeVisible({ timeout: 10000 });

    await page.reload({ waitUntil: "networkidle" });
    await expect(page.getByText("Milo")).toBeVisible({ timeout: 10000 });

    // 4. Toggle Lost Mode on Overview
    await page.getByRole("tab", { name: /Overview/i }).click();
    await page.getByRole("button", { name: "Mark as lost" }).click();
    await expect(page.getByText("Marked as lost", { exact: true })).toBeVisible({ timeout: 10000 });

    // 5. Scan history, Notifications & Account Settings: export data + logout
    await page.getByRole("tab", { name: /Scan history/i }).click();
    await page.getByRole("tab", { name: /Notifications/i }).click();
    await page.getByRole("tab", { name: /Settings/i }).click();
    const exportStatus = await page.evaluate(async (apiBase) => {
      const r = await fetch(`${apiBase}/account/data-export`, { credentials: "include" });
      return r.status;
    }, API_BASE);
    expect(exportStatus).toBe(200);

    await page.getByRole("button", { name: /Sign out/i }).first().click();
    await page.waitForURL(/\/sign-in/, { timeout: 15000 });

    const postLogoutStatus = await page.evaluate(async (apiBase) => {
      const r = await fetch(`${apiBase}/auth/me`, { credentials: "include" });
      return r.status;
    }, API_BASE);
    expect(postLogoutStatus).toBe(401);

    await ctx.close();
  });
});
