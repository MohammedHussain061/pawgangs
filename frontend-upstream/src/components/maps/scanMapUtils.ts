import type { OwnerScanEvent } from "@/lib/api/finder";

export const MIN_PRIVACY_RADIUS_METERS = 5000;

export interface EligibleScanMarker {
  id: string;
  petId: string;
  petName: string;
  tagId: string | null;
  lat: number;
  lng: number;
  radiusMeters: number;
  coarseArea: string | null;
  createdAt: string;
  locationProvenance: string;
}

export function isValidCoordinatePair(
  lat: unknown,
  lng: unknown,
): lat is number {
  if (typeof lat !== "number" || typeof lng !== "number") {
    return false;
  }
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
    return false;
  }
  return lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180;
}

export function isValidUncertaintyRadius(radius: unknown): radius is number {
  return (
    typeof radius === "number" &&
    Number.isFinite(radius) &&
    radius >= MIN_PRIVACY_RADIUS_METERS
  );
}

export function formatUncertaintyRadiusKm(radiusMeters: number): string {
  const km = radiusMeters / 1000;
  // Never round down below actual backend uncertainty radius
  const ceiledTenths = Math.ceil(km * 10 - 1e-9) / 10;
  const formatted = Number.isInteger(ceiledTenths)
    ? String(ceiledTenths)
    : ceiledTenths.toFixed(1).replace(/\.0$/, "");
  return `approximately ${formatted} km`;
}

export function getPrivacyRadiusMeters(radius?: number | null): number {
  if (typeof radius !== "number" || !Number.isFinite(radius)) {
    return MIN_PRIVACY_RADIUS_METERS;
  }
  return Math.max(radius, MIN_PRIVACY_RADIUS_METERS);
}

export function extractEligibleScanMarkers(
  scans: OwnerScanEvent[],
): EligibleScanMarker[] {
  const markers: EligibleScanMarker[] = [];

  for (const scan of scans) {
    if (
      !scan?.id ||
      !isValidCoordinatePair(
        scan.generalized_latitude,
        scan.generalized_longitude,
      )
    ) {
      continue;
    }

    markers.push({
      id: scan.id,
      petId: scan.pet_id,
      petName: scan.pet_name || "Pet",
      tagId: scan.tag_id || null,
      lat: scan.generalized_latitude,
      lng: scan.generalized_longitude as number,
      radiusMeters: getPrivacyRadiusMeters(scan.uncertainty_radius_meters),
      coarseArea: scan.coarse_area ?? null,
      createdAt: scan.created_at,
      locationProvenance: scan.location_provenance,
    });
  }

  return markers;
}
