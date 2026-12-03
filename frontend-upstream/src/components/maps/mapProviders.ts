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
    },
  ) => GoogleMapInstance;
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

declare global {
  interface Window {
    google?: GoogleMapsNamespace;
    gm_authFailure?: () => void;
  }
}

let mapsScriptPromise: Promise<GoogleMapsApi> | null = null;
let mapsScriptKey: string | null = null;

export function resetGoogleMapsLoaderForTests(): void {
  mapsScriptPromise = null;
  mapsScriptKey = null;
}

export function loadGoogleMapsScript(apiKey: string): Promise<GoogleMapsApi> {
  if (window.google?.maps) {
    return Promise.resolve(window.google.maps);
  }

  if (mapsScriptPromise && mapsScriptKey === apiKey) {
    return mapsScriptPromise;
  }

  mapsScriptKey = apiKey;
  mapsScriptPromise = new Promise((resolve, reject) => {
    const previousAuthFailure = window.gm_authFailure;
    window.gm_authFailure = () => {
      mapsScriptPromise = null;
      if (typeof previousAuthFailure === "function") {
        previousAuthFailure();
      }
      reject(new Error("Google Maps authentication failed"));
    };

    const existing = document.getElementById(
      GOOGLE_MAPS_SCRIPT_ID,
    ) as HTMLScriptElement | null;
    if (existing) {
      if (window.google?.maps) {
        resolve(window.google.maps);
        return;
      }
      existing.addEventListener("load", () => {
        if (window.google?.maps) {
          resolve(window.google.maps);
        } else {
          mapsScriptPromise = null;
          reject(
            new Error("Google Maps JavaScript API unavailable after script load"),
          );
        }
      });
      existing.addEventListener("error", () => {
        mapsScriptPromise = null;
        reject(new Error("Failed to load Google Maps JavaScript API"));
      });
      return;
    }

    const script = document.createElement("script");
    script.id = GOOGLE_MAPS_SCRIPT_ID;
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}&v=weekly`;
    script.async = true;
    script.defer = true;

    script.onload = () => {
      if (window.google?.maps) {
        resolve(window.google.maps);
      } else {
        mapsScriptPromise = null;
        reject(new Error("Google Maps JavaScript API unavailable after load"));
      }
    };

    script.onerror = () => {
      mapsScriptPromise = null;
      reject(new Error("Failed to load Google Maps JavaScript API"));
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
