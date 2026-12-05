import { getRouteApi } from "@tanstack/react-router";

const dashboardRoute = getRouteApi("/dashboard");

/** The authenticated user resolved once by the /dashboard layout route. */
export function useDashboardUser() {
  return dashboardRoute.useLoaderData().user;
}
