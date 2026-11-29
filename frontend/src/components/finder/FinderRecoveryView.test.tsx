import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FinderRecoveryView } from "./FinderRecoveryView";
import * as api from "@/lib/api";

const sampleProfile: api.FinderPublicProfile = {
  valid: true,
  serial: "FUR-TEST123",
  scan_id: "00000000-0000-0000-0000-000000000001",
  message: null,
  pet_name: "Milo",
  species: "dog",
  breed: "Indie",
  photo_url: null,
  status: "lost",
  lost_message: "Gentle, responds to Milo.",
  primary_phone: "+919876543210",
  tel_url: "tel:+919876543210",
  whatsapp_url: "https://wa.me/919876543210",
  public_details: { collar_colour: "Powder blue" },
};

describe("FinderRecoveryView geolocation consent semantics", () => {
  it("submits denied ONLY when user explicitly denies geolocation permission", async () => {
    const submitSpy = vi
      .spyOn(api, "submitFinderScan")
      .mockResolvedValue({ recorded: true, message: "Recorded" });

    Object.defineProperty(globalThis.navigator, "geolocation", {
      configurable: true,
      value: {
        getCurrentPosition: (_ok: PositionCallback, err: PositionErrorCallback) => {
          err({
            code: 1,
            PERMISSION_DENIED: 1,
            POSITION_UNAVAILABLE: 2,
            TIMEOUT: 3,
            message: "Denied",
          } as GeolocationPositionError);
        },
      },
    });

    render(<FinderRecoveryView profile={sampleProfile} />);
    fireEvent.click(screen.getByRole("button", { name: /share approximate location/i }));

    await waitFor(() => {
      expect(submitSpy).toHaveBeenCalledWith("FUR-TEST123", {
        scan_id: sampleProfile.scan_id,
        location_consent: "denied",
      });
    });
    submitSpy.mockRestore();
  });

  it("does NOT record denied when geolocation times out", async () => {
    const submitSpy = vi
      .spyOn(api, "submitFinderScan")
      .mockResolvedValue({ recorded: true, message: "Recorded" });

    Object.defineProperty(globalThis.navigator, "geolocation", {
      configurable: true,
      value: {
        getCurrentPosition: (_ok: PositionCallback, err: PositionErrorCallback) => {
          err({
            code: 3,
            PERMISSION_DENIED: 1,
            POSITION_UNAVAILABLE: 2,
            TIMEOUT: 3,
            message: "Timeout",
          } as GeolocationPositionError);
        },
      },
    });

    render(<FinderRecoveryView profile={sampleProfile} />);
    fireEvent.click(screen.getByRole("button", { name: /share approximate location/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/timed out/i);
    });
    expect(submitSpy).not.toHaveBeenCalled();
    submitSpy.mockRestore();
  });
});
