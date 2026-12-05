import { createFileRoute } from "@tanstack/react-router";
import { TagsView } from "@/components/dashboard/TagsView";

export const Route = createFileRoute("/dashboard/tags")({
  head: () => ({ meta: [{ title: "Tags — Pawgangs" }] }),
  component: TagsView,
});
