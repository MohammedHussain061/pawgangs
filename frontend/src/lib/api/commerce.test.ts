import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import {
  addCartItem,
  clearCart,
  formatMinorCurrency,
  getProduct,
  listProducts,
  removeCartItem,
  updateCartItem,
} from "./commerce";
import { normalizeTagSerial } from "./finder";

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
});
