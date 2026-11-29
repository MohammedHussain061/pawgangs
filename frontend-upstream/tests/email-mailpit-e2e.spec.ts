import { execSync } from "node:child_process";
import { test, expect } from "@playwright/test";

const BASE = process.env.PLAYWRIGHT_BASE_URL || "http://localhost:3000";
const MAILPIT_API = "http://127.0.0.1:8025/api/v1";
const RUN_ID = Date.now();
const USER_EMAIL = `otp-e2e.${RUN_ID}@example.in`;
const INITIAL_PW = "InitialSecurePass2026!";
const NEW_PW = "ResetValidPass2026!!";

function psqlLocal(sql: string): string {
  return execSync(
    `docker exec furrever-db-1 psql -U postgres -d furever_local_dev -tAc "${sql}"`,
    { encoding: "utf8" },
  ).trim();
}

function clearRateLimits(): void {
  try {
    execSync("docker exec furrever-redis-1 redis-cli FLUSHDB", { stdio: "ignore" });
  } catch {
    // ignore
  }
}

async function clearMailpit(): Promise<void> {
  await fetch(`${MAILPIT_API}/messages`, { method: "DELETE" });
}

interface MailpitSummary {
  ID: string;
  Subject: string;
  Created: string;
  To: Array<{ Address: string }>;
}

interface MailpitDetail {
  ID: string;
  Subject: string;
  Text: string;
  HTML: string;
}

async function listMailpitMessagesFor(
  toEmail: string,
  subjectPart: string,
): Promise<MailpitSummary[]> {
  const res = await fetch(`${MAILPIT_API}/messages`);
  const data = (await res.json()) as { messages?: MailpitSummary[] };
  return (data.messages ?? [])
    .filter(
      (m) =>
        m.To.some((t) => t.Address.toLowerCase() === toEmail.toLowerCase()) &&
        m.Subject.includes(subjectPart),
    )
    .sort((a, b) => new Date(b.Created).getTime() - new Date(a.Created).getTime());
}

async function waitForMailpitMessage(
  toEmail: string,
  subjectPart: string,
): Promise<MailpitDetail> {
  for (let i = 0; i < 30; i++) {
    const matches = await listMailpitMessagesFor(toEmail, subjectPart);
    const newest = matches[0];
    if (newest) {
      const detailRes = await fetch(`${MAILPIT_API}/message/${newest.ID}`);
      return (await detailRes.json()) as MailpitDetail;
    }
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`Timed out waiting for Mailpit email to ${toEmail} (${subjectPart})`);
}

