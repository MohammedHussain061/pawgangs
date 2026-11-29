/**
 * Owner In-App Notifications API service.
 */

import { apiClient, type ApiClient } from "./client";

export interface DeliveryChannelStatus {
  channel: string;
  status: string;
  last_error: string | null;
  sent_at: string | null;
  delivered_at: string | null;
  provider_message_id: string | null;
}

export interface NotificationItem {
  id: string;
  pet_id: string;
  tag_id: string;
  scan_event_id: string;
  title: string;
  message: string;
  coarse_location: string | null;
  location_shared: boolean;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
  delivery_channels: DeliveryChannelStatus[];
}

export interface UnreadCountResponse {
  unread_count: number;
}

export interface NotificationReadResponse {
  id: string;
  is_read: boolean;
  read_at: string | null;
}

export const NOTIFICATIONS_QUERY_KEY = ["notifications"] as const;
export const UNREAD_COUNT_QUERY_KEY = ["notifications", "unread-count"] as const;

export async function listNotifications(
  params?: { unread_only?: boolean; limit?: number; offset?: number },
  client: ApiClient = apiClient,
): Promise<NotificationItem[]> {
  return client.get<NotificationItem[]>("/notifications", { params });
}

export async function getUnreadNotificationCount(
  client: ApiClient = apiClient,
): Promise<UnreadCountResponse> {
  return client.get<UnreadCountResponse>("/notifications/unread-count");
}

export async function markNotificationRead(
  notificationId: string,
  client: ApiClient = apiClient,
): Promise<NotificationReadResponse> {
  return client.patch<NotificationReadResponse>(
    `/notifications/${encodeURIComponent(notificationId)}/read`,
  );
}
