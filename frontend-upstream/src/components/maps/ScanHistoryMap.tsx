import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Loader2, MapPin, ShieldCheck } from "lucide-react";
import type L from "leaflet";

import type { OwnerScanEvent } from "@/lib/api/finder";
import { resolveGoogleMapsBrowserKey } from "@/lib/api/maps";
import {
  loadGoogleMapsScript,
  loadLeaflet,
  type GoogleCircleInstance,
  type GoogleMarkerInstance,
  type LeafletModule,
} from "./mapProviders";
import {
  extractEligibleScanMarkers,
  type EligibleScanMarker,
} from "./scanMapUtils";

export interface ScanHistoryMapProps {
  scans: OwnerScanEvent[];
  selectedScanId: string | null;
  onSelectScan: (scanId: string) => void;
  isDemoMode?: boolean | undefined;
  apiKeyOverride?: string | null | undefined;
  leafletLoaderOverride?: (() => Promise<LeafletModule>) | undefined;
}

type ProviderKind = "google" | "leaflet";

interface GoogleLayerEntry {
  marker: GoogleMarkerInstance;
  circle: GoogleCircleInstance;
  lat: number;
  lng: number;
}

interface LeafletLayerEntry {
  marker: L.CircleMarker;
  circle: L.Circle;
  lat: number;
  lng: number;
}

const DEFAULT_STROKE = "#0f766e";
const DEFAULT_FILL = "#14b8a6";
const SELECTED_STROKE = "#ea580c";
const SELECTED_FILL = "#fb923c";

