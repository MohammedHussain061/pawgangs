/**
 * API Configuration.
 *
 * The base URL is injected at build time via Vite's define config.
 * Falls back to localhost for development.
 */

const rawBaseUrl = (
  (import.meta.env as Record<string, string>)["VITE_API_BASE_URL"] ?? "http://localhost:8000/api/v1"
).replace(/\/+$/, "");

export const API_BASE_URL = rawBaseUrl.endsWith("/api/v1") ? rawBaseUrl : `${rawBaseUrl}/api/v1`;
