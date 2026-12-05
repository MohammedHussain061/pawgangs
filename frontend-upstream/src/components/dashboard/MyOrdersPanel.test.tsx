import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MyOrdersPanel } from "@/components/dashboard/MyOrdersPanel";
import { cartActions } from "@/hooks/use-cart";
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

function makeOrder(id: string, orderNumber: string): api.OrderResponse {
  return {
    id,
    order_number: orderNumber,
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
      city: "Chennai",
      country: "IN",
    },
    items: [
      {
        id: "item-1",
        product_id: "prod-sky",
        product_variant_id: "var-sky-m",
        product_name_snapshot: "Sky Collar",
        sku_snapshot: "PG-SKY-M",
        selected_size: "M",
        selected_colour: "Sky",
        quantity: 2,
        unit_price_minor_units: 249900,
        total_minor_units: 499800,
      },
    ],
    payments: [],
    created_at: "2026-12-03T10:00:00Z",
    updated_at: "2026-12-03T10:05:00Z",
  };
}

describe("MyOrdersPanel", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    cartActions.clear();
  });

  it("renders order summaries, supports filtering and pagination", async () => {
    const listSpy = vi
      .spyOn(api, "listOrders")
      .mockResolvedValueOnce({
        items: [makeOrder("ord-1", "FUR-20261203-0001")],
        total: 12,
        limit: 10,
        offset: 0,
      })
      .mockResolvedValueOnce({
        items: [makeOrder("ord-2", "FUR-20261203-0002")],
        total: 12,
        limit: 10,
        offset: 10,
      })
      .mockResolvedValueOnce({
        items: [makeOrder("ord-3", "FUR-20261203-0003")],
        total: 1,
        limit: 10,
        offset: 0,
      });

    render(<MyOrdersPanel />);

    expect(await screen.findByText("FUR-20261203-0001")).toBeTruthy();
    expect(screen.getByText(/Sky Collar/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Next/i }));
    await waitFor(() => {
      expect(listSpy).toHaveBeenCalledWith(
        expect.objectContaining({ limit: 10, offset: 10 }),
      );
    });

    fireEvent.change(screen.getByLabelText(/Filter by order status/i), {
      target: { value: "confirmed" },
    });
    await waitFor(() => {
      expect(listSpy).toHaveBeenCalledWith(
        expect.objectContaining({ offset: 0, order_status: "confirmed" }),
      );
    });
  });

  it("renders exactly one Order date input and filters by local calendar date", async () => {
    const listSpy = vi.spyOn(api, "listOrders").mockResolvedValue({
      items: [],
      total: 0,
      limit: 10,
      offset: 0,
    });

    const { container } = render(<MyOrdersPanel />);
    await screen.findByTestId("my-orders-empty");

    const dateInputs = container.querySelectorAll('input[type="date"]');
    expect(dateInputs.length).toBe(1);
    expect(dateInputs[0]?.getAttribute("placeholder")).toBe("dd-mm-yyyy");

    fireEvent.change(screen.getByLabelText(/Order date/i), {
      target: { value: "2026-12-03" },
    });

    const expectedStart = new Date(2026, 11, 3, 0, 0, 0, 0).toISOString();
    const expectedEnd = new Date(2026, 11, 4, 0, 0, 0, 0).toISOString();

    await waitFor(() => {
      expect(listSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          offset: 0,
          created_after: expectedStart,
          created_before: expectedEnd,
        }),
      );
    });
  });

  it("applies AND filters (Pending + Failed), updates filtered count, clears filters, and ignores stale responses", async () => {
    let resolveSlow!: (val: api.OrderListResponse) => void;
    const slowPromise = new Promise<api.OrderListResponse>((res) => {
      resolveSlow = res;
    });

    const listSpy = vi
      .spyOn(api, "listOrders")
      .mockResolvedValueOnce({
        items: [makeOrder("ord-1", "FUR-20261203-0001")],
        total: 8,
        limit: 10,
        offset: 0,
      })
      .mockReturnValueOnce(slowPromise)
      .mockResolvedValueOnce({
        items: [
          {
            ...makeOrder("ord-pf", "FUR-20261203-PF01"),
            order_status: "pending",
            payment_status: "failed",
          },
        ],
        total: 1,
        limit: 10,
        offset: 0,
      })
      .mockResolvedValueOnce({
        items: [makeOrder("ord-1", "FUR-20261203-0001")],
        total: 8,
        limit: 10,
        offset: 0,
      });

    render(<MyOrdersPanel />);
    expect(await screen.findByText("My orders (8)")).toBeTruthy();

    // First filter triggers slow in-flight request
    fireEvent.change(screen.getByLabelText(/Filter by order status/i), {
      target: { value: "pending" },
    });
    // Rapid second filter triggers newer request
    fireEvent.change(screen.getByLabelText(/Filter by payment status/i), {
      target: { value: "failed" },
    });

    expect(await screen.findByText("My orders (1)")).toBeTruthy();
    expect(screen.getByText("FUR-20261203-PF01")).toBeTruthy();
    expect(listSpy).toHaveBeenLastCalledWith(
      expect.objectContaining({
        offset: 0,
        order_status: "pending",
        payment_status: "failed",
      }),
    );

    // Resolve the stale slow request — it must NOT overwrite the newer filtered result
    resolveSlow({
      items: [makeOrder("ord-stale", "FUR-STALE-9999")],
      total: 99,
      limit: 10,
      offset: 0,
    });
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByText("FUR-STALE-9999")).toBeNull();
    expect(screen.getByText("My orders (1)")).toBeTruthy();

    // Clear filters restores unfiltered list and total count
    fireEvent.click(screen.getByRole("button", { name: /Clear filters/i }));
    expect(await screen.findByText("My orders (8)")).toBeTruthy();
  });

  it("renders empty state with shopping link when no orders exist", async () => {
    vi.spyOn(api, "listOrders").mockResolvedValue({
      items: [],
      total: 0,
      limit: 10,
      offset: 0,
    });

    render(<MyOrdersPanel />);

    expect(await screen.findByTestId("my-orders-empty")).toBeTruthy();
    expect(
      screen.getByRole("link", { name: /Shop smart collars/i }).getAttribute(
        "href",
      ),
    ).toBe("/collars");
  });

  it("reorders available in-stock products to cart without creating a new order", async () => {
    vi.spyOn(api, "listOrders").mockResolvedValue({
      items: [makeOrder("ord-1", "FUR-20261203-0001")],
      total: 1,
      limit: 10,
      offset: 0,
    });
    vi.spyOn(api, "listProducts").mockResolvedValue({
      items: [
        {
          id: "prod-sky",
          slug: "sky",
          name: "Sky Collar",
          tagline: null,
          image_url: null,
          description: "Smart collar",
          category: "smart_collar",
          gallery_urls: [],
          highlights: [],
          available_sizes: ["M"],
          available_colours: ["Sky"],
          min_price_minor_units: 249900,
          currency: "INR",
          variants: [
            {
              id: "var-sky-m",
              sku: "PG-SKY-M",
              size: "M",
              colour: "Sky",
              price_minor_units: 249900,
              currency: "INR",
              inventory_tracking_enabled: false,
              stock_quantity: null,
              in_stock: true,
              is_active: true,
            },
          ],
        },
      ],
      total: 1,
      limit: 100,
      offset: 0,
    });
    const createOrderSpy = vi.spyOn(api, "createOrder");
    const addSpy = vi.spyOn(cartActions, "add");

    render(<MyOrdersPanel />);

    const reorderBtn = await screen.findByRole("button", { name: /Reorder/i });
    fireEvent.click(reorderBtn);

    await waitFor(() => {
      expect(addSpy).toHaveBeenCalledWith({ slug: "sky", size: "M", qty: 2 });
    });
    expect(createOrderSpy).not.toHaveBeenCalled();
  });

  it("applies strict AND filter combinations across 7 conflicting orders and updates counts", async () => {
    const sevenOrders: api.OrderResponse[] = [
      { ...makeOrder("ord-a", "FUR-A"), order_status: "pending", payment_status: "failed" },
      { ...makeOrder("ord-b", "FUR-B"), order_status: "pending", payment_status: "captured" },
      { ...makeOrder("ord-c", "FUR-C"), order_status: "pending", payment_status: "cancelled" },
      { ...makeOrder("ord-d", "FUR-D"), order_status: "confirmed", payment_status: "failed" },
      { ...makeOrder("ord-e", "FUR-E"), order_status: "confirmed", payment_status: "captured" },
      { ...makeOrder("ord-f", "FUR-F"), order_status: "processing", payment_status: "failed" },
      { ...makeOrder("ord-g", "FUR-G"), order_status: "cancelled", payment_status: "failed" },
    ];

    const listSpy = vi.spyOn(api, "listOrders").mockImplementation(async (params) => {
      const filtered = sevenOrders.filter((order) => {
        if (params?.order_status && order.order_status !== params.order_status) return false;
        if (params?.payment_status && order.payment_status !== params.payment_status) return false;
        return true;
      });
      return {
        items: filtered,
        total: filtered.length,
        limit: params?.limit ?? 10,
        offset: params?.offset ?? 0,
      };
    });

    render(<MyOrdersPanel />);

    // Initial All + All -> 7
    expect(await screen.findByText("My orders (7)")).toBeTruthy();

    // Pending + All -> 3 (A, B, C)
    fireEvent.change(screen.getByLabelText(/Filter by order status/i), {
      target: { value: "pending" },
    });
    expect(await screen.findByText("My orders (3)")).toBeTruthy();
    expect(screen.getByText("FUR-A")).toBeTruthy();
    expect(screen.getByText("FUR-B")).toBeTruthy();
    expect(screen.getByText("FUR-C")).toBeTruthy();
    expect(screen.queryByText("FUR-D")).toBeNull();
    expect(listSpy).toHaveBeenLastCalledWith({
      limit: 10,
      offset: 0,
      order_status: "pending",
    });

    // Pending + Failed -> 1 (A only)
    fireEvent.change(screen.getByLabelText(/Filter by payment status/i), {
      target: { value: "failed" },
    });
    expect(await screen.findByText("My orders (1)")).toBeTruthy();
    expect(screen.getByText("FUR-A")).toBeTruthy();
    expect(screen.queryByText("FUR-B")).toBeNull();
    expect(screen.queryByText("FUR-D")).toBeNull();
    expect(listSpy).toHaveBeenLastCalledWith({
      limit: 10,
      offset: 0,
      order_status: "pending",
      payment_status: "failed",
    });

    // Confirmed + Failed -> 1 (D only)
    fireEvent.change(screen.getByLabelText(/Filter by order status/i), {
      target: { value: "confirmed" },
    });
    expect(await screen.findByText("My orders (1)")).toBeTruthy();
    expect(screen.getByText("FUR-D")).toBeTruthy();
    expect(screen.queryByText("FUR-A")).toBeNull();

    // All + Failed -> 4 (A, D, F, G)
    fireEvent.change(screen.getByLabelText(/Filter by order status/i), {
      target: { value: "" },
    });
    expect(await screen.findByText("My orders (4)")).toBeTruthy();
    expect(screen.getByText("FUR-A")).toBeTruthy();
    expect(screen.getByText("FUR-D")).toBeTruthy();
    expect(screen.getByText("FUR-F")).toBeTruthy();
    expect(screen.getByText("FUR-G")).toBeTruthy();
    expect(screen.queryByText("FUR-E")).toBeNull();
    expect(listSpy).toHaveBeenLastCalledWith({
      limit: 10,
      offset: 0,
      payment_status: "failed",
    });

    // Clear filters -> All + All (7)
    fireEvent.click(screen.getByRole("button", { name: /Clear filters/i }));
    expect(await screen.findByText("My orders (7)")).toBeTruthy();
  });
});
