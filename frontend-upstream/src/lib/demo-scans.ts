import type { OwnerScanEvent } from "@/lib/api/finder";

export interface DemoOwnerScanEvent extends OwnerScanEvent {
  is_demo: true;
  demo_label: "DEMO DATA — ILLUSTRATIVE ONLY";
}

export const DEMO_BANNER_TEXT = "DEMO DATA — ILLUSTRATIVE ONLY";

export function isDemoScan(
  scan: OwnerScanEvent | DemoOwnerScanEvent,
): scan is DemoOwnerScanEvent {
  return (
    ("is_demo" in scan && scan.is_demo === true) ||
    scan.id.startsWith("demo-scan-")
  );
}

/**
 * Fictional, illustrative scan records around Chennai, India.
 * Used exclusively on the frontend when no real scans exist and Demo Mode is active.
 * Never persisted to any backend database or sent to mutation APIs.
 */
export const DEMO_SCAN_EVENTS: DemoOwnerScanEvent[] = [
  {
    id: "demo-scan-chennai-01",
    tag_id: "DEMO-PG-101",
    pet_id: "demo-pet-bruno",
    pet_name: "Bruno",
    location_provenance: "finder_granted",
    coarse_area: "Adyar, Chennai",
    generalized_latitude: 13.0012,
    generalized_longitude: 80.2565,
    uncertainty_radius_meters: 5000,
    location_consent_status: "granted",
    created_at: "2026-12-01T09:15:00Z",
    is_demo: true,
    demo_label: "DEMO DATA — ILLUSTRATIVE ONLY",
  },
  {
    id: "demo-scan-chennai-02",
    tag_id: "DEMO-PG-102",
    pet_id: "demo-pet-snowy",
    pet_name: "Snowy",
    location_provenance: "finder_granted",
    coarse_area: "Besant Nagar, Chennai",
    generalized_latitude: 12.9985,
    generalized_longitude: 80.2667,
    uncertainty_radius_meters: 5000,
    location_consent_status: "granted",
    created_at: "2026-12-01T07:40:00Z",
    is_demo: true,
    demo_label: "DEMO DATA — ILLUSTRATIVE ONLY",
  },
  {
    id: "demo-scan-chennai-03",
    tag_id: "DEMO-PG-103",
    pet_id: "demo-pet-milo",
    pet_name: "Milo",
    location_provenance: "finder_granted",
    coarse_area: "Anna Nagar, Chennai",
    generalized_latitude: 13.085,
    generalized_longitude: 80.2101,
    uncertainty_radius_meters: 5000,
    location_consent_status: "granted",
    created_at: "2026-11-30T16:20:00Z",
    is_demo: true,
    demo_label: "DEMO DATA — ILLUSTRATIVE ONLY",
  },
  {
    id: "demo-scan-chennai-04",
    tag_id: "DEMO-PG-104",
    pet_id: "demo-pet-koko",
    pet_name: "Koko",
    location_provenance: "finder_granted",
    coarse_area: "T. Nagar, Chennai",
    generalized_latitude: 13.0418,
    generalized_longitude: 80.2341,
    uncertainty_radius_meters: 5000,
    location_consent_status: "granted",
    created_at: "2026-11-30T11:05:00Z",
    is_demo: true,
    demo_label: "DEMO DATA — ILLUSTRATIVE ONLY",
  },
  {
    id: "demo-scan-chennai-05",
    tag_id: "DEMO-PG-105",
    pet_id: "demo-pet-luna",
    pet_name: "Luna",
    location_provenance: "finder_granted",
    coarse_area: "Velachery, Chennai",
    generalized_latitude: 12.9815,
    generalized_longitude: 80.218,
    uncertainty_radius_meters: 5000,
    location_consent_status: "granted",
    created_at: "2026-11-29T18:50:00Z",
    is_demo: true,
    demo_label: "DEMO DATA — ILLUSTRATIVE ONLY",
  },
  {
    id: "demo-scan-chennai-06",
    tag_id: "DEMO-PG-106",
    pet_id: "demo-pet-simba",
    pet_name: "Simba",
    location_provenance: "finder_denied",
    coarse_area: "Mylapore, Chennai (location not shared)",
    generalized_latitude: null,
    generalized_longitude: null,
    uncertainty_radius_meters: null,
    location_consent_status: "denied",
    created_at: "2026-11-29T14:10:00Z",
    is_demo: true,
    demo_label: "DEMO DATA — ILLUSTRATIVE ONLY",
  },
];
