import { createFileRoute, redirect } from "@tanstack/react-router";
import { OverviewView } from "@/components/dashboard/OverviewView";
import { useDashboardUser } from "@/components/dashboard/use-dashboard-user";

// Old bookmarks used in-page anchors (/dashboard#pets). Send them to the matching view.
const LEGACY_HASH_TO_PATH = {
  pets: "/dashboard/pets",
  tags: "/dashboard/tags",
  orders: "/dashboard/orders",
  scans: "/dashboard/scans",
  notifications: "/dashboard/notifications",
  settings: "/dashboard/settings",
  profile: "/dashboard/profile",
} as const;

export const Route = createFileRoute("/dashboard/")({
  beforeLoad: ({ location }) => {
    const key = location.hash.replace(/^#/, "") as keyof typeof LEGACY_HASH_TO_PATH;
    const target = LEGACY_HASH_TO_PATH[key];
    if (target) throw redirect({ to: target });
  },
  head: () => ({ meta: [{ title: "Overview — Pawgangs" }] }),
  component: Page,
});

function Page() {
  const user = useDashboardUser();
  return <OverviewView user={user} />;
}
