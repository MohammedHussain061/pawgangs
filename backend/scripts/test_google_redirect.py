import asyncio
import urllib.parse

from playwright.async_api import async_playwright

from app.core.config import settings


async def test_redirect():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        page = await browser.new_page()
        print("1. Navigating to http://localhost:8000/login.html...")
        await page.goto("http://localhost:8000/login.html")
        google_btn = page.locator('button[data-provider="Google"]')
        visible = await google_btn.is_visible()
        enabled = await google_btn.is_enabled()
        print(f"Google sign-in button visible: {visible}, enabled: {enabled}")

        print("2. Clicking Google sign-in button...")
        async with page.expect_navigation():
            await google_btn.click()

        final_url = page.url
        print(f"3. Redirected URL: {final_url[:75]}...")
        parsed = urllib.parse.urlparse(final_url)
        params = urllib.parse.parse_qs(parsed.query)

        is_google_host = "accounts.google.com" in parsed.netloc
        print(f"Redirected to accounts.google.com: {is_google_host}")

        req_client_id = params.get("client_id", [None])[0]
        configured_client_id = settings.GOOGLE_OAUTH_CLIENT_ID
        matches_client_id = (req_client_id == configured_client_id)
        print(f"Requested client_id matches configured GOOGLE_OAUTH_CLIENT_ID: {matches_client_id}")

        req_scopes = params.get("scope", [""])[0].split(" ")
        expected_scopes = ["openid", "email", "profile"]
        print(f"Requested scopes: {req_scopes}")
        print(f"Scopes limited to openid, email, profile: {sorted(req_scopes) == sorted(expected_scopes)}")

        req_redirect_uri = params.get("redirect_uri", [None])[0]
        print(f"Requested redirect_uri: {req_redirect_uri}")
        print(f"Redirect URI matches expected: {req_redirect_uri == settings.GOOGLE_OAUTH_REDIRECT_URI}")

        print(f"Has PKCE code_challenge: {'code_challenge' in params}")
        print(f"Has state: {'state' in params}")
        print(f"Has nonce: {'nonce' in params}")

        title = await page.title()
        print(f"Google page title: {title}")

        shot_path = r"C:\Users\Rida\.gemini\antigravity\brain\ba09e756-0805-46a2-b1b8-0654a8d89574\google_consent_screen.png"
        await page.screenshot(path=shot_path)
        print(f"Captured screenshot to: {shot_path}")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(test_redirect())
