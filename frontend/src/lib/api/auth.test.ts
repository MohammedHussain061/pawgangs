import { describe, expect, it, vi } from "vitest";
import {
  getCurrentUser,
  loginUser,
  logoutUser,
  refreshSession,
  registerUser,
  requestEmailVerificationChallenge,
  sanitizeRedirectUrl,
  verifyEmailOtp,
} from "./auth";
import { ApiClient } from "./client";
import { ApiError } from "./errors";
import { createServerApiClient } from "./server";

describe("Auth Service — Open-Redirect Protection", () => {
  it("accepts valid same-origin application-relative paths", () => {
    expect(sanitizeRedirectUrl("/")).toBe("/");
    expect(sanitizeRedirectUrl("/dashboard")).toBe("/dashboard");
    expect(sanitizeRedirectUrl("/collars/sky")).toBe("/collars/sky");
    expect(sanitizeRedirectUrl("/dashboard?tab=pets")).toBe("/dashboard?tab=pets");
    expect(sanitizeRedirectUrl("/dashboard?tab=overview#details")).toBe(
      "/dashboard?tab=overview#details",
    );
  });

  it("rejects protocol-relative URLs", () => {
    expect(sanitizeRedirectUrl("//external.example")).toBeUndefined();
    expect(sanitizeRedirectUrl("///external.example")).toBeUndefined();
    expect(sanitizeRedirectUrl("//evil.com/path")).toBeUndefined();
    expect(sanitizeRedirectUrl("//localhost:8000")).toBeUndefined();
  });

  it("rejects absolute external URLs", () => {
    expect(sanitizeRedirectUrl("https://evil.example.com")).toBeUndefined();
    expect(sanitizeRedirectUrl("http://evil.example.com")).toBeUndefined();
    expect(sanitizeRedirectUrl("ftp://evil.example.com")).toBeUndefined();
    expect(sanitizeRedirectUrl("https://furever.pet/dashboard")).toBeUndefined();
  });

  it("rejects backslash-based URL tricks", () => {
    expect(sanitizeRedirectUrl("/\\evil.com")).toBeUndefined();
    expect(sanitizeRedirectUrl("\\evil.com")).toBeUndefined();
    expect(sanitizeRedirectUrl("/path\\evil.com")).toBeUndefined();
    expect(sanitizeRedirectUrl("/\\")).toBeUndefined();
    expect(sanitizeRedirectUrl("/dashboard\\../evil")).toBeUndefined();
  });

  it("rejects dangerous URI schemes and control characters", () => {
    expect(sanitizeRedirectUrl("javascript:alert(1)")).toBeUndefined();
    expect(sanitizeRedirectUrl("data:text/html,<h1>PWNED</h1>")).toBeUndefined();
    expect(sanitizeRedirectUrl("vbscript:MsgBox(1)")).toBeUndefined();
    expect(sanitizeRedirectUrl("/dashboard\n/evil")).toBeUndefined();
    expect(sanitizeRedirectUrl("/dashboard\r/evil")).toBeUndefined();
    expect(sanitizeRedirectUrl("/dashboard\0")).toBeUndefined();
  });

  it("rejects non-string and empty inputs", () => {
    expect(sanitizeRedirectUrl("")).toBeUndefined();
    expect(sanitizeRedirectUrl("   ")).toBeUndefined();
    expect(sanitizeRedirectUrl(null)).toBeUndefined();
    expect(sanitizeRedirectUrl(undefined)).toBeUndefined();
    expect(sanitizeRedirectUrl(12345)).toBeUndefined();
    expect(sanitizeRedirectUrl({})).toBeUndefined();
  });
});

describe("Auth Service — User Registration", () => {
  it("submits registration with adult confirmation and consent version", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          email: "newuser@example.com",
          status: "pending",
          message: "Verification code sent to your email.",
        }),
        {
          status: 201,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const res = await registerUser(
      {
        email: "newuser@example.com",
        password: "SuperSecretPassword123!",
        is_adult_confirmed: true,
        consent_version: "v1.0",
      },
      client,
    );

    expect(res.status).toBe("pending");
    expect(res.email).toBe("newuser@example.com");
    expect(mockFetch).toHaveBeenCalledTimes(1);

    const call = mockFetch.mock.calls[0];
    expect(call).toBeDefined();
    if (call) {
      const [calledUrl, calledInit] = call;
      expect(calledUrl).toBe("http://localhost:8000/api/v1/auth/register");
      expect(calledInit.method).toBe("POST");
      const body = JSON.parse(calledInit.body as string);
      expect(body.email).toBe("newuser@example.com");
      expect(body.is_adult_confirmed).toBe(true);
      expect(body.consent_version).toBe("v1.0");
    }
  });

  it("handles 409 conflict when email is already registered", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: "An account with this email already exists.",
        }),
        {
          status: 409,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    await expect(
      registerUser(
        {
          email: "existing@example.com",
          password: "SuperSecretPassword123!",
          is_adult_confirmed: true,
          consent_version: "v1.0",
        },
        client,
      ),
    ).rejects.toThrow("An account with this email already exists.");
  });

  it("handles 422 validation error for short passwords", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: [
            {
              loc: ["body", "password"],
              msg: "String should have at least 12 characters",
              type: "string_too_short",
            },
          ],
        }),
        {
          status: 422,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    try {
      await registerUser(
        {
          email: "test@example.com",
          password: "short",
          is_adult_confirmed: true,
          consent_version: "v1.0",
        },
        client,
      );
      expect.fail("Expected registerUser to throw ApiError");
    } catch (err: unknown) {
      expect(err).toBeInstanceOf(ApiError);
      const apiErr = err as ApiError;
      expect(apiErr.status).toBe(422);
      expect(apiErr.message).toContain("at least 12 characters");
    }
  });
});

describe("Auth Service — Email Verification", () => {
  it("submits 6-digit OTP verification code with challenge_id", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          activated: true,
          message: "Account activated successfully. Please sign in.",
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

    const res = await verifyEmailOtp(
      {
        challenge_id: "c4b4a1b0-1234-5678-90ab-cdef12345678",
        otp: "123456",
      },
      client,
    );

    expect(res.activated).toBe(true);
    expect(res.message).toBe("Account activated successfully. Please sign in.");
    expect(mockFetch).toHaveBeenCalledTimes(1);

    const call = mockFetch.mock.calls[0];
    expect(call).toBeDefined();
    if (call) {
      const [calledUrl, calledInit] = call;
      expect(calledUrl).toBe("http://localhost:8000/api/v1/auth/email/verify");
      expect(calledInit.method).toBe("POST");
      const body = JSON.parse(calledInit.body as string);
      expect(body.challenge_id).toBe("c4b4a1b0-1234-5678-90ab-cdef12345678");
      expect(body.otp).toBe("123456");
    }
  });

  it("handles 400 error on invalid or expired OTP code", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: "INVALID_OTP",
        }),
        {
          status: 400,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    await expect(
      verifyEmailOtp(
        {
          challenge_id: "c4b4a1b0-1234-5678-90ab-cdef12345678",
          otp: "000000",
        },
        client,
      ),
    ).rejects.toThrow("INVALID_OTP");
  });

  it("submits email verification challenge resend request", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          message: "If an account exists, a verification email will be sent.",
        }),
        {
          status: 202,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const res = await requestEmailVerificationChallenge({ email: "user@example.com" }, client);

    expect(res.message).toBe("If an account exists, a verification email will be sent.");
    expect(mockFetch).toHaveBeenCalledTimes(1);

    const call = mockFetch.mock.calls[0];
    expect(call).toBeDefined();
    if (call) {
      const [calledUrl, calledInit] = call;
      expect(calledUrl).toBe("http://localhost:8000/api/v1/auth/email/verification-challenges");
      expect(calledInit.method).toBe("POST");
    }
  });
});

