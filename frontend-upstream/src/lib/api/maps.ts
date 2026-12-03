/**
 * Public Google Maps Configuration API service.
 */

import { apiClient, type ApiClient } from "./client";

export interface FrontendMapsConfig {
  maps_browser_key: string | null;
}

export async function getMapsConfig(
  client: ApiClient = apiClient,
): Promise<FrontendMapsConfig> {
  return client.get<FrontendMapsConfig>("/config/maps");
}

/**
 * Resolve the browser-restricted Google Maps JavaScript API key.
 *
 * Priority:
 * 1. Vite build/runtime env var `VITE_GOOGLE_MAPS_BROWSER_API_KEY`
 * 2. Backend public config endpoint `/api/v1/config/maps` (`maps_browser_key`)
 *
 * Never embeds or falls back to any hardcoded key.
 */
export async function resolveGoogleMapsBrowserKey(
  client: ApiClient = apiClient,
): Promise<string | null> {
  const envKey = (import.meta.env as Record<string, string | undefined>)[
    "VITE_GOOGLE_MAPS_BROWSER_API_KEY"
  ];
  if (typeof envKey === "string" && envKey.trim().length > 0) {
    return envKey.trim();
  }

  try {
    const config = await getMapsConfig(client);
    const serverKey = config?.maps_browser_key;
    if (typeof serverKey === "string" && serverKey.trim().length > 0) {
      return serverKey.trim();
    }
  } catch {
    // Treated as unavailable key; caller renders a safe error/fallback state.
  }

  return null;
}
