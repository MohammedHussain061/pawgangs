import { createFileRoute, Link } from "@tanstack/react-router";
import { SiteLayout } from "@/components/site/SiteLayout";

export const Route = createFileRoute("/terms")({
  head: () => ({
    meta: [
      { title: "Terms of Service — Pawgangs" },
      {
        name: "description",
        content: "Terms of Service for using Pawgangs smart NFC pet tags and owner recovery tools.",
      },
    ],
  }),
  component: TermsPage,
});

function TermsPage() {
  return (
    <SiteLayout>
      <section className="container-site max-w-3xl py-16 lg:py-24">
        <span className="eyebrow">Legal</span>
        <h1 className="display-lg mt-3">Terms of Service</h1>
        <p className="mt-4 text-sm text-muted-foreground">Effective version: v1.0 · Pawgangs.com</p>

        <div className="mt-10 space-y-8 text-[15px] leading-relaxed text-foreground">
          <div>
            <h2 className="text-xl font-bold text-ink">1. Eligibility & Account Responsibility</h2>
            <p className="mt-2 text-muted-foreground">
              You must be at least 18 years old to create a Pawgangs account. You are responsible
              for keeping your login credentials, pet profile details, and verified recovery phone
              number accurate and up to date.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-ink">2. Smart Tag Recovery Service</h2>
            <p className="mt-2 text-muted-foreground">
              Pawgangs provides NFC/collar-ID pet identification and owner scan alerts. Pawgangs is
              not a continuous GPS tracker and does not guarantee pet recovery. When you claim a
              tag, you explicitly acknowledge that your verified primary phone and WhatsApp contact
              link will be shown to finders who scan your tag.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-ink">3. Acceptable Use</h2>
            <p className="mt-2 text-muted-foreground">
              You agree not to misuse finder lookup endpoints, enumerate tag serials, upload
              unlawful media, or submit false lost-pet alerts. Abuse may result in rate limiting or
              account suspension.
            </p>
          </div>

          <div>
            <h2 className="text-xl font-bold text-ink">4. Storefront & Online Ordering</h2>
            <p className="mt-2 text-muted-foreground">
              Online checkout and payment processing are currently disabled while payment gateway
              integration is completed. No charges are processed through the website at this time.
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
