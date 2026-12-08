# Pawgangs — Gmail SMTP Staging & Local Testing Guide

**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

---

## 1. How Gmail SMTP Works in Cloud Staging (`ENVIRONMENT=staging`)
- `compose.cloud.yaml` requires an explicit `ENVIRONMENT` (`staging` or `production`) and forwards `EMAIL_PROVIDER=smtp`, `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USE_TLS=true`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, and `SMTP_FROM_NAME` to both `api` and `worker`.
- In `ENVIRONMENT=staging`:
  - Domainless local URLs are allowed: `FRONTEND_BASE_URL=http://localhost:8080`, `CORS_ALLOWED_ORIGINS=["http://localhost:8080"]`, `ALLOWED_HOSTS=["localhost","127.0.0.1"]`.
  - Mailpit, localhost SMTP, and dev sinks (`logging`, `in_memory`) are still **blocked**.
  - Non-dev `JWT_SIGNING_KEY`, `RATE_LIMIT_HMAC_KEY`, `OTP_HMAC_KEY`, authenticated cloud Redis (`CLOUD_REDIS_PASSWORD`), and external Supabase with `DB_SSL_MODE=verify-full` are still **required** (fail-closed at API and worker startup).
  - Twilio WhatsApp and Google Maps production keys remain optional in staging, while `ENVIRONMENT=production` still requires HTTPS public domains and all production integrations.

### Required `.env.cloud` Keys for Domainless Cloud Staging
```dotenv
ENVIRONMENT=staging
CLOUD_REDIS_PASSWORD=<strong-random-redis-password>
JWT_SIGNING_KEY=<at-least-32-chars-non-dev>
RATE_LIMIT_HMAC_KEY=<at-least-16-chars-non-dev>
OTP_HMAC_KEY=<at-least-16-chars-non-dev>
# Existing Supabase, CLOUD_UPLOADS_HOST_PATH, and Gmail SMTP keys remain unchanged:
# EMAIL_PROVIDER=smtp
# SMTP_HOST=smtp.gmail.com
# SMTP_PORT=587
# SMTP_USE_TLS=true
# SMTP_USERNAME=pawgangs4@gmail.com
# SMTP_PASSWORD=<16-char Gmail App Password>
# SMTP_FROM_EMAIL=pawgangs4@gmail.com
# SMTP_FROM_NAME=Pawgangs
```

---

## 2. How to Enable Gmail SMTP Locally (`compose.yaml` + `.env`)
Local development defaults to Mailpit (`SMTP_HOST=mailpit`, `SMTP_PORT=1025`). To opt in to Gmail SMTP locally without a public domain:
1. Ensure your Google account (`pawgangs4@gmail.com`) has 2-Step Verification enabled and generate a 16-character **Gmail App Password**.
2. Set in `.env`:
   ```dotenv
   EMAIL_PROVIDER=smtp
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USE_TLS=true
   SMTP_USERNAME=pawgangs4@gmail.com
   SMTP_PASSWORD=<your-16-char-gmail-app-password>
   SMTP_FROM_EMAIL=pawgangs4@gmail.com
   SMTP_FROM_NAME=Pawgangs
   FRONTEND_BASE_URL=http://localhost:8080
   ```
3. To switch back to local Mailpit (`http://localhost:8025`), change `.env` back to:
   ```dotenv
   EMAIL_PROVIDER=smtp
   SMTP_HOST=mailpit
   SMTP_PORT=1025
   SMTP_USE_TLS=false
   SMTP_USERNAME=
   SMTP_PASSWORD=
   SMTP_FROM_EMAIL=noreply@pawgangs.local
   ```

---

## 3. Domainless URLs & Why External Recipients Cannot Use Localhost Reset Links
- **Frontend UI:** `http://localhost:8080`
- **Cloud Staging API:** `http://localhost:8001` (local dev API: `http://localhost:8000`)
- Because `FRONTEND_BASE_URL=http://localhost:8080`, password-reset and verification links in emails point to `http://localhost:8080/sign-in?...`. Those links **only work on the same machine** running the frontend dev server; external recipients on other devices cannot resolve `localhost:8080`.
- `ENVIRONMENT=production` continues to reject `http://` and `localhost` `FRONTEND_BASE_URL` values at startup.

---

## 4. Manual Email Smoke Test (Explicitly Initiated Only)
After `.env.cloud` is updated and the stack is explicitly started, trigger **one** password-reset request for a real controlled test mailbox:
```powershell
Invoke-RestMethod -Method Post -Uri "http://localhost:8001/api/v1/auth/password/forgot" `
  -ContentType "application/json" `
  -Body '{"email":"<your-real-test-gmail>"}'
```
Then check `docker compose -p pawgangs-cloud logs --tail=20 api` for `Password reset completed ... accepted=True` and verify actual inbox arrival in Gmail (do not treat SMTP acceptance alone as inbox delivery).
