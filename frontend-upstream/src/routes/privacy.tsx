import { createFileRoute } from "@tanstack/react-router";
import { SiteLayout } from "@/components/site/SiteLayout";

export const Route = createFileRoute("/privacy")({
  head: () => ({
    meta: [
      { title: "Privacy Policy — Pawgangs" },
      { name: "description", content: "Pawgangs Privacy Policy - how we collect, use, and protect your data." },
      { property: "og:title", content: "Privacy Policy — Pawgangs" },
      { property: "og:description", content: "Pawgangs Privacy Policy - how we collect, use, and protect your data." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: PrivacyPage,
});

function PrivacyPage() {
  return (
    <SiteLayout>
      <div className="container-site py-16 lg:py-24">
        <div className="mx-auto max-w-3xl space-y-10">
          <header className="text-center">
            <h1 className="display-lg">Privacy Policy</h1>
            <p className="mt-4 text-lg text-muted-foreground">Last updated: November 2026</p>
          </header>

          <section className="prose prose-invert max-w-none space-y-6">
            <p>Pawgangs ("we", "our", "us") is committed to protecting your privacy. This Privacy Policy explains how we collect, use, disclose, and safeguard your information when you use our website, mobile applications, smart collar products, and related services (the "Service").</p>

            <h2>1. Information We Collect</h2>
            <h3>Account Information</h3>
            <p>When you create an account, we collect your name, email address, password (hashed using Argon2id), and optional phone number for WhatsApp verification.</p>

            <h3>Pet Profiles</h3>
            <p>You may provide information about your pets including names, species, breeds, ages, medical information, care instructions, temperament notes, and photos. You control which of this information is visible to finders who scan your pet's tag.</p>

            <h3>Tag and Scan Data</h3>
            <p>When a finder scans your pet's tag, we record the scan event including timestamp, the tag serial, and optional approximate location (if the finder consents). Location data is generalized to a minimum 5 km radius server-side; raw GPS coordinates are never stored.</p>

            <h3>Communication Data</h3>
            <p>If you enable WhatsApp integration, we store your verified phone number and WhatsApp Business API credentials. We do not read or store the content of WhatsApp messages between you and finders.</p>

            <h3>Usage and Device Data</h3>
            <p>We automatically collect standard web analytics data including IP address, browser type, device information, and pages visited. This data is used for security, fraud prevention, and service improvement.</p>

            <h2>2. How We Use Your Information</h2>
            <ul>
              <li>To provide and maintain the Service, including pet profiles and tag scanning</li>
              <li>To authenticate you and secure your account</li>
              <li>To send account-related emails (verification, password reset, security alerts)</li>
              <li>To enable the finder recovery service when your pet's tag is scanned</li>
              <li>To send WhatsApp scan alerts (only with your explicit consent)</li>
              <li>To improve the Service and develop new features</li>
              <li>To comply with legal obligations and enforce our Terms</li>
            </ul>

            <h2>3. Information Sharing</h2>
            <h3>With Finders (Public Profile)</h3>
            <p>When a finder scans your pet's tag, they see only the information you have explicitly chosen to share via your privacy settings. This may include: pet name, species, breed, your phone number, WhatsApp link, and any notes you've marked as visible. Medical and care information is private by default.</p>

            <h3>With Service Providers</h3>
            <p>We share data with trusted third-party providers who perform services on our behalf:</p>
            <ul>
              <li>Cloudflare (hosting, CDN, Workers)</li>
              <li>Database and backend infrastructure providers</li>
              <li>Email delivery service (for verification and password reset)</li>
              <li>WhatsApp Business API provider (for optional alerts)</li>
            </ul>
            <p>These providers are contractually bound to protect your data and use it only for the specified purposes.</p>

            <h3>Legal Requirements</h3>
            <p>We may disclose your information if required by law, regulation, or valid legal process, or to protect our rights, safety, or the safety of others.</p>

            <h2>4. Data Security</h2>
            <ul>
              <li>Passwords are hashed using Argon2id (memory-hard, resistant to GPU attacks)</li>
              <li>Authentication uses HttpOnly, Secure, SameSite cookies; no tokens in localStorage</li>
              <li>JWT access tokens are short-lived (15 min); refresh tokens rotate on each use with reuse detection</li>
              <li>All API communication uses HTTPS/TLS</li>
              <li>Rate limiting and abuse detection on all authentication endpoints</li>
              <li>Account enumeration resistance: generic responses for forgot password, reset, and verification</li>
            </ul>

            <h2>5. Data Retention</h2>
            <ul>
              <li>Account data: retained while your account is active</li>
              <li>Pet profiles: retained while associated with your account</li>
              <li>Scan events: retained for 2 years for recovery history</li>
              <li>Authentication logs: retained for 90 days for security auditing</li>
              <li>Deleted account data: purged within 30 days of deletion request</li>
            </ul>

            <h2>6. Your Rights</h2>
            <p>You have the following rights regarding your personal data:</p>
            <ul>
              <li><strong>Access:</strong> Request a copy of your data via the dashboard export feature</li>
              <li><strong>Rectification:</strong> Update your information at any time in the dashboard</li>
              <li><strong>Erasure:</strong> Delete your account and all associated data from settings</li>
              <li><strong>Portability:</strong> Export your data in JSON format</li>
              <li><strong>Restriction:</strong> Disable WhatsApp alerts and finder contact at any time</li>
              <li><strong>Objection:</strong> Opt out of non-essential communications</li>
            </ul>

            <h2>7. Cookies and Tracking</h2>
            <p>We use essential cookies for authentication and session management. These are HttpOnly and cannot be accessed by JavaScript. We do not use third-party advertising or analytics cookies. You can manage cookie preferences through your browser settings, but disabling essential cookies will break authentication.</p>

            <h2>8. Children's Privacy</h2>
            <p>The Service is not directed to children under 18. We do not knowingly collect personal information from children under 18. If you believe a child has provided us with personal information, please contact us to have it removed.</p>

            <h2>9. International Transfers</h2>
            <p>Our infrastructure is hosted in India and selected global regions via Cloudflare. By using the Service, you consent to the transfer of your data to these locations, which may have different data protection laws than your country of residence.</p>

            <h2>10. Changes to This Policy</h2>
            <p>We may update this Privacy Policy from time to time. We will notify you of material changes by email or through the Service. The "Last updated" date at the top indicates the most recent revision.</p>

            <h2>11. Contact</h2>
            <p>If you have questions about this Privacy Policy or your data, please contact us at privacy@pawgangs.com or use the data export feature in your dashboard to review what we hold.</p>
          </section>
        </div>
      </div>
    </SiteLayout>
  );
}