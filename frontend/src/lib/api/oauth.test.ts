import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import {
  formatOAuthErrorMessage,
  getOAuthAuthorizationUrl,
  getOAuthConfig,
  initiateOAuthLogin,
  type FrontendOAuthConfig,
} from "./auth";
import { ApiClient } from "./client";

describe("OAuth Service — Authorization URL Generation", () => {
  const client = new ApiClient({
    baseUrl: "http://localhost:8000/api/v1",
  });

  it("generates correct Google authorization URL with default redirect", () => {
    const url = getOAuthAuthorizationUrl("google", undefined, client);
    expect(url).toContain("http://localhost:8000/api/v1/auth/oauth/google/authorize");
    expect(url).toContain("redirect_url=");
    const parsed = new URL(url);
    const target = parsed.searchParams.get("redirect_url");
    expect(target).toBeTruthy();
    expect(target).toContain("/dashboard");
  });

  it("generates correct Apple authorization URL with default redirect", () => {
    const url = getOAuthAuthorizationUrl("apple", undefined, client);
    expect(url).toContain("http://localhost:8000/api/v1/auth/oauth/apple/authorize");
    const parsed = new URL(url);
    const target = parsed.searchParams.get("redirect_url");
    expect(target).toBeTruthy();
    expect(target).toContain("/dashboard");
  });

  it("preserves valid application-relative redirect destination", () => {
    const url = getOAuthAuthorizationUrl("google", "/pets/edit/123", client);
    const parsed = new URL(url);
    const target = parsed.searchParams.get("redirect_url");
    expect(target).toContain("/pets/edit/123");
  });

  it("sanitizes open-redirect attempts back to /dashboard", () => {
    const evilUrls = [
      "https://evil.example.com",
      "//evil.com",
      "/\\evil.com",
      "javascript:alert(1)",
    ];

    for (const evil of evilUrls) {
      const url = getOAuthAuthorizationUrl("google", evil, client);
      const parsed = new URL(url);
      const target = parsed.searchParams.get("redirect_url");
      expect(target).not.toContain("evil.com");
      expect(target).toContain("/dashboard");
    }
  });
});

describe("OAuth Service — Provider Availability Configuration", () => {
  it("fetches active OAuth configuration from backend", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          google_enabled: true,
          apple_enabled: false,
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const config: FrontendOAuthConfig = await getOAuthConfig(client);
    expect(config.google_enabled).toBe(true);
    expect(config.apple_enabled).toBe(false);
    expect(mockFetch).toHaveBeenCalledTimes(1);
  });

  it("fails safely to disabled state when config endpoint is unreachable", async () => {
    const mockFetch = vi.fn().mockRejectedValue(new Error("Network connection error"));

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const config = await getOAuthConfig(client);
    expect(config.google_enabled).toBe(false);
    expect(config.apple_enabled).toBe(false);
  });

  it("fails safely when endpoint returns non-200 HTTP error", async () => {
    const mockFetch = vi.fn().mockResolvedValue(new Response("Not Found", { status: 404 }));

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const config = await getOAuthConfig(client);
    expect(config.google_enabled).toBe(false);
    expect(config.apple_enabled).toBe(false);
  });
});

describe("OAuth Service — Error Code Formatting", () => {
  it("formats account_exists_link_required collision error with password instruction", () => {
    const msg = formatOAuthErrorMessage("account_exists_link_required");
    expect(msg).toContain("account with this email already exists");
    expect(msg).toContain("sign in with your password to link");
  });

  it("formats access_denied and cancelled errors as user cancellation", () => {
    expect(formatOAuthErrorMessage("access_denied")).toBe("Social sign-in was cancelled.");
    expect(formatOAuthErrorMessage("cancelled")).toBe("Social sign-in was cancelled.");
  });

  it("formats state_expired error", () => {
    expect(formatOAuthErrorMessage("state_expired")).toBe(
      "Your sign-in session expired. Please try again.",
    );
  });

  it("formats unconfigured provider errors with clear environment guidance", () => {
    expect(formatOAuthErrorMessage("Google OAuth client ID is not configured")).toBe(
      "Google Sign-In is not currently configured on this environment.",
    );
    expect(formatOAuthErrorMessage("google_not_configured")).toBe(
      "Google Sign-In is not currently configured on this environment.",
    );
    expect(formatOAuthErrorMessage("Apple OAuth client ID (Services ID) is not configured")).toBe(
      "Apple Sign-In is not currently configured on this environment.",
    );
    expect(formatOAuthErrorMessage("apple_not_configured")).toBe(
      "Apple Sign-In is not currently configured on this environment.",
    );
  });

  it("decodes generic URL-encoded error strings", () => {
    const raw = "Invalid%20credentials%20or%20expired%20token";
    expect(formatOAuthErrorMessage(raw)).toBe("Invalid credentials or expired token");
  });
});

describe("OAuth Service — Browser Redirection Initiation", () => {
  beforeEach(() => {
    vi.stubGlobal("location", {
      href: "http://localhost:3000/sign-in",
      origin: "http://localhost:3000",
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("assigns backend Google authorize endpoint to window.location.href", () => {
    initiateOAuthLogin("google", "/dashboard");
    expect(window.location.href).toContain("/api/v1/auth/oauth/google/authorize");
    expect(window.location.href).toContain(encodeURIComponent("http://localhost:3000/dashboard"));
  });

  it("assigns backend Apple authorize endpoint to window.location.href", () => {
    initiateOAuthLogin("apple", "/settings");
    expect(window.location.href).toContain("/api/v1/auth/oauth/apple/authorize");
    expect(window.location.href).toContain(encodeURIComponent("http://localhost:3000/settings"));
  });
});
