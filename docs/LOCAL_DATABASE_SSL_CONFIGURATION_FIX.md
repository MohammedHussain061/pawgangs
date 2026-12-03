# Pawgangs — Local Database SSL Configuration Fix

**Working directory:** `D:\Furrever`  
**Date:** 2026-12-02

## 1. Root Cause

The local `furrever-api-1` and `furrever-worker-1` containers were crash-looping (`FileNotFoundError: [Errno 2] No such file or directory` at `ctx = ssl.create_default_context(cafile=effective_ca_file)` in [db.py](file:///D:/Furrever/backend/app/infrastructure/db.py#L53)).

Specifically:
1. Root `.env` contained cloud-specific PostgreSQL SSL settings (`DB_SSL_MODE=verify-full` and a Windows host path `DB_SSL_CA_FILE=D:\Data\pawgang-secretssupabase-ca.pem`).
2. [compose.yaml](file:///D:/Furrever/compose.yaml) already isolated `DATABASE_URL` from `.env` using `COMPOSE_DATABASE_URL` (defaulting to the local Docker network `db:5432` Postgres container), **but** passed `DB_SSL_MODE=${DB_SSL_MODE:-}` and `DB_SSL_CA_FILE=${DB_SSL_CA_FILE:-}` to both `api` and `worker`.
3. Docker Compose interpolated those variables from root `.env` into the local Linux containers, causing `prepare_asyncpg_connection()` in [db.py](file:///D:/Furrever/backend/app/infrastructure/db.py#L22-L70) to attempt loading a non-existent Windows host CA file path inside Linux containers against the unencrypted local `postgres:15-alpine` `db` service.

## 2. Files Inspected and Changed

### Inspected (Read-Only)
- [backend/app/infrastructure/db.py](file:///D:/Furrever/backend/app/infrastructure/db.py)
- [backend/app/core/config.py](file:///D:/Furrever/backend/app/core/config.py)
- [compose.cloud.yaml](file:///D:/Furrever/compose.cloud.yaml)
- Root `.env` (SSL key names only; unchanged)

### Modified
- [compose.yaml](file:///D:/Furrever/compose.yaml) (local Docker Compose only)

## 3. Exact Local-Only Configuration Correction

In [compose.yaml](file:///D:/Furrever/compose.yaml), updated both `api` (lines 20–21) and `worker` (lines 66–67) from:

```yaml
- DB_SSL_MODE=${DB_SSL_MODE:-}
- DB_SSL_CA_FILE=${DB_SSL_CA_FILE:-}
```

to:

```yaml
- DB_SSL_MODE=${COMPOSE_DB_SSL_MODE:-disable}
- DB_SSL_CA_FILE=${COMPOSE_DB_SSL_CA_FILE:-}
```

This keeps local Docker Compose SSL configuration strictly isolated from root `.env` cloud settings (matching the existing `COMPOSE_DATABASE_URL` isolation pattern), while allowing optional local override via `COMPOSE_DB_SSL_MODE` / `COMPOSE_DB_SSL_CA_FILE`.

## 4. Container Status

After recreating only `api` and `worker` (`docker compose -f compose.yaml up -d --no-deps api worker`):

| Container | Status |
|---|---|
| `furrever-api-1` | `Up 15 seconds (healthy)` |
| `furrever-worker-1` | `Up 15 seconds (healthy)` |
| `furrever-db-1` | `Up About an hour (healthy)` |
| `furrever-redis-1` | `Up About an hour (healthy)` |
| `furrever-minio-1` | `Up About an hour (healthy)` |
| `furrever-mailpit-1` | `Up About an hour (healthy)` |
| `pawgangs-cloud-api-1` | `Up About an hour (healthy)` |

Cloud worker was not started or modified.

## 5. Health & Readiness Results

- `GET http://localhost:8000/health`: `{"status":"ok"}`
- `GET http://localhost:8000/ready`: `{"status":"ready"}`

## 6. Cloud TLS Settings Confirmation

Verified via `docker inspect` that `pawgangs-cloud-api-1` and [compose.cloud.yaml](file:///D:/Furrever/compose.cloud.yaml) retain:
- `DB_SSL_MODE=verify-full`
- `DB_SSL_CA_FILE=/run/certs/supabase-root-ca.pem`
- Certificate bind mount (`${SUPABASE_CA_HOST_PATH}:/run/certs/supabase-root-ca.pem:ro`)

`.env.cloud`, [compose.cloud.yaml](file:///D:/Furrever/compose.cloud.yaml), certificates, database schemas, and volumes were not modified.

## 7. Remaining Issues

None for local API/worker startup. Note that root `.env` still holds `DB_SSL_MODE=verify-full` and `DB_SSL_CA_FILE=D:\Data\pawgang-secretssupabase-ca.pem` for host-side use, which no longer affects local Docker Compose containers due to `COMPOSE_DB_SSL_*` isolation.
