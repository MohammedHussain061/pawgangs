import { createFileRoute } from "@tanstack/react-router";
import { SettingsView } from "@/components/dashboard/SettingsView";
import { useDashboardUser } from "@/components/dashboard/use-dashboard-user";

export const Route = createFileRoute("/dashboard/settings")({
  head: () => ({ meta: [{ title: "Settings — Pawgangs" }] }),
  component: Page,
});

function Page() {
  const user = useDashboardUser();
  return <SettingsView user={user!} />;
}
