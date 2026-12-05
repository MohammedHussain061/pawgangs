import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Logo } from "@/components/site/Logo";
import { SiteHeader } from "@/components/site/SiteHeader";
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
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>{ui}</QueryClientProvider>,
  );
}

describe("Logo & SiteHeader authentication preservation", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("Logo links to '/' and never calls logoutUser", () => {
    const logoutSpy = vi.spyOn(api, "logoutUser");
    renderWithQuery(<Logo />);

    const link = screen.getByRole("link", { name: /Pawgangs home/i });
    expect(link.getAttribute("href")).toBe("/");
    fireEvent.click(link);
    expect(logoutSpy).not.toHaveBeenCalled();
  });

  it("SiteHeader preserves authenticated state and shows Dashboard instead of Sign in", async () => {
    vi.spyOn(api, "getCurrentUser").mockResolvedValue({
      user_id: "user-1",
      email: "owner@example.com",
      status: "active",
      email_verified_at: "2026-12-01T00:00:00Z",
      phone_number: null,
      phone_verified_at: null,
      is_whatsapp_enabled: true,
      sms_alerts_enabled: false,
      whatsapp_alerts_enabled: false,
      consent_version: "v1",
      is_adult_confirmed: true,
      created_at: "2026-12-01T00:00:00Z",
      has_password: true,
    } as api.UserStatus);
    const logoutSpy = vi.spyOn(api, "logoutUser");

    renderWithQuery(<SiteHeader />);

    const dashboardLink = await screen.findByRole("link", {
      name: /^Dashboard$/i,
    });
    expect(dashboardLink.getAttribute("href")).toBe("/dashboard");
    expect(screen.queryByRole("link", { name: /^Sign in$/i })).toBeNull();
    expect(logoutSpy).not.toHaveBeenCalled();
  });

  it("SiteHeader shows Sign in and Register pet when unauthenticated", async () => {
    vi.spyOn(api, "getCurrentUser").mockResolvedValue(null);

    renderWithQuery(<SiteHeader />);

    const signInLink = await screen.findByRole("link", { name: /^Sign in$/i });
    expect(signInLink.getAttribute("href")).toBe("/sign-in");
    expect(screen.getByRole("link", { name: /Register pet/i })).toBeTruthy();
  });
});
