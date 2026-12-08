import { createFileRoute } from "@tanstack/react-router";
import { SignInPage } from "@/components/auth/SignInPage";

type SignInSearch = {
  mode?: "register" | "verify" | "forgot" | "reset" | undefined;
  challenge_id?: string | undefined;
  token?: string | undefined;
  error?: string | undefined;
};

export const Route = createFileRoute("/sign-in")({
  validateSearch: (search: Record<string, unknown>): SignInSearch => {
    const mode = search["mode"];
    const validModes = ["register", "verify", "forgot", "reset"];
    return {
      mode: validModes.includes(mode as string) ? (mode as SignInSearch["mode"]) : undefined,
      challenge_id: typeof search["challenge_id"] === "string" ? search["challenge_id"] : undefined,
      token: typeof search["token"] === "string" ? search["token"] : undefined,
      error: typeof search["error"] === "string" ? search["error"] : undefined,
    };
  },
  head: () => ({
    meta: [
      { title: "Sign in — Pawgangs" },
      {
        name: "description",
        content: "Sign in to manage your pet's Pawgangs tag, profile and privacy settings.",
      },
      { property: "og:title", content: "Sign in — Pawgangs" },
      {
        property: "og:description",
        content: "Manage your pet's Pawgangs tag, profile and privacy settings.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: SignInPage,
});
