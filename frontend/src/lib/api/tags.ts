/**
 * Tag Claiming & Pet Assignment API service.
 */

import { apiClient, type ApiClient } from "./client";

export interface TagRecord {
  tag_id: string;
  display_serial: string;
  state: string;
  claimed_at: string | null;
  assigned_pet_id: string | null;
  assigned_pet_name: string | null;
  created_at: string;
}

export interface TagClaimInput {
  serial: string;
  pin: string;
  public_disclosure_acknowledged: boolean;
}

export const TAGS_QUERY_KEY = ["tags"] as const;

export async function listTags(client: ApiClient = apiClient): Promise<TagRecord[]> {
  return client.get<TagRecord[]>("/tags");
}

export async function claimTag(
  data: TagClaimInput,
  client: ApiClient = apiClient,
): Promise<TagRecord> {
  return client.post<TagRecord>("/tags/claim", data);
}

export async function assignTag(
  tagId: string,
  petId: string,
  client: ApiClient = apiClient,
): Promise<TagRecord> {
  return client.post<TagRecord>(`/tags/${encodeURIComponent(tagId)}/assignments`, {
    pet_id: petId,
  });
}

export async function unassignTag(
  tagId: string,
  client: ApiClient = apiClient,
): Promise<TagRecord> {
  return client.delete<TagRecord>(`/tags/${encodeURIComponent(tagId)}/assignments/current`);
}
