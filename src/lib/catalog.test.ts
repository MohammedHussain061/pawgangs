import { describe, expect, it } from "vitest";

import { collars, formatINR } from "./catalog";

describe("formatINR", () => {
  it("formats collar prices with the rupee symbol and Indian grouping", () => {
    expect(formatINR(2499)).toBe("₹2,499");
    expect(formatINR(2699)).toBe("₹2,699");
  });

  it("formats all catalogue prices with the rupee symbol", () => {
    expect(collars.map((collar) => formatINR(collar.price))).toEqual([
      "₹2,499",
      "₹2,499",
      "₹2,699",
    ]);
  });
});
