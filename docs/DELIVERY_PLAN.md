# Furever Backend Delivery Plan

## Deployment Target
- **Region**: India (preferred; legal residency requirement OPEN)
- **Hosting**: Single DigitalOcean VPS (Bangalore preferred) running Docker Compose (API, PostgreSQL, Redis, reverse proxy), behind Cloudflare
- **Object Storage**: MinIO for dev; Backblaze B2, Cloudflare R2, DigitalOcean Spaces for prod (verify pricing)

**Production S3-Compatible Options**
- **Backblaze B2**: US$0.02/GB (storage) + egress fees
- **Cloudflare R2**: US$0.015/GB (storage) + egress fees
- **DigitalOcean Spaces**: US$0.02/GB (storage) + egress fees
- **Managed Services (Upgrade Options)**: PostgreSQL/Redis (e.g., AWS RDS/ElastiCache India region)

**Cost Estimate (ESTIMATED)**: US$15-20/month (~INR 1,400-1,800)
- VPS 2GB Bangalore: budgetary estimate only; verify current DigitalOcean price, taxes and billing terms before client approval
- Weekly backups: US$2.40/month (ESTIMATED, from backup SaaS)
- Object storage & offsite backups: Free tier (ESTIMATED, limits to verify)
- Cloudflare: Free

**Single-Server Risk**: Loss of the VPS node causes downtime; managed services would mitigate this risk.



## Security Infrastructure
- **Bot verification**: Cloudflare Turnstile on finder validation. Turnstile is not a WAF; any Cloudflare WAF/edge rules are a separate control and must be configured separately.
- **Rate Limiting**: Redis enforces application per-IP/device/account limits and fails closed for finder validation when unavailable; optional Cloudflare edge rate/WAF rules are additional controls, not replacements.
- **TLS**: HTTPS from client to Cloudflare and TLS from Cloudflare to origin; configure Cloudflare SSL/TLS mode to Full (strict) with a valid origin certificate. Do not rely on edge-only TLS.
- **CORS**: Strict origin restrictions
- **Headers**: Security headers via Cloudflare

## Lost-Mode Behavior (DECIDED)
- When pet marked "lost":
  - Public profile shows "Lost - Contact owner"
  - Finder sees enhanced urgency message
  - Owner's verified primary phone number and WhatsApp contact are displayed to finders on the validated recovery profile; owner is informed of this public visibility before activation
  - Browser location sharing is optional and requires explicit consent; owner notification still occurs if location is declined
  - Owner receives immediate notification on any scan

## IP Fallback Decision
- **Status**: DISABLED (DECIDED)
- **Reason**: Privacy-first approach; only GPS location with explicit consent
- **Future**: Any change requires explicit product, privacy and legal approval; do not add an enablement flag in the MVP

## Personal-Data Retention Policy
- **Scans/Notifications**: 12 months retention (PROPOSED, LEGAL-PENDING)
- **Owner Deletion**: Anytime via account deletion or scan history
- **Automated Cleanup**: Do not enable automatic expiry or schedule a cleanup job until the retention period and deletion rules are legally confirmed and approved.
- **Legal Basis**: DPDP Act (India); GDPR applies only if EU users are targeted (OPEN)
- **Backup schedule**: Nightly pg_dump, weekly VPS snapshots (7-14 days), offsite copy. This is backup retention, not personal-data retention.
- **Restore**: Monthly drill documented, recovery steps written

## Backup & Recovery
- **Frequency**: Nightly pg_dump, weekly VPS snapshots
- **Retention**: 7-14 days, offsite copy
- **Testing**: Monthly restore drill documented in runbook
- **PITR**: Optional later upgrade (not MVP)

## Monitoring & Alerting
- **Uptime**: UptimeRobot/Pingdom checks every 5 minutes
- **Errors**: Sentry for application exceptions
- **Performance**: Prometheus/Grafana dashboards
- **Security**: Cloudflare security events

## Release Process
- Deploy the approved application version to the single VPS.
- Take a verified backup before production database migrations.
- Prefer backward-compatible migrations; do not assume every database migration can be safely rolled back.
- Run health checks and a focused smoke test after deployment.
- If the application release fails, roll back the application version and use the documented database recovery procedure where necessary.
- Record the deployed version, migration status and any incident.

*Updated for India hosting, lost-mode, IP-fallback-disabled, retention decisions*

## Contact Verification and Account Linking
- Primary phone is verified by SMS OTP before tag activation.
- WhatsApp may use the verified primary phone after explicit owner confirmation that it is WhatsApp-enabled; a different WhatsApp number requires its own OTP.
- SMS/email delivery provider, sender registration, pricing and any recurring charges require client approval. Implement provider-neutral adapters until approved.
- OAuth account linking requires an authenticated existing account, fresh re-authentication where appropriate, and explicit user confirmation. A provider verified-email claim alone is insufficient.

## Cost and Vendor Approval
All provider, storage, email/SMS, monitoring, backup and tax figures are planning assumptions until checked against current vendor pricing and approved by the client. Do not provision paid services or incur recurring charges without written approval. Turnstile, WAF, TLS and rate limiting are separate controls with separate configuration responsibilities.
