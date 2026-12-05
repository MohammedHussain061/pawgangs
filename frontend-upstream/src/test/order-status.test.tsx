import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import { OrderCancelledView } from "@/routes/order-cancelled";
import { OrderFailedView } from "@/routes/order-failed";
import { OrderPlacedView } from "@/routes/order-placed";
import { OrderDetailView } from "@/routes/orders.$orderId";

const navigateMock = vi.fn();

vi.mock("@tanstack/react-router", async () => {
  const actual = await vi.importActual<typeof import("@tanstack/react-router")>(
    "@tanstack/react-router",
  );
  return {
    ...actual,
    useNavigate: () => navigateMock,
    Link: ({
      children,
      to,
      params,
      ...rest
    }: {
      children: React.ReactNode;
      to?: string;
      params?: Record<string, string>;
      [key: string]: unknown;
    }) => {
      let href = typeof to === "string" ? to : "#";
      if (params && href.includes("$orderId") && params["orderId"]) {
        href = href.replace("$orderId", params["orderId"]);
      }
      return (
        <a href={href} {...rest}>
          {children}
        </a>
      );
    },
  };
});

function makeOrder(
  overrides: Partial<api.OrderResponse> = {},
): api.OrderResponse {
  return {
    id: "ord-123",
    order_number: "PG-2026-0001",
    order_status: "confirmed",
    payment_status: "captured",
    subtotal_minor_units: 249900,
    shipping_minor_units: 0,
    discount_minor_units: 0,
    tax_minor_units: 0,
    total_minor_units: 249900,
    currency: "INR",
    shipping_address_snapshot: {
      full_name: "Ananya Rao",
      address_line1: "12 Besant Avenue",
      city: "Chennai",
      state: "Tamil Nadu",
      postal_code: "600020",
      country: "IN",
    },
    items: [
      {
        id: "item-1",
        product_id: "prod-1",
        product_variant_id: "var-1",
        product_name_snapshot: "Sky Collar",
        sku_snapshot: "PG-SKY-M",
        selected_size: "M",
        selected_colour: "Sky",
        quantity: 1,
        unit_price_minor_units: 249900,
        total_minor_units: 249900,
      },
    ],
    payments: [],
    created_at: "2026-12-03T10:00:00Z",
    updated_at: "2026-12-03T10:01:00Z",
    ...overrides,
  };
}

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>{ui}</QueryClientProvider>,
  );
}

