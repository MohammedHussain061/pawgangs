import { useCallback, useEffect, useState } from "react";
import { AlertCircle, Bell, Loader2, RefreshCw } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  ApiError,
  getUnreadNotificationCount,
  listNotifications,
  markNotificationRead,
  type NotificationItem,
} from "@/lib/api";

export function NotificationsView() {
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadNotifications = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [data, unreadRes] = await Promise.all([
        listNotifications({ limit: 50 }),
        getUnreadNotificationCount().catch(() => ({ unread_count: 0 })),
      ]);
      setNotifications(data);
      setUnreadCount(unreadRes.unread_count);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Unable to load notifications right now.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadNotifications();
  }, [loadNotifications]);

  async function handleMarkRead(id: string) {
    try {
      await markNotificationRead(id);
      setNotifications((prev) =>
        prev.map((n) =>
          n.id === id
            ? { ...n, is_read: true, read_at: new Date().toISOString() }
            : n,
        ),
      );
      setUnreadCount((prev) => Math.max(0, prev - 1));
    } catch {
      toast.error("Failed to mark as read");
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader2 className="size-5 animate-spin text-primary" />
      </div>
    );
  }

  if (errorMsg) {
    return (
      <div className="rounded-3xl border border-destructive/30 bg-destructive/5 p-8 text-center">
        <AlertCircle className="mx-auto size-10 text-destructive" />
        <h3 className="mt-3 text-lg font-bold">Could not load notifications</h3>
        <p className="mt-1 text-sm text-muted-foreground">{errorMsg}</p>
        <Button onClick={() => void loadNotifications()} className="mt-5" size="sm">
          <RefreshCw className="size-4" /> Retry
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <span className="eyebrow">Notifications</span>
          <h2 className="mt-1 text-3xl font-bold">
            Alerts &amp; updates{" "}
            {unreadCount > 0 && (
              <span className="ml-2 rounded-full bg-primary px-2 py-0.5 text-xs font-bold text-primary-foreground">
                {unreadCount}
              </span>
            )}
          </h2>
        </div>
      </div>

      {notifications.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-border bg-card p-12 text-center">
          <Bell className="mx-auto size-12 text-muted-foreground" />
          <h3 className="mt-4 text-xl font-bold">No notifications</h3>
          <p className="mt-2 text-muted-foreground">
            You&apos;ll see alerts here when your pet&apos;s tag is scanned.
          </p>
        </div>
      ) : (
        <div className="overflow-hidden rounded-3xl border border-border bg-card">
          <ul className="divide-y divide-border">
            {notifications.map((notif) => (
              <li
                key={notif.id}
                className={`flex items-start gap-4 p-4 transition-colors ${!notif.is_read ? "bg-muted/30" : "hover:bg-muted/50"}`}
              >
                <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
                  <Bell className="size-4" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-foreground">{notif.title}</p>
                  <p className="mt-0.5 text-sm text-muted-foreground">
                    {notif.message}
                  </p>
                  {notif.coarse_location && (
                    <p className="mt-1 text-xs text-muted-foreground">
                      Approximate area: {notif.coarse_location}
                    </p>
                  )}
                  <time className="mt-1 block text-xs text-muted-foreground">
                    {new Date(notif.created_at).toLocaleString()}
                  </time>
                </div>
                {!notif.is_read && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => void handleMarkRead(notif.id)}
                  >
                    Mark read
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
