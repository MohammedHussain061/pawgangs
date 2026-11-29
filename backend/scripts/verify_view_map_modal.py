"""Comprehensive Playwright verification for dashboard View Map modal functionality."""

import asyncio
import os
import uuid
from datetime import UTC, datetime

import asyncpg
import redis
from playwright.async_api import async_playwright

ARTIFACT_DIR = r"C:\Users\Rida\.gemini\antigravity\brain\ba09e756-0805-46a2-b1b8-0654a8d89574"
DEMO_DB_URL = "postgresql://postgres:postgres@localhost:5432/furever_demo"

def clear_rate_limits():
    try:
        r = redis.from_url("redis://127.0.0.1:6379/0")
        keys = r.keys("rl:login:*")
        for k in keys:
            r.delete(k)
    except Exception:
        pass

async def test_view_map_modal():
    print("=== STARTING VIEW MAP MODAL ACCEPTANCE VERIFICATION ===")

    # 1. Connect to DB to get pet IDs
    conn = await asyncpg.connect(DEMO_DB_URL)
    try:
        pets = await conn.fetch("SELECT id, name, status FROM pets ORDER BY name ASC")
        print(f"Loaded {len(pets)} pets from furever_demo:")
        pet_map = {}
        for p in pets:
            print(f"  - {p['name']} ({p['id']}) [status={p['status']}]")
            pet_map[p['name']] = str(p['id'])
    finally:
        await conn.close()

    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        context = await browser.new_context(viewport={"width": 1440, "height": 900})
        page = await context.new_page()

        console_errors = []
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

        # Step 1: Login as demo.owner@furever.com
        print("\n--- 1. Logging in ---")
        clear_rate_limits()
        await page.goto("http://127.0.0.1:8000/login.html")
        await page.fill("#email", "demo.owner@furever.com")
        await page.fill("#pw", "DemoPassword1234!")
        await page.click("#go")
        await page.wait_for_url("**/dashboard.html")
        print("Logged in successfully. On dashboard.")

        # Wait for pets to render
        await page.wait_for_selector(".card-actions .btn-view-map")
        await page.wait_for_timeout(1000)

        # ---------------------------------------------------------
        # Scenario A: Bella (GPS Location Present)
        # ---------------------------------------------------------
        print("\n--- 2. Scenario A: Bella (GPS Location) ---")
        # Find Bella's card
        bella_card = page.locator(".card", has_text="Bella").first
        bella_btn = bella_card.locator(".btn-view-map")
        await bella_btn.click()
        await page.wait_for_selector("#map-modal.open")
        print("Map modal opened for Bella.")

        # Check modal title
        title_text = await page.text_content("#map-modal-title")
        print(f"Modal Title: '{title_text}'")
        assert "Bella" in title_text, f"Expected 'Bella' in title, got: {title_text}"

        # Wait for scan details to load and map to render
        await page.wait_for_timeout(1500)

        banner_text = await page.text_content("#map-modal-status-banner")
        print(f"Banner Text: '{banner_text}'")
        assert "Approximate last scan area" in banner_text, f"Banner missing approximate text: {banner_text}"
        assert ("Chennai" in banner_text or "Approximate area" in banner_text), f"Banner missing coarse location: {banner_text}"
        assert "5 km uncertainty circle" in banner_text, f"Banner missing uncertainty radius: {banner_text}"

        # Verify Google Maps canvas rendered
        map_canvas = page.locator("#map-modal-container .gm-style")
        canvas_count = await map_canvas.count()
        print(f"Google Maps gm-style canvas count: {canvas_count}")
        assert canvas_count >= 1, "Google Maps canvas not found in modal!"

        # Verify container dimensions are non-zero
        box = await page.locator("#map-modal-container").bounding_box()
        print(f"Map modal container bbox: width={box['width']}, height={box['height']}")
        assert box['width'] > 200 and box['height'] > 200, "Map container has invalid dimensions!"

        # Verify NO exact marker exists (only circle overlay)
        markers = await page.locator('#map-modal-container img[src*="spotlight"], #map-modal-container div[role="button"][title]').count()
        print(f"Exact markers detected: {markers} (strictly expected: 0)")
        assert markers == 0, f"Privacy violation: exact marker found on owner map! Count={markers}"

        # Capture desktop screenshot
        desktop_screenshot = os.path.join(ARTIFACT_DIR, "screenshot_phase5_view_map_modal_desktop.png")
        await page.screenshot(path=desktop_screenshot)
        print(f"Saved desktop screenshot to: {desktop_screenshot}")

        # Test close button
        await page.click('#map-modal button.close-modal[data-modal="map-modal"]')
        await page.wait_for_timeout(300)
        is_open = await page.locator("#map-modal").evaluate("el => el.classList.contains('open')")
        print(f"Modal open status after close button: {is_open}")
        assert not is_open, "Modal did not close after clicking close button"

        # ---------------------------------------------------------
        # Scenario B: Milo (Location Denied by Finder)
        # ---------------------------------------------------------
        print("\n--- 3. Scenario B: Milo (Location Denied) ---")
        milo_card = page.locator(".card", has_text="Milo").first
        milo_btn = milo_card.locator(".btn-view-map")
        await milo_btn.click()
        await page.wait_for_selector("#map-modal.open")
        print("Map modal opened for Milo.")

        await page.wait_for_timeout(1000)
        milo_title = await page.text_content("#map-modal-title")
        print(f"Milo Modal Title: '{milo_title}'")
        assert "Milo" in milo_title

        milo_banner = await page.text_content("#map-modal-status-banner")
        print(f"Milo Banner: '{milo_banner}'")
        assert "Location not shared by finder" in milo_banner

        milo_box = await page.text_content("#map-modal-container")
        print(f"Milo Container Content: '{milo_box}'")
        assert "Location Not Shared" in milo_box
        assert "without granting location permission" in milo_box

        # Confirm no gm-style Google Maps is present
        milo_canvas = await page.locator("#map-modal-container .gm-style").count()
        assert milo_canvas == 0, "Google Maps canvas should NOT be rendered when location is not shared!"

        # Test Escape key closing
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(300)
        is_open = await page.locator("#map-modal").evaluate("el => el.classList.contains('open')")
        print(f"Modal open status after Escape: {is_open}")
        assert not is_open, "Modal did not close after Escape key"

        # ---------------------------------------------------------
        # Scenario C: Luna (No Scans Recorded)
        # ---------------------------------------------------------
        print("\n--- 4. Scenario C: Luna (No Scans) ---")
        luna_card = page.locator(".card", has_text="Luna").first
        luna_btn = luna_card.locator(".btn-view-map")
        await luna_btn.click()
        await page.wait_for_selector("#map-modal.open")

        await page.wait_for_timeout(1000)
        luna_title = await page.text_content("#map-modal-title")
        print(f"Luna Modal Title: '{luna_title}'")
        assert "Luna" in luna_title

        luna_banner = await page.text_content("#map-modal-status-banner")
        print(f"Luna Banner: '{luna_banner}'")
        assert "No scans recorded yet" in luna_banner

        luna_box = await page.text_content("#map-modal-container")
        print(f"Luna Container Content: '{luna_box}'")
        assert "No Scans Recorded" in luna_box

        # Test backdrop click closing
        await page.locator("#map-modal").click(position={"x": 10, "y": 10})
        await page.wait_for_timeout(300)
        is_open = await page.locator("#map-modal").evaluate("el => el.classList.contains('open')")
        print(f"Modal open status after backdrop click: {is_open}")
        assert not is_open, "Modal did not close after clicking backdrop"

        # ---------------------------------------------------------
        # Scenario D: Notification Card "View Map" Button
        # ---------------------------------------------------------
        print("\n--- 5. Scenario D: Notification Card 'View Map' Button ---")
        notif_btn = page.locator("#notif-container .btn-view-map").first
        if await notif_btn.count() > 0:
            print("Found View Map button inside notification item.")
            await notif_btn.click()
            await page.wait_for_selector("#map-modal.open")
            print("Modal opened from notification item!")
            await page.wait_for_timeout(500)
            await page.keyboard.press("Escape")
            await page.wait_for_timeout(300)
        else:
            print("No notifications with pet_id found.")

        # ---------------------------------------------------------
        # Scenario E: Stale Coordinate Protection
        # ---------------------------------------------------------
        print("\n--- 6. Scenario E: Stale Coordinate Protection ---")
        # Bella currently has GPS coordinates (UUID: d1c32853-0957-4154-b713-514e993b813f).
        # Now let's simulate a NEW scan for Bella where the finder declined location sharing.
        conn = await asyncpg.connect(DEMO_DB_URL)
        test_scan_id = uuid.uuid4()
        bella_id = uuid.UUID("d1c32853-0957-4154-b713-514e993b813f")
        tag_id = uuid.UUID("b01c9ea9-5488-4d20-93a8-2cb044bea04c")
        try:

            now = datetime.now(UTC)
            await conn.execute(
                """
                INSERT INTO scan_events (
                    id, tag_id, pet_id, location_provenance, location_consent_status,
                    coarse_area, created_at
                ) VALUES ($1, $2, $3, 'none', 'denied', 'Location not shared', $4)
                """,
                test_scan_id, tag_id, bella_id, now
            )
            print("Inserted new scan for Bella with location_provenance='none' and location_consent_status='denied'.")

            # Reload or re-click Bella View Map
            await bella_card.locator(".btn-view-map").click()
            await page.wait_for_selector("#map-modal.open")
            await page.wait_for_timeout(1000)

            bella_stale_banner = await page.text_content("#map-modal-status-banner")
            print(f"Bella banner after location-denied scan: '{bella_stale_banner}'")
            assert "Location not shared by finder" in bella_stale_banner, "Stale banner should show location not shared!"

            bella_stale_box = await page.text_content("#map-modal-container")
            print(f"Bella container after location-denied scan: '{bella_stale_box}'")
            assert "Location Not Shared" in bella_stale_box, "Stale box should show Location Not Shared!"

            # Ensure gm-style Google Maps is NOT rendered
            stale_canvas = await page.locator("#map-modal-container .gm-style").count()
            print(f"Canvas count for Bella with newest scan location denied: {stale_canvas}")
            assert stale_canvas == 0, "Privacy violation! Stale map coordinates displayed after newest scan denied location!"

            await page.keyboard.press("Escape")
            await page.wait_for_timeout(300)
        finally:
            # Clean up the test scan
            await conn.execute("DELETE FROM scan_events WHERE id = $1", test_scan_id)
            print("Cleaned up temporary test scan. Bella's original scan restored.")
            await conn.close()

        # ---------------------------------------------------------
        # Scenario F: Mobile Viewport (390 x 844)
        # ---------------------------------------------------------
        print("\n--- 7. Scenario F: Mobile Viewport (390 x 844) ---")
        mobile_context = await browser.new_context(
            viewport={"width": 390, "height": 844},
            is_mobile=True,
            has_touch=True
        )
        mobile_page = await mobile_context.new_page()
        clear_rate_limits()
        await mobile_page.goto("http://127.0.0.1:8000/login.html")
        await mobile_page.fill("#email", "demo.owner@furever.com")
        await mobile_page.fill("#pw", "DemoPassword1234!")
        await mobile_page.click("#go")
        await mobile_page.wait_for_url("**/dashboard.html")
        await mobile_page.wait_for_selector(".card-actions .btn-view-map")
        await mobile_page.wait_for_timeout(1000)

        # Open Bella on mobile
        m_bella_btn = mobile_page.locator(".card", has_text="Bella").first.locator(".btn-view-map")
        await m_bella_btn.click()
        await mobile_page.wait_for_selector("#map-modal.open")
        await mobile_page.wait_for_timeout(1500)

        mobile_screenshot = os.path.join(ARTIFACT_DIR, "screenshot_phase5_view_map_modal_mobile.png")
        await mobile_page.screenshot(path=mobile_screenshot)
        print(f"Saved mobile screenshot to: {mobile_screenshot}")

        mobile_box = await mobile_page.locator("#map-modal-container").bounding_box()
        print(f"Mobile map modal container bbox: width={mobile_box['width']}, height={mobile_box['height']}")
        assert mobile_box['width'] > 200 and mobile_box['height'] > 200, "Mobile map container has invalid dimensions!"

        # Check console errors
        print(f"\nTotal browser console errors: {len(console_errors)}")
        for err in console_errors:
            print(f"  Console error: {err}")
        assert len(console_errors) == 0, f"Unexpected browser console errors: {console_errors}"

        await browser.close()
        print("\n=== ALL VIEW MAP MODAL ACCEPTANCE TESTS PASSED! ===")

if __name__ == "__main__":
    asyncio.run(test_view_map_modal())
