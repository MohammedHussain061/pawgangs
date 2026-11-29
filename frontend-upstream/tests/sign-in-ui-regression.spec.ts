import { test, expect } from "@playwright/test";

const BASE = process.env.PLAYWRIGHT_BASE_URL || "http://localhost:3000";
const ARTIFACT_DIR =
  "C:/Users/Rida/.gemini/antigravity/brain/ba09e756-0805-46a2-b1b8-0654a8d89574";

test.describe("Sign-In UI Regression Verification", () => {
  test("Desktop (1280x800) & Mobile (390x844) across Login, Register, Forgot, and Reset", async ({
    browser,
  }) => {
    test.setTimeout(90000);

    // Desktop verification
    const desktopCtx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const page = await desktopCtx.newPage();

    // 1. Login (/sign-in)
    await page.goto(`${BASE}/sign-in`, { waitUntil: "networkidle" });
    await expect(page.getByRole("heading", { name: "Hello, pet parent." })).toBeVisible();
    const googleBtnLogin = page.getByRole("button", { name: /Continue with Google/i });
    await expect(googleBtnLogin).toBeVisible();
    await expect(page.getByText("OR", { exact: true })).toBeVisible();

    // Verify right-panel circular tag illustration loaded cleanly
    const imgStats = await page.evaluate(() => {
      const img = document.querySelector('img[alt*="Pawgangs"]') as HTMLImageElement | null;
      return img
        ? {
            complete: img.complete,
            naturalWidth: img.naturalWidth,
            naturalHeight: img.naturalHeight,
            src: img.getAttribute("src"),
          }
        : null;
    });
    expect(imgStats).not.toBeNull();
    expect(imgStats!.complete).toBe(true);
    expect(imgStats!.naturalWidth).toBeGreaterThan(0);
    expect(imgStats!.naturalHeight).toBeGreaterThan(0);

    await page.screenshot({ path: `${ARTIFACT_DIR}/verify_sign_in_desktop.png`, fullPage: false });

    // 2. Register (/sign-in?mode=register)
    await page.goto(`${BASE}/sign-in?mode=register`, { waitUntil: "networkidle" });
    await expect(page.getByRole("heading", { name: "Welcome to the family." })).toBeVisible();
    await expect(page.getByRole("button", { name: /Continue with Google/i })).toBeVisible();
    await expect(page.getByText("OR", { exact: true })).toBeVisible();
    await page.screenshot({ path: `${ARTIFACT_DIR}/verify_register_desktop.png`, fullPage: false });

    // 3. Forgot Password (/sign-in?mode=forgot)
    await page.goto(`${BASE}/sign-in?mode=forgot`, { waitUntil: "networkidle" });
    await expect(page.getByRole("heading", { name: "Reset your password" })).toBeVisible();
    await expect(
      page.getByText("Enter your email and we'll send a reset link if an account exists."),
    ).toBeVisible();
    await expect(
      page.getByText("Enter your email address. If an account exists, we'll send a password reset link."),
    ).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Continue with Google/i })).toHaveCount(0);
    await expect(page.getByText("OR", { exact: true })).toHaveCount(0);
    await page.screenshot({ path: `${ARTIFACT_DIR}/verify_forgot_desktop.png`, fullPage: false });

    // 4. Reset Password (/sign-in?mode=reset#token=sample-token)
    await page.goto(`${BASE}/sign-in?mode=reset#token=sample-token`, { waitUntil: "networkidle" });
    await expect(page.getByRole("heading", { name: "Set new password" })).toBeVisible();
    await expect(page).not.toHaveURL(/#token=/);
    await expect(page.getByRole("button", { name: /Continue with Google/i })).toHaveCount(0);
    await expect(page.getByText("OR", { exact: true })).toHaveCount(0);
    await page.screenshot({ path: `${ARTIFACT_DIR}/verify_reset_desktop.png`, fullPage: false });

    // Check desktop horizontal overflow
    const desktopOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(desktopOverflow).toBe(false);
    await desktopCtx.close();

    // Mobile verification (390x844)
    const mobileCtx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const mobilePage = await mobileCtx.newPage();

    for (const [name, path] of [
      ["login", "/sign-in"],
      ["register", "/sign-in?mode=register"],
      ["forgot", "/sign-in?mode=forgot"],
      ["reset", "/sign-in?mode=reset#token=sample-token"],
    ] as const) {
      await mobilePage.goto(`${BASE}${path}`, { waitUntil: "networkidle" });
      const overflow = await mobilePage.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
      );
      expect(overflow).toBe(false);
      await mobilePage.screenshot({
        path: `${ARTIFACT_DIR}/verify_${name}_mobile.png`,
        fullPage: false,
      });
    }

    await mobileCtx.close();
  });
});
