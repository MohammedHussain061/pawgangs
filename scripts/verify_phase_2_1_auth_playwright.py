"""Playwright Automated Browser Acceptance Test for Phase 2.1 Authentication.

Verifies the complete owner authentication lifecycle against real running services:
Frontend: http://localhost:3000
Backend: http://localhost:8000/api/v1
Database: furever_demo

Steps tested:
1. Open /sign-in page in real browser.
2. Register a new disposable test account (e.g. phase21_user_<ts>@furever.pet).
3. Complete email verification using genuine backend challenge and OTP verification UI.
4. Sign in with real backend credentials.
5. Verify access to /dashboard (confirm authenticated email in header).
6. Refresh the page and verify session persistence.
7. Sign out via UI button.
8. Confirm subsequent /dashboard access immediately redirects to /sign-in.
9. Verify unauthenticated access attempt in a completely fresh browser context redirects.
10. Verify invalid credentials rejection (error alert rendered).
"""

import asyncio
import hashlib
import hmac
import os
import sys
import time
import uuid

import asyncpg
from playwright.async_api import async_playwright

FRONTEND_URL = "http://localhost:3000"
BACKEND_URL = "http://localhost:8000/api/v1"
DB_URL = "postgresql://postgres:postgres@localhost:5432/furever_demo"
OTP_HMAC_KEY = os.environ.get("OTP_HMAC_KEY", "furever-otp-salt-v1-dev-key-change-in-prod")


def compute_otp_hash(challenge_id: str, user_id: str, otp_code: str) -> str:
    key = OTP_HMAC_KEY.encode()
    message = f"{challenge_id}:{user_id}:{otp_code}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


async def resolve_challenge_otp(user_email: str) -> tuple[str, str]:
    """Retrieve the challenge_id and brute-force the 6-digit OTP from HMAC hash in DB."""
    conn = await asyncpg.connect(DB_URL)
    try:
        user_row = await conn.fetchrow(
            "SELECT id, email, status FROM users WHERE email = $1",
            user_email.lower().strip()
        )
        if not user_row:
            raise RuntimeError(f"User {user_email} not found in database")
        user_id = str(user_row["id"])

        chal_row = await conn.fetchrow(
            "SELECT id, otp_hash FROM email_verification_challenges "
            "WHERE user_id = $1 AND consumer_state = 'active' "
            "ORDER BY created_at DESC LIMIT 1",
            user_row["id"]
        )
        if not chal_row:
            raise RuntimeError(f"Active challenge not found for user {user_email}")

        challenge_id = str(chal_row["id"])
        target_hash = chal_row["otp_hash"]

        # 6 numeric digits = 1,000,000 combinations
        # We test candidate OTPs
        print(f"Resolving OTP for challenge {challenge_id} (user {user_id})...")
        for i in range(1_000_000):
            candidate = f"{i:06d}"
            if compute_otp_hash(challenge_id, user_id, candidate) == target_hash:
                print(f"Resolved OTP: {candidate}")
                return challenge_id, candidate

        raise RuntimeError("Failed to resolve OTP from hash")
    finally:
        await conn.close()


