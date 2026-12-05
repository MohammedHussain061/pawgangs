import { QueryClient } from "@tanstack/react-query";
import { createRouter, rootRouteId } from "@tanstack/react-router";
import { describe, expect, it } from "vitest";

import { routeTree } from "@/routeTree.gen";

// Match routes without running loaders or rendering: loaders may need a server or
// network the test run lacks, and jsdom never loads the stylesheets React waits on.
describe("App routing", () => {
  it("matches a page for / instead of falling back to not found", () => {
    const router = createRouter({ routeTree, context: { queryClient: new QueryClient() } });

    const matches = router.matchRoutes("/");

    expect(matches.at(-1)?.routeId).not.toBe(rootRouteId);
  });

  it("resolves every dashboard sidebar view to its own child route", () => {
    const router = createRouter({ routeTree, context: { queryClient: new QueryClient() } });
    const expected: Record<string, string> = {
      "/dashboard": "/dashboard/",
      "/dashboard/pets": "/dashboard/pets",
      "/dashboard/tags": "/dashboard/tags",
      "/dashboard/orders": "/dashboard/orders",
      "/dashboard/scans": "/dashboard/scans",
      "/dashboard/notifications": "/dashboard/notifications",
      "/dashboard/settings": "/dashboard/settings",
      "/dashboard/profile": "/dashboard/profile",
      "/orders/abc": "/orders/$orderId",
    };
    for (const [path, routeId] of Object.entries(expected)) {
      expect(router.matchRoutes(path).at(-1)?.routeId).toBe(routeId);
    }
  });
});
