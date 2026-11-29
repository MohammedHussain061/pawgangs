/**
 * Typed HTTP Client for Furrever API.
 *
 * Provides a lightweight wrapper around the browser and SSR fetch API with:
 * - Credentials included by default for secure HttpOnly cookie sessions
 * - Automatic query string serialization
 * - Multipart FormData upload support (without manual Content-Type header)
 * - RFC 9457 Problem Details error translation
 * - Configurable abort and timeout support
 * - Zero token storage in localStorage/sessionStorage
 */

import { API_BASE_URL } from "./config";
import { ApiError, parseApiError } from "./errors";

export interface RequestOptions extends Omit<RequestInit, "body" | "headers"> {
  headers?: HeadersInit | undefined;
  params?: Record<string, string | number | boolean | undefined | null> | undefined;
  timeoutMs?: number | undefined;
}

export interface ApiClientConfig {
  baseUrl?: string | undefined;
  defaultHeaders?: Record<string, string> | undefined;
  fetchFn?: typeof fetch | undefined;
  onUnauthorizedRefresh?: (() => Promise<boolean>) | undefined;
}

const SKIP_AUTO_REFRESH_PREFIXES = [
  "/auth/login",
  "/auth/web/login",
  "/auth/register",
  "/auth/refresh",
  "/auth/web/refresh",
  "/auth/web/logout",
  "/auth/email/",
  "/auth/oauth/",
  "/auth/password/forgot",
  "/auth/password/reset",
];

export class ApiClient {
  private readonly baseUrl: string;
  private readonly defaultHeaders: Record<string, string>;
  private readonly fetchFn: typeof fetch;
  private onUnauthorizedRefresh?: (() => Promise<boolean>) | undefined;

  constructor(config: ApiClientConfig = {}) {
    this.baseUrl = (config.baseUrl ?? API_BASE_URL).replace(/\/+$/, "");
    this.defaultHeaders = config.defaultHeaders ?? {};
    this.fetchFn = config.fetchFn ?? ((...args) => fetch(...args));
    this.onUnauthorizedRefresh = config.onUnauthorizedRefresh;
  }

  setUnauthorizedRefreshHandler(handler: (() => Promise<boolean>) | undefined): void {
    this.onUnauthorizedRefresh = handler;
  }

  getBaseUrl(): string {
    return this.baseUrl;
  }

  private buildUrl(
    endpoint: string,
    params?: Record<string, string | number | boolean | undefined | null> | undefined,
  ): string {
    const cleanEndpoint = endpoint.startsWith("/") ? endpoint : `/${endpoint}`;

    // Handle relative base paths (e.g., /api/v1) vs absolute URLs
    const isAbsolute = /^https?:\/\//i.test(this.baseUrl);
    const dummyOrigin = "http://localhost";
    const fullUrl = new URL(
      `${this.baseUrl}${cleanEndpoint}`,
      isAbsolute ? undefined : dummyOrigin,
    );

    if (params) {
      for (const [key, val] of Object.entries(params)) {
        if (val !== undefined && val !== null) {
          fullUrl.searchParams.append(key, String(val));
        }
      }
    }

    return isAbsolute ? fullUrl.toString() : `${fullUrl.pathname}${fullUrl.search}`;
  }

  async request<T>(
    endpoint: string,
    options: RequestOptions & { body?: unknown; _retriedAfterRefresh?: boolean } = {},
  ): Promise<T> {
    const url = this.buildUrl(endpoint, options.params);
    const headers = new Headers(this.defaultHeaders);

    // Merge any custom headers provided in options
    if (options.headers) {
      new Headers(options.headers).forEach((value, key) => {
        headers.set(key, value);
      });
    }

    let bodyPayload: BodyInit | undefined;

    if (options.body !== undefined && options.body !== null) {
      if (options.body instanceof FormData || options.body instanceof Blob) {
        // Let the browser set the boundary and multipart Content-Type automatically
        headers.delete("Content-Type");
        bodyPayload = options.body;
      } else if (typeof options.body === "string") {
        if (!headers.has("Content-Type")) {
          headers.set("Content-Type", "application/json");
        }
        bodyPayload = options.body;
      } else {
        if (!headers.has("Content-Type")) {
          headers.set("Content-Type", "application/json");
        }
        bodyPayload = JSON.stringify(options.body);
      }
    }

    // Configure request timeout and signal handling
    const controller = new AbortController();
    let timeoutId: ReturnType<typeof setTimeout> | undefined;

    if (options.signal) {
      options.signal.addEventListener("abort", () => {
        controller.abort(options.signal?.reason);
      });
    }

    if (options.timeoutMs && options.timeoutMs > 0) {
      timeoutId = setTimeout(() => {
        controller.abort(new DOMException("Request timed out", "TimeoutError"));
      }, options.timeoutMs);
    }

    const init: RequestInit = {
      headers,
      signal: controller.signal,
      credentials: options.credentials ?? "include",
    };

    if (options.method) {
      init.method = options.method;
    }

    if (bodyPayload !== undefined) {
      init.body = bodyPayload;
    }

    try {
      const response = await this.fetchFn(url, init);

      if (!response.ok) {
        const cleanEndpoint = endpoint.startsWith("/") ? endpoint : `/${endpoint}`;
        const shouldTryRefresh =
          response.status === 401 &&
          !options._retriedAfterRefresh &&
          typeof window !== "undefined" &&
          this.onUnauthorizedRefresh &&
          !SKIP_AUTO_REFRESH_PREFIXES.some((prefix) => cleanEndpoint.startsWith(prefix));

        if (shouldTryRefresh && this.onUnauthorizedRefresh) {
          const refreshed = await this.onUnauthorizedRefresh();
          if (refreshed) {
            return this.request<T>(endpoint, { ...options, _retriedAfterRefresh: true });
          }
        }

        let errorData: unknown;
        const contentType = response.headers.get("content-type") || "";
        if (contentType.includes("application/json") || contentType.includes("problem+json")) {
          try {
            errorData = await response.json();
          } catch {
            errorData = await response.text();
          }
        } else {
          errorData = await response.text();
        }
        throw parseApiError(response, errorData);
      }

      // 204 No Content
      if (response.status === 204) {
        return undefined as T;
      }

      const contentType = response.headers.get("content-type") || "";
      if (contentType.includes("application/json") || contentType.includes("problem+json")) {
        return (await response.json()) as T;
      }

      return (await response.text()) as unknown as T;
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        throw err;
      }

      if (controller.signal.aborted) {
        const isTimeout =
          controller.signal.reason?.name === "TimeoutError" ||
          String(err).includes("timed out") ||
          (err instanceof DOMException && err.name === "TimeoutError");

        throw new ApiError(isTimeout ? "Request timed out" : "Request was aborted", {
          isTimeout,
          isAbort: !isTimeout,
          cause: err,
        });
      }

      // Network errors (e.g. connection refused, offline, DNS lookup failure)
      throw new ApiError("Network request failed: unable to connect to the Pawgangs API server", {
        isNetworkError: true,
        cause: err,
      });
    } finally {
      if (timeoutId) {
        clearTimeout(timeoutId);
      }
    }
  }

  get<T>(endpoint: string, options?: RequestOptions): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: "GET" });
  }

  post<T>(endpoint: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: "POST", body });
  }

  put<T>(endpoint: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: "PUT", body });
  }

  patch<T>(endpoint: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: "PATCH", body });
  }

  delete<T>(endpoint: string, options?: RequestOptions): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: "DELETE" });
  }
}

// Global browser client singleton
export const apiClient = new ApiClient();
