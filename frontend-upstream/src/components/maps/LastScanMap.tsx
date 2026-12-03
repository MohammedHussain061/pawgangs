import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Loader2, MapPin, ShieldCheck } from "lucide-react";

import { resolveGoogleMapsBrowserKey } from "@/lib/api/maps";
import type { PetLastScanDetail } from "@/lib/api/pets";
import {
  loadGoogleMapsScript,
  resetGoogleMapsLoaderForTests,
  type GoogleCircleInstance,
  type GoogleLatLngLiteral,
  type GoogleMarkerInstance,
} from "./mapProviders";
import {
  getPrivacyRadiusMeters,
  isValidCoordinatePair,
} from "./scanMapUtils";

export { resetGoogleMapsLoaderForTests };

export interface LastScanMapProps {
  petName: string;
  scan: PetLastScanDetail | null;
  loading?: boolean;
  apiKeyOverride?: string | null;
}

export function LastScanMap({
  petName,
  scan,
  loading = false,
  apiKeyOverride,
}: LastScanMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [mapState, setMapState] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const hasGeneralizedLocation = Boolean(
    scan &&
      scan.location_shared &&
      !scan.location_unavailable &&
      isValidCoordinatePair(
        scan.generalized_latitude,
        scan.generalized_longitude,
      ),
  );

  const generalizedLat = hasGeneralizedLocation ? (scan!.generalized_latitude as number) : null;
  const generalizedLng = hasGeneralizedLocation ? (scan!.generalized_longitude as number) : null;
  const privacyRadiusMeters = getPrivacyRadiusMeters(scan?.uncertainty_radius_meters);

  useEffect(() => {
    if (loading || !hasGeneralizedLocation || generalizedLat === null || generalizedLng === null) {
      setMapState("idle");
      setErrorMessage(null);
      return;
    }

    let cancelled = false;
    let marker: GoogleMarkerInstance | null = null;
    let circle: GoogleCircleInstance | null = null;

    async function initMap() {
      setMapState("loading");
      setErrorMessage(null);

      const resolvedKey =
        apiKeyOverride !== undefined
          ? apiKeyOverride
          : await resolveGoogleMapsBrowserKey();

      if (cancelled) return;

      if (!resolvedKey) {
        setMapState("error");
        setErrorMessage("Google Maps browser API key is not configured.");
        return;
      }

      try {
        const maps = await loadGoogleMapsScript(resolvedKey);
        if (cancelled || !containerRef.current) return;

        const center: GoogleLatLngLiteral = {
          lat: generalizedLat!,
          lng: generalizedLng!,
        };

        const map = new maps.Map(containerRef.current, {
          center,
          zoom: 12,
          mapTypeId: maps.MapTypeId?.ROADMAP ?? "roadmap",
          mapTypeControl: false,
          streetViewControl: false,
          rotateControl: false,
          fullscreenControl: true,
          zoomControl: true,
          tilt: 0,
          gestureHandling: "cooperative",
        });

        marker = new maps.Marker({
          position: center,
          map,
          title: `${petName} — generalized last scan area`,
        });

        circle = new maps.Circle({
          map,
          center,
          radius: privacyRadiusMeters,
          strokeColor: "#0f766e",
          strokeOpacity: 0.85,
          strokeWeight: 2,
          fillColor: "#14b8a6",
          fillOpacity: 0.16,
        });

        const bounds = circle.getBounds?.();
        if (bounds && map.fitBounds) {
          map.fitBounds(bounds);
        }

        setMapState("ready");
      } catch (err) {
        if (cancelled) return;
        setMapState("error");
        setErrorMessage(
          err instanceof Error
            ? err.message
            : "Unable to load Google Maps right now.",
        );
      }
    }

    void initMap();

    return () => {
      cancelled = true;
      marker?.setMap(null);
      circle?.setMap(null);
    };
  }, [
    loading,
    hasGeneralizedLocation,
    generalizedLat,
    generalizedLng,
    privacyRadiusMeters,
    petName,
    apiKeyOverride,
  ]);

  if (loading) {
    return (
      <div
        className="mt-4 rounded-xl border border-border bg-background/60 p-4"
        data-testid="last-scan-map-loading"
      >
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin text-primary" />
          <span>Loading last-scan location…</span>
        </div>
      </div>
    );
  }

  if (!hasGeneralizedLocation) {
    return (
      <div
        className="mt-4 rounded-xl border border-border bg-background/60 p-4"
        data-testid="last-scan-map-unavailable"
      >
        <div className="flex items-start gap-3">
          <div className="grid size-9 shrink-0 place-items-center rounded-lg bg-muted text-muted-foreground">
            <MapPin className="size-4" />
          </div>
          <div>
            <p className="text-sm font-semibold text-foreground">
              Last scan location unavailable
            </p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {scan?.scan_id
                ? "The finder did not share GPS location for the latest scan."
                : "No tag scans with shared location have been recorded yet."}
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div
      className="mt-4 rounded-xl border border-border bg-background/60 p-4"
      data-testid="last-scan-map-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="eyebrow">Last scan area</span>
          <h4 className="mt-0.5 font-bold text-foreground">
            {scan?.coarse_area || "Approximate scan zone"}
          </h4>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-success-soft px-2.5 py-1 text-xs font-medium text-success">
          <ShieldCheck className="size-3.5" />
          {Math.round(privacyRadiusMeters / 1000)} km privacy radius
        </span>
      </div>

      {mapState === "error" ? (
        <div
          className="mt-3 flex items-start gap-3 rounded-lg border border-border bg-muted/40 p-3 text-xs text-muted-foreground"
          data-testid="last-scan-map-error"
        >
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-600" />
          <div>
            <p className="font-medium text-foreground">Map preview unavailable</p>
            <p className="mt-0.5">{errorMessage}</p>
            {scan?.coarse_area && (
              <p className="mt-1">Reported area: {scan.coarse_area}</p>
            )}
          </div>
        </div>
      ) : (
        <div className="relative mt-3 w-full overflow-hidden rounded-lg border border-border">
          {mapState === "loading" && (
            <div className="absolute inset-0 z-10 flex items-center justify-center bg-background/70">
              <Loader2 className="size-5 animate-spin text-primary" />
            </div>
          )}
          <div
            ref={containerRef}
            className="h-48 w-full sm:h-56"
            role="region"
            aria-label={`Generalized last scan map for ${petName}`}
            data-testid="last-scan-map-canvas"
          />
        </div>
      )}

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <span>
          Generalized coordinates only · exact finder GPS is never shown
        </span>
        {scan?.scanned_at && (
          <time>{new Date(scan.scanned_at).toLocaleString()}</time>
        )}
      </div>
    </div>
  );
}
