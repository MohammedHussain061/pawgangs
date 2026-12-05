import { createFileRoute, Link, Outlet, redirect, useNavigate } from "@tanstack/react-router";
import { Bell, History, LayoutGrid, LogOut, Package, Settings, Tag, User } from "lucide-react";
import { toast } from "sonner";

import { Logo, PawMark } from "@/components/site/Logo";
import { Button } from "@/components/ui/button";
import { getCurrentUser, logoutUser } from "@/lib/api";

export { ScanHistoryView as ScanHistoryTab } from "@/components/dashboard/ScanHistoryView";

/**
 * /dashboard is a layout route: it owns the auth guard and the sidebar, and each
 * sidebar item is its own child route rendered into <Outlet />:
 *   /dashboard (overview) · /pets · /tags · /orders · /scans · /notifications · /settings · /profile
 */
export const Route = createFileRoute("/dashboard")({
  ssr: false,
  // Don't keep the previous user's data cached after leaving the dashboard (sign-out / account switch).
  gcTime: 0,
  loader: async () => {
    const user = await getCurrentUser();
    if (!user) {
      throw redirect({ to: "/sign-in" });
    }
    return { user };
  },
  head: () => ({
    meta: [
      { title: "Pet dashboard — Pawgangs" },
      {
        name: "description",
        content: "See your pet's status, recent tag scans and what finders can see.",
      },
      { property: "og:title", content: "Pet dashboard — Pawgangs" },
      {
        property: "og:description",
        content: "Your pet's status, recent tag scans and privacy settings in one place.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: DashboardLayout,
});

const NAV = [
  { to: "/dashboard", label: "Overview", icon: LayoutGrid, exact: true },
  { to: "/dashboard/pets", label: "My pets", icon: PawMark, exact: false },
  { to: "/dashboard/tags", label: "Tags", icon: Tag, exact: false },
  { to: "/dashboard/orders", label: "My orders", icon: Package, exact: false },
  { to: "/dashboard/scans", label: "Scan history", icon: History, exact: false },
  { to: "/dashboard/notifications", label: "Notifications", icon: Bell, exact: false },
  { to: "/dashboard/settings", label: "Settings", icon: Settings, exact: false },
  { to: "/dashboard/profile", label: "Profile", icon: User, exact: false },
] as const;

function DashboardLayout() {
  const navigate = useNavigate();

  async function handleSignOut() {
    await logoutUser();
    toast.success("Signed out");
    navigate({ to: "/sign-in" });
  }

  return (
    <div className="min-h-screen bg-background lg:grid lg:grid-cols-[260px_1fr]">
      <aside className="bg-sidebar text-sidebar-foreground lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:p-6">
        <div className="flex items-center justify-between px-5 py-4 lg:block lg:p-0">
          <Logo tone="light" />
          <div className="flex items-center gap-3 lg:hidden">
            <Link to="/" className="text-sm font-medium text-sidebar-foreground">
              Back to site
            </Link>
            <button
              type="button"
              onClick={handleSignOut}
              aria-label="Sign out"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium text-sidebar-foreground hover:bg-sidebar-border"
            >
              <LogOut className="size-4" />
              <span>Sign out</span>
            </button>
          </div>
        </div>
        <nav
          aria-label="Dashboard"
          className="flex gap-1 overflow-x-auto px-4 pb-4 lg:mt-10 lg:flex-col lg:p-0"
        >
          {NAV.map(({ to, label, icon: Icon, exact }) => (
            <Link
              key={to}
              to={to}
              activeOptions={{ exact }}
              className="flex shrink-0 cursor-pointer items-center gap-3 rounded-xl px-4 py-2.5 text-sm font-medium transition-colors"
              activeProps={{
                className: "bg-sidebar-accent text-sidebar-accent-foreground",
                "aria-current": "page",
              }}
              inactiveProps={{ className: "hover:bg-sidebar-border" }}
            >
              <Icon className="size-4" />
              {label}
            </Link>
          ))}
        </nav>
        <div className="mt-auto hidden lg:block">
          <div className="rounded-2xl bg-sidebar-border p-4">
            <p className="font-display text-sm font-bold text-primary-foreground">
              Add another pet
            </p>
            <p className="mt-1 text-xs text-sidebar-foreground">
              Every collar gets its own profile.
            </p>
            <Button asChild size="sm" variant="peach" className="mt-3 w-full">
              <Link to="/collars">Shop collars</Link>
            </Button>
          </div>
          <button
            type="button"
            onClick={handleSignOut}
            className="mt-4 flex w-full cursor-pointer items-center gap-3 px-4 py-2.5 text-left text-sm font-medium hover:text-sidebar-primary"
          >
            <LogOut className="size-4" /> Sign out
          </button>
        </div>
      </aside>

      <main className="px-5 py-8 sm:px-8 lg:px-12 lg:py-10">
        <Outlet />
      </main>
    </div>
  );
}