export function ScanHistoryMap({
  scans,
  selectedScanId,
  onSelectScan,
  isDemoMode = false,
  apiKeyOverride,
  leafletLoaderOverride,
}: ScanHistoryMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const onSelectScanRef = useRef(onSelectScan);
  onSelectScanRef.current = onSelectScan;

  const eligibleMarkers = useMemo(
    () => extractEligibleScanMarkers(scans),
    [scans],
  );

  const selectedMarker: EligibleScanMarker | null = useMemo(() => {
    if (!eligibleMarkers.length) return null;
    if (selectedScanId) {
      const found = eligibleMarkers.find((m) => m.id === selectedScanId);
      if (found) return found;
    }
    return null;
  }, [eligibleMarkers, selectedScanId]);

  const [status, setStatus] = useState<"idle" | "loading" | "ready" | "error">(
    "idle",
  );
  const [activeProvider, setActiveProvider] = useState<ProviderKind | null>(
    null,
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [fallbackReason, setFallbackReason] = useState<string | null>(null);

  const googleLayersRef = useRef<Map<string, GoogleLayerEntry>>(new Map());
  const leafletLayersRef = useRef<Map<string, LeafletLayerEntry>>(new Map());
  const leafletMapRef = useRef<L.Map | null>(null);

  // Initialize map + markers whenever the eligible scan list changes
  useEffect(() => {
    if (eligibleMarkers.length === 0) {
      setStatus("idle");
      setActiveProvider(null);
      setErrorMessage(null);
      return;
    }

    let cancelled = false;
    let googleMapCleanup: (() => void) | null = null;
    let leafletMapCleanup: (() => void) | null = null;

    async function initLeaflet(markers: EligibleScanMarker[]) {
      const LMod = leafletLoaderOverride
        ? await leafletLoaderOverride()
        : await loadLeaflet();
      if (cancelled || !containerRef.current) return;

      const first = markers[0]!;
      const map = LMod.map(containerRef.current, {
        center: [first.lat, first.lng],
        zoom: 12,
        zoomControl: true,
      });
      leafletMapRef.current = map;

      LMod.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
        maxZoom: 18,
      }).addTo(map);

      const layerMap = new Map<string, LeafletLayerEntry>();
      const latLngs: [number, number][] = [];

      for (const item of markers) {
        const isSelected = item.id === selectedScanId;
        const circle = LMod.circle([item.lat, item.lng], {
          radius: item.radiusMeters,
          color: isSelected ? SELECTED_STROKE : DEFAULT_STROKE,
          weight: isSelected ? 3 : 2,
          opacity: 0.85,
          fillColor: isSelected ? SELECTED_FILL : DEFAULT_FILL,
          fillOpacity: isSelected ? 0.25 : 0.16,
        }).addTo(map);

        const marker = LMod.circleMarker([item.lat, item.lng], {
          radius: isSelected ? 9 : 7,
          color: "#ffffff",
          weight: 2,
          fillColor: isSelected ? SELECTED_STROKE : DEFAULT_STROKE,
          fillOpacity: 1,
        }).addTo(map);

        marker.on("click", () => {
          onSelectScanRef.current(item.id);
        });

        layerMap.set(item.id, {
          marker,
          circle,
          lat: item.lat,
          lng: item.lng,
        });
        latLngs.push([item.lat, item.lng]);
      }

      leafletLayersRef.current = layerMap;

      if (markers.length === 1) {
        map.setView([first.lat, first.lng], 12);
      } else {
        const bounds = LMod.latLngBounds(latLngs);
        map.fitBounds(bounds, { padding: [32, 32], maxZoom: 12 });
      }

      leafletMapCleanup = () => {
        for (const entry of layerMap.values()) {
          entry.marker.remove();
          entry.circle.remove();
        }
        layerMap.clear();
        leafletLayersRef.current = new Map();
        map.remove();
        leafletMapRef.current = null;
      };

      setActiveProvider("leaflet");
      setStatus("ready");
    }

    async function initGoogle(
      apiKey: string,
      markers: EligibleScanMarker[],
    ): Promise<void> {
      const maps = await loadGoogleMapsScript(apiKey);
      if (cancelled || !containerRef.current) return;

      const first = markers[0]!;
      const map = new maps.Map(containerRef.current, {
        center: { lat: first.lat, lng: first.lng },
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

      const layerMap = new Map<string, GoogleLayerEntry>();
      const bounds = maps.LatLngBounds ? new maps.LatLngBounds() : null;

      for (const item of markers) {
        const isSelected = item.id === selectedScanId;
        const pos = { lat: item.lat, lng: item.lng };

        const marker = new maps.Marker({
          position: pos,
          map,
          title: `${item.petName} — ${item.coarseArea || "Approximate scan zone"}`,
          zIndex: isSelected ? 20 : 10,
        });

        marker.addListener?.("click", () => {
          onSelectScanRef.current(item.id);
        });

        const circle = new maps.Circle({
          map,
          center: pos,
          radius: item.radiusMeters,
          strokeColor: isSelected ? SELECTED_STROKE : DEFAULT_STROKE,
          strokeOpacity: 0.85,
          strokeWeight: isSelected ? 3 : 2,
          fillColor: isSelected ? SELECTED_FILL : DEFAULT_FILL,
          fillOpacity: isSelected ? 0.25 : 0.16,
          zIndex: isSelected ? 15 : 5,
        });

        layerMap.set(item.id, {
          marker,
          circle,
          lat: item.lat,
          lng: item.lng,
        });
        bounds?.extend(pos);
      }

      googleLayersRef.current = layerMap;

      if (markers.length === 1) {
        const firstLayer = layerMap.get(first.id);
        const circleBounds = firstLayer?.circle.getBounds?.();
        if (circleBounds && map.fitBounds) {
          map.fitBounds(circleBounds);
        }
      } else if (bounds && map.fitBounds) {
        map.fitBounds(bounds);
      }

      googleMapCleanup = () => {
        for (const entry of layerMap.values()) {
          entry.marker.setMap(null);
          entry.circle.setMap(null);
        }
        layerMap.clear();
        googleLayersRef.current = new Map();
      };

      setActiveProvider("google");
      setStatus("ready");
    }

    async function setupMap() {
      setStatus("loading");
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
          await initGoogle(resolvedKey, eligibleMarkers);
          return;
        } catch (err) {
          // Automatic fallback to Leaflet when Google Maps fails or auth fails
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
        await initLeaflet(eligibleMarkers);
        if (!cancelled && googleFailureReason) {
          setFallbackReason(
            `${googleFailureReason} Showing OpenStreetMap fallback.`,
          );
        }
      } catch (err) {
        if (cancelled) return;
        setActiveProvider(null);
        setStatus("error");
        setErrorMessage(
          err instanceof Error
            ? err.message
            : "Unable to initialize map providers.",
        );
      }
    }

    void setupMap();

    return () => {
      cancelled = true;
      googleMapCleanup?.();
      leafletMapCleanup?.();
    };
  }, [eligibleMarkers, apiKeyOverride, leafletLoaderOverride]);

  // Synchronize selected marker/circle styling without re-creating the map
  useEffect(() => {
    if (activeProvider === "google") {
      for (const [id, entry] of googleLayersRef.current.entries()) {
        const isSelected = id === selectedScanId;
        entry.marker.setZIndex?.(isSelected ? 20 : 10);
        entry.circle.setOptions?.({
          strokeColor: isSelected ? SELECTED_STROKE : DEFAULT_STROKE,
          fillColor: isSelected ? SELECTED_FILL : DEFAULT_FILL,
          fillOpacity: isSelected ? 0.25 : 0.16,
          strokeWeight: isSelected ? 3 : 2,
          zIndex: isSelected ? 15 : 5,
        });
      }
    } else if (activeProvider === "leaflet") {
      for (const [id, entry] of leafletLayersRef.current.entries()) {
        const isSelected = id === selectedScanId;
        entry.circle.setStyle({
          color: isSelected ? SELECTED_STROKE : DEFAULT_STROKE,
          fillColor: isSelected ? SELECTED_FILL : DEFAULT_FILL,
          fillOpacity: isSelected ? 0.25 : 0.16,
          weight: isSelected ? 3 : 2,
        });
        entry.marker.setStyle({
          radius: isSelected ? 9 : 7,
          fillColor: isSelected ? SELECTED_STROKE : DEFAULT_STROKE,
        });
        if (isSelected) {
          entry.marker.bringToFront();
        }
      }
    }
  }, [selectedScanId, activeProvider]);

  if (scans.length === 0) {
    return (
      <div
        className="rounded-3xl border border-dashed border-border bg-card/60 p-6"
        data-testid="scan-history-map-empty"
      >
        <div className="flex items-start gap-3">
          <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-muted text-muted-foreground">
            <MapPin className="size-5" />
          </div>
          <div>
            <p className="font-semibold text-foreground">
              Scan location map preview
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              Scan locations will appear here once a finder scans a tag and
              location sharing is available.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (eligibleMarkers.length === 0) {
    return (
      <div
        className="rounded-3xl border border-border bg-card p-6"
        data-testid="scan-history-map-no-coords"
      >
        <div className="flex items-start gap-3">
          <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-muted text-muted-foreground">
            <MapPin className="size-5" />
          </div>
          <div>
            <p className="font-semibold text-foreground">
              Location information unavailable
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              None of the recorded scans include shared location coordinates.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div
      className="rounded-3xl border border-border bg-card p-4 sm:p-5"
      data-testid="scan-history-map-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="eyebrow">Scan locations</span>
          <h3 className="mt-0.5 text-lg font-bold text-foreground">
            {eligibleMarkers.length}{" "}
            {eligibleMarkers.length === 1 ? "location" : "locations"} shared
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {isDemoMode && (
            <span
              className="rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-1 text-xs font-semibold text-amber-800 dark:text-amber-200"
              data-testid="scan-map-demo-badge"
            >
              DEMO DATA — ILLUSTRATIVE ONLY
            </span>
          )}
          {activeProvider && (
            <span
              className="rounded-full bg-muted px-2.5 py-1 text-xs font-medium text-muted-foreground"
              data-testid="scan-history-map-provider"
            >
              {activeProvider === "google" ? "Google Maps" : "OpenStreetMap"}
            </span>
          )}
          <span className="inline-flex items-center gap-1.5 rounded-full bg-success-soft px-2.5 py-1 text-xs font-medium text-success">
            <ShieldCheck className="size-3.5" />
            5 km privacy radius
          </span>
        </div>
      </div>

      {status === "error" ? (
        <div
          className="mt-3 flex items-start gap-3 rounded-2xl border border-border bg-muted/40 p-4 text-sm text-muted-foreground"
          data-testid="scan-history-map-error"
        >
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-600" />
          <div>
            <p className="font-semibold text-foreground">
              Unable to load interactive map
            </p>
            <p className="mt-1 text-xs">
              {errorMessage ||
                "Both Google Maps and OpenStreetMap fallback failed to initialize."}
            </p>
          </div>
        </div>
      ) : (
        <div className="relative mt-3 w-full overflow-hidden rounded-2xl border border-border">
          {status === "loading" && (
            <div
              className="absolute inset-0 z-10 flex items-center justify-center bg-background/70"
              data-testid="scan-history-map-loading"
            >
              <Loader2 className="size-5 animate-spin text-primary" />
            </div>
          )}
          <div
            ref={containerRef}
            className="h-64 w-full sm:h-80"
            role="region"
            aria-label="Interactive scan history map"
            data-testid="scan-history-map-canvas"
          />
        </div>
      )}

      {activeProvider === "leaflet" && fallbackReason && (
        <div
          className="mt-3 flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-900 dark:text-amber-200"
          data-testid="scan-history-map-fallback-notice"
        >
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
          <span>{fallbackReason}</span>
        </div>
      )}

      {selectedMarker && (
        <div
          className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-background/60 px-3.5 py-2.5 text-xs"
          data-testid="scan-history-map-selected-info"
        >
          <div className="min-w-0">
            <span className="font-semibold text-foreground">
              {selectedMarker.petName}
            </span>
            <span className="mx-1.5 text-muted-foreground">·</span>
            <span className="text-muted-foreground">
              {selectedMarker.coarseArea || "Approximate scan zone"}
            </span>
            {selectedMarker.tagId && (
              <>
                <span className="mx-1.5 text-muted-foreground">·</span>
                <span className="text-muted-foreground">
                  Tag {selectedMarker.tagId}
                </span>
              </>
            )}
          </div>
          <time className="text-muted-foreground whitespace-nowrap">
            {new Date(selectedMarker.createdAt).toLocaleString()}
          </time>
        </div>
      )}

      <p className="mt-2 text-xs text-muted-foreground">
        Generalized coordinates only · exact finder GPS is never shown
      </p>
    </div>
  );
}
