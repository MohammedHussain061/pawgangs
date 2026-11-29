"""Reproduction script for Dashboard View Map functionality."""

from playwright.sync_api import sync_playwright


def test_view_map_reproduction():
    console_messages = []
    failed_requests = []
    
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        
        page.on("console", lambda msg: console_messages.append(f"[{msg.type}] {msg.text}"))
        page.on("requestfailed", lambda req: failed_requests.append(f"{req.method} {req.url} - {req.failure}"))
        
        # 1. Login
        page.goto("http://127.0.0.1:8000/login.html")
        page.fill("#email", "demo.owner@furever.com")
        page.fill("#pw", "DemoPassword1234!")
        page.click("#go")
        page.wait_for_url("**/dashboard.html")
        page.wait_for_selector(".pet-name")
        page.wait_for_timeout(1000)
        
        print("\n--- Diagnostic: Initial Page State ---")
        print("Page URL:", page.url)
        print("google.maps loaded in window?", page.evaluate("() => Boolean(window.google && window.google.maps)"))
        
        # Check pets listed
        pets = page.query_selector_all(".card .pet-name")
        print(f"Total pet cards found: {len(pets)}")
        for idx, pet in enumerate(pets):
            print(f"  Pet {idx}: {pet.inner_text()}")
            
        # Check map buttons
        map_buttons = page.query_selector_all("button:has-text('View on Map')")
        print(f"Total 'View on Map' buttons found: {len(map_buttons)}")
        
        # Click View on Map for Pet 0 (Bella)
        print("\n--- Diagnostic: Clicking 'View on Map' for Bella ---")
        initial_scroll = page.evaluate("() => window.scrollY")
        map_buttons[0].click()
        page.wait_for_timeout(1000)
        
        post_click_scroll = page.evaluate("() => window.scrollY")
        print(f"Scroll Y: before={initial_scroll}, after={post_click_scroll}")
        
        # Check if any modal opened
        open_modals = page.query_selector_all(".modal.open")
        print(f"Open modals count: {len(open_modals)}")
        
        # Check map-container visibility and dimensions
        map_box = page.query_selector("#map-container")
        if map_box:
            bbox = map_box.bounding_box()
            is_visible = map_box.is_visible()
            html_snippet = page.evaluate("() => document.getElementById('map-container').innerHTML.substring(0, 150)")
            banner_text = page.inner_text("#map-status-banner")
            print(f"Map container: is_visible={is_visible}, bounding_box={bbox}")
            print(f"Map status banner text: {banner_text}")
            print(f"Map container innerHTML snippet: {html_snippet}")
            
        print("\n--- Diagnostic: Console Messages ---")
        for m in console_messages:
            print(" ", m)
            
        print("\n--- Diagnostic: Failed Requests ---")
        for f in failed_requests:
            print(" ", f)
            
        browser.close()

if __name__ == "__main__":
    test_view_map_reproduction()
