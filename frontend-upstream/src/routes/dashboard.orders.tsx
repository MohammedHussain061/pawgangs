import { createFileRoute } from "@tanstack/react-router";

import { MyOrdersPanel } from "@/components/dashboard/MyOrdersPanel";

export const Route = createFileRoute("/dashboard/orders")({
  head: () => ({ meta: [{ title: "My orders — Pawgangs" }] }),
  component: MyOrdersPanel,
});
