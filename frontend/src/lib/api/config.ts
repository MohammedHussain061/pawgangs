/**
 * API configuration module for Furrever frontend.
 *
 * Resolves the backend API base URL from Vite environment variables (VITE_API_BASE_URL)
 * or defaults to local FastAPI development backend (http://localhost:8000/api/v1).
 */

export function getApiBaseUrl(): string {
  // Check import.meta.env (Vite client & SSR) then process.env (Node SSR fallback)
  const metaEnv = typeof import.meta !== "undefined" ? import.meta.env : undefined;
  const procEnv = typeof process !== "undefined" ? process.env : undefined;

  const rawUrl =
    (metaEnv && metaEnv["VITE_API_BASE_URL"]) ||
    (procEnv && procEnv["VITE_API_BASE_URL"]) ||
    "http://localhost:8000/api/v1";

  const trimmed = String(rawUrl).trim().replace(/\/+$/, "");

  // Validate: must be an absolute HTTP/HTTPS URL or an absolute path (e.g. '/api/v1' for reverse-proxy)
  if (!/^https?:\/\//i.test(trimmed) && !trimmed.startsWith("/")) {
    throw new Error(
      `Invalid VITE_API_BASE_URL configuration: "${trimmed}". Must start with http://, https://, or /`,
    );
  }

  return trimmed;
}

export const API_BASE_URL = getApiBaseUrl();
