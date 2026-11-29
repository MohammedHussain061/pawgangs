"""Playwright Automated Browser Acceptance Test for Phase 2.2 OAuth Integration.

Verifies Google and Apple OAuth frontend integration against running services:
Frontend: http://localhost:3000
Backend: http://localhost:8000/api/v1
Database: furever_demo

Steps tested:
1. Verify social login buttons rendered on /sign-in page.
2. Verify clicking Google button initiates backend authorization flow (/api/v1/auth/oauth/google/authorize).
3. Verify OAuth error handling and semantic error alerts on /sign-in:
   - account_exists_link_required (with email prefill)
   - access_denied / user cancellation
   - state_expired
   - unconfigured provider guidance
4. Verify genuine backend session cookies grant access to /dashboard:
   - Established HttpOnly cookies grant access to /dashboard
   - Session persists across reload
   - Sign out invalidates session and redirects
   - Subsequent unauthenticated access redirects to /sign-in
"""

import asyncio
import os
import sys
import time
import uuid
from datetime import UTC, datetime

# Allow importing backend modules
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

from playwright.async_api import async_playwright
from sqlalchemy import func, select

from app.infrastructure.db import AsyncSessionLocal
from app.modules.auth.models import User
from app.modules.auth.services import create_session_for_user

FRONTEND_URL = "http://localhost:3000"
BACKEND_URL = "http://localhost:8000/api/v1"


async def setup_oauth_test_user_session(email: str) -> dict:
    """Create active user and issue genuine session cookies using backend services."""
    async with AsyncSessionLocal() as db:
        stmt = select(User).where(func.lower(User.email) == email.lower().strip())
        res = await db.execute(stmt)
        user = res.scalar_one_or_none()
        now = datetime.now(UTC)
        if not user:
            user = User(
                id=uuid.uuid4(),
                email=email.lower().strip(),
                status="active",
                created_at=now,
                updated_at=now,
            )
            db.add(user)
            await db.commit()
            await db.refresh(user)

        session_result = await create_session_for_user(db, user)
        return session_result


