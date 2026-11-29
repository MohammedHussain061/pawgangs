import { createFileRoute, Link } from "@tanstack/react-router";
import { SiteLayout } from "@/components/site/SiteLayout";

export const Route = createFileRoute("/privacy")({
  head: () => ({
    meta: [
      { title: "Privacy Policy — Pawgangs" },
      {
        name: "description",
        content:
          "How Pawgangs protects pet owner privacy, generalized scan locations, and contact visibility.",
      },
    ],
  }),
  component: PrivacyPage,
});

function PrivacyPage() {
  return (
    <SiteLayout>
      <section className="container-site max-w-3xl py-16 lg:py-24">
        <span className="eyebrow">Legal</span>
        <h1 className="display-lg mt-3">Privacy Policy</h1>
        <p className="mt-4 text-sm text-muted-foreground">Effective version: v1.0 · Pawgangs.com</p>

        <div className="mt-10 space-y-8 text-[15px] leading-relaxed text-foreground">
          <div>
            <h2 className="text-xl font-bold text-ink">1. Field-Level Pet Profile Visibility</h2>
            <p className="mt-2 text-muted-foreground">
              You control which optional pet details (breed, age, medical notes, care instructions,
              feeding warnings) are visible to finders. Sensitive medical and care fields default to
              private until you enable them.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-ink">2. Recovery Contact Disclosure</h2>
            <p className="mt-2 text-muted-foreground">
              To help a finder reach you quickly, your verified primary phone number and WhatsApp
              link are displayed when a claimed, active tag is scanned. Your private account email
              address is never exposed on public finder pages.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-ink">3. Location Privacy & No Raw GPS Storage</h2>
            <p className="mt-2 text-muted-foreground">
              Finders are never required to share their location. When a finder grants browser
              geolocation permission, coordinates are generalized server-side to at least a 5 km
              privacy radius before storage. Raw GPS coordinates and raw IP addresses are not
              persisted.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-ink">4. Session Security & Data Export</h2>
            <p className="mt-2 text-muted-foreground">
              Authentication uses HttpOnly cookies rather than browser localStorage. You can export
              your account data at any time from your Pawgangs dashboard.
            </p>
          </div>
        </div>

        <div className="mt-12 border-t border-border pt-6 text-sm">
          <Link to="/sign-in" className="font-semibold text-ink underline underline-offset-4">
            &larr; Back to Sign in
          </Link>
        </div>
      </section>
    </SiteLayout>
  );
}