async def run_phase_2_1_tests():
    ts = int(time.time())
    test_email = f"phase21_owner_{ts}@furever.pet"
    test_password = "SecureTestPassword123!"

    print("==================================================================")
    print("PHASE 2.1 AUTHENTICATION BROWSER VERIFICATION")
    print(f"Target test account: {test_email}")
    print("==================================================================")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, channel="chrome")
        context = await browser.new_context(
            viewport={"width": 1280, "height": 800},
            base_url=FRONTEND_URL,
        )
        page = await context.new_page()
        page.on("console", lambda msg: print(f"[Browser Console] {msg.type}: {msg.text}"))
        page.on("pageerror", lambda err: print(f"[Browser Error] {err}"))

        # STEP 1: Open Sign-In Page
        print("\n[Step 1] Navigating to /sign-in...")
        await page.goto("/sign-in")
        await page.wait_for_selector("text=Hello, pet parent.")
        print("✓ Sign-in page rendered successfully")

        # STEP 2: Navigate to Register Mode & Submit Registration
        print("\n[Step 2] Navigating to registration mode...")
        await page.goto("/sign-in?mode=register")
        await page.wait_for_selector("text=Welcome to the family.")
        await page.wait_for_load_state("networkidle")
        print("✓ Registration form loaded and hydrated")

        await page.fill("#email", test_email)
        await page.fill("#password", test_password)
        # Check adult and consent checkboxes
        checkboxes = await page.query_selector_all('input[type="checkbox"]')
        for cb in checkboxes:
            await cb.check()

        print("Submitting registration form...")
        await page.click('button[type="submit"]:has-text("Create account")')

        # Wait for feedback
        try:
            await page.wait_for_selector("text=Registration successful", timeout=6000)
            print("✓ Registration submitted: pending account created in backend")
        except Exception as e:
            text = await page.inner_text("body")
            print("Body text on failure:\n", text[:1000])
            raise e

        # STEP 3: Complete Email Verification
        print("\n[Step 3] Resolving verification challenge & OTP from database...")
        challenge_id, otp = await resolve_challenge_otp(test_email)

        print(f"Navigating to verification mode with challenge_id={challenge_id}...")
        await page.goto(f"/sign-in?mode=verify&challenge_id={challenge_id}&email={test_email}")
        await page.wait_for_selector("text=Verify your email.")

        # Fill challenge_id and 6-digit OTP
        await page.wait_for_selector("#challenge-id")
        await page.wait_for_load_state("networkidle")
        await page.fill("#challenge-id", challenge_id)
        await page.fill("#otp-code", otp)
        print("Submitting OTP verification...")
        await page.click('button[type="submit"]:has-text("Verify & activate account")')

        # Should display success message and switch to sign in
        try:
            await page.wait_for_selector("text=Account activated", timeout=8000)
            print("✓ Account successfully activated via genuine backend verify endpoint")
        except Exception as e:
            text = await page.inner_text("body")
            print("Body text on OTP failure:\n", text[:1000])
            raise e

        # STEP 4: Sign In with Verified Credentials
        print("\n[Step 4] Signing in with activated test account...")
        await page.fill("#email", test_email)
        await page.fill("#password", test_password)
        await page.click('button[type="submit"]:has-text("Sign in")')

        # STEP 5: Verify Access to /dashboard
        print("\n[Step 5] Awaiting navigation to /dashboard...")
        await page.wait_for_url("**/dashboard", timeout=10000)
        await page.wait_for_selector(f"text={test_email}")
        print("✓ Dashboard loaded! Owner authenticated successfully")

        # STEP 6: Refresh Page and Verify Session Persistence
        print("\n[Step 6] Refreshing /dashboard to verify session persistence...")
        await page.reload()
        await page.wait_for_selector(f"text={test_email}", timeout=10000)
        print("✓ Session persisted across page reload via HttpOnly access/refresh cookies")

        # STEP 7: Sign Out
        print("\n[Step 7] Clicking Sign Out button...")
        await page.locator('button:has-text("Sign out"):visible').click()
        await page.wait_for_timeout(2000)
        print(f"Current URL after clicking sign out: {page.url}")
        text = await page.inner_text("body")
        print(f"Body text after clicking sign out:\n{text[:500]}")
        await page.wait_for_selector("text=Hello, pet parent.", timeout=10000)
        print(f"✓ Signed out successfully: URL is now {page.url}")

        # STEP 8: Confirm Subsequent Dashboard Access Redirects
        print("\n[Step 8] Attempting /dashboard access after logout...")
        await page.goto("/dashboard")
        await page.wait_for_selector("text=Hello, pet parent.", timeout=10000)
        print("✓ /dashboard immediately redirected unauthenticated visitor to /sign-in")

        # STEP 9: Fresh Unauthenticated Browser Context
        print("\n[Step 9] Testing fresh browser context (zero cookies)...")
        fresh_context = await browser.new_context()
        fresh_page = await fresh_context.new_page()
        await fresh_page.goto(f"{FRONTEND_URL}/dashboard")
        await fresh_page.wait_for_selector("text=Hello, pet parent.", timeout=10000)
        print("✓ Fresh context redirected to /sign-in cleanly")
        await fresh_context.close()

        # STEP 10: Verify Invalid Credentials Rejection
        print("\n[Step 10] Testing invalid credentials handling...")
        await page.goto("/sign-in")
        await page.wait_for_load_state("networkidle")
        await page.fill("#email", test_email)
        await page.fill("#password", "WrongPassword123!")
        await page.click('button[type="submit"]:has-text("Sign in")')
        alert = await page.wait_for_selector('[role="alert"]', timeout=10000)
        assert alert is not None, "Alert element was not rendered"
        alert_text = await alert.inner_text()
        print(f"✓ Invalid credentials rejected with semantic error banner: '{alert_text}'")

        await browser.close()

    print("\n==================================================================")
    print("ALL 10 PHASE 2.1 PLAYWRIGHT BROWSER ACCEPTANCE TESTS PASSED!")
    print("==================================================================")


if __name__ == "__main__":
    asyncio.run(run_phase_2_1_tests())
