import { createFileRoute } from "@tanstack/react-router";
import { MyPetsView } from "@/components/dashboard/MyPetsView";

export const Route = createFileRoute("/dashboard/pets")({
  head: () => ({ meta: [{ title: "My pets — Pawgangs" }] }),
  component: MyPetsView,
});
