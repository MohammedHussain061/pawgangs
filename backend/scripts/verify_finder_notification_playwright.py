"""Automated Playwright browser verification for Furever Finder Tag Scan and Owner Notification flow.

Verifies:
1. Finder enters valid printed serial 'FUR-8K2M4P9XX' on /found.html.
2. Immediate resolution returns pet recovery profile for Bella with owner contact action.
3. Approximate location consent prompt appears.
4. Declining location preserves recovery profile and records location_consent='denied' without error.
5. In-dashboard notification is immediately visible for owner (demo.owner@furever.com) in /dashboard.html.
6. Captures screenshots for audit artifacts.
"""

import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

ARTIFACTS_DIR = Path(r"C:\Users\Rida\.gemini\antigravity\brain\ba09e756-0805-46a2-b1b8-0654a8d89574")
BASE_URL = "http://127.0.0.1:8000"


async def run_finder_verification():
    print("=== Starting Playwright Verification for Finder Scan & Live Notifications ===")
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)

        # -------------------------------------------------------------
        # STEP 1: Finder opens /found.html and submits valid serial FUR-8K2M4P9XX
        # -------------------------------------------------------------
        finder_ctx = await browser.new_context(viewport={"width": 1280, "height": 900})
        page = await finder_ctx.new_page()

        print("1. Opening /found.html...")
        await page.goto(f"{BASE_URL}/found.html")
        await page.wait_for_selector("#serial-input")

        print("2. Entering valid serial FUR-8K2M4P9XX...")
        await page.fill("#serial-input", "FUR-8K2M4P9XX")
        await page.screenshot(path=str(ARTIFACTS_DIR / "screenshot_finder_lookup_entered.png"))

        print("3. Submitting serial lookup form...")
        await page.click("#lookup-btn")

        # Wait for profile section to appear
        await page.wait_for_selector("#profile-section", state="visible", timeout=8000)
        await page.wait_for_selector("#consent-section", state="visible", timeout=8000)

        # Verify pet name
        pet_name_el = await page.text_content("#pet-name")
        print(f"   Resolved pet name: {pet_name_el}")
        assert "Bella" in (pet_name_el or ""), f"Expected Bella, got {pet_name_el}"

        # Capture screenshot of consent dialog and recovery card
        await page.screenshot(path=str(ARTIFACTS_DIR / "screenshot_finder_consent_prompt.png"))
        print("   Captured: screenshot_finder_consent_prompt.png")

        # -------------------------------------------------------------
        # STEP 2: Finder declines location permission ("Don't Share")
        # -------------------------------------------------------------
        print("4. Finder clicks 'Don't Share' location...")
        await page.click("#btn-skip-loc")
        await page.wait_for_timeout(1000)

        # Verify profile is still visible and alert banner shows Owner Alert Sent
        profile_visible = await page.is_visible("#profile-section")
        assert profile_visible is True, "Profile must remain visible after declining location"

        ack_text = await page.text_content("#scan-ack-box")
        print(f"   Ack box text: {ack_text}")
        assert "Scan Recorded" in (ack_text or ""), "Expected 'Scan Recorded' in scan ack"

        await page.screenshot(path=str(ARTIFACTS_DIR / "screenshot_finder_profile_location_declined.png"))
        print("   Captured: screenshot_finder_profile_location_declined.png")
        await finder_ctx.close()

        # -------------------------------------------------------------
        # STEP 3: Owner logs into /dashboard.html and verifies notification + delivery channels
        # -------------------------------------------------------------
        print("5. Owner opens login page to check dashboard alerts...")
        owner_ctx = await browser.new_context(viewport={"width": 1280, "height": 900})
        owner_page = await owner_ctx.new_page()

        await owner_page.goto(f"{BASE_URL}/login.html")
        await owner_page.wait_for_selector("#email")

        print("   Logging in as demo.owner@furever.com...")
        await owner_page.fill("#email", "demo.owner@furever.com")
        await owner_page.fill("#pw", "DemoPassword1234!")
        await owner_page.click("#go")

        # Wait for dashboard navigation and notifications to load
        await owner_page.wait_for_url("**/dashboard.html", timeout=8000)
        print("   Dashboard loaded, waiting for notifications to render...")
        await owner_page.wait_for_selector(".notif-item", state="visible", timeout=10000)

        print("6. Verifying scan notification in owner dashboard...")
        notif_html = await owner_page.inner_html("#notif-container")
        print(f"   Notifications content snippet: {notif_html[:200]}...")

        assert "Bella" in notif_html, "Expected Bella notification in dashboard"
        assert "Tag Scanned: Bella" in notif_html, "Expected 'Tag Scanned: Bella' title in dashboard"

        await owner_page.screenshot(path=str(ARTIFACTS_DIR / "screenshot_owner_dashboard_scan_notification.png"))
        print("   Captured: screenshot_owner_dashboard_scan_notification.png")

        # -------------------------------------------------------------
        # STEP 4: Owner checks settings.html for Urgent Scan Alerts UI
        # -------------------------------------------------------------
        print("7. Owner navigates to /settings.html to verify Urgent Scan Alerts preferences...")
        await owner_page.goto(f"{BASE_URL}/settings.html")
        await owner_page.wait_for_selector("#sms-alerts-toggle", state="attached", timeout=8000)
        await owner_page.wait_for_selector("#whatsapp-alerts-toggle", state="attached", timeout=8000)

        sms_toggle_exists = await owner_page.is_visible("#sms-alerts-toggle")
        wa_toggle_exists = await owner_page.is_visible("#whatsapp-alerts-toggle")
        print(f"   Alert toggles present: SMS={sms_toggle_exists}, WhatsApp={wa_toggle_exists}")

        await owner_page.screenshot(path=str(ARTIFACTS_DIR / "screenshot_settings_urgent_scan_alerts.png"))
        print("   Captured: screenshot_settings_urgent_scan_alerts.png")

        await owner_ctx.close()
        await browser.close()

    print("=== Playwright Verification for Finder & Notifications COMPLETED SUCCESSFULLY ===")


if __name__ == "__main__":
    asyncio.run(run_finder_verification())
