import { getCurrentUser } from "@/lib/api";

export function ProfileView({ user }: { user: Awaited<ReturnType<typeof getCurrentUser>> }) {
  return (
    <div className="space-y-6">
      <div>
        <span className="eyebrow">Profile</span>
        <h2 className="mt-1 text-3xl font-bold">Your account</h2>
      </div>

      <div className="rounded-3xl border border-border bg-card p-7 space-y-4">
        <dl className="grid gap-4 sm:grid-cols-2">
          <div>
            <dt className="text-sm text-muted-foreground">Email</dt>
            <dd className="mt-1 font-medium text-ink">{user?.email}</dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">Status</dt>
            <dd className="mt-1 font-medium capitalize text-success">{user?.status}</dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">Phone</dt>
            <dd className="mt-1 font-medium text-ink">{user?.phone_number || "Not verified"}</dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">WhatsApp</dt>
            <dd className="mt-1 font-medium">
              {user?.is_whatsapp_enabled ? "Enabled" : "Disabled"}
            </dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">Scan alerts</dt>
            <dd className="mt-1 font-medium">
              {user?.whatsapp_alerts_enabled ? "Enabled" : "Disabled"}
            </dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">Has password</dt>
            <dd className="mt-1 font-medium">{user?.has_password ? "Yes" : "No (OAuth only)"}</dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">Member since</dt>
            <dd className="mt-1 font-medium text-ink">
              {user?.created_at ? new Date(user.created_at).toLocaleDateString() : "Unknown"}
            </dd>
          </div>
        </dl>
      </div>
    </div>
  );
}
