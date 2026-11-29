/**
 * TanStack Query Configuration and QueryClient Factory.
 *
 * Provides resilient defaults tailored for the Furrever API:
 * - Per-request isolation for SSR rendering (prevents cache leakage across users)
 * - Intelligent retry rules: never retries client 4xx errors; retries 5xx/network errors up to 2 times
 * - Non-idempotent mutation protection: zero automatic retries on mutations
 * - Stale and garbage collection time defaults
 */

import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import { ApiError } from "./errors";

export function createAppQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({
      onError: (error) => {
        if (error instanceof ApiError && error.isUnauthorized) {
          // Future Phase: Can trigger session expiry event or redirect
        }
      },
    }),
    mutationCache: new MutationCache({
      onError: (error) => {
        if (error instanceof ApiError && error.isUnauthorized) {
          // Future Phase: Can trigger session expiry event or redirect
        }
      },
    }),
    defaultOptions: {
      queries: {
        staleTime: 1000 * 60, // 1 minute
        gcTime: 1000 * 60 * 5, // 5 minutes
        refetchOnWindowFocus: false, // Prevent disruptive background refetches
        retry: (failureCount, error) => {
          // Never retry client errors (400, 401, 403, 404, 422, etc.)
          if (error instanceof ApiError && error.isClientError) {
            return false;
          }
          // Retry network failures or 5xx server errors up to 2 times
          return failureCount < 2;
        },
      },
      mutations: {
        // Non-idempotent mutations must NEVER retry automatically
        retry: false,
      },
    },
  });
}
