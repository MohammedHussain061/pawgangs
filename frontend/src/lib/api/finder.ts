/**
 * Finder Tag Resolution & Owner Scan History API service.
 */

import { apiClient, type ApiClient } from "./client";

export interface FinderPublicProfile {
  valid: boolean;
  serial: string;
  scan_id: string | null;
  message: string | null;
  pet_name: string | null;
  species: string | null;
  breed: string | null;
  photo_url: string | null;
  status: string | null;
  lost_message: string | null;
  primary_phone: string | null;
  tel_url: string | null;
  whatsapp_url: string | null;
  public_details: Record<string, unknown>;
}

export interface FinderScanSubmitInput {
  scan_id?: string | null;
  location_consent: "granted" | "denied" | "not_requested";
  latitude?: number | null;
  longitude?: number | null;
  accuracy_meters?: number | null;
  approximate_area?: string | null;
  idempotency_key?: string | null;
}

export interface FinderScanSubmitResponse {
  recorded: boolean;
  message: string;
}

export interface OwnerScanEvent {
  id: string;
  tag_id: string;
  pet_id: string;
  pet_name: string;
  location_provenance: string;
  coarse_area: string | null;
  generalized_latitude: number | null;
  generalized_longitude: number | null;
  uncertainty_radius_meters: number | null;
  location_consent_status: string;
  created_at: string;
}

export const SCANS_QUERY_KEY = ["scans"] as const;

/** Normalize a tag serial input (e.g., "fur 8k2m4p9x7" -> "FUR-8K2M4P9X7", "pl 20481" -> "PL-20481"). */
export function normalizeTagSerial(input: string): string {
  const cleaned = input
    .trim()
    .toUpperCase()
    .replace(/[^A-Z0-9-]/g, "");
  if (!cleaned) return "";
  if (cleaned.includes("-")) return cleaned;
  const prefixMatch = cleaned.match(/^([A-Z]{2,5})([A-Z0-9]+)$/);
  if (prefixMatch && prefixMatch[1] && prefixMatch[2]) {
    return `${prefixMatch[1]}-${prefixMatch[2]}`;
  }
  return cleaned;
}

export async function resolveFinderTag(
  serial: string,
  client: ApiClient = apiClient,
): Promise<FinderPublicProfile> {
  const normalized = normalizeTagSerial(serial);
  return client.post<FinderPublicProfile>(`/finder/${encodeURIComponent(normalized)}/resolve`);
}

export async function submitFinderScan(
  serial: string,
  payload: FinderScanSubmitInput,
  client: ApiClient = apiClient,
): Promise<FinderScanSubmitResponse> {
  const normalized = normalizeTagSerial(serial);
  return client.post<FinderScanSubmitResponse>(
    `/finder/${encodeURIComponent(normalized)}/scan`,
    payload,
  );
}

export async function listOwnerScans(
  params?: { pet_id?: string; limit?: number; offset?: number },
  client: ApiClient = apiClient,
): Promise<OwnerScanEvent[]> {
  return client.get<OwnerScanEvent[]>("/scans", { params });
}
