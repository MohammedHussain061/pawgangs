/**
 * Pet Management & Visibility API service.
 */

import { apiClient, type ApiClient } from "./client";

export interface PetCreateInput {
  name: string;
  species: string;
  breed?: string | null;
  age_display?: string | null;
  gender?: "male" | "female" | "unknown" | null;
  coat_colour?: string | null;
  medical_information?: string | null;
  care_instructions?: string | null;
  temperament?: string | null;
  feeding_warnings?: string | null;
  collar_colour?: string | null;
  distinguishing_features?: string | null;
  responds_to_names?: string | null;
  photo_url?: string | null;
}

export type PetUpdateInput = Partial<PetCreateInput>;

export interface Pet {
  id: string;
  owner_id: string;
  name: string;
  species: string;
  breed: string | null;
  age_display: string | null;
  gender: string | null;
  coat_colour: string | null;
  medical_information: string | null;
  care_instructions: string | null;
  temperament: string | null;
  feeding_warnings: string | null;
  collar_colour: string | null;
  distinguishing_features: string | null;
  responds_to_names: string | null;
  status: "normal" | "lost" | "found" | string;
  lost_message: string | null;
  photo_url: string | null;
  last_scanned_at: string | null;
  last_scanned_location: string | null;
  created_at: string;
  updated_at: string;
}

export interface PetVisibility {
  pet_id: string;
  visibility: Record<string, boolean>;
}

export interface PetLastScanDetail {
  pet_id: string;
  scan_id: string | null;
  tag_id: string | null;
  scanned_at: string | null;
  location_shared: boolean;
  location_unavailable: boolean;
  coarse_area: string | null;
  generalized_latitude: number | null;
  generalized_longitude: number | null;
  uncertainty_radius_meters: number | null;
  location_provenance: string;
}

export const PETS_QUERY_KEY = ["pets"] as const;

export function resolveMediaUrl(
  photoUrl: string | null | undefined,
  client: ApiClient = apiClient,
): string | null {
  if (!photoUrl) return null;
  if (/^https?:\/\//i.test(photoUrl)) return photoUrl;
  const base = client.getBaseUrl();
  // Backend serves /uploads/... at origin root (strip /api/v1 suffix if present)
  const originBase = base.replace(/\/api\/v1$/, "");
  return `${originBase}${photoUrl.startsWith("/") ? photoUrl : `/${photoUrl}`}`;
}

export async function listPets(client: ApiClient = apiClient): Promise<Pet[]> {
  return client.get<Pet[]>("/pets");
}

export async function getPet(petId: string, client: ApiClient = apiClient): Promise<Pet> {
  return client.get<Pet>(`/pets/${encodeURIComponent(petId)}`);
}

export async function createPet(data: PetCreateInput, client: ApiClient = apiClient): Promise<Pet> {
  return client.post<Pet>("/pets", data);
}

export async function updatePet(
  petId: string,
  data: PetUpdateInput,
  client: ApiClient = apiClient,
): Promise<Pet> {
  return client.patch<Pet>(`/pets/${encodeURIComponent(petId)}`, data);
}

export async function deletePet(petId: string, client: ApiClient = apiClient): Promise<void> {
  return client.delete<void>(`/pets/${encodeURIComponent(petId)}`);
}

export async function uploadPetPhoto(
  petId: string,
  file: File,
  client: ApiClient = apiClient,
): Promise<Pet> {
  const form = new FormData();
  form.append("file", file);
  return client.post<Pet>(`/pets/${encodeURIComponent(petId)}/photo`, form);
}

export async function setPetLostMode(
  petId: string,
  payload: { status: "normal" | "lost" | "found"; lost_message?: string | null },
  client: ApiClient = apiClient,
): Promise<Pet> {
  return client.patch<Pet>(`/pets/${encodeURIComponent(petId)}/lost-mode`, payload);
}

export async function getPetVisibility(
  petId: string,
  client: ApiClient = apiClient,
): Promise<PetVisibility> {
  return client.get<PetVisibility>(`/pets/${encodeURIComponent(petId)}/visibility`);
}

export async function updatePetVisibility(
  petId: string,
  visibility: Record<string, boolean>,
  client: ApiClient = apiClient,
): Promise<PetVisibility> {
  return client.put<PetVisibility>(`/pets/${encodeURIComponent(petId)}/visibility`, { visibility });
}

export async function getPetLastScan(
  petId: string,
  client: ApiClient = apiClient,
): Promise<PetLastScanDetail> {
  return client.get<PetLastScanDetail>(`/pets/${encodeURIComponent(petId)}/last-scan`);
}
