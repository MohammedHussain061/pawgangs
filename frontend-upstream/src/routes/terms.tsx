import { createFileRoute } from "@tanstack/react-router";
import { SiteLayout } from "@/components/site/SiteLayout";

export const Route = createFileRoute("/terms")({
  head: () => ({
    meta: [
      { title: "Terms of Service — Pawgangs" },
      { name: "description", content: "Pawgangs Terms of Service and User Agreement." },
      { property: "og:title", content: "Terms of Service — Pawgangs" },
      { property: "og:description", content: "Pawgangs Terms of Service and User Agreement." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: TermsPage,
});

function TermsPage() {
  return (
    <SiteLayout>
      <div className="container-site py-16 lg:py-24">
        <div className="mx-auto max-w-3xl space-y-10">
          <header className="text-center">
            <h1 className="display-lg">Terms of Service</h1>
            <p className="mt-4 text-lg text-muted-foreground">Last updated: November 2026</p>
          </header>

          <section className="prose prose-invert max-w-none space-y-6">
            <p>Welcome to Pawgangs. By accessing or using our website, mobile applications, smart collar products, and related services (collectively, the "Service"), you agree to be bound by these Terms of Service ("Terms"). If you do not agree to these Terms, please do not use the Service.</p>

            <h2>1. Eligibility</h2>
            <p>You must be at least 18 years old to create an account and use the Service. By creating an account, you represent and warrant that you are at least 18 years of age and have the legal capacity to enter into these Terms.</p>

            <h2>2. Account Registration</h2>
            <p>To use certain features of the Service, you must register for an account. You agree to provide accurate, current, and complete information during registration and to keep your account information updated. You are responsible for maintaining the confidentiality of your account credentials and for all activities that occur under your account.</p>

            <h2>3. Smart Collars and Tags</h2>
            <p>Pawgangs smart collars include an NFC-enabled tag that allows finders to access your pet's profile when scanned. You are responsible for:</p>
            <ul>
              <li>Ensuring the collar fits your pet properly and is used safely</li>
              <li>Keeping your pet's profile information accurate and up to date</li>
              <li>Configuring privacy settings to control what information is visible to finders</li>
              <li>Understanding that the tag does not provide GPS tracking; it only shares information when actively scanned</li>
            </ul>

            <h2>4. Finder Recovery Service</h2>
            <p>When a finder scans your pet's tag, they may see the information you have chosen to share (such as your pet's name, your contact phone number, and any notes you've added). You acknowledge that:</p>
            <ul>
              <li>Information you mark as visible will be accessible to anyone who scans the tag</li>
              <li>Phone numbers and WhatsApp links you enable will be publicly displayed to finders</li>
              <li>Location sharing by finders is optional and generalized to a minimum 5 km radius for privacy</li>
              <li>We do not guarantee that a finder will scan the tag or contact you</li>
            </ul>

            <h2>5. Privacy and Data Protection</h2>
            <p>Your use of the Service is also governed by our Privacy Policy. We collect and process personal data in accordance with applicable data protection laws. You have the right to access, rectify, and delete your personal data, and to export your account data at any time.</p>

            <h2>6. WhatsApp Integration</h2>
            <p>The Service offers optional WhatsApp integration for finder contact and scan alerts. This feature requires a verified phone number and your explicit consent. WhatsApp is a third-party service with its own terms and privacy policy. We are not responsible for WhatsApp's data practices.</p>

            <h2>7. Intellectual Property</h2>
            <p>The Service, including all software, designs, trademarks, and content, is owned by or licensed to Pawgangs. You may not copy, modify, distribute, or create derivative works based on the Service without our written permission.</p>

            <h2>8. Disclaimers</h2>
            <p>The Service is provided "as is" and "as available" without warranties of any kind. We do not warrant that the Service will be uninterrupted, error-free, or that the tag will prevent pet loss. The Service is a recovery aid, not a guarantee of pet safety.</p>

            <h2>9. Limitation of Liability</h2>
            <p>To the maximum extent permitted by law, Pawgangs shall not be liable for any indirect, incidental, special, consequential, or punitive damages, or any loss of profits, data, or business opportunities arising from your use of the Service.</p>

            <h2>10. Termination</h2>
            <p>We may suspend or terminate your access to the Service at any time for violation of these Terms. You may delete your account at any time through the dashboard settings.</p>

            <h2>11. Governing Law</h2>
            <p>These Terms shall be governed by the laws of India, without regard to conflict of law principles. Any disputes shall be resolved in the courts of Bangalore, Karnataka.</p>

            <h2>12. Changes to Terms</h2>
            <p>We may update these Terms from time to time. We will notify you of material changes by email or through the Service. Your continued use after changes take effect constitutes acceptance of the new Terms.</p>

            <h2>13. Contact</h2>
            <p>If you have questions about these Terms, please contact us at legal@pawgangs.com.</p>
          </section>
        </div>
      </div>
    </SiteLayout>
  );
}