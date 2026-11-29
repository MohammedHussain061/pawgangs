import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import { getApiBaseUrl } from "./config";
import { ApiError, parseApiError } from "./errors";
import { createServerApiClient } from "./server";

describe("API Infrastructure — Config & URL Resolution", () => {
  it("resolves default API base URL correctly", () => {
    const url = getApiBaseUrl();
    expect(url).toMatch(/^https?:\/\//);
    expect(url.endsWith("/api/v1")).toBe(true);
  });
});

describe("API Infrastructure — Error Parsing (RFC 9457)", () => {
  it("parses RFC 9457 problem details with detail string", () => {
    const mockResponse = new Response(null, {
      status: 400,
      headers: { "X-Request-ID": "req-123" },
    });
    const problemPayload = {
      type: "https://tools.ietf.org/html/rfc9457",
      title: "Bad Request",
      status: 400,
      detail: "Invalid activation PIN",
      instance: "/api/v1/tags/claim",
      request_id: "req-123",
    };

    const error = parseApiError(mockResponse, problemPayload);
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(400);
    expect(error.message).toBe("Invalid activation PIN");
    expect(error.requestId).toBe("req-123");
    expect(error.isClientError).toBe(true);
    expect(error.isServerError).toBe(false);
  });

  it("parses FastAPI validation error array into formatted detail", () => {
    const mockResponse = new Response(null, { status: 422 });
    const validationPayload = {
      detail: [
        {
          loc: ["body", "password"],
          msg: "String should have at least 12 characters",
          type: "string_too_short",
        },
      ],
    };

    const error = parseApiError(mockResponse, validationPayload);
    expect(error.status).toBe(422);
    expect(error.message).toBe("password: String should have at least 12 characters");
  });

  it("handles plain text non-JSON error responses", () => {
    const mockResponse = new Response(null, {
      status: 502,
      statusText: "Bad Gateway",
    });
    const error = parseApiError(mockResponse, "Cloudflare Bad Gateway");
    expect(error.status).toBe(502);
    expect(error.message).toBe("Cloudflare Bad Gateway");
    expect(error.isServerError).toBe(true);
  });
});

describe("API Infrastructure — HTTP Client", () => {
  it("executes JSON GET request with query parameters and credentials", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ pets: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const result = await client.get("/pets", {
      params: { limit: 10, offset: 0, filter: null, active: true },
    });

    expect(result).toEqual({ pets: [] });
    expect(mockFetch).toHaveBeenCalledTimes(1);

    const call = mockFetch.mock.calls[0];
    expect(call).toBeDefined();
    if (call) {
      const [calledUrl, calledInit] = call;
      expect(calledUrl).toBe("http://localhost:8000/api/v1/pets?limit=10&offset=0&active=true");
      expect(calledInit.method).toBe("GET");
      expect(calledInit.credentials).toBe("include");
    }
  });

  it("executes JSON POST mutation with JSON payload", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: "created", id: "123" }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const payload = { name: "Bruno", species: "dog" };
    const result = await client.post("/pets", payload);

    expect(result).toEqual({ status: "created", id: "123" });
    const call = mockFetch.mock.calls[0];
    expect(call).toBeDefined();
    if (call) {
      const [, calledInit] = call;
      expect(calledInit.method).toBe("POST");
      expect(calledInit.body).toBe(JSON.stringify(payload));
      expect(calledInit.headers.get("Content-Type")).toBe("application/json");
    }
  });

  it("handles FormData upload without manual Content-Type header", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ photo_url: "/uploads/pets/123.jpg" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const formData = new FormData();
    formData.append("file", new Blob(["fake-image"], { type: "image/jpeg" }));

    const result = await client.post("/pets/123/photo", formData);
    expect(result).toEqual({ photo_url: "/uploads/pets/123.jpg" });

    const call = mockFetch.mock.calls[0];
    expect(call).toBeDefined();
    if (call) {
      const [, calledInit] = call;
      expect(calledInit.headers.has("Content-Type")).toBe(false);
      expect(calledInit.body).toBe(formData);
    }
  });

  it("handles 204 No Content response gracefully", async () => {
    const mockFetch = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const result = await client.delete("/tags/123/assignments/current");
    expect(result).toBeUndefined();
  });

  it("translates fetch network errors to ApiError with isNetworkError flag", async () => {
    const mockFetch = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    await expect(client.get("/ready")).rejects.toThrowError(ApiError);
    try {
      await client.get("/ready");
    } catch (err) {
      const apiErr = err as ApiError;
      expect(apiErr.isNetworkError).toBe(true);
    }
  });

  it("handles aborted request signals cleanly", async () => {
    const controller = new AbortController();
    const mockFetch = vi.fn().mockImplementation((_url, init) => {
      return new Promise((_, reject) => {
        init.signal.addEventListener("abort", () => {
          reject(new DOMException("The user aborted a request.", "AbortError"));
        });
      });
    });

    const client = new ApiClient({
      baseUrl: "http://localhost:8000/api/v1",
      fetchFn: mockFetch as unknown as typeof fetch,
    });

    const promise = client.get("/scans", { signal: controller.signal });
    controller.abort();

    await expect(promise).rejects.toThrowError(ApiError);
    try {
      await promise;
    } catch (err) {
      const apiErr = err as ApiError;
      expect(apiErr.isAbort).toBe(true);
    }
  });
});

describe("API Infrastructure — SSR Server Client & Request Isolation", () => {
  it("forwards incoming request cookie and headers in isolated SSR client", async () => {
    const mockFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ user_id: "user-123" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const ssrClient = createServerApiClient(
      {
        cookieHeader: "access_token=jwt123; refresh_token=ref456",
        clientIp: "198.51.100.42",
        requestId: "trace-xyz",
      },
      {
        baseUrl: "http://localhost:8000/api/v1",
        fetchFn: mockFetch as unknown as typeof fetch,
      },
    );

    await ssrClient.get("/auth/me");

    expect(mockFetch).toHaveBeenCalledTimes(1);
    const call = mockFetch.mock.calls[0];
    expect(call).toBeDefined();
    if (call) {
      const [, calledInit] = call;
      expect(calledInit.headers.get("Cookie")).toBe("access_token=jwt123; refresh_token=ref456");
      expect(calledInit.headers.get("X-Forwarded-For")).toBe("198.51.100.42");
      expect(calledInit.headers.get("X-Request-ID")).toBe("trace-xyz");
    }
  });
});
