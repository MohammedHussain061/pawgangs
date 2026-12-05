# Pawgangs — Backend Database Performance & Integrity Audit

**Date:** 2026-12-05  
**Branch:** `auth-checkout`

---

## 1. Query Performance & Pagination
- **Pagination Bounds:** `list_pets`, `list_owner_scans`, `list_owner_notifications`, and `list_orders` all enforce bounded `limit` (`<= 100`) and non-negative `offset`.
- **N+1 Avoidance:** `list_owner_notifications` batches `NotificationOutbox` lookups via `scan_event_id.in_(scan_ids)` in a single query; `build_user_data_export` uses `selectinload` and batched queries.
- **Strict AND Filtering (`list_orders`):** Uses single `WHERE` clause list + identical filters for `count(*)` and `SELECT` queries.

## 2. SQLAlchemy Session Management & Connection Pooling
- **Remediation Implemented (Medium):** Replaced `async for session in get_db(): ... break` in `/metrics` and `/ready` (`app/main.py`) with `async with AsyncSessionLocal() as session:` for deterministic connection release.
- **Remediation Implemented (Low):** Added `pool_timeout=15` to PostgreSQL `create_async_engine` in `app/infrastructure/db.py` alongside existing `pool_size`, `max_overflow`, `pool_pre_ping`, and `pool_recycle`, plus Supabase PgBouncer `statement_cache_size=0` in `transaction` pool mode.

## 3. Transaction Integrity & Concurrency Locking
- Tag activation, pet-tag assignment, order creation (`with_for_update`), payment verification (`with_for_update`), and webhook processing (`with_for_update` on `Payment` then `Order`) use consistent lock ordering and transactional boundaries.
- Outbox worker (`process_outbox_queue`) claims rows in a short commit with `WITH FOR UPDATE SKIP LOCKED` before acquiring per-owner `FOR SHARE` locks, preventing AB-BA deadlocks with account deactivation.

## 4. Recommended Future Schema/Index Improvements (No Migrations Executed)
1. **Partial index on `notification_outbox`:** `(status, next_attempt_at) WHERE status IN ('pending', 'processing')` to keep outbox worker polling O(pending) as historical `sent`/`failed` rows grow.
2. **Composite index on `orders`:** `(user_id, created_at DESC)` and `(user_id, order_status, payment_status)` to accelerate filtered My Orders queries at scale.
3. **Database-level `check_constraint` on `scan_events`:** `uncertainty_radius_meters IS NULL OR uncertainty_radius_meters >= 5000` as defense-in-depth behind `geospatial.py`.
