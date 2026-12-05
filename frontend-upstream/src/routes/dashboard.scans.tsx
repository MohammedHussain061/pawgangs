import { createFileRoute } from "@tanstack/react-router";
import { ScanHistoryView } from "@/components/dashboard/ScanHistoryView";

export const Route = createFileRoute("/dashboard/scans")({
  head: () => ({ meta: [{ title: "Scan history — Pawgangs" }] }),
  component: ScanHistoryView,
});
