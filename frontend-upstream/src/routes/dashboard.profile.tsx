import { createFileRoute } from "@tanstack/react-router";
import { ProfileView } from "@/components/dashboard/ProfileView";
import { useDashboardUser } from "@/components/dashboard/use-dashboard-user";

export const Route = createFileRoute("/dashboard/profile")({
  head: () => ({ meta: [{ title: "Profile — Pawgangs" }] }),
  component: Page,
});

function Page() {
  const user = useDashboardUser();
  return <ProfileView user={user!} />;
}
