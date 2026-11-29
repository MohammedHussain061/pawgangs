"""Automated Playwright browser verification for Google & Apple OAuth on login.html."""

import asyncio
import os

from playwright.async_api import async_playwright

ARTIFACT_DIR = r"C:\Users\Rida\.gemini\antigravity\brain\ba09e756-0805-46a2-b1b8-0654a8d89574"


async def run_verification():
    print("=== Starting Playwright OAuth Browser Verification ===")
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        context = await browser.new_context()
        page = await context.new_page()

        # Step 1: Load login.html
        print("Navigating to http://127.0.0.1:8000/login.html...")
        res = await page.goto("http://127.0.0.1:8000/login.html")
        assert res.status == 200, f"Expected 200, got {res.status}"
        print("Page loaded successfully.")

        # Step 2: Verify social buttons exist
        google_btn = page.locator('button[data-provider="Google"]')
        apple_btn = page.locator('button[data-provider="Apple"]')

        assert await google_btn.is_visible(), "Google button is not visible"
        assert await apple_btn.is_visible(), "Apple button is not visible"
        print("Google and Apple buttons are present and visible.")

        # Step 3: Test URL error parameter prefill (Account Collision state)
        print("Testing account collision error parameter handling...")
        await page.goto("http://127.0.0.1:8000/login.html?error=account_exists_link_required&email=sarah%40furrever.demo")
        status_text = await page.locator("#st").inner_text()
        email_val = await page.locator("#email").input_value()

        assert "An account with this email already exists" in status_text, f"Unexpected status: {status_text}"
        assert email_val == "sarah@furrever.demo", f"Expected prefilled email, got {email_val}"
        print(f"Collision error verified! Status: '{status_text}', Prefilled email: '{email_val}'")

        # Step 4: Capture collision error screenshot
        screenshot_path = os.path.join(ARTIFACT_DIR, "screenshot_oauth_collision_state.png")
        await page.screenshot(path=screenshot_path)
        print(f"Captured screenshot: {screenshot_path}")

        # Step 5: Test clicking Google button
        print("Testing Google button click navigation...")
        # Since GOOGLE_OAUTH_CLIENT_ID is not configured in local .env, authorize redirects back to login with error
        await page.goto("http://127.0.0.1:8000/login.html")
        async with page.expect_navigation():
            await google_btn.click()

        current_url = page.url
        status_after_click = await page.locator("#st").inner_text()
        print(f"Google button clicked. Landed on URL: {current_url}")
        print(f"Status message: {status_after_click}")
        assert "Google" in status_after_click or "google" in current_url.lower()

        # Step 6: Test clicking Apple button
        print("Testing Apple button click navigation...")
        await page.goto("http://127.0.0.1:8000/login.html")
        async with page.expect_navigation():
            await apple_btn.click()

        current_url_apple = page.url
        status_after_apple = await page.locator("#st").inner_text()
        print(f"Apple button clicked. Landed on URL: {current_url_apple}")
        print(f"Status message: {status_after_apple}")
        assert "Apple" in status_after_apple or "apple" in current_url_apple.lower()

        screenshot_final = os.path.join(ARTIFACT_DIR, "screenshot_oauth_buttons.png")
        await page.screenshot(path=screenshot_final)
        print(f"Captured final screenshot: {screenshot_final}")

        await browser.close()
        print("=== Playwright OAuth Browser Verification Complete: SUCCESS ===")


if __name__ == "__main__":
    asyncio.run(run_verification())
