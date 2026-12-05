import { createFileRoute, redirect } from "@tanstack/react-router";

import { MyOrdersPanel } from "@/components/dashboard/MyOrdersPanel";
import { SiteLayout } from "@/components/site/SiteLayout";
import { getCurrentUser } from "@/lib/api";

export const Route = createFileRoute("/orders/")({
  ssr: false,
  beforeLoad: async () => {
    const user = await getCurrentUser();
    if (!user) {
      throw redirect({ to: "/sign-in" });
    }
  },
  head: () => ({
    meta: [
      { title: "My orders — Pawgangs" },
      { name: "robots", content: "noindex" },
    ],
  }),
  component: OrdersIndexPage,
});

function OrdersIndexPage() {
  return (
    <SiteLayout>
      <div className="container-site py-10 lg:py-14">
        <MyOrdersPanel />
      </div>
    </SiteLayout>
  );
}
