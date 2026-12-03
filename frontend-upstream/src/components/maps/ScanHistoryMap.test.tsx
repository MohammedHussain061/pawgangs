import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { OwnerScanEvent } from "@/lib/api/finder";
import {
  GOOGLE_MAPS_SCRIPT_ID,
  resetGoogleMapsLoaderForTests,
  type LeafletModule,
} from "@/components/maps/mapProviders";
import { ScanHistoryMap } from "@/components/maps/ScanHistoryMap";
import { DEMO_SCAN_EVENTS } from "@/lib/demo-scans";
import { ScanHistoryTab } from "@/routes/dashboard";

const SCAN_1: OwnerScanEvent = {
  id: "scan-1",
  tag_id: "PG-001",
  pet_id: "pet-1",
  pet_name: "Milo",
  location_provenance: "finder_granted",
  coarse_area: "Indiranagar, Bengaluru",
  generalized_latitude: 12.97,
  generalized_longitude: 77.64,
  uncertainty_radius_meters: 5000,
  location_consent_status: "granted",
  created_at: "2026-12-01T10:00:00Z",
};

const SCAN_2: OwnerScanEvent = {
  id: "scan-2",
  tag_id: "PG-002",
  pet_id: "pet-2",
  pet_name: "Luna",
  location_provenance: "finder_granted",
  coarse_area: "Koramangala, Bengaluru",
  generalized_latitude: 12.93,
  generalized_longitude: 77.62,
  uncertainty_radius_meters: 5000,
  location_consent_status: "granted",
  created_at: "2026-12-01T12:00:00Z",
};

const SCAN_NO_COORDS: OwnerScanEvent = {
  id: "scan-no-coords",
  tag_id: "PG-003",
  pet_id: "pet-1",
  pet_name: "Milo",
  location_provenance: "finder_denied",
  coarse_area: null,
  generalized_latitude: null,
  generalized_longitude: null,
  uncertainty_radius_meters: null,
  location_consent_status: "denied",
  created_at: "2026-12-01T13:00:00Z",
};

function createLeafletMock() {
  const clickHandlers = new Map<number, () => void>();
  let markerIndex = 0;

  const mapInstance = {
    setView: vi.fn(),
    fitBounds: vi.fn(),
    remove: vi.fn(),
  };

  const circleSetStyleSpies: Array<ReturnType<typeof vi.fn>> = [];
  const markerBringToFrontSpies: Array<ReturnType<typeof vi.fn>> = [];

  const mockModule = {
    map: vi.fn().mockReturnValue(mapInstance),
    tileLayer: vi.fn().mockReturnValue({ addTo: vi.fn() }),
    circle: vi.fn().mockImplementation(() => {
      const setStyle = vi.fn();
      circleSetStyleSpies.push(setStyle);
      return {
        addTo: vi.fn().mockReturnThis(),
        setStyle,
        remove: vi.fn(),
      };
    }),
    circleMarker: vi.fn().mockImplementation(() => {
      const idx = markerIndex++;
      const bringToFront = vi.fn();
      markerBringToFrontSpies.push(bringToFront);
      return {
        addTo: vi.fn().mockReturnThis(),
        on: vi.fn().mockImplementation((event: string, cb: () => void) => {
          if (event === "click") {
            clickHandlers.set(idx, cb);
          }
        }),
        setStyle: vi.fn(),
        bringToFront,
        remove: vi.fn(),
      };
    }),
    latLngBounds: vi.fn().mockImplementation((pts: unknown) => ({ pts })),
  };

  return {
    loader: async () => mockModule as unknown as LeafletModule,
    mockModule,
    mapInstance,
    clickHandlers,
    circleSetStyleSpies,
    markerBringToFrontSpies,
  };
}

