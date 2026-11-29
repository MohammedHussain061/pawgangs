import { createServerFn } from "@tanstack/react-start";
import { getRequestHeader } from "@tanstack/react-start/server";
import { createServerApiClient } from "./server";
import { getCurrentUser, type UserStatus } from "./auth";

/**
 * Server function to fetch the current user during SSR.
 * Extracts the incoming request's Cookie header and creates a request-scoped ApiClient.
 */
export const fetchCurrentUserServer = createServerFn({ method: "GET" }).handler(
  async (): Promise<UserStatus | null> => {
    try {
      const cookieHeader = getRequestHeader("cookie");
      const serverClient = createServerApiClient({ cookieHeader });
      return await getCurrentUser(serverClient);
    } catch {
      return null;
    }
  },
);