test.describe("Local Email Delivery via Mailpit — Registration OTP & Forgot Password", () => {
  test.beforeAll(async () => {
    clearRateLimits();
    await clearMailpit();
  });

  test("End-to-end Registration OTP -> Mailpit -> Activation -> Forgot Password -> Reset -> Session Revocation", async ({
    browser,
  }) => {
    test.setTimeout(90000);
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const page = await ctx.newPage();

    // 1. Register via actual frontend Sign Up form (verify exact backend payload & no resend)
    const registerPayloads: Record<string, unknown>[] = [];
    let resendCalls = 0;
    page.on("request", (req) => {
      if (req.method() === "POST" && req.url().endsWith("/auth/register")) {
        const body = req.postDataJSON() as Record<string, unknown> | null;
        if (body) registerPayloads.push(body);
      }
      if (req.url().includes("/auth/email/verification-challenges")) {
        resendCalls += 1;
      }
    });

    await page.goto(`${BASE}/sign-in?mode=register`, { waitUntil: "networkidle" });
    await page.fill("#email", USER_EMAIL);
    await page.fill("#password", INITIAL_PW);
    await page.fill("#confirmPassword", INITIAL_PW);
    await page.check("#adult-confirm");
    await page.check("#consent");
    await page.click('button[type="submit"]');
    await page.waitForURL(/\/sign-in\?mode=verify/, { timeout: 15000 });

    expect(resendCalls).toBe(0);
    expect(registerPayloads).toHaveLength(1);
    expect(Object.keys(registerPayloads[0]!).sort()).toEqual([
      "consent_version",
      "email",
      "is_adult_confirmed",
      "password",
    ]);

    // Confirm user is pending and unverified in PostgreSQL (no SQL activation!)
    expect(
      psqlLocal(
        `SELECT status || '|' || (email_verified_at IS NOT NULL)::text FROM users WHERE email='${USER_EMAIL}';`,
      ),
    ).toBe("pending|false");

    // 2. Confirm single verification email captured in Mailpit (from initial registration) and extract newest OTP + verify URL
    const verifyMsg = await waitForMailpitMessage(USER_EMAIL, "Verify your Pawgangs account");
    const matchingVerifyEmails = await listMailpitMessagesFor(
      USER_EMAIL,
      "Verify your Pawgangs account",
    );
    expect(matchingVerifyEmails).toHaveLength(1);
    const otpMatch = verifyMsg.Text.match(/verification code is:\s*(\d{6})/i);
    expect(otpMatch?.[1]).toMatch(/^\d{6}$/);
    const otpCode = otpMatch![1]!;

    const verifyUrlMatch = verifyMsg.Text.match(
      /http:\/\/localhost:\d+(\/sign-in\?mode=verify&challenge_id=[a-f0-9-]+)/i,
    );
    expect(verifyUrlMatch?.[1]).toBeTruthy();
    const verifyUrl = `${BASE}${verifyUrlMatch![1]!}`;

    // 3. Invalid OTP is rejected
    await page.goto(verifyUrl, { waitUntil: "networkidle" });
    await page.fill("#otp", "000000");
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="alert"]')).toContainText(/Invalid|expired/i);
    expect(psqlLocal(`SELECT status FROM users WHERE email='${USER_EMAIL}';`)).toBe("pending");

    // 4. Valid OTP activates account in PostgreSQL -> Sign In succeeds
    await page.fill("#otp", otpCode);
    await page.click('button[type="submit"]');
    await page.waitForURL(/\/sign-in(?:\?|$)/, { timeout: 10000 });
    expect(
      psqlLocal(
        `SELECT status || '|' || (email_verified_at IS NOT NULL)::text FROM users WHERE email='${USER_EMAIL}';`,
      ),
    ).toBe("active|true");

    await page.fill("#email", USER_EMAIL);
    await page.fill("#password", INITIAL_PW);
    await page.click('button[type="submit"]');
    await page.waitForURL(/.*\/dashboard/, { timeout: 15000 });

    // Keep an active second context to verify session revocation after password reset
    const ctxSession = await browser.newContext();
    const sessionPage = await ctxSession.newPage();
    await sessionPage.goto(`${BASE}/sign-in`, { waitUntil: "networkidle" });
    await sessionPage.fill("#email", USER_EMAIL);
    await sessionPage.fill("#password", INITIAL_PW);
    await sessionPage.click('button[type="submit"]');
    await sessionPage.waitForURL(/.*\/dashboard/, { timeout: 15000 });

    // 5. Forgot Password enumeration check: unknown email -> generic response, 0 Mailpit emails
    await clearMailpit();
    await page.goto(`${BASE}/sign-in?mode=forgot`, { waitUntil: "networkidle" });
    await page.fill("#email", `unknown.${RUN_ID}@example.in`);
    await page.click('button[type="submit"]');
    await expect(page.getByText(/If an eligible account exists/i).first()).toBeVisible({
      timeout: 10000,
    });
    const afterUnknown = (await (await fetch(`${MAILPIT_API}/messages`)).json()) as {
      total?: number;
    };
    expect(afterUnknown.total ?? 0).toBe(0);

    // 6. Forgot Password for registered account -> generic response + Mailpit captures reset link
    await page.goto(`${BASE}/sign-in?mode=forgot`, { waitUntil: "networkidle" });
    await page.fill("#email", USER_EMAIL);
    await page.click('button[type="submit"]');
    await expect(page.getByText(/If an eligible account exists/i).first()).toBeVisible({
      timeout: 10000,
    });

    const resetMsg = await waitForMailpitMessage(USER_EMAIL, "Reset your Pawgangs password");
    const resetLinkMatch = resetMsg.Text.match(
      /http:\/\/localhost:\d+(\/sign-in\?mode=reset#token=[A-Za-z0-9_-]+)/,
    );
    expect(resetLinkMatch?.[1]).toBeTruthy();
    const resetLink = `${BASE}${resetLinkMatch![1]!}`;

    // 7. Open reset link -> #token= extracted and scrubbed -> whitespace rejected -> valid reset succeeds
    await page.goto(resetLink, { waitUntil: "networkidle" });
    await expect(page).not.toHaveURL(/#token=/);

    await page.fill("#password", "Reset With Space 2026!");
    await page.fill("#confirmPassword", "Reset With Space 2026!");
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="alert"]')).toContainText(/spaces|whitespace/i);

    await page.fill("#password", NEW_PW);
    await page.fill("#confirmPassword", NEW_PW);
    await page.click('button[type="submit"]');
    await page.waitForURL(/\/sign-in(?:\?|$)/, { timeout: 15000 });

    // 8. Old password rejected; new password logs in
    await page.fill("#email", USER_EMAIL);
    await page.fill("#password", INITIAL_PW);
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="alert"]')).toContainText(/Invalid/i);

    await page.fill("#password", NEW_PW);
    await page.click('button[type="submit"]');
    await page.waitForURL(/.*\/dashboard/, { timeout: 15000 });

    // 9. Previously active session is revoked
    const meStatusAfterReset = await sessionPage.evaluate(async () => {
      const r = await fetch("http://localhost:8000/api/v1/auth/me", { credentials: "include" });
      return r.status;
    });
    expect(meStatusAfterReset).toBe(401);

    // 10. Reset token reuse is rejected
    await page.goto(resetLink, { waitUntil: "networkidle" });
    await page.fill("#password", "AnotherValidPass2026!!");
    await page.fill("#confirmPassword", "AnotherValidPass2026!!");
    await page.click('button[type="submit"]');
    await expect(page.locator('[role="alert"]')).toContainText(/used|revoked|invalid|expired/i);

    await ctxSession.close();
    await ctx.close();
  });
});
