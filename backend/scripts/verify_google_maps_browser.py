"""Automated Playwright browser verification for Google Maps integration in Furever."""

import asyncio
import json
from pathlib import Path

from playwright.async_api import async_playwright

ARTIFACT_DIR = Path(r"C:\Users\Rida\.gemini\antigravity\brain\ba09e756-0805-46a2-b1b8-0654a8d89574")
CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BASE_URL = "http://127.0.0.1:8000"

DEMO_EMAIL = "demo.owner@furever.com"
DEMO_PASSWORD = "DemoPassword1234!"


async def main() -> None:
    results: dict = {
        "google_maps_js_loaded": False,
        "google_maps_initialized": False,
        "map_tiles_loaded": False,
        "tiles_count": 0,
        "auth_errors": [],
        "console_errors": [],
        "failed_requests": [],
        "bella": {},
        "milo": {},
        "luna": {},
    }

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            executable_path=CHROME_PATH,
            headless=True,
            args=["--disable-web-security", "--allow-running-insecure-content"]
        )
        context = await browser.new_context(viewport={"width": 1280, "height": 900})
        page = await context.new_page()

        # Monitor console messages
        def on_console(msg):
            text = msg.text
            if msg.type == "error":
                results["console_errors"].append(text)
            for err_type in ["RefererNotAllowedMapError", "BillingNotEnabledMapError", "InvalidKeyMapError", "ApiNotActivatedMapError"]:
                if err_type in text:
                    results["auth_errors"].append(err_type)

        page.on("console", on_console)

        # Monitor network requests
        def on_response(resp):
            url = resp.url
            status = resp.status
            if "/auth/web/login" in url:
                print(f"[AUTH] /auth/web/login responded with {status}")
            if "maps.googleapis.com/maps/api/js" in url:
                results["google_maps_js_loaded"] = (status == 200)
            if "maps.googleapis.com" in url and ("/vt" in url or "/geometry" in url or "/place" in url or "/style" in url):
                if status == 200:
                    results["map_tiles_loaded"] = True
                    results["tiles_count"] += 1
            if status >= 400:
                clean_url = url.split("?")[0]
                results["failed_requests"].append({"url": clean_url, "status": status})

        page.on("response", on_response)

        print("[1] Navigating to login page...")
        await page.goto(f"{BASE_URL}/login.html", wait_until="networkidle")

        print("[2] Filling demo login credentials...")
        await page.fill("#email", DEMO_EMAIL)
        await page.fill("#pw", DEMO_PASSWORD)
        await page.click("#go")

        print("[3] Waiting for dashboard navigation...")
        try:
            await page.wait_for_url("**/dashboard*", timeout=10000)
        except Exception as e:
            status_text = await page.text_content("#stat")
            print(f"[ERROR] Failed to navigate to dashboard! Status message on page: {status_text}")
            raise e
        await page.wait_for_load_state("networkidle")
        await asyncio.sleep(2.0)

        # 4. Check Google Maps initialization
        gm_initialized = await page.evaluate("() => typeof window.google !== 'undefined' && typeof window.google.maps !== 'undefined'")
        results["google_maps_initialized"] = bool(gm_initialized)
        print(f"[4] Google Maps JS API initialized (window.google.maps): {gm_initialized}")

        # Wait a moment for pet list and map to render
        await asyncio.sleep(2.0)

        # Verify Bella (Location Shared state)
        print("[5] Verifying Bella (Location Shared)...")
        # Ensure Bella is selected
        await page.select_option("#map-pet-select", label="Bella (dog)")
        await asyncio.sleep(2.0)

        bella_banner = await page.text_content("#map-status-banner")
        has_gm_style = await page.evaluate("() => document.querySelector('#map-container .gm-style') !== null")
        circle_radius = await page.evaluate("() => window.currentCircle ? window.currentCircle.getRadius() : null")
        circle_center = await page.evaluate("() => window.currentCircle ? {lat: window.currentCircle.getCenter().lat(), lng: window.currentCircle.getCenter().lng()} : null")
        has_marker = await page.evaluate("() => typeof window.currentMarker !== 'undefined' && window.currentMarker !== null")

        results["bella"] = {
            "banner_text": bella_banner.strip() if bella_banner else "",
            "gm_style_container_present": bool(has_gm_style),
            "circle_radius_meters": circle_radius,
            "circle_center": circle_center,
            "exact_marker_displayed": bool(has_marker),
        }
        print(f"    Bella banner: {bella_banner}")
        print(f"    Google Maps canvas (.gm-style) rendered: {has_gm_style}")
        print(f"    Uncertainty circle radius: {circle_radius}m (>=5000: {circle_radius >= 5000 if circle_radius else False})")
        print(f"    Exact marker displayed: {has_marker}")

        # Capture Bella dashboard screenshot
        bella_screenshot_path = ARTIFACT_DIR / "screenshot_dashboard_map.png"
        await page.screenshot(path=str(bella_screenshot_path), full_page=False)
        print(f"    Saved Bella dashboard screenshot: {bella_screenshot_path}")

        # Capture focused map container screenshot
        map_el = await page.query_selector("#map-container")
        if map_el:
            circle_screenshot_path = ARTIFACT_DIR / "screenshot_bella_circle.png"
            await map_el.screenshot(path=str(circle_screenshot_path))
            print(f"    Saved Bella circle screenshot: {circle_screenshot_path}")

        # 6. Verify Milo (Location Denied state)
        print("[6] Verifying Milo (Location Denied)...")
        await page.select_option("#map-pet-select", label="Milo (cat)")
        await asyncio.sleep(1.5)

        milo_banner = await page.text_content("#map-status-banner")
        milo_box = await page.text_content("#map-container")
        results["milo"] = {
            "banner_text": milo_banner.strip() if milo_banner else "",
            "box_content": milo_box.strip() if milo_box else "",
        }
        print(f"    Milo banner: {milo_banner}")
        print(f"    Milo container text: {milo_box.strip() if milo_box else ''}")

        milo_screenshot_path = ARTIFACT_DIR / "screenshot_location_denied.png"
        if map_el:
            await map_el.screenshot(path=str(milo_screenshot_path))
            print(f"    Saved Milo location-denied screenshot: {milo_screenshot_path}")

        # 7. Verify Luna (No Scans Recorded state)
        print("[7] Verifying Luna (No Scans Recorded)...")
        await page.select_option("#map-pet-select", label="Luna (dog)")
        await asyncio.sleep(1.5)

        luna_banner = await page.text_content("#map-status-banner")
        luna_box = await page.text_content("#map-container")
        results["luna"] = {
            "banner_text": luna_banner.strip() if luna_banner else "",
            "box_content": luna_box.strip() if luna_box else "",
        }
        print(f"    Luna banner: {luna_banner}")
        print(f"    Luna container text: {luna_box.strip() if luna_box else ''}")

        luna_screenshot_path = ARTIFACT_DIR / "screenshot_no_scans.png"
        if map_el:
            await map_el.screenshot(path=str(luna_screenshot_path))
            print(f"    Saved Luna no-scans screenshot: {luna_screenshot_path}")

        # Summary of diagnostics
        print("\n[8] Diagnostics Summary:")
        print(f"    Google Maps JS loaded: {results['google_maps_js_loaded']}")
        print(f"    Google Maps initialized: {results['google_maps_initialized']}")
        print(f"    Tiles loaded: {results['map_tiles_loaded']} (count: {results['tiles_count']})")
        print(f"    Auth errors: {results['auth_errors']}")
        print(f"    Console errors count: {len(results['console_errors'])}")

        await browser.close()

    # Save summary JSON
    out_path = ARTIFACT_DIR / "maps_browser_verification.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"\nVerification completed and saved to {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
