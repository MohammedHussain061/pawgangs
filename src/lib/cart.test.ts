import { describe, expect, it } from "vitest";
import { addLine, cartTotals, setQty } from "./cart";

describe("cart", () => {
  it("merges the same collar and size and caps quantity at 9", () => {
    const a = addLine([], { slug: "charcoal", size: "M", qty: 5 });
    const b = addLine(a, { slug: "charcoal", size: "M", qty: 6 });
    expect(b).toEqual([{ slug: "charcoal", size: "M", qty: 9 }]);
  });
  it("totals use catalogue prices", () => {
    const lines = [
      { slug: "powder-blue", size: "S", qty: 2 },
      { slug: "charcoal", size: "M", qty: 1 },
    ];
    expect(cartTotals(lines)).toMatchObject({ subtotal: 2499 * 2 + 2699, total: 7697, count: 3 });
  });
  it("quantity 0 removes the line", () => {
    expect(setQty([{ slug: "charcoal", size: "M", qty: 1 }], "charcoal:M", 0)).toEqual([]);
  });
});