describe("Auth Service — Web Cookie Login", () => {
  it("submits web login and receives authentication response", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          status: "authenticated",
          email: "demo.owner@furever.com",
          user: { id: "user-123", email: "demo.owner@furever.com" },
          message: "Login successful",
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

    const res = await loginUser(
      {
        email: "demo.owner@furever.com",
        password: "DemoPassword1234!",
        remember_me: true,
      },
      client,
    );

    expect(res.status).toBe("authenticated");
    expect(res.user.email).toBe("demo.owner@furever.com");

    const call = mockFetch.mock.calls[0];
    expect(call).toBeDefined();
    if (call) {
      const [calledUrl, calledInit] = call;
      expect(calledUrl).toBe("http://localhost:8000/api/v1/auth/web/login");
      expect(calledInit.credentials).toBe("include");
      const body = JSON.parse(calledInit.body as string);
      expect(body.remember_me).toBe(true);
    }
  });

  it("throws ApiError with 401 status on invalid credentials", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: "Invalid email or password",
        }),
        {
          status: 401,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    try {
      await loginUser(
        {
          email: "wrong@example.com",
          password: "WrongPassword123!",
        },
        client,
      );
      expect.fail("Expected loginUser to throw 401");
    } catch (err: unknown) {
      expect(err).toBeInstanceOf(ApiError);
      const apiErr = err as ApiError;
      expect(apiErr.status).toBe(401);
      expect(apiErr.message).toBe("Invalid email or password");
    }
  });

  it("handles 429 rate limiting error", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: "Rate limit exceeded. Please try again later.",
        }),
        {
          status: 429,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    try {
      await loginUser(
        {
          email: "demo@furever.com",
          password: "DemoPassword1234!",
        },
        client,
      );
      expect.fail("Expected loginUser to throw 429");
    } catch (err: unknown) {
      expect(err).toBeInstanceOf(ApiError);
      const apiErr = err as ApiError;
      expect(apiErr.status).toBe(429);
      expect(apiErr.isClientError).toBe(true);
    }
  });
});

