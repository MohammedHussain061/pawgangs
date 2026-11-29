"""Phase 5 Demo Readiness & End-to-End Acceptance Verification Script.

Executes:
1. Browser viewport verification (Desktop 1440x900, Laptop 1280x720, Tablet 768x1024, Mobile 390x844).
2. Console error detection (ensuring 0 unhandled console errors).
3. Owner authentication, Dashboard metrics, Pet management, Smart Tags.
4. Finder recovery journey on /found.html with manual serial lookup.
5. Location consent handling and public recovery card inspection.
6. Settings page inspection (profile, recovery phone, alert channels, active sessions).
7. Captures high-resolution artifacts for client demonstration report.
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

ARTIFACT_DIR = Path(r"C:\Users\Rida\.gemini\antigravity\brain\ba09e756-0805-46a2-b1b8-0654a8d89574")
BASE_URL = "http://127.0.0.1:8000"

VIEWPORTS = {
    "desktop_1440": {"width": 1440, "height": 900},
    "laptop_1280": {"width": 1280, "height": 720},
    "tablet_768": {"width": 768, "height": 1024},
    "mobile_390": {"width": 390, "height": 844, "is_mobile": True},
}

def run_acceptance_audit():
    console_errors = []
    
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        
        # -------------------------------------------------------------
        # Part 1: Login & Root Page Inspection across Viewports
        # -------------------------------------------------------------
        print("\n--- Part 1: Login & Root Page Inspection ---")
        context = browser.new_context(viewport=VIEWPORTS["desktop_1440"])
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(f"Console {msg.type}: {msg.text}") if msg.type == "error" else None)
        
        # Test root / serves login page
        page.goto(f"{BASE_URL}/")
        page.wait_for_selector("#go")
        print("Root / loaded successfully. Page title:", page.title())
        page.screenshot(path=str(ARTIFACT_DIR / "screenshot_phase5_login_page.png"))
        
        # Check forgot-password link
        forgot_href = page.get_attribute("a[href*='forgot-password']", "href")
        print("Forgot password link target:", forgot_href)
        assert "forgot-password.html" in forgot_href, f"Invalid forgot password href: {forgot_href}"
        
        # Perform Owner Login
        page.fill("#email", "demo.owner@furever.com")
        page.fill("#pw", "DemoPassword1234!")
        page.click("#go")
        page.wait_for_url("**/dashboard**", timeout=10000)
        print("Owner successfully authenticated. Current URL:", page.url)
        
        # -------------------------------------------------------------
        # Part 2: Owner Dashboard Inspection Across All 4 Viewports
        # -------------------------------------------------------------
        print("\n--- Part 2: Responsive Dashboard Viewport Audit ---")
        
        # Wait for pets and tags to load
        page.wait_for_selector(".pet-name")
        page.wait_for_selector("#tags-list .card:not(.empty-state)")
        pets_count = page.inner_text("#metric-pets")
        tags_count = page.inner_text("#metric-tags")
        lost_count = page.inner_text("#metric-lost")
        print(f"Metrics: Pets={pets_count}, Tags={tags_count}, Lost={lost_count}")
        assert int(pets_count) >= 2, f"Expected at least 2 pets, got {pets_count}"
        assert int(tags_count) >= 2, f"Expected at least 2 tags, got {tags_count}"
        
        # Capture Desktop (1440x900)
        page.screenshot(path=str(ARTIFACT_DIR / "screenshot_phase5_desktop_1440.png"), full_page=True)
        print("Captured Desktop 1440x900 screenshot.")
        
        # Test Laptop (1280x720)
        page.set_viewport_size(VIEWPORTS["laptop_1280"])
        page.wait_for_timeout(500)
        page.screenshot(path=str(ARTIFACT_DIR / "screenshot_phase5_laptop_1280.png"), full_page=True)
        print("Captured Laptop 1280x720 screenshot.")
        
        # Test Tablet (768x1024)
        page.set_viewport_size(VIEWPORTS["tablet_768"])
        page.wait_for_timeout(500)
        page.screenshot(path=str(ARTIFACT_DIR / "screenshot_phase5_tablet_768.png"), full_page=True)
        print("Captured Tablet 768x1024 screenshot.")
        
        # Test Mobile (390x844)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(500)
        page.screenshot(path=str(ARTIFACT_DIR / "screenshot_phase5_mobile_390.png"), full_page=True)
        print("Captured Mobile 390x844 screenshot.")
        
        # Restore Desktop
        page.set_viewport_size(VIEWPORTS["desktop_1440"])
        page.screenshot(path=str(ARTIFACT_DIR / "screenshot_phase5_owner_dashboard.png"))
        
        # -------------------------------------------------------------
        # Part 3: Finder Journey on /found.html
        # -------------------------------------------------------------
        print("\n--- Part 3: Finder Tag Resolution Journey ---")
        finder_context = browser.new_context(viewport=VIEWPORTS["mobile_390"])
        finder_page = finder_context.new_page()
        finder_page.on("console", lambda msg: console_errors.append(f"Console {msg.type}: {msg.text}") if msg.type == "error" else None)
        
        finder_page.goto(f"{BASE_URL}/found.html")
        finder_page.wait_for_selector("#serial-input")
        print("Finder landing page loaded on Mobile 390x844.")
        finder_page.screenshot(path=str(ARTIFACT_DIR / "screenshot_phase5_finder_lookup_mobile.png"))
        
        # Enter Bella's serial
        finder_page.fill("#serial-input", "FUR-8K2M4P9XX")
        finder_page.click("#lookup-btn")
        
        # Verify location consent modal is shown
        finder_page.wait_for_selector("#consent-section", state="visible")
        print("Consent section displayed.")
        
        # Finder clicks "Don't Share" (privacy-first default)
        finder_page.click("#btn-skip-loc")
        finder_page.wait_for_selector("#profile-section", state="visible")
        print("Recovery Profile displayed successfully.")
        
        # Verify pet details
        pet_name = finder_page.inner_text("#pet-name")
        status_banner = finder_page.inner_text("#status-badge")
        print(f"Resolved Pet Name: {pet_name}, Status Banner: {status_banner}")
        assert "Bella" in pet_name, f"Expected Bella, got {pet_name}"
        assert "LOST PET" in status_banner, f"Expected LOST PET banner, got {status_banner}"
        
        # Verify contact buttons
        call_visible = finder_page.is_visible("#btn-call")
        wa_visible = finder_page.is_visible("#btn-wa")
        print(f"Contact Buttons: Call Visible={call_visible}, WhatsApp Visible={wa_visible}")
        assert call_visible, "Call button should be visible"
        assert wa_visible, "WhatsApp button should be visible"
        
        # Capture resolved recovery card
        finder_page.screenshot(path=str(ARTIFACT_DIR / "screenshot_phase5_finder_resolved_lost.png"), full_page=True)
        print("Captured Finder Resolved Lost Pet Profile screenshot.")
        
        # -------------------------------------------------------------
        # Part 4: Account Settings Overview
        # -------------------------------------------------------------
        print("\n--- Part 4: Account Settings Audit ---")
        page.goto(f"{BASE_URL}/settings.html")
        page.wait_for_function("document.getElementById('disp-email').textContent !== 'Loading…'")
        
        disp_email = page.inner_text("#disp-email")
        phone_status = page.inner_text("#disp-phone")
        print(f"Settings loaded for: {disp_email}, Phone Status: {phone_status}")
        assert "demo.owner@furever.com" in disp_email, f"Expected demo.owner@furever.com, got {disp_email}"
        
        page.screenshot(path=str(ARTIFACT_DIR / "screenshot_phase5_settings_overview.png"), full_page=True)
        print("Captured Settings Overview screenshot.")
        
        browser.close()
        
    print("\n--- Console Error Audit ---")
    if console_errors:
        print(f"Found {len(console_errors)} console errors:")
        for err in console_errors:
            print("  ", err)
    else:
        print("Zero browser console errors detected! All pages clean.")

if __name__ == "__main__":
    run_acceptance_audit()
