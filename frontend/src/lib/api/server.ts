/**
 * Server-only API client factory for TanStack Start SSR.
 *
 * Provides request-scoped API clients that extract and forward cookies
 * from incoming user HTTP requests to the backend during SSR evaluation.
 *
 * Ensures:
 * - Cookies are strictly isolated per incoming request (zero cross-user leakage)
 * - Server functions and route loaders have a typed communication path
 * - Never includes browser globals
 */

import { ApiClient, type ApiClientConfig } from "./client";
import { API_BASE_URL } from "./config";

export interface SsrRequestContext {
  /** Raw incoming Cookie header from the client's browser request */
  cookieHeader?: string | null | undefined;
  /** Client IP address for rate-limiting and audit provenance */
  clientIp?: string | null | undefined;
  /** Request ID for distributed tracing and logs */
  requestId?: string | null | undefined;
}

/**
 * Creates an isolated ApiClient instance bound exclusively to the current SSR request.
 *
 * @param context Request-scoped metadata (Cookie header, client IP, request ID)
 * @param config Optional base overrides (e.g., custom fetch function or internal service URL)
 */
export function createServerApiClient(
  context: SsrRequestContext,
  config?: Partial<ApiClientConfig>,
): ApiClient {
  const headers: Record<string, string> = {
    ...(config?.defaultHeaders ?? {}),
  };

  if (context.cookieHeader) {
    headers["Cookie"] = context.cookieHeader;
  }

  if (context.clientIp) {
    headers["X-Forwarded-For"] = context.clientIp;
  }

  if (context.requestId) {
    headers["X-Request-ID"] = context.requestId;
  }

  const clientConfig: ApiClientConfig = {
    baseUrl: config?.baseUrl ?? API_BASE_URL,
    defaultHeaders: headers,
  };

  if (config?.fetchFn) {
    clientConfig.fetchFn = config.fetchFn;
  }

  return new ApiClient(clientConfig);
}
