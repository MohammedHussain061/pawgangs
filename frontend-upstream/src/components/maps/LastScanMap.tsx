import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Loader2, MapPin, RefreshCw, ShieldCheck } from "lucide-react";
import type L from "leaflet";

import { Button } from "@/components/ui/button";
import { resolveGoogleMapsBrowserKey } from "@/lib/api/maps";
import type { PetLastScanDetail } from "@/lib/api/pets";
import {
  loadGoogleMapsScript,
  loadLeaflet,
  resetGoogleMapsLoaderForTests,
  type GoogleCircleInstance,
  type GoogleLatLngLiteral,
  type GoogleMarkerInstance,
  type LeafletModule,
} from "./mapProviders";
import {
  formatUncertaintyRadiusKm,
  isValidCoordinatePair,
  isValidUncertaintyRadius,
} from "./scanMapUtils";

export { resetGoogleMapsLoaderForTests };

export interface LastScanMapProps {
  petName: string;
  scan: PetLastScanDetail | null;
  loading?: boolean;
  error?: string | null;
  onRetry?: (() => void) | undefined;
  apiKeyOverride?: string | null;
  mapIdOverride?: string | null;
  leafletLoaderOverride?: (() => Promise<LeafletModule>) | undefined;
}

type ProviderKind = "google" | "leaflet";

function resolveGoogleMapsMapId(override?: string | null): string | null {
  if (override !== undefined) {
    return override && override.trim().length > 0 ? override.trim() : null;
  }
  const envMapId = (import.meta.env as Record<string, string | undefined>)[
    "VITE_GOOGLE_MAPS_MAP_ID"
  ];
  return typeof envMapId === "string" && envMapId.trim().length > 0
    ? envMapId.trim()
    : null;
}