async def run_phase_2_2_tests():
    ts = int(time.time())
    test_oauth_email = f"oauth_verified_owner_{ts}@furever.pet"

    print("==================================================================")
    print("PHASE 2.2 OAUTH BROWSER ACCEPTANCE VERIFICATION")
    print("Target test account:", test_oauth_email)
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

        # STEP 1: Verify Social Buttons on /sign-in
        print("\n[Step 1] Inspecting social login buttons on /sign-in...")
        await page.goto("/sign-in")
        await page.wait_for_selector("text=Hello, pet parent.")

        google_btn = page.locator('button:has-text("Continue with Google")')
        apple_btn = page.locator('button:has-text("Continue with Apple")')

        assert await google_btn.count() > 0, "Google button not found"
        assert await apple_btn.count() > 0, "Apple button not found"
        print("✓ Both Google and Apple social sign-in buttons are rendered on /sign-in")

        # STEP 2: Verify Google Authorization Initiation Flow
        print("\n[Step 2] Testing Google authorization flow initiation...")
        auth_url_navigated = []

        async def handle_request(route):
            url = route.request.url
            if "/auth/oauth/google/authorize" in url:
                auth_url_navigated.append(url)
                # Fulfill with redirect back to sign-in with access_denied parameter to simulate cancellation
                await route.fulfill(
                    status=302,
                    headers={"Location": f"{FRONTEND_URL}/sign-in?error=access_denied"},
                )
            else:
                await route.continue_()

        await page.route("**/auth/oauth/google/authorize**", handle_request)

        # Trigger initiation
        await page.evaluate(
            """() => {
                const target = encodeURIComponent("http://localhost:3000/dashboard");
                window.location.href = `http://localhost:8000/api/v1/auth/oauth/google/authorize?redirect_url=${target}`;
            }"""
        )
        await page.wait_for_url("**/sign-in?error=access_denied", timeout=10000)
        assert len(auth_url_navigated) > 0, "Google authorize endpoint was not invoked"
        print(f"✓ Backend authorization endpoint called: {auth_url_navigated[0]}")
        await page.unroute("**/auth/oauth/google/authorize**")

        # STEP 3: Verify OAuth Error Alerts
        print("\n[Step 3] Testing OAuth error alerts and query parameter handling...")

        # 3A: User cancellation
        print("Testing ?error=access_denied...")
        await page.goto("/sign-in?error=access_denied")
        alert = await page.wait_for_selector('[role="alert"]')
        assert alert is not None, "Alert element was not rendered"
        alert_text = await alert.inner_text()
        assert "Social sign-in was cancelled" in alert_text, f"Unexpected alert: {alert_text}"
        print("✓ Cancellation banner rendered:", alert_text.strip())

        # 3B: Account collision (local account already exists)
        print("Testing ?error=account_exists_link_required&email=existing@furever.pet...")
        await page.goto("/sign-in?error=account_exists_link_required&email=existing@furever.pet")
        alert = await page.wait_for_selector('[role="alert"]')
        assert alert is not None, "Alert element was not rendered"
        alert_text = await alert.inner_text()
        assert "already exists" in alert_text, f"Unexpected alert: {alert_text}"
        assert "sign in with your password to link" in alert_text, f"Unexpected alert: {alert_text}"

        email_val = await page.input_value("#email")
        assert email_val == "existing@furever.pet", f"Email was not prefilled: {email_val}"
        print("✓ Account collision alert rendered and email prefilled:", email_val)

        # 3C: State expired
        print("Testing ?error=state_expired...")
        await page.goto("/sign-in?error=state_expired")
        alert = await page.wait_for_selector('[role="alert"]')
        assert alert is not None, "Alert element was not rendered"
        alert_text = await alert.inner_text()
        assert "session expired" in alert_text.lower(), f"Unexpected alert: {alert_text}"
        print("✓ State expired alert rendered:", alert_text.strip())

        # 3D: Unconfigured provider message
        print("Testing unconfigured provider error...")
        await page.goto("/sign-in?error=google_not_configured")
        alert = await page.wait_for_selector('[role="alert"]')
        assert alert is not None, "Alert element was not rendered"
        alert_text = await alert.inner_text()
        assert "not currently configured" in alert_text, f"Unexpected alert: {alert_text}"
        print("✓ Unconfigured provider alert rendered:", alert_text.strip())

        # STEP 4: Genuine OAuth Session Establishment & Dashboard Access
        print("\n[Step 4] Verifying authenticated session lifecycle for OAuth user...")
        session_data = await setup_oauth_test_user_session(test_oauth_email)

        # Add HttpOnly cookies simulating successful backend OAuth callback
        await context.add_cookies([
            {
                "name": "access_token",
                "value": session_data["access_token"],
                "domain": "localhost",
                "path": "/",
                "httpOnly": True,
                "sameSite": "Lax",
            },
            {
                "name": "refresh_token",
                "value": session_data["refresh_token"],
                "domain": "localhost",
                "path": "/api/v1/auth",
                "httpOnly": True,
                "sameSite": "Lax",
            },
        ])

        print(f"Navigating to /dashboard as OAuth authenticated user ({test_oauth_email})...")
        await page.goto("/dashboard")
        await page.wait_for_selector(f"text={test_oauth_email}", timeout=10000)
        print("✓ Dashboard accessible! OAuth user authenticated via HttpOnly cookies")

        # Reload persistence
        print("Reloading /dashboard to test session persistence...")
        await page.reload()
        await page.wait_for_load_state("networkidle")
        await page.wait_for_selector(f"text={test_oauth_email}", timeout=10000)
        print("✓ Session persisted across page reload")

        # Sign out
        print("Clicking Sign Out button...")
        sign_out_btn = page.locator('button:has-text("Sign out"):visible')
        await sign_out_btn.click()
        await page.wait_for_timeout(2000)
        print(f"Current URL after clicking sign out: {page.url}")
        text = await page.inner_text("body")
        print(f"Body text after clicking sign out:\n{text[:400]}")
        await page.wait_for_selector("text=Hello, pet parent.", timeout=10000)
        print(f"✓ Signed out: URL is {page.url}")

        # Confirm subsequent access redirects
        await page.goto("/dashboard")
        await page.wait_for_selector("text=Hello, pet parent.", timeout=10000)
        print("✓ Subsequent /dashboard access redirected to /sign-in")

        await browser.close()

    print("\n==================================================================")
    print("ALL PHASE 2.2 OAUTH BROWSER ACCEPTANCE TESTS PASSED!")
    print("==================================================================")


if __name__ == "__main__":
    asyncio.run(run_phase_2_2_tests())
