import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { OverviewView } from "@/components/dashboard/OverviewView";
import * as api from "@/lib/api";

vi.mock("@tanstack/react-router", async () => {
  const actual = await vi.importActual<typeof import("@tanstack/react-router")>(
    "@tanstack/react-router",
  );
  return {
    ...actual,
    Link: ({
      children,
      to,
      ...rest
    }: {
      children: React.ReactNode;
      to?: string;
      [key: string]: unknown;
    }) => (
      <a href={typeof to === "string" ? to : "#"} {...rest}>
        {children}
      </a>
    ),
  };
});

function renderWithQuery(ui: React.ReactElement) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

const FAKE_USER = {
  id: "user-1",
  email: "ananya@pawgangs.local",
  status: "active",
  phone_number: "+919876543210",
  phone_verified_at: "2026-12-01T00:00:00Z",
  is_whatsapp_enabled: true,
  whatsapp_alerts_enabled: true,
  has_password: true,
  created_at: "2026-12-01T00:00:00Z",
} as unknown as Awaited<ReturnType<typeof api.getCurrentUser>>;

describe("OverviewView", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("shows loading state initially without flashing empty state", () => {
    vi.spyOn(api, "listPets").mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, "listTags").mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, "listOrders").mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, "listOwnerScans").mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, "getUnreadNotificationCount").mockReturnValue(
      new Promise(() => {}),
    );

    renderWithQuery(<OverviewView user={FAKE_USER} />);
    expect(screen.getByTestId("overview-loading")).toBeTruthy();
    expect(screen.queryByTestId("overview-pets-empty")).toBeNull();
  });

  it("renders populated account summary, pet card, recent scans, recent orders, and navigation links", async () => {
    vi.spyOn(api, "listPets").mockResolvedValue([
      {
        id: "pet-1",
        owner_id: "user-1",
        name: "Milo",
        species: "dog",
        breed: "Indie",
        age_display: "2 yrs",
        gender: "male",
        collar_colour: "Sky",
        temperament: "Friendly",
        coat_colour: null,
        distinguishing_features: null,
        responds_to_names: null,
        last_scanned_at: null,
        last_scanned_location: null,
        medical_information: null,
        care_instructions: null,
        feeding_warnings: null,
        photo_url: null,
        status: "normal",
        lost_message: null,
        created_at: "2026-12-01T00:00:00Z",
        updated_at: "2026-12-01T00:00:00Z",
      },
    ]);
    vi.spyOn(api, "getPetVisibility").mockResolvedValue({ pet_id: "pet-1", visibility: { name: true } });
    vi.spyOn(api, "getPetLastScan").mockResolvedValue({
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
    });
    vi.spyOn(api, "listTags").mockResolvedValue([]);
    vi.spyOn(api, "listOrders").mockResolvedValue({
      items: [
        {
          id: "ord-1",
          order_number: "FUR-20261205-0001",
          order_status: "confirmed",
          payment_status: "captured",
          subtotal_minor_units: 249900,
          shipping_minor_units: 0,
          discount_minor_units: 0,
          tax_minor_units: 0,
          total_minor_units: 249900,
          currency: "INR",
          shipping_address_snapshot: {},
          items: [],
          payments: [],
          created_at: "2026-12-05T10:00:00Z",
          updated_at: "2026-12-05T10:00:00Z",
        },
      ],
      total: 1,
      limit: 3,
      offset: 0,
    });
    vi.spyOn(api, "listOwnerScans").mockResolvedValue([
      {
        id: "scan-1",
        tag_id: "tag-1",
        pet_id: "pet-1",
        pet_name: "Milo",
        location_provenance: "finder_granted",
        coarse_area: "Indiranagar, Bengaluru",
        generalized_latitude: 12.97,
        generalized_longitude: 77.64,
        uncertainty_radius_meters: 5000,
        location_consent_status: "granted",
        created_at: "2026-12-05T09:00:00Z",
      },
    ]);
    vi.spyOn(api, "getUnreadNotificationCount").mockResolvedValue({
      unread_count: 2,
    });

    renderWithQuery(<OverviewView user={FAKE_USER} />);

    expect(await screen.findByText(/Welcome back, ananya\./i)).toBeTruthy();
    expect(screen.getByText("Live data")).toBeTruthy();
    expect(screen.getByTestId("overview-summary-cards")).toBeTruthy();
    expect(await screen.findByText("FUR-20261205-0001")).toBeTruthy();
    expect(await screen.findByText("Indiranagar, Bengaluru")).toBeTruthy();

    const hrefs = screen
      .getAllByRole("link")
      .map((a) => a.getAttribute("href"));
    expect(hrefs).toContain("/dashboard/pets");
    expect(hrefs).toContain("/dashboard/tags");
    expect(hrefs).toContain("/dashboard/orders");
    expect(hrefs).toContain("/dashboard/scans");
    expect(hrefs).toContain("/dashboard/notifications");
  });

  it("renders empty state when account has no pets", async () => {
    vi.spyOn(api, "listPets").mockResolvedValue([]);
    vi.spyOn(api, "listTags").mockResolvedValue([]);
    vi.spyOn(api, "listOrders").mockResolvedValue({
      items: [],
      total: 0,
      limit: 3,
      offset: 0,
    });
    vi.spyOn(api, "listOwnerScans").mockResolvedValue([]);
    vi.spyOn(api, "getUnreadNotificationCount").mockResolvedValue({
      unread_count: 0,
    });

    renderWithQuery(<OverviewView user={FAKE_USER} />);
    expect(await screen.findByTestId("overview-pets-empty")).toBeTruthy();
    expect(screen.getByRole("link", { name: /Get a smart collar/i })).toBeTruthy();
  });

  it("renders error state with Retry when listPets fails without showing empty state", async () => {
    vi.spyOn(api, "listPets").mockRejectedValue(new Error("Server unavailable"));
    vi.spyOn(api, "listTags").mockResolvedValue([]);
    vi.spyOn(api, "listOrders").mockResolvedValue({
      items: [],
      total: 0,
      limit: 3,
      offset: 0,
    });
    vi.spyOn(api, "listOwnerScans").mockResolvedValue([]);
    vi.spyOn(api, "getUnreadNotificationCount").mockResolvedValue({
      unread_count: 0,
    });

    renderWithQuery(<OverviewView user={FAKE_USER} />);
    expect(await screen.findByTestId("overview-pets-error")).toBeTruthy();
    expect(screen.queryByTestId("overview-pets-empty")).toBeNull();
  });
});