describe("ScanHistoryMap & ScanHistoryTab", () => {
  beforeEach(() => {
    resetGoogleMapsLoaderForTests();
    delete window.google;
    delete window.gm_authFailure;
    document.getElementById(GOOGLE_MAPS_SCRIPT_ID)?.remove();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("1. initializes Google Maps 2D Roadmap when key is configured", async () => {
    const extendMock = vi.fn();
    const fitBoundsMock = vi.fn();
    const mapCtor = vi.fn().mockImplementation(function () {
      return { fitBounds: fitBoundsMock };
    });
    const markerCtor = vi.fn().mockImplementation(function () {
      return { setMap: vi.fn(), addListener: vi.fn(), setZIndex: vi.fn() };
    });
    const circleCtor = vi.fn().mockImplementation(function () {
      return {
        getBounds: () => ({}),
        setMap: vi.fn(),
        setOptions: vi.fn(),
      };
    });
    const boundsCtor = vi.fn().mockImplementation(function () {
      return { extend: extendMock };
    });

    window.google = {
      maps: {
        Map: mapCtor as never,
        Marker: markerCtor as never,
        Circle: circleCtor as never,
        LatLngBounds: boundsCtor as never,
        MapTypeId: { ROADMAP: "roadmap" },
      },
    };

    render(
      <ScanHistoryMap
        scans={[SCAN_1, SCAN_2]}
        selectedScanId={null}
        onSelectScan={vi.fn()}
        apiKeyOverride="google-key"
      />,
    );

    await waitFor(() => {
      expect(mapCtor).toHaveBeenCalledTimes(1);
    });

    expect(screen.getByTestId("scan-history-map-provider").textContent).toBe(
      "Google Maps",
    );
    expect(mapCtor.mock.calls[0]?.[1]).toMatchObject({
      mapTypeId: "roadmap",
      mapTypeControl: false,
      streetViewControl: false,
      tilt: 0,
    });
    expect(markerCtor).toHaveBeenCalledTimes(2);
    expect(extendMock).toHaveBeenCalledTimes(2);
    expect(fitBoundsMock).toHaveBeenCalledTimes(1);
  });

  it("2. falls back to Leaflet/OpenStreetMap automatically when Google Maps key is missing", async () => {
    const leaflet = createLeafletMock();

    render(
      <ScanHistoryMap
        scans={[SCAN_1, SCAN_2]}
        selectedScanId={null}
        onSelectScan={vi.fn()}
        apiKeyOverride={null}
        leafletLoaderOverride={leaflet.loader}
      />,
    );

    await waitFor(() => {
      expect(leaflet.mockModule.map).toHaveBeenCalledTimes(1);
    });

    expect(screen.getByTestId("scan-history-map-provider").textContent).toBe(
      "OpenStreetMap",
    );
    expect(leaflet.mockModule.tileLayer).toHaveBeenCalledWith(
      "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
      expect.any(Object),
    );
    expect(leaflet.mockModule.circleMarker).toHaveBeenCalledTimes(2);
    expect(leaflet.mockModule.latLngBounds).toHaveBeenCalledWith([
      [12.97, 77.64],
      [12.93, 77.62],
    ]);
    expect(leaflet.mapInstance.fitBounds).toHaveBeenCalledTimes(1);
  });

  it("3. falls back to Leaflet when Google Maps script fails to load", async () => {
    const leaflet = createLeafletMock();
    const appendSpy = vi
      .spyOn(document.head, "appendChild")
      .mockImplementation((node: Node) => {
        const script = node as HTMLScriptElement;
        setTimeout(() => {
          script.onerror?.(new Event("error"));
        }, 0);
        return node;
      });

    render(
      <ScanHistoryMap
        scans={[SCAN_1]}
        selectedScanId={null}
        onSelectScan={vi.fn()}
        apiKeyOverride="bad-key"
        leafletLoaderOverride={leaflet.loader}
      />,
    );

    await waitFor(() => {
      expect(leaflet.mockModule.map).toHaveBeenCalledTimes(1);
    });

    expect(appendSpy).toHaveBeenCalled();
    expect(screen.getByTestId("scan-history-map-provider").textContent).toBe(
      "OpenStreetMap",
    );
    expect(leaflet.mapInstance.setView).toHaveBeenCalledWith(
      [12.97, 77.64],
      12,
    );
  });

  it("4. displays a useful error state when both providers fail", async () => {
    render(
      <ScanHistoryMap
        scans={[SCAN_1]}
        selectedScanId={null}
        onSelectScan={vi.fn()}
        apiKeyOverride={null}
        leafletLoaderOverride={async () => {
          throw new Error("Leaflet failed to load");
        }}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("scan-history-map-error")).toBeTruthy();
    });

    expect(screen.getByText(/Unable to load interactive map/i)).toBeTruthy();
    expect(screen.getByText(/Leaflet failed to load/i)).toBeTruthy();
  });

  it("5. shows Demo Mode by default when real scans are empty, and Live Mode displays No scans yet", async () => {
    const leaflet = createLeafletMock();
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const getCurrentPosition = vi.fn();
    Object.defineProperty(navigator, "geolocation", {
      value: { getCurrentPosition },
      configurable: true,
    });

    render(
      <ScanHistoryTab
        initialScans={[]}
        apiKeyOverride={null}
        leafletLoaderOverride={leaflet.loader}
      />,
    );

    await waitFor(() => {
      expect(leaflet.mockModule.map).toHaveBeenCalledTimes(1);
    });

    // Demo banner, map badge, and Chennai demo records are shown by default
    expect(screen.getByTestId("scan-demo-banner").textContent).toContain(
      "DEMO DATA — ILLUSTRATIVE ONLY",
    );
    expect(screen.getByTestId("scan-map-demo-badge").textContent).toContain(
      "DEMO DATA — ILLUSTRATIVE ONLY",
    );
    expect(screen.getByTestId(`scan-row-${DEMO_SCAN_EVENTS[0]!.id}`)).toBeTruthy();

    // All 5 demo scans with coordinates have 5000m privacy circles
    expect(leaflet.mockModule.circle).toHaveBeenCalledTimes(5);
    for (const call of leaflet.mockModule.circle.mock.calls) {
      expect(call[1]?.radius).toBe(5000);
    }

    // Never calls browser geolocation or backend mutation APIs
    expect(getCurrentPosition).not.toHaveBeenCalled();
    expect(fetchSpy).not.toHaveBeenCalled();

    // Switching to Live Mode shows genuine empty state
    fireEvent.click(screen.getByTestId("scan-mode-live"));
    expect(screen.getByText("No scans yet")).toBeTruthy();
    expect(screen.getByTestId("scan-history-map-empty")).toBeTruthy();
    expect(screen.queryByTestId("scan-demo-banner")).toBeNull();
  });

  it("prioritizes real scans over demo records by default and synchronizes demo rows/markers when toggled", async () => {
    const leaflet = createLeafletMock();

    render(
      <ScanHistoryTab
        initialScans={[SCAN_1]}
        apiKeyOverride={null}
        leafletLoaderOverride={leaflet.loader}
      />,
    );

    await waitFor(() => {
      expect(leaflet.mockModule.map).toHaveBeenCalledTimes(1);
    });

    // Real scan takes priority over demo mode
    expect(screen.queryByTestId("scan-demo-banner")).toBeNull();
    expect(screen.getByTestId("scan-row-scan-1")).toBeTruthy();

    // User can explicitly switch to Demo Mode and synchronize demo rows <-> markers
    fireEvent.click(screen.getByTestId("scan-mode-demo"));
    await waitFor(() => {
      expect(screen.getByTestId("scan-demo-banner")).toBeTruthy();
    });

    const demoRow1 = screen.getByTestId(`scan-row-${DEMO_SCAN_EVENTS[0]!.id}`);
    const demoRow2 = screen.getByTestId(`scan-row-${DEMO_SCAN_EVENTS[1]!.id}`);

    fireEvent.click(demoRow1);
    expect(demoRow1.getAttribute("aria-selected")).toBe("true");
    expect(screen.getByTestId("scan-history-map-selected-info").textContent).toContain(
      "Adyar, Chennai",
    );

    // Clicking the second demo marker highlights the second demo row
    const marker2Click = leaflet.clickHandlers.get(2);
    expect(marker2Click).toBeDefined();
    marker2Click!();

    await waitFor(() => {
      expect(demoRow2.getAttribute("aria-selected")).toBe("true");
    });
    expect(demoRow1.getAttribute("aria-selected")).toBe("false");
  });

  it("6. does not produce markers when scans have no coordinates", () => {
    const leaflet = createLeafletMock();

    render(
      <ScanHistoryMap
        scans={[SCAN_NO_COORDS]}
        selectedScanId={null}
        onSelectScan={vi.fn()}
        apiKeyOverride={null}
        leafletLoaderOverride={leaflet.loader}
      />,
    );

    expect(screen.getByTestId("scan-history-map-no-coords")).toBeTruthy();
    expect(leaflet.mockModule.map).not.toHaveBeenCalled();
    expect(leaflet.mockModule.circleMarker).not.toHaveBeenCalled();
  });

  it("7 & 11. produces markers for valid coordinates and safely ignores invalid coordinates", async () => {
    const leaflet = createLeafletMock();
    const invalidScans: OwnerScanEvent[] = [
      SCAN_1,
      {
        ...SCAN_2,
        id: "scan-nan",
        generalized_latitude: Number.NaN,
      },
      {
        ...SCAN_2,
        id: "scan-out-of-range",
        generalized_latitude: 120,
      },
      SCAN_NO_COORDS,
    ];

    render(
      <ScanHistoryMap
        scans={invalidScans}
        selectedScanId={null}
        onSelectScan={vi.fn()}
        apiKeyOverride={null}
        leafletLoaderOverride={leaflet.loader}
      />,
    );

    await waitFor(() => {
      expect(leaflet.mockModule.map).toHaveBeenCalledTimes(1);
    });

    expect(leaflet.mockModule.circleMarker).toHaveBeenCalledTimes(1);
    expect(leaflet.mockModule.circleMarker).toHaveBeenCalledWith(
      [12.97, 77.64],
      expect.any(Object),
    );
  });

  it("9 & 10. synchronizes clicking a scan row and clicking a map marker bidirectionally", async () => {
    const leaflet = createLeafletMock();

    render(
      <ScanHistoryTab
        initialScans={[SCAN_1, SCAN_2]}
        apiKeyOverride={null}
        leafletLoaderOverride={leaflet.loader}
      />,
    );

    await waitFor(() => {
      expect(leaflet.mockModule.map).toHaveBeenCalledTimes(1);
    });

    const row1 = screen.getByTestId("scan-row-scan-1");
    const row2 = screen.getByTestId("scan-row-scan-2");

    // Click row 1 -> highlights row 1 and updates marker/circle styles
    fireEvent.click(row1);
    expect(row1.getAttribute("aria-selected")).toBe("true");
    expect(row2.getAttribute("aria-selected")).toBe("false");
    expect(screen.getByTestId("scan-history-map-selected-info").textContent).toContain(
      "Indiranagar, Bengaluru",
    );
    expect(leaflet.markerBringToFrontSpies[0]).toHaveBeenCalled();

    // Click marker 2 on the map -> highlights row 2
    const marker2Click = leaflet.clickHandlers.get(1);
    expect(marker2Click).toBeDefined();
    marker2Click!();

    await waitFor(() => {
      expect(row2.getAttribute("aria-selected")).toBe("true");
    });
    expect(row1.getAttribute("aria-selected")).toBe("false");
    expect(screen.getByTestId("scan-history-map-selected-info").textContent).toContain(
      "Koramangala, Bengaluru",
    );
  });

  it("13. preserves minimum 5000m privacy uncertainty radius", async () => {
    const leaflet = createLeafletMock();

    render(
      <ScanHistoryMap
        scans={[{ ...SCAN_1, uncertainty_radius_meters: 200 }]}
        selectedScanId={null}
        onSelectScan={vi.fn()}
        apiKeyOverride={null}
        leafletLoaderOverride={leaflet.loader}
      />,
    );

    await waitFor(() => {
      expect(leaflet.mockModule.circle).toHaveBeenCalledTimes(1);
    });

    expect(leaflet.mockModule.circle).toHaveBeenCalledWith(
      [12.97, 77.64],
      expect.objectContaining({ radius: 5000 }),
    );
  });
});
