import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  GOOGLE_MAPS_SCRIPT_ID,
  loadGoogleMapsScript,
  resetGoogleMapsLoaderForTests,
  type GoogleMapsApi,
} from "@/components/maps/mapProviders";
import { resolveGoogleMapsBrowserKey } from "@/lib/api/maps";
import type { ApiClient } from "@/lib/api/client";

function createFakeGoogleMaps(): GoogleMapsApi {
  return {
    Map: vi.fn(),
    Marker: vi.fn(),
    Circle: vi.fn(),
    LatLngBounds: vi.fn(),
    MapTypeId: { ROADMAP: "roadmap" },
  } as unknown as GoogleMapsApi;
}

describe("Google Maps singleton loader & key resolution", () => {
  beforeEach(() => {
    resetGoogleMapsLoaderForTests();
    delete window.google;
    delete window.gm_authFailure;
    document.getElementById(GOOGLE_MAPS_SCRIPT_ID)?.remove();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
    resetGoogleMapsLoaderForTests();
    delete window.google;
    delete window.gm_authFailure;
    document.getElementById(GOOGLE_MAPS_SCRIPT_ID)?.remove();
  });

  it("rejects immediately when API key is empty or whitespace without injecting a script", async () => {
    const appendSpy = vi.spyOn(document.head, "appendChild");

    await expect(loadGoogleMapsScript("   ")).rejects.toThrow(
      "Google Maps browser API key is missing",
    );
    expect(appendSpy).not.toHaveBeenCalled();
    expect(document.getElementById(GOOGLE_MAPS_SCRIPT_ID)).toBeNull();
  });

  it("loads Google Maps once as a singleton across concurrent and repeat calls (tab switches)", async () => {
    const fakeMaps = createFakeGoogleMaps();
    let injectedScript: HTMLScriptElement | null = null;

    const appendSpy = vi
      .spyOn(document.head, "appendChild")
      .mockImplementation((node: Node) => {
        injectedScript = node as HTMLScriptElement;
        document.documentElement.appendChild(injectedScript);
        return node;
      });

    const p1 = loadGoogleMapsScript("test-browser-key");
    const p2 = loadGoogleMapsScript("test-browser-key");

    expect(appendSpy).toHaveBeenCalledTimes(1);
    expect(injectedScript).not.toBeNull();
    expect(injectedScript!.src).toContain("loading=async");
    expect(injectedScript!.src).toContain("callback=__pawgangsGoogleMapsInit");
    expect(injectedScript!.src).toContain("v=weekly");

    // Simulate Google Maps async callback firing
    window.google = { maps: fakeMaps };
    (window as unknown as Record<string, (() => void) | undefined>)[
      "__pawgangsGoogleMapsInit"
    ]?.();

    const [res1, res2] = await Promise.all([p1, p2]);
    expect(res1).toBe(fakeMaps);
    expect(res2).toBe(fakeMaps);

    // Subsequent call (e.g. after switching dashboard tabs) reuses window.google.maps without reloading
    const res3 = await loadGoogleMapsScript("test-browser-key");
    expect(res3).toBe(fakeMaps);
    expect(appendSpy).toHaveBeenCalledTimes(1);
  });

  it("resets singleton state on script load error so subsequent attempts can recover", async () => {
    const fakeMaps = createFakeGoogleMaps();
    let attempt = 0;

    vi.spyOn(document.head, "appendChild").mockImplementation((node: Node) => {
      attempt += 1;
      const script = node as HTMLScriptElement;
      setTimeout(() => {
        if (attempt === 1) {
          script.onerror?.(new Event("error"));
        } else {
          window.google = { maps: fakeMaps };
          script.onload?.(new Event("load"));
        }
      }, 0);
      return node;
    });

    await expect(loadGoogleMapsScript("test-key")).rejects.toThrow(
      "Failed to load Google Maps JavaScript API",
    );
    expect(document.getElementById(GOOGLE_MAPS_SCRIPT_ID)).toBeNull();

    const recovered = await loadGoogleMapsScript("test-key");
    expect(recovered).toBe(fakeMaps);
    expect(attempt).toBe(2);
  });

  it("handles Google Maps gm_authFailure and resets singleton state", async () => {
    vi.spyOn(document.head, "appendChild").mockImplementation((node: Node) => {
      setTimeout(() => {
        window.gm_authFailure?.();
      }, 0);
      return node;
    });

    await expect(loadGoogleMapsScript("invalid-key")).rejects.toThrow(
      "Google Maps authentication failed",
    );
    expect(document.getElementById(GOOGLE_MAPS_SCRIPT_ID)).toBeNull();
  });

  it("resolves browser key from VITE_GOOGLE_MAPS_BROWSER_API_KEY before backend fallback", async () => {
    vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_API_KEY", "env-browser-key");
    const fakeClient = {
      get: vi.fn(),
    } as unknown as ApiClient;

    const resolved = await resolveGoogleMapsBrowserKey(fakeClient);
    expect(resolved).toBe("env-browser-key");
    expect(fakeClient.get).not.toHaveBeenCalled();
  });

  it("returns null gracefully when both env var and backend /config/maps are unavailable", async () => {
    vi.stubEnv("VITE_GOOGLE_MAPS_BROWSER_API_KEY", "");
    const fakeClient = {
      get: vi.fn().mockRejectedValue(new Error("Network error")),
    } as unknown as ApiClient;

    const resolved = await resolveGoogleMapsBrowserKey(fakeClient);
    expect(resolved).toBeNull();
  });

  it("waits for __pawgangsGoogleMapsInit when script.onload fires before google.maps.Map is ready", async () => {
    const fakeMaps = createFakeGoogleMaps();
    let injectedScript: HTMLScriptElement | null = null;

    vi.spyOn(document.head, "appendChild").mockImplementation((node: Node) => {
      injectedScript = node as HTMLScriptElement;
      return node;
    });

    const promise = loadGoogleMapsScript("test-async-key");
    // Simulate partial google.maps namespace at script.onload (without Map constructor yet)
    window.google = { maps: {} as GoogleMapsApi };
    injectedScript!.onload?.(new Event("load"));

    // Now Google invokes the async callback with Map ready
    window.google = { maps: fakeMaps };
    (window as unknown as Record<string, (() => void) | undefined>)[
      "__pawgangsGoogleMapsInit"
    ]?.();

    const resolved = await promise;
    expect(resolved).toBe(fakeMaps);
    // Callback remains a safe no-op if invoked late
    expect(
      typeof (window as unknown as Record<string, unknown>)[
        "__pawgangsGoogleMapsInit"
      ],
    ).toBe("function");
  });
});
