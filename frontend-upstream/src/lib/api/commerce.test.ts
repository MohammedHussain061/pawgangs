import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import {
  addCartItem,
  clearCart,
  createOrder,
  formatMinorCurrency,
  getCommerceConfig,
  getProduct,
  initiateOrderPayment,
  listProducts,
  removeCartItem,
  updateCartItem,
  verifyOrderPayment,
} from "./commerce";
import { normalizeTagSerial } from "./tags";

describe("Commerce & Finder API helpers", () => {
  it("formats INR minor units cleanly", () => {
    expect(formatMinorCurrency(249900, "INR")).toBe("₹2,499");
    expect(formatMinorCurrency(269900, "INR")).toBe("₹2,699");
  });

  it("normalizes tag serial formats", () => {
    expect(normalizeTagSerial(" fur 8k2m4p9x7 ")).toBe(
      "FUR8K2M4P9X7".replace(/^([A-Z]{2,5})/, "$1-"),
    );
    expect(normalizeTagSerial("FUR-8K2M4P9X7")).toBe("FUR-8K2M4P9X7");
    expect(normalizeTagSerial("pl 20481")).toBe("PL-20481");
  });

  it("calls /products, /products/:slug, and /cart endpoints", async () => {
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      ),
    );
    const client = new ApiClient({ baseUrl: "http://localhost:8000/api/v1", fetchFn: fetchMock });

    await listProducts(undefined, client);
    await getProduct("powder-blue", client);
    await addCartItem("var-1", 2, client);
    await updateCartItem("item-1", 3, client);
    await removeCartItem("item-1", client);
    await clearCart(client);

    const calledUrls = fetchMock.mock.calls.map((c) => String(c[0]));
    expect(calledUrls).toEqual([
      "http://localhost:8000/api/v1/products",
      "http://localhost:8000/api/v1/products/powder-blue",
      "http://localhost:8000/api/v1/cart/items",
      "http://localhost:8000/api/v1/cart/items/item-1",
      "http://localhost:8000/api/v1/cart/items/item-1",
      "http://localhost:8000/api/v1/cart",
    ]);
  });

  it("calls /commerce/config, /orders, /payments, and /payments/verify endpoints", async () => {
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      ),
    );
    const client = new ApiClient({ baseUrl: "http://localhost:8000/api/v1", fetchFn: fetchMock });

    await getCommerceConfig(client);
    await createOrder(
      {
        idempotency_key: "idem-12345678",
        payment_preference: "upi",
        shipping_address: {
          full_name: "Ananya Rao",
          phone: "+919876543210",
          email: "ananya@example.in",
          address_line1: "100 Feet Road",
          city: "Bengaluru",
          state: "Karnataka",
          postal_code: "560038",
        },
        items: [{ slug: "powder-blue", size: "M", quantity: 1 }],
      },
      client,
    );
    await initiateOrderPayment("ord-1", "pay-12345678", client);
    await verifyOrderPayment(
      "ord-1",
      {
        provider_order_id: "order_Rzp1",
        provider_payment_id: "pay_Rzp1",
        signature: "sig_abc",
      },
      client,
    );

    const calledUrls = fetchMock.mock.calls.map((c) => String(c[0]));
    expect(calledUrls).toEqual([
      "http://localhost:8000/api/v1/commerce/config",
      "http://localhost:8000/api/v1/orders",
      "http://localhost:8000/api/v1/orders/ord-1/payments",
      "http://localhost:8000/api/v1/orders/ord-1/payments/verify",
    ]);
  });
});