describe("Auth Service — Session Refresh & Deduplication", () => {
  it("deduplicates concurrent refresh requests into a single network call", async () => {
    let resolveRefresh: (value: Response) => void;
    const refreshPromise = new Promise<Response>((resolve) => {
      resolveRefresh = resolve;
    });

    const mockFetch = vi.fn().mockReturnValue(refreshPromise);

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    // Fire 3 concurrent refresh calls
    const promise1 = refreshSession(client);
    const promise2 = refreshSession(client);
    const promise3 = refreshSession(client);

    // Resolve the single network call
    resolveRefresh!(
      new Response(JSON.stringify({ status: "refreshed" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const [res1, res2, res3] = await Promise.all([promise1, promise2, promise3]);

    expect(res1).toBe(true);
    expect(res2).toBe(true);
    expect(res3).toBe(true);
    expect(mockFetch).toHaveBeenCalledTimes(1);

    const call = mockFetch.mock.calls[0];
    expect(call).toBeDefined();
    if (call) {
      const [calledUrl] = call;
      expect(calledUrl).toBe("http://localhost:8000/api/v1/auth/web/refresh");
    }
  });

  it("returns false when session refresh fails", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Missing refresh session cookie" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const res = await refreshSession(client);
    expect(res).toBe(false);
  });
});

describe("Auth Service — Get Current User & SSR Isolation", () => {
  it("returns user profile when session is valid", async () => {
    const mockUser = {
      id: "u-123",
      email: "demo.owner@furever.com",
      status: "active",
      email_verified_at: "2026-03-01T00:00:00Z",
      phone_number: "+919876543210",
      phone_verified_at: null,
      is_whatsapp_enabled: true,
      sms_alerts_enabled: false,
      whatsapp_alerts_enabled: false,
      is_adult_confirmed: true,
      consent_version: "v1.0",
      created_at: "2026-03-01T00:00:00Z",
      has_password: true,
    };

    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(mockUser), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const user = await getCurrentUser(client);
    expect(user).toEqual(mockUser);
    expect(mockFetch).toHaveBeenCalledTimes(1);
    const call = mockFetch.mock.calls[0];
    expect(call).toBeDefined();
    if (call) {
      const [calledUrl] = call;
      expect(calledUrl).toBe("http://localhost:8000/api/v1/auth/me");
    }
  });

  it("creates isolated SSR ApiClient forwarding cookies to trusted backend without cross-request leakage", async () => {
    const mockFetch = vi.fn().mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify({ id: "user-ssr", email: "ssr@example.com" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    // Request 1
    const serverClient1 = createServerApiClient(
      { cookieHeader: "access_token=token-alice", clientIp: "1.1.1.1" },
      { fetchFn: mockFetch as unknown as typeof fetch },
    );
    await serverClient1.get("/auth/me");

    expect(mockFetch).toHaveBeenCalledTimes(1);
    const call1 = mockFetch.mock.calls[0];
    expect(call1).toBeDefined();
    if (call1) {
      const [url1, init1] = call1;
      expect(url1).toContain("/auth/me");
      const headers1 = new Headers(init1.headers);
      expect(headers1.get("Cookie")).toBe("access_token=token-alice");
      expect(headers1.get("X-Forwarded-For")).toBe("1.1.1.1");
    }

    // Request 2 (different user context)
    const serverClient2 = createServerApiClient(
      { cookieHeader: "access_token=token-bob", clientIp: "2.2.2.2" },
      { fetchFn: mockFetch as unknown as typeof fetch },
    );
    await serverClient2.get("/auth/me");

    expect(mockFetch).toHaveBeenCalledTimes(2);
    const call2 = mockFetch.mock.calls[1];
    expect(call2).toBeDefined();
    if (call2) {
      const [, init2] = call2;
      const headers2 = new Headers(init2.headers);
      expect(headers2.get("Cookie")).toBe("access_token=token-bob");
      expect(headers2.get("X-Forwarded-For")).toBe("2.2.2.2");
      // Verify client 1 headers did not leak into client 2
      expect(headers2.get("Cookie")).not.toBe("access_token=token-alice");
    }
  });

  it("attempts refresh on 401 and succeeds on retried /auth/me", async () => {
    const mockUser = {
      id: "u-123",
      email: "demo.owner@furever.com",
      status: "active",
      email_verified_at: "2026-03-01T00:00:00Z",
      phone_number: null,
      phone_verified_at: null,
      is_whatsapp_enabled: true,
      sms_alerts_enabled: false,
      whatsapp_alerts_enabled: false,
      is_adult_confirmed: true,
      consent_version: "v1.0",
      created_at: "2026-03-01T00:00:00Z",
      has_password: true,
    };

    let callCount = 0;
    const mockFetch = vi.fn().mockImplementation((url: string) => {
      callCount++;
      if (url.includes("/auth/me") && callCount === 1) {
        // First /auth/me returns 401 expired
        return Promise.resolve(
          new Response(JSON.stringify({ detail: "Token expired" }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (url.includes("/auth/web/refresh")) {
        // Refresh succeeds
        return Promise.resolve(
          new Response(JSON.stringify({ status: "refreshed" }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (url.includes("/auth/me") && callCount === 3) {
        // Retried /auth/me succeeds
        return Promise.resolve(
          new Response(JSON.stringify(mockUser), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return Promise.reject(new Error("Unexpected endpoint"));
    });

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const user = await getCurrentUser(client);
    expect(user).toEqual(mockUser);
    expect(mockFetch).toHaveBeenCalledTimes(3);
  });

  it("returns null when /auth/me returns 401 and refresh also fails", async () => {
    const mockFetch = vi.fn().mockImplementation((url: string) => {
      if (url.includes("/auth/me")) {
        return Promise.resolve(
          new Response(JSON.stringify({ detail: "Unauthorized" }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (url.includes("/auth/web/refresh")) {
        return Promise.resolve(
          new Response(JSON.stringify({ detail: "Session expired" }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return Promise.reject(new Error("Unexpected call"));
    });

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const user = await getCurrentUser(client);
    expect(user).toBeNull();
  });
});

describe("Auth Service — Logout", () => {
  it("invokes web logout endpoint", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: "logged_out" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    await logoutUser(client);
    expect(mockFetch).toHaveBeenCalledTimes(1);
    const call = mockFetch.mock.calls[0];
    expect(call).toBeDefined();
    if (call) {
      const [calledUrl, calledInit] = call;
      expect(calledUrl).toBe("http://localhost:8000/api/v1/auth/web/logout");
      expect(calledInit.method).toBe("POST");
    }
  });

  it("swallows errors on logout without throwing", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Session already expired" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    // Should complete cleanly without rejecting
    await expect(logoutUser(client)).resolves.toBeUndefined();
  });
});

describe("Auth Service — Google Credential OAuth", () => {
  it("submits Google ID token to /auth/oauth/google/credential without triggering auto-refresh on 401", async () => {
    const refreshSpy = vi.fn().mockResolvedValue(true);
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Google authentication failed." }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
      onUnauthorizedRefresh: refreshSpy,
    });

    await expect(
      client.post("/auth/oauth/google/credential", {
        credential: "eyJhbGciOiJSUzI1NiJ9.bad.sig",
        is_adult_confirmed: true,
        consent_version: "v1.0",
      }),
    ).rejects.toThrow();

    expect(refreshSpy).not.toHaveBeenCalled();
    expect(mockFetch).toHaveBeenCalledTimes(1);
  });
});
