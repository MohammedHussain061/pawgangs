export const GOOGLE_MAPS_SCRIPT_ID = "pawgangs-google-maps-js";

export interface GoogleLatLngLiteral {
  lat: number;
  lng: number;
}

export interface GoogleBoundsInstance {
  extend: (point: GoogleLatLngLiteral) => void;
}

export interface GoogleMapInstance {
  fitBounds?: (bounds: unknown) => void;
  setCenter?: (center: GoogleLatLngLiteral) => void;
  setZoom?: (zoom: number) => void;
}

export interface GoogleCircleInstance {
  getBounds?: () => unknown;
  setMap: (map: GoogleMapInstance | null) => void;
  setOptions?: (opts: {
    strokeColor?: string;
    fillColor?: string;
    fillOpacity?: number;
    strokeWeight?: number;
    zIndex?: number;
  }) => void;
}

export interface GoogleMarkerInstance {
  setMap: (map: GoogleMapInstance | null) => void;
  addListener?: (eventName: string, handler: () => void) => void;
  setZIndex?: (zIndex: number) => void;
}

export interface GoogleMapsApi {
  Map: new (
    el: HTMLElement,
    opts: {
      center: GoogleLatLngLiteral;
      zoom: number;
      mapTypeId: string;
      mapTypeControl?: boolean;
      streetViewControl?: boolean;
      rotateControl?: boolean;
      fullscreenControl?: boolean;
      zoomControl?: boolean;
      tilt?: number;
      gestureHandling?: string;
      mapId?: string;
    },
  ) => GoogleMapInstance;
  importLibrary?: (libraryName: string) => Promise<Record<string, unknown>>;
  Marker: new (opts: {
    position: GoogleLatLngLiteral;
    map: GoogleMapInstance;
    title?: string;
    zIndex?: number;
  }) => GoogleMarkerInstance;
  Circle: new (opts: {
    map: GoogleMapInstance;
    center: GoogleLatLngLiteral;
    radius: number;
    strokeColor?: string;
    strokeOpacity?: number;
    strokeWeight?: number;
    fillColor?: string;
    fillOpacity?: number;
    zIndex?: number;
  }) => GoogleCircleInstance;
  LatLngBounds?: new () => GoogleBoundsInstance;
  MapTypeId?: {
    ROADMAP?: string;
  };
}

interface GoogleMapsNamespace {
  maps?: GoogleMapsApi;
}

const GOOGLE_MAPS_CALLBACK_NAME = "__pawgangsGoogleMapsInit";
const GOOGLE_MAPS_LOAD_TIMEOUT_MS = 15000;

declare global {
  interface Window {
    google?: GoogleMapsNamespace;
    gm_authFailure?: () => void;
    [GOOGLE_MAPS_CALLBACK_NAME]?: () => void;
  }
}

let mapsScriptPromise: Promise<GoogleMapsApi> | null = null;
let mapsScriptKey: string | null = null;

function isGoogleMapsReady(): boolean {
  return typeof window !== "undefined" && typeof window.google?.maps?.Map === "function";
}

export function resetGoogleMapsLoaderForTests(): void {
  mapsScriptPromise = null;
  mapsScriptKey = null;
  if (typeof window !== "undefined") {
    delete window[GOOGLE_MAPS_CALLBACK_NAME];
  }
}

export function loadGoogleMapsScript(apiKey: string): Promise<GoogleMapsApi> {
  const trimmedKey = apiKey.trim();
  if (!trimmedKey) {
    return Promise.reject(new Error("Google Maps browser API key is missing"));
  }

  if (isGoogleMapsReady()) {
    return Promise.resolve(window.google!.maps!);
  }

  if (mapsScriptPromise && mapsScriptKey === trimmedKey) {
    return mapsScriptPromise;
  }

  mapsScriptKey = trimmedKey;
  mapsScriptPromise = new Promise((resolve, reject) => {
    let settled = false;
    let timeoutId: ReturnType<typeof setTimeout> | null = null;

    const clearTimer = () => {
      if (timeoutId !== null) {
        clearTimeout(timeoutId);
        timeoutId = null;
      }
    };

    const fail = (message: string, removeScript = false) => {
      if (settled) return;
      settled = true;
      clearTimer();
      mapsScriptPromise = null;
      mapsScriptKey = null;
      // Keep a safe no-op callback so late async invocation never throws ReferenceError/TypeError.
      window[GOOGLE_MAPS_CALLBACK_NAME] = () => {};
      if (removeScript) {
        document.getElementById(GOOGLE_MAPS_SCRIPT_ID)?.remove();
      }
      reject(new Error(message));
    };

    const succeed = (fromCallback = false) => {
      if (settled) return;
      if (!isGoogleMapsReady()) {
        if (fromCallback) {
          fail("Google Maps JavaScript API unavailable after initialization", true);
        }
        return;
      }
      settled = true;
      clearTimer();
      window[GOOGLE_MAPS_CALLBACK_NAME] = () => {};
      resolve(window.google!.maps!);
    };

    timeoutId = setTimeout(() => {
      fail("Timed out loading Google Maps JavaScript API", true);
    }, GOOGLE_MAPS_LOAD_TIMEOUT_MS);

    const previousAuthFailure = window.gm_authFailure;
    window.gm_authFailure = () => {
      if (typeof previousAuthFailure === "function") {
        previousAuthFailure();
      }
      fail("Google Maps authentication failed", true);
    };

    window[GOOGLE_MAPS_CALLBACK_NAME] = () => {
      succeed(true);
    };

    const existing = document.getElementById(
      GOOGLE_MAPS_SCRIPT_ID,
    ) as HTMLScriptElement | null;
    if (existing) {
      if (isGoogleMapsReady()) {
        succeed(false);
        return;
      }
      existing.addEventListener("load", () => {
        if (isGoogleMapsReady()) {
          succeed(false);
        }
      });
      existing.addEventListener("error", () => {
        fail("Failed to load Google Maps JavaScript API", true);
      });
      return;
    }

    const script = document.createElement("script");
    script.id = GOOGLE_MAPS_SCRIPT_ID;
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(trimmedKey)}&v=weekly&loading=async&callback=${GOOGLE_MAPS_CALLBACK_NAME}`;
    script.async = true;
    script.defer = true;

    script.onload = () => {
      // With loading=async, Google invokes __pawgangsGoogleMapsInit once google.maps.Map is ready.
      // Only resolve here if google.maps.Map is already populated (e.g. cached or unit test mocks).
      if (isGoogleMapsReady()) {
        succeed(false);
      }
    };

    script.onerror = () => {
      fail("Failed to load Google Maps JavaScript API", true);
    };

    document.head.appendChild(script);
  });

  return mapsScriptPromise;
}

export type LeafletModule = typeof import("leaflet");

export async function loadLeaflet(): Promise<LeafletModule> {
  await import("leaflet/dist/leaflet.css");
  const mod = await import("leaflet");
  return (mod.default ?? mod) as LeafletModule;
}
