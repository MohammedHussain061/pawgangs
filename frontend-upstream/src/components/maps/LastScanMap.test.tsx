import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  LastScanMap,
  resetGoogleMapsLoaderForTests,
} from "@/components/maps/LastScanMap";
import type { PetLastScanDetail } from "@/lib/api/pets";

const SHARED_SCAN: PetLastScanDetail = {
  pet_id: "pet-1",
  scan_id: "scan-1",
  tag_id: "tag-1",
  scanned_at: "2026-12-01T12:00:00Z",
  location_shared: true,
  location_unavailable: false,
  coarse_area: "Indiranagar, Bengaluru",
  generalized_latitude: 12.97,
  generalized_longitude: 77.64,
  uncertainty_radius_meters: 5000,
  location_provenance: "gps",
};

describe("LastScanMap", () => {
  beforeEach(() => {
    resetGoogleMapsLoaderForTests();
    delete window.google;
    delete window.gm_authFailure;
    document.getElementById("pawgangs-google-maps-js")?.remove();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders a 2D Roadmap map, generalized marker, and 5000m privacy circle", async () => {
    const fitBoundsMock = vi.fn();
    const mapCtor = vi.fn().mockImplementation(function () {
      return { fitBounds: fitBoundsMock };
    });
    const markerCtor = vi.fn().mockImplementation(function () {
      return { setMap: vi.fn() };
    });
    const circleBounds = { north: 13.0, south: 12.9, east: 77.7, west: 77.5 };
    const circleCtor = vi.fn().mockImplementation(function () {
      return {
        getBounds: () => circleBounds,
        setMap: vi.fn(),
      };
    });

    window.google = {
      maps: {
        Map: mapCtor as never,
        Marker: markerCtor as never,
        Circle: circleCtor as never,
        MapTypeId: { ROADMAP: "roadmap" },
      },
    };

    render(
      <LastScanMap
        petName="Milo"
        scan={SHARED_SCAN}
        apiKeyOverride="test-browser-key"
      />,
    );

    await waitFor(() => {
      expect(mapCtor).toHaveBeenCalledTimes(1);
    });

    const firstCall = mapCtor.mock.calls[0];
    expect(firstCall).toBeDefined();
    const mapOptions = firstCall?.[1];
    expect(mapOptions).toMatchObject({
      center: { lat: 12.97, lng: 77.64 },
      mapTypeId: "roadmap",
      mapTypeControl: false,
      streetViewControl: false,
      rotateControl: false,
      tilt: 0,
    });

    expect(markerCtor).toHaveBeenCalledWith(
      expect.objectContaining({
        position: { lat: 12.97, lng: 77.64 },
      }),
    );

    expect(circleCtor).toHaveBeenCalledWith(
      expect.objectContaining({
        center: { lat: 12.97, lng: 77.64 },
        radius: 5000,
      }),
    );

    expect(fitBoundsMock).toHaveBeenCalledWith(circleBounds);

    const canvas = screen.getByTestId("last-scan-map-canvas");
    expect(canvas.className).toContain("w-full");
    expect(canvas.className).toContain("h-48");
    expect(canvas.className).toContain("sm:h-56");
    expect(screen.getAllByText(/approximately 5 km/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByTestId("last-scan-map-provider").textContent).toBe(
      "Google Maps",
    );
  });

  it("renders actual backend uncertainty radius when larger than 5000m (e.g. 7500m -> approximately 7.5 km)", async () => {
    const circleCtor = vi.fn().mockImplementation(function () {
      return { getBounds: () => undefined, setMap: vi.fn() };
    });

    window.google = {
      maps: {
        Map: vi.fn().mockImplementation(function () {
          return {};
        }) as never,
        Marker: vi.fn().mockImplementation(function () {
          return { setMap: vi.fn() };
        }) as never,
        Circle: circleCtor as never,
        MapTypeId: { ROADMAP: "roadmap" },
      },
    };

    render(
      <LastScanMap
        petName="Milo"
        scan={{ ...SHARED_SCAN, uncertainty_radius_meters: 7500 }}
        apiKeyOverride="test-browser-key"
      />,
    );

    await waitFor(() => {
      expect(circleCtor).toHaveBeenCalledTimes(1);
    });
    expect(circleCtor.mock.calls[0]?.[0]?.radius).toBe(7500);
    expect(screen.getAllByText(/approximately 7\.5 km/i).length).toBeGreaterThanOrEqual(1);
  });

  it("uses AdvancedMarkerElement when mapIdOverride and importLibrary are available", async () => {
    const advancedCtor = vi.fn().mockImplementation(function () {
      return { map: null };
    });
    const fallbackMarkerCtor = vi.fn();

    window.google = {
      maps: {
        Map: vi.fn().mockImplementation(function () {
          return {};
        }) as never,
        Marker: fallbackMarkerCtor as never,
        Circle: vi.fn().mockImplementation(function () {
          return { getBounds: () => undefined, setMap: vi.fn() };
        }) as never,
        importLibrary: vi.fn().mockResolvedValue({
          AdvancedMarkerElement: advancedCtor,
        }),
        MapTypeId: { ROADMAP: "roadmap" },
      },
    };

    render(
      <LastScanMap
        petName="Milo"
        scan={SHARED_SCAN}
        apiKeyOverride="test-browser-key"
        mapIdOverride="test-map-id"
      />,
    );

    await waitFor(() => {
      expect(advancedCtor).toHaveBeenCalledTimes(1);
    });
    expect(fallbackMarkerCtor).not.toHaveBeenCalled();
  });

  it("rejects radius below 5000m and invalid coordinates without manufacturing a location", () => {
    const mapCtor = vi.fn();
    window.google = {
      maps: {
        Map: mapCtor as never,
        Marker: vi.fn() as never,
        Circle: vi.fn() as never,
      },
    };

    const { rerender } = render(
      <LastScanMap
        petName="Milo"
        scan={{ ...SHARED_SCAN, uncertainty_radius_meters: 500 }}
        apiKeyOverride="test-browser-key"
      />,
    );

    expect(screen.getByTestId("last-scan-map-invalid-data")).toBeTruthy();
    expect(mapCtor).not.toHaveBeenCalled();

    rerender(
      <LastScanMap
        petName="Milo"
        scan={{ ...SHARED_SCAN, uncertainty_radius_meters: Number.NaN }}
        apiKeyOverride="test-browser-key"
      />,
    );
    expect(screen.getByTestId("last-scan-map-invalid-data")).toBeTruthy();

    rerender(
      <LastScanMap
        petName="Milo"
        scan={{ ...SHARED_SCAN, generalized_latitude: 999 }}
        apiKeyOverride="test-browser-key"
      />,
    );
    expect(screen.getByTestId("last-scan-map-invalid-data")).toBeTruthy();
    expect(mapCtor).not.toHaveBeenCalled();
  });

  it("renders unavailable-location state with scan timestamp when consent is denied", () => {
    const mapCtor = vi.fn();
    window.google = {
      maps: {
        Map: mapCtor as never,
        Marker: vi.fn() as never,
        Circle: vi.fn() as never,
      },
    };

    render(
      <LastScanMap
        petName="Milo"
        scan={{
          ...SHARED_SCAN,
          location_shared: false,
          location_unavailable: true,
          generalized_latitude: null,
          generalized_longitude: null,
          uncertainty_radius_meters: null,
        }}
        apiKeyOverride="test-browser-key"
      />,
    );

    expect(screen.getByTestId("last-scan-map-unavailable")).toBeTruthy();
    expect(screen.getByText(/Location not shared for this scan/i)).toBeTruthy();
    expect(screen.getByText(/Latest scan:/i)).toBeTruthy();
    expect(mapCtor).not.toHaveBeenCalled();
  });

  it("renders empty state when no scan history exists for the pet", () => {
    render(
      <LastScanMap
        petName="Milo"
        scan={{
          pet_id: "pet-1",
          scan_id: null,
          tag_id: null,
          scanned_at: null,
          location_shared: false,
          location_unavailable: true,
          coarse_area: null,
          generalized_latitude: null,
          generalized_longitude: null,
          uncertainty_radius_meters: null,
          location_provenance: "none",
        }}
      />,
    );

    expect(screen.getByTestId("last-scan-map-empty")).toBeTruthy();
    expect(screen.getByText(/No scan history yet/i)).toBeTruthy();
  });

  it("renders API error state with retry action", () => {
    const onRetry = vi.fn();
    render(
      <LastScanMap
        petName="Milo"
        scan={null}
        error="Network timeout"
        onRetry={onRetry}
      />,
    );

    expect(screen.getByTestId("last-scan-map-api-error")).toBeTruthy();
    expect(screen.getByText("Network timeout")).toBeTruthy();
    screen.getByRole("button", { name: /Retry/i }).click();
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("falls back to Leaflet when Google Maps key is missing and displays fallback notice", async () => {
    const mapInstance = {
      setView: vi.fn(),
      fitBounds: vi.fn(),
      remove: vi.fn(),
    };
    const circleBounds = { isBounds: true };
    const leafletLoader = vi.fn().mockResolvedValue({
      map: vi.fn().mockReturnValue(mapInstance),
      tileLayer: vi.fn().mockReturnValue({ addTo: vi.fn() }),
      circle: vi.fn().mockReturnValue({
        addTo: vi.fn().mockReturnThis(),
        getBounds: vi.fn().mockReturnValue(circleBounds),
        remove: vi.fn(),
      }),
      circleMarker: vi.fn().mockReturnValue({
        addTo: vi.fn().mockReturnThis(),
        remove: vi.fn(),
      }),
    });

    render(
      <LastScanMap
        petName="Milo"
        scan={SHARED_SCAN}
        apiKeyOverride={null}
        leafletLoaderOverride={leafletLoader}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("last-scan-map-provider").textContent).toBe(
        "OpenStreetMap",
      );
    });
    expect(screen.getByTestId("last-scan-map-fallback-notice")).toBeTruthy();
    expect(mapInstance.fitBounds).toHaveBeenCalledWith(circleBounds, {
      padding: [24, 24],
      maxZoom: 13,
    });
  });

  it("renders error state with coarse area fallback when both providers fail", async () => {
    render(
      <LastScanMap
        petName="Milo"
        scan={SHARED_SCAN}
        apiKeyOverride={null}
        leafletLoaderOverride={vi
          .fn()
          .mockRejectedValue(new Error("Leaflet failed"))}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("last-scan-map-error")).toBeTruthy();
    });

    expect(screen.getByText(/Map preview unavailable/i)).toBeTruthy();
    expect(screen.getByText(/Reported area: Indiranagar, Bengaluru/)).toBeTruthy();
  });

  it("renders loading state while scan location is loading", () => {
    render(<LastScanMap petName="Milo" scan={null} loading={true} />);
    expect(screen.getByTestId("last-scan-map-loading")).toBeTruthy();
  });
});