describe("Order status pages (/order-placed, /order-failed, /order-cancelled)", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    navigateMock.mockReset();
  });

  it("OrderPlacedView displays verified order details when payment is captured", async () => {
    vi.spyOn(api, "getOrder").mockResolvedValue(makeOrder());

    renderWithQuery(<OrderPlacedView orderId="ord-123" />);

    const confirmed = await screen.findByTestId("order-placed-confirmed");
    expect(confirmed.textContent).toContain("PG-2026-0001");
    expect(confirmed.textContent).toContain("Sky Collar");
    expect(confirmed.textContent).toContain("Chennai");
  });

  it("OrderPlacedView shows pending state (not confirmed) when payment is pending", async () => {
    vi.spyOn(api, "getOrder").mockResolvedValue(
      makeOrder({ order_status: "pending", payment_status: "pending" }),
    );

    renderWithQuery(<OrderPlacedView orderId="ord-123" />);

    const pending = await screen.findByTestId("order-placed-pending");
    expect(pending.textContent).toContain("Payment pending");
    expect(screen.queryByTestId("order-placed-confirmed")).toBeNull();
  });

  it("OrderPlacedView handles missing orderId safely", async () => {
    renderWithQuery(<OrderPlacedView orderId={undefined} />);
    expect(await screen.findByTestId("order-placed-missing")).toBeTruthy();
  });

  it("OrderFailedView displays failure details and retries payment on existing orderId without creating a duplicate order", async () => {
    vi.spyOn(api, "getOrder").mockResolvedValue(
      makeOrder({ order_status: "pending", payment_status: "failed" }),
    );
    const createOrderSpy = vi.spyOn(api, "createOrder");
    const initSpy = vi.spyOn(api, "initiateOrderPayment").mockResolvedValue({
      payment: {
        id: "pay-1",
        order_id: "ord-123",
        provider: "mock",
        provider_payment_id: null,
        provider_order_id: "mock_ord_1",
        amount_minor_units: 249900,
        currency: "INR",
        payment_status: "pending",
        failure_reason_code: null,
        created_at: "2026-12-03T10:00:00Z",
        updated_at: "2026-12-03T10:00:00Z",
      },
      provider_checkout_payload: {
        provider: "mock",
        is_test_payment: true,
        provider_order_id: "mock_ord_1",
        amount_minor_units: 249900,
        currency: "INR",
      },
    });
    vi.spyOn(api, "verifyOrderPayment").mockResolvedValue({
      verified: true,
      is_test_payment: true,
      order: makeOrder({ payment_status: "captured" }),
      payment: {
        id: "pay-1",
        order_id: "ord-123",
        provider: "mock",
        provider_payment_id: "mock_pay_1",
        provider_order_id: "mock_ord_1",
        amount_minor_units: 249900,
        currency: "INR",
        payment_status: "captured",
        failure_reason_code: null,
        created_at: "2026-12-03T10:00:00Z",
        updated_at: "2026-12-03T10:01:00Z",
      },
    });

    renderWithQuery(<OrderFailedView orderId="ord-123" />);

    const failedView = await screen.findByTestId("order-failed-view");
    expect(failedView.textContent).toContain("PG-2026-0001");

    fireEvent.click(screen.getByRole("button", { name: /Retry payment/i }));

    await waitFor(() => {
      expect(initSpy).toHaveBeenCalledWith("ord-123", expect.any(String));
    });
    expect(createOrderSpy).not.toHaveBeenCalled();
    expect(navigateMock).toHaveBeenCalledWith({
      to: "/order-placed",
      search: { orderId: "ord-123" },
    });
  });

  it("OrderFailedView never shows a captured order as failed", async () => {
    vi.spyOn(api, "getOrder").mockResolvedValue(
      makeOrder({ payment_status: "captured" }),
    );
    renderWithQuery(<OrderFailedView orderId="ord-123" />);
    expect(await screen.findByTestId("order-failed-already-paid")).toBeTruthy();
    expect(screen.queryByTestId("order-failed-view")).toBeNull();
  });

  it("OrderCancelledView confirms backend cancellation and never shows captured orders as cancelled", async () => {
    vi.spyOn(api, "getOrder").mockResolvedValue(
      makeOrder({ order_status: "cancelled", payment_status: "cancelled" }),
    );
    renderWithQuery(<OrderCancelledView orderId="ord-123" />);
    const view = await screen.findByTestId("order-cancelled-view");
    expect(view.textContent).toContain("Checkout cancelled");
    expect(view.textContent).toContain("PG-2026-0001");

    cleanup();
    vi.spyOn(api, "getOrder").mockResolvedValue(
      makeOrder({ payment_status: "captured" }),
    );
    renderWithQuery(<OrderCancelledView orderId="ord-123" />);
    expect(await screen.findByTestId("order-cancelled-already-paid")).toBeTruthy();
  });

  it("handles unauthorized or invalid guest credentials safely on all three order-status pages", async () => {
    vi.spyOn(api, "getOrder").mockRejectedValue(
      new api.ApiError("Order not found.", { status: 404 }),
    );

    renderWithQuery(<OrderPlacedView orderId="ord-invalid" />);
    const placedMissing = await screen.findByTestId("order-placed-missing");
    expect(placedMissing.textContent).toContain("Order not found.");

    cleanup();
    renderWithQuery(<OrderFailedView orderId="ord-invalid" />);
    const failedView = await screen.findByTestId("order-failed-view");
    expect(failedView.textContent).toContain("Order not found.");
    expect(screen.queryByRole("button", { name: /Retry payment/i })).toBeNull();

    cleanup();
    renderWithQuery(<OrderCancelledView orderId="ord-invalid" />);
    const cancelledView = await screen.findByTestId("order-cancelled-view");
    expect(cancelledView.textContent).toContain("Order not found.");
  });

  it("OrderPlacedView displays live tracking timeline, Track order link, polls until delivered, and cleans up on unmount", async () => {
    const getOrderSpy = vi
      .spyOn(api, "getOrder")
      .mockResolvedValueOnce(
        makeOrder({ order_status: "confirmed", payment_status: "captured" }),
      )
      .mockResolvedValueOnce(
        makeOrder({ order_status: "delivered", payment_status: "captured" }),
      );

    const { unmount } = renderWithQuery(
      <OrderPlacedView orderId="ord-123" pollIntervalMs={40} />,
    );

    const section = await screen.findByTestId("order-tracking-section");
    expect(section.textContent).toContain("What happens next?");
    expect(section.textContent).toContain("Order status: confirmed");
    expect(section.textContent).toContain("Payment status: captured");

    const trackLink = screen.getByRole("link", { name: /Track order/i });
    expect(trackLink.getAttribute("href")).toBe("/orders/ord-123");

    const placedStage = section.querySelector('[data-stage="pending"]');
    const confirmedStage = section.querySelector('[data-stage="confirmed"]');
    const shippedStage = section.querySelector('[data-stage="shipped"]');
    expect(placedStage?.getAttribute("data-state")).toBe("completed");
    expect(confirmedStage?.getAttribute("data-state")).toBe("current");
    expect(shippedStage?.getAttribute("data-state")).toBe("upcoming");

    // Wait for poll to update to delivered and stop polling
    await waitFor(() => {
      expect(section.textContent).toContain("Order status: delivered");
    });
    const callsAfterDelivered = getOrderSpy.mock.calls.length;
    await new Promise((r) => setTimeout(r, 90));
    expect(getOrderSpy.mock.calls.length).toBe(callsAfterDelivered);

    unmount();
  });

  it("OrderDetailView centers Items card icon box across all order and payment statuses", () => {
    const orderStatuses = [
      "pending",
      "confirmed",
      "processing",
      "shipped",
      "delivered",
      "cancelled",
    ];
    const paymentStatuses = [
      "pending",
      "authorized",
      "captured",
      "failed",
      "cancelled",
      "partially_refunded",
      "refunded",
    ];

    for (const orderStatus of orderStatuses) {
      for (const paymentStatus of paymentStatuses) {
        renderWithQuery(
          <OrderDetailView
            order={makeOrder({
              order_status: orderStatus,
              payment_status: paymentStatus,
            })}
          />,
        );
        const iconBox = screen.getByTestId("order-item-icon-box");
        expect(iconBox.className).toContain("grid");
        expect(iconBox.className).toContain("place-items-center");
        expect(iconBox.className).toContain("size-16");
        expect(iconBox.className).toContain("shrink-0");
        cleanup();
      }
    }
  });

  it("OrderDetailView renders mathematically consistent tax-inclusive (₹2,499 / ₹381) and tax-exclusive summaries", () => {
    // Model B: Tax-inclusive (₹2,499 subtotal incl. ₹381 tax -> ₹2,118 before tax + ₹381 included = ₹2,499 total)
    renderWithQuery(
      <OrderDetailView
        order={makeOrder({
          subtotal_minor_units: 249900,
          tax_minor_units: 38120,
          shipping_minor_units: 0,
          discount_minor_units: 0,
          total_minor_units: 249900,
          tax_inclusive: true,
        })}
      />,
    );
    const inclusiveCard = screen.getByTestId("order-summary-card");
    expect(inclusiveCard.textContent).toContain("Subtotal (before tax)");
    expect(inclusiveCard.textContent).toContain("₹2,118");
    expect(inclusiveCard.textContent).toContain("Tax (included)");
    expect(inclusiveCard.textContent).toContain("₹381");
    expect(inclusiveCard.textContent).toContain("Subtotal (incl. tax)");
    expect(inclusiveCard.textContent).toContain("₹2,499");
    cleanup();

    // Model A: Tax-exclusive (₹2,499 - ₹50 discount + ₹100 shipping + ₹381 tax = ₹2,930)
    renderWithQuery(
      <OrderDetailView
        order={makeOrder({
          subtotal_minor_units: 249900,
          discount_minor_units: 5000,
          shipping_minor_units: 10000,
          tax_minor_units: 38120,
          total_minor_units: 293020,
          tax_inclusive: false,
        })}
      />,
    );
    const exclusiveCard = screen.getByTestId("order-summary-card");
    expect(exclusiveCard.textContent).toContain("Subtotal");
    expect(exclusiveCard.textContent).toContain("₹2,499");
    expect(exclusiveCard.textContent).toContain("−₹50");
    expect(exclusiveCard.textContent).toContain("₹100");
    expect(exclusiveCard.textContent).toContain("₹381");
    expect(exclusiveCard.textContent).toContain("₹2,930");
  });
});
