# Pawgangs — Backend Worker & Redis Reliability Audit

**Date:** 2026-12-05  
**Branch:** `auth-checkout`

---

## 1. Redis Architecture (`app/infrastructure/redis.py` & `rate_limiter.py`)
- Configured with `socket_timeout=5.0`, `socket_connect_timeout=5.0`, `health_check_interval=30`, and `retry_on_timeout=True`.
- Rate limiting uses atomic Lua scripts (`RATE_LIMIT_LUA`, `COOLDOWN_LUA`) with bounded TTLs and fail-closed `HTTP 503` on Redis outage.
- **Remediation Implemented (Low):** Updated `app/main.py` shutdown to call `await redis_client.aclose()` (replacing deprecated `close()`).

## 2. Outbox Worker Reliability (`scripts/notification_worker.py` & `notifications/services.py`)
- **Transactional Outbox:** `create_scan_notification_and_outbox` persists in-app notifications and outbox rows in the same DB transaction as `ScanEvent`, with a 2-minute per-tag external flood throttle.
- **Claim Lease & Crash Recovery:** `process_outbox_queue` uses `WITH FOR UPDATE SKIP LOCKED` and sets `status = 'processing'` with `next_attempt_at = now + 120s` (`PROCESSING_LEASE_SECONDS`). If a worker crashes mid-dispatch, stalled `processing` tasks are automatically reclaimed once the 120s lease expires.
- **Exponential Backoff & Max Attempts:** `_handle_failure` retries up to `max_attempts=5` with `30s * 2^(attempts-1)` backoff before marking `status = 'failed'`.
- **Graceful Shutdown & Health:** `notification_worker.py` handles `SIGINT`/`SIGTERM`, waits up to `WORKER_SHUTDOWN_TIMEOUT` (`30s`) for in-flight tasks, writes a heartbeat file verified by `check_worker_health()`, and disposes DB/Redis pools cleanly.
- **Channel Readiness:** `scan_alert_whatsapp` routing is already wired for `WhatsAppProvider` without enabling external Meta/Twilio calls in this task.

## 3. Remaining Worker Recommendations
- Add a dead-letter / alerting threshold check when `notification_outbox` `failed` count exceeds a configured threshold.
- Consider jitter on exponential backoff (`30s * 2^(attempts-1) + random_jitter`) to avoid thundering-herd retries if an upstream provider recovers after an outage.