export function LastScanMap({
  petName,
  scan,
  loading = false,
  error = null,
  onRetry,
  apiKeyOverride,
  mapIdOverride,
  leafletLoaderOverride,
}: LastScanMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [mapState, setMapState] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [activeProvider, setActiveProvider] = useState<ProviderKind | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [fallbackReason, setFallbackReason] = useState<string | null>(null);

  const hasScanRecord = Boolean(scan?.scan_id);
  const locationShared = Boolean(
    scan && scan.location_shared && !scan.location_unavailable,
  );
  const hasValidCoords = Boolean(
    locationShared &&
      isValidCoordinatePair(
        scan?.generalized_latitude,
        scan?.generalized_longitude,
      ),
  );
  const hasValidRadius = Boolean(
    locationShared && isValidUncertaintyRadius(scan?.uncertainty_radius_meters),
  );

  const hasRenderableLocation = hasValidCoords && hasValidRadius;
  const hasInvalidGeospatialPayload =
    locationShared && (!hasValidCoords || !hasValidRadius);

  const generalizedLat = hasRenderableLocation
    ? (scan!.generalized_latitude as number)
    : null;
  const generalizedLng = hasRenderableLocation
    ? (scan!.generalized_longitude as number)
    : null;
  const uncertaintyRadiusMeters = hasRenderableLocation
    ? (scan!.uncertainty_radius_meters as number)
    : null;

  useEffect(() => {
    if (
      loading ||
      error ||
      !hasRenderableLocation ||
      generalizedLat === null ||
      generalizedLng === null ||
      uncertaintyRadiusMeters === null
    ) {
      setMapState("idle");
      setActiveProvider(null);
      setErrorMessage(null);
      setFallbackReason(null);
      return;
    }

    const lat = generalizedLat;
    const lng = generalizedLng;
    const radiusMeters = uncertaintyRadiusMeters;

    let cancelled = false;
    let googleCleanup: (() => void) | null = null;
    let leafletCleanup: (() => void) | null = null;

    async function initGoogle(apiKey: string) {
      const maps = await loadGoogleMapsScript(apiKey);
      if (cancelled || !containerRef.current) return;

      const center: GoogleLatLngLiteral = { lat, lng };
      const mapId = resolveGoogleMapsMapId(mapIdOverride);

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
        ...(mapId ? { mapId } : {}),
      });

      let marker: GoogleMarkerInstance | null = null;
      let advancedMarker: { map: unknown } | null = null;

      if (mapId && typeof maps.importLibrary === "function") {
        try {
          const markerLib = await maps.importLibrary("marker");
          const AdvancedMarkerElement = markerLib?.["AdvancedMarkerElement"] as
            | (new (opts: {
                map: unknown;
                position: GoogleLatLngLiteral;
                title?: string;
              }) => { map: unknown })
            | undefined;
          if (AdvancedMarkerElement && !cancelled) {
            advancedMarker = new AdvancedMarkerElement({
              map,
              position: center,
              title: `${petName} — approximate scan location`,
            });
          }
        } catch {
          // Fall back to classic Marker below if marker library cannot be imported
        }
      }

      if (!advancedMarker && !cancelled) {
        marker = new maps.Marker({
          position: center,
          map,
          title: `${petName} — approximate scan location`,
        });
      }

      const circle: GoogleCircleInstance = new maps.Circle({
        map,
        center,
        radius: radiusMeters,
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

      googleCleanup = () => {
        marker?.setMap(null);
        if (advancedMarker) {
          advancedMarker.map = null;
        }
        circle.setMap(null);
      };

      if (!cancelled) {
        setActiveProvider("google");
        setMapState("ready");
      }
    }

    async function initLeaflet() {
      const LMod = leafletLoaderOverride
        ? await leafletLoaderOverride()
        : await loadLeaflet();
      if (cancelled || !containerRef.current) return;

      const map: L.Map = LMod.map(containerRef.current, {
        center: [lat, lng],
        zoom: 12,
        zoomControl: true,
      });

      LMod.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
        maxZoom: 18,
      }).addTo(map);

      const circle = LMod.circle([lat, lng], {
        radius: radiusMeters,
        color: "#0f766e",
        weight: 2,
        opacity: 0.85,
        fillColor: "#14b8a6",
        fillOpacity: 0.16,
      }).addTo(map);

      const marker = LMod.circleMarker([lat, lng], {
        radius: 8,
        color: "#ffffff",
        weight: 2,
        fillColor: "#0f766e",
        fillOpacity: 1,
      }).addTo(map);

      const circleBounds = circle.getBounds?.();
      if (circleBounds) {
        map.fitBounds(circleBounds, { padding: [24, 24], maxZoom: 13 });
      } else {
        map.setView([lat, lng], 12);
      }

      leafletCleanup = () => {
        marker.remove();
        circle.remove();
        map.remove();
      };

      if (!cancelled) {
        setActiveProvider("leaflet");
        setMapState("ready");
      }
    }

    async function setupMap() {
      setMapState("loading");
      setErrorMessage(null);
      setFallbackReason(null);

      const resolvedKey =
        apiKeyOverride !== undefined
          ? apiKeyOverride
          : await resolveGoogleMapsBrowserKey();

      if (cancelled) return;

      let googleFailureReason: string | null = null;
      if (resolvedKey && resolvedKey.trim().length > 0) {
        try {
          await initGoogle(resolvedKey);
          return;
        } catch (err) {
          if (cancelled) return;
          googleFailureReason =
            err instanceof Error
              ? err.message
              : "Google Maps failed to initialize.";
        }
      } else {
        googleFailureReason = "Google Maps browser API key is not configured.";
      }

      try {
        await initLeaflet();
        if (!cancelled && googleFailureReason) {
          setFallbackReason(
            `${googleFailureReason} Showing OpenStreetMap fallback.`,
          );
        }
      } catch (err) {
        if (cancelled) return;
        setActiveProvider(null);
        setMapState("error");
        setErrorMessage(
          err instanceof Error
            ? err.message
            : "Unable to load Google Maps right now.",
        );
      }
    }

    void setupMap();

    return () => {
      cancelled = true;
      googleCleanup?.();
      leafletCleanup?.();
    };
  }, [
    loading,
    error,
    hasRenderableLocation,
    generalizedLat,
    generalizedLng,
    uncertaintyRadiusMeters,
    petName,
    apiKeyOverride,
    mapIdOverride,
    leafletLoaderOverride,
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
        <div className="mt-3 h-48 w-full animate-pulse rounded-lg bg-muted/60 sm:h-56" />
      </div>
    );
  }

  if (error) {
    return (
      <div
        className="mt-4 rounded-xl border border-destructive/30 bg-destructive/5 p-4"
        data-testid="last-scan-map-api-error"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" />
            <div>
              <p className="text-sm font-semibold text-foreground">
                Unable to load last-scan location
              </p>
              <p className="mt-0.5 text-xs text-muted-foreground">{error}</p>
            </div>
          </div>
          {onRetry && (
            <Button variant="outline" size="sm" onClick={onRetry}>
              <RefreshCw className="size-3.5" />
              Retry
            </Button>
          )}
        </div>
      </div>
    );
  }

  if (!hasScanRecord) {
    return (
      <div
        className="mt-4 rounded-xl border border-border bg-background/60 p-4"
        data-testid="last-scan-map-empty"
      >
        <div className="flex items-start gap-3">
          <div className="grid size-9 shrink-0 place-items-center rounded-lg bg-muted text-muted-foreground">
            <MapPin className="size-4" />
          </div>
          <div>
            <p className="text-sm font-semibold text-foreground">
              No scan history yet
            </p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              No tag scans have been recorded for {petName} yet.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (!locationShared) {
    return (
      <div
        className="mt-4 rounded-xl border border-border bg-background/60 p-4"
        data-testid="last-scan-map-unavailable"
      >
        <div className="flex items-start gap-3">
          <div className="grid size-9 shrink-0 place-items-center rounded-lg bg-muted text-muted-foreground">
            <MapPin className="size-4" />
          </div>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold text-foreground">
              Location not shared for this scan
            </p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              A scan was recorded for {petName}, but the finder did not share GPS
              location.
            </p>
            {scan?.scanned_at && (
              <p className="mt-1.5 text-xs text-muted-foreground">
                Latest scan:{" "}
                <time dateTime={scan.scanned_at}>
                  {new Date(scan.scanned_at).toLocaleString()}
                </time>
              </p>
            )}
          </div>
        </div>
      </div>
    );
  }

  if (hasInvalidGeospatialPayload || uncertaintyRadiusMeters === null) {
    return (
      <div
        className="mt-4 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4"
        data-testid="last-scan-map-invalid-data"
      >
        <div className="flex items-start gap-3">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-700 dark:text-amber-300" />
          <div className="min-w-0 flex-1 text-xs">
            <p className="text-sm font-semibold text-foreground">
              Approximate location data is invalid
            </p>
            <p className="mt-0.5 text-muted-foreground">
              The scan location did not meet the minimum 5 km privacy radius or
              valid coordinate requirements, so the map marker is hidden.
            </p>
            {scan?.coarse_area && (
              <p className="mt-1 text-muted-foreground">
                Reported area: {scan.coarse_area}
              </p>
            )}
            {scan?.scanned_at && (
              <p className="mt-1 text-muted-foreground">
                Latest scan:{" "}
                <time dateTime={scan.scanned_at}>
                  {new Date(scan.scanned_at).toLocaleString()}
                </time>
              </p>
            )}
          </div>
        </div>
      </div>
    );
  }

  const formattedRadius = formatUncertaintyRadiusKm(uncertaintyRadiusMeters);

  return (
    <div
      className="mt-4 rounded-xl border border-border bg-background/60 p-4"
      data-testid="last-scan-map-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="eyebrow">Approximate scan location</span>
          <h4 className="mt-0.5 font-bold text-foreground">
            {scan?.coarse_area || "Approximate scan zone"}
          </h4>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {activeProvider && (
            <span
              className="rounded-full bg-muted px-2.5 py-1 text-xs font-medium text-muted-foreground"
              data-testid="last-scan-map-provider"
            >
              {activeProvider === "google" ? "Google Maps" : "OpenStreetMap"}
            </span>
          )}
          <span className="inline-flex items-center gap-1.5 rounded-full bg-success-soft px-2.5 py-1 text-xs font-medium text-success">
            <ShieldCheck className="size-3.5" />
            {formattedRadius} ({uncertaintyRadiusMeters.toLocaleString()} m)
          </span>
        </div>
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
            aria-label={`Generalized last scan map for ${petName} with ${formattedRadius} privacy circle`}
            data-testid="last-scan-map-canvas"
          />
        </div>
      )}

      {activeProvider === "leaflet" && fallbackReason && (
        <div
          className="mt-3 flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-900 dark:text-amber-200"
          data-testid="last-scan-map-fallback-notice"
        >
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
          <span>{fallbackReason}</span>
        </div>
      )}

      <div
        className="mt-3 space-y-1 text-xs text-muted-foreground"
        data-testid="last-scan-map-summary"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span>
            <strong className="font-medium text-foreground">{petName}</strong>
            {" · "}
            {scan?.coarse_area || "Approximate scan zone"}
            {" · "}
            Uncertainty: {formattedRadius}
          </span>
          {scan?.scanned_at && (
            <time dateTime={scan.scanned_at}>
              {new Date(scan.scanned_at).toLocaleString()}
            </time>
          )}
        </div>
        <p>
          This map shows a generalized location, not the exact location of the
          person who scanned your pet&apos;s tag.
        </p>
      </div>
    </div>
  );
}
