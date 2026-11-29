"""Automated Playwright browser verification for Furever Owner Account Settings.

Verifies:
1. Unauthenticated redirect to /login.html.
2. Authenticated settings page loading and profile data.
3. Password change success and round-trip restore.
4. Google OAuth identity display and Anti-Lockout enforcement on OAuth-only account.
5. Phone verification OTP challenge modal and step progression.
6. Global session logout revoking cookies and redirecting to login.
"""

import asyncio
import uuid
from pathlib import Path

from playwright.async_api import async_playwright
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.modules.auth.security import create_access_token, create_refresh_token

ARTIFACTS_DIR = Path(r"C:\Users\Rida\.gemini\antigravity\brain\ba09e756-0805-46a2-b1b8-0654a8d89574")
BASE_URL = "http://127.0.0.1:8000"
DB_URL = "postgresql+asyncpg://postgres:postgres@localhost:5432/furever_demo"


async def get_db_user(email: str):
    engine = create_async_engine(DB_URL)
    async with engine.connect() as conn:
        res = await conn.execute(
            text("SELECT id, email, hashed_password, phone_number, public_disclosure_acknowledged_at FROM users WHERE email = :email"),
            {"email": email},
        )
        row = res.fetchone()
    await engine.dispose()
    return row


async def run_verification():
    print("=== Starting Playwright Verification for Account Settings ===")
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)

        # -------------------------------------------------------------
        # Test 1: Unauthenticated visitor is redirected to /login.html
        # -------------------------------------------------------------
        print("\n--- Test 1: Unauthenticated Access Redirect ---")
        context_anon = await browser.new_context()
        page_anon = await context_anon.new_page()
        await page_anon.goto(f"{BASE_URL}/settings.html", wait_until="networkidle")
        print(f"Current URL after navigating to /settings.html unauthenticated: {page_anon.url}")
        assert "login" in page_anon.url, f"Expected redirect to login, got {page_anon.url}"
        screenshot_1 = ARTIFACTS_DIR / "screenshot_settings_unauthenticated_redirect.png"
        await page_anon.screenshot(path=str(screenshot_1))
        print(f"Saved: {screenshot_1}")
        await context_anon.close()

        # -------------------------------------------------------------
        # Test 2: Authenticated Owner Login & Settings Page Load
        # -------------------------------------------------------------
        print("\n--- Test 2: Authenticated Owner Access & Profile Display ---")
        context_owner = await browser.new_context()
        page_owner = await context_owner.new_page()

        # Log in via login.html
        await page_owner.goto(f"{BASE_URL}/login.html", wait_until="networkidle")
        await page_owner.fill("#email", "demo.owner@furever.com")
        await page_owner.fill("#pw", "DemoPassword1234!")
        await page_owner.click("#go")
        await page_owner.wait_for_url("**/dashboard*", timeout=10000)
        print(f"Logged in successfully. Navigated to: {page_owner.url}")

        # Navigate to Settings
        await page_owner.goto(f"{BASE_URL}/settings.html", wait_until="networkidle")
        await page_owner.wait_for_selector("#disp-email")
        email_text = await page_owner.text_content("#disp-email")
        print(f"Account email on settings page: {email_text}")
        assert "demo.owner@furever.com" in (email_text or "")

        # Verify password change card is displayed for password account
        pw_change_visible = await page_owner.is_visible("#password-change-container")
        print(f"Password change container visible: {pw_change_visible}")
        assert pw_change_visible is True

        screenshot_2 = ARTIFACTS_DIR / "screenshot_settings_authenticated_owner.png"
        await page_owner.screenshot(path=str(screenshot_2))
        print(f"Saved: {screenshot_2}")

        # -------------------------------------------------------------
        # Test 3: Password Change Flow
        # -------------------------------------------------------------
        print("\n--- Test 3: Password Change ---")
        await page_owner.fill("#cur-pw", "DemoPassword1234!")
        await page_owner.fill("#new-pw", "DemoPasswordUpdated2026!")
        await page_owner.fill("#conf-pw", "DemoPasswordUpdated2026!")
        await page_owner.click("#btn-save-pw")

        # Wait for toast banner
        await page_owner.wait_for_selector("#status-banner.show.success", timeout=10000)
        banner_text = await page_owner.text_content("#banner-text")
        print(f"Password update feedback: {banner_text}")
        assert "Password updated successfully" in (banner_text or "")

        screenshot_3 = ARTIFACTS_DIR / "screenshot_settings_password_changed.png"
        await page_owner.screenshot(path=str(screenshot_3))
        print(f"Saved: {screenshot_3}")

        # Immediately restore original password
        await page_owner.fill("#cur-pw", "DemoPasswordUpdated2026!")
        await page_owner.fill("#new-pw", "DemoPassword1234!")
        await page_owner.fill("#conf-pw", "DemoPassword1234!")
        await page_owner.click("#btn-save-pw")
        await page_owner.wait_for_selector("#status-banner.show.success", timeout=10000)
        print("Password successfully restored to DemoPassword1234!")

        # -------------------------------------------------------------
        # Test 4: Google Identity & Anti-Lockout on OAuth-Only User
        # -------------------------------------------------------------
        print("\n--- Test 4: Google OAuth Display & Anti-Lockout on OAuth-only Account ---")
        oauth_user = await get_db_user("mdaaqil2006@gmail.com")
        assert oauth_user is not None, "mdaaqil2006@gmail.com not found in demo database"
        user_id = oauth_user[0]
        sid = uuid.uuid4()

        access_tok = create_access_token(user_id=user_id, sid=sid)
        refresh_tok = create_refresh_token(user_id=user_id, sid=sid)

        context_oauth = await browser.new_context()
        await context_oauth.add_cookies([
            {"name": "access_token", "value": access_tok, "domain": "127.0.0.1", "path": "/"},
            {"name": "refresh_token", "value": refresh_tok, "domain": "127.0.0.1", "path": "/api/v1/auth"},
        ])

        page_oauth = await context_oauth.new_page()
        await page_oauth.goto(f"{BASE_URL}/settings.html", wait_until="networkidle")

        oauth_email = await page_oauth.text_content("#disp-email")
        print(f"OAuth User email on settings page: {oauth_email}")
        assert "mdaaqil2006@gmail.com" in (oauth_email or "")

        # Verify Google Connected badge
        google_badge = await page_oauth.text_content("#badge-google")
        print(f"Google badge: {google_badge}")
        assert "Connected" in (google_badge or "")

        # Verify OAuth-only notice is displayed and password change is hidden
        oauth_banner_visible = await page_oauth.is_visible("#oauth-only-notice")
        pw_form_visible = await page_oauth.is_visible("#password-change-container")
        print(f"OAuth banner visible: {oauth_banner_visible}, Password form visible: {pw_form_visible}")
        assert oauth_banner_visible is True
        assert pw_form_visible is False

        # Verify Unlink button is disabled with anti-lockout tooltip
        unlink_btn = page_oauth.locator("#btn-unlink-google")
        is_disabled = await unlink_btn.is_disabled()
        btn_title = await unlink_btn.get_attribute("title")
        print(f"Unlink button disabled: {is_disabled}, title: {btn_title}")
        assert is_disabled is True
        assert "only sign-in method" in (btn_title or "")

        screenshot_4 = ARTIFACTS_DIR / "screenshot_settings_oauth_antilockout.png"
        await page_oauth.screenshot(path=str(screenshot_4))
        print(f"Saved: {screenshot_4}")
        await context_oauth.close()

        # -------------------------------------------------------------
        # Test 5: Recovery Phone OTP Workflow & Modal
        # -------------------------------------------------------------
        print("\n--- Test 5: Recovery Phone OTP Workflow Modal ---")
        # Open phone modal
        await page_owner.click("text=Change / Verify Phone")
        await page_owner.wait_for_selector("#phone-modal", state="visible")
        modal_visible = await page_owner.is_visible("#phone-modal")
        print(f"Phone verification modal visible: {modal_visible}")
        assert modal_visible is True

        screenshot_5 = ARTIFACTS_DIR / "screenshot_settings_phone_modal_opened.png"
        await page_owner.screenshot(path=str(screenshot_5))
        print(f"Saved: {screenshot_5}")

        # Fill phone number and trigger challenge
        test_new_phone = "+15559876543"
        await page_owner.fill("#phone-input", test_new_phone)
        await page_owner.click("#btn-send-otp")

        # Verify OTP step is now visible
        await page_owner.wait_for_selector("#phone-step-2", state="visible", timeout=10000)
        otp_step_visible = await page_owner.is_visible("#phone-step-2")
        print(f"OTP verification step 2 visible: {otp_step_visible}")
        assert otp_step_visible is True

        screenshot_6 = ARTIFACTS_DIR / "screenshot_settings_phone_otp_challenge.png"
        await page_owner.screenshot(path=str(screenshot_6))
        print(f"Saved: {screenshot_6}")

        # Close modal
        await page_owner.click(".close-modal")

        # -------------------------------------------------------------
        # Test 6: Sign Out of All Devices (Logout All)
        # -------------------------------------------------------------
        print("\n--- Test 6: Sign Out of All Devices (Global Session Revocation) ---")
        await page_owner.click("text=Sign Out of All Devices")
        await page_owner.wait_for_selector("#logout-all-modal", state="visible")

        screenshot_7 = ARTIFACTS_DIR / "screenshot_settings_logout_all_modal.png"
        await page_owner.screenshot(path=str(screenshot_7))
        print(f"Saved: {screenshot_7}")

        # Confirm logout everywhere
        await page_owner.click("#btn-exec-logout-all")
        await page_owner.wait_for_url("**/login*", timeout=10000)
        print(f"Successfully signed out everywhere. Navigated to: {page_owner.url}")
        assert "login" in page_owner.url

        # Verify trying to revisit settings immediately redirects
        await page_owner.goto(f"{BASE_URL}/settings.html", wait_until="networkidle")
        print(f"Attempting to re-access /settings.html redirects to: {page_owner.url}")
        assert "login" in page_owner.url

        screenshot_8 = ARTIFACTS_DIR / "screenshot_settings_post_logout_all_redirect.png"
        await page_owner.screenshot(path=str(screenshot_8))
        print(f"Saved: {screenshot_8}")

        await context_owner.close()
        await browser.close()

    print("\n=== All Playwright Verifications Completed Successfully! ===")


if __name__ == "__main__":
    asyncio.run(run_verification())
