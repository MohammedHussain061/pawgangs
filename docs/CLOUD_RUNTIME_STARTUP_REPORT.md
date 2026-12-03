# Pawgangs Cloud Runtime Startup Report

**Project:** `D:\Furrever`
**Execution timestamp:** 2026-12-01T01:21:56.581+05:30
**Final verdict:** **STARTUP BLOCKED — safety or health check failed**

## Decision

Startup was stopped before setting launch variables or running any Docker/container command. The configured cloud worker automatically processes the notification outbox. That processing commits database state changes and can dispatch email, SMS, or WhatsApp messages. This conflicts with the instruction not to run database mutations or send notifications, and the outbox contents cannot be inspected under the current restrictions. Therefore neither the API nor worker was started.

## Pre-start inspection

Read-only inspection covered the Compose service command/entrypoint definitions, backend Dockerfile, API lifespan, standalone notification worker, and outbox processing function. No `.env.cloud` contents, connection strings, credentials, or certificate contents were inspected or printed.

- The API image command is Uvicorn ([Dockerfile](../backend/Dockerfile#L23)); its Docker health check requests `/health` (line 22). No Alembic or schema-creation command appears in that image command.
- The worker command in [compose.yaml](../compose.yaml#L57) is `python -m scripts.notification_worker`. [compose.cloud.yaml](../compose.cloud.yaml) does not replace that command, so the cloud worker inherits it.
- The API's in-process outbox loop is disabled by the base Compose environment (`ENABLE_IN_PROCESS_OUTBOX_WORKER=false`, [compose.yaml](../compose.yaml#L26)). This does not disable the separate worker.
- The standalone worker enters a repeated polling loop and calls `process_outbox_queue` ([notification_worker.py](../backend/scripts/notification_worker.py#L105)).
- The queue processor claims pending rows by setting status and lease fields, then commits ([services.py](../backend/app/modules/notifications/services.py#L332), lines 385–387). It can call email, SMS, and WhatsApp provider methods (lines 423–449) and commits outcomes (lines 454–482).

**Safety gate:** Automatic database mutation and possible notification dispatch are established from source. Since the pending outbox state is not available for inspection, it cannot be proven that startup would be side-effect-free. The instruction requires stopping in this case.

## Commands and checks

- Read-only source search (command/entrypoint and outbox paths):

  ```powershell
  rg -n -C 2 "CMD \[|command:|entrypoint:|process_outbox_queue|await db\.commit\(\)|send_scan_alert_(email|sms|whatsapp)|ENABLE_IN_PROCESS_OUTBOX_WORKER" D:\Furrever\backend\Dockerfile D:\Furrever\compose.yaml D:\Furrever\compose.cloud.yaml D:\Furrever\backend\scripts\notification_worker.py D:\Furrever\backend\app\modules\notifications\services.py D:\Furrever\backend\app\main.py
  ```

- Read-only migration/schema/seed search in application and worker startup source:

  ```powershell
  rg -n --glob "*.{py,sh,Dockerfile}" "alembic\s+upgrade|upgrade\s+head|metadata\.create_all|create_all\(|drop_all\(|seed|truncate|process_outbox_queue|notification_outbox|commit\(" D:\Furrever\backend\app D:\Furrever\backend\scripts D:\Furrever\backend\Dockerfile
  ```

- `docker compose ... up -d --no-deps api worker`: **not run**.
- `docker ps`, network inspection, merged runtime inspection, health requests, log inspection, tests, and variable setup: **skipped** after the safety gate.
- No migration, database operation, container lifecycle command, provider call, or external request was made.

## Runtime and local stack status

API/worker container names, status, health, ports, mounts, and network attachment were **not checked during this startup attempt** because startup was blocked before runtime checks. No cloud API or worker container was started or replaced by this task.

The previous pre-launch report recorded six healthy local containers and the `furrever_default` network. That is historical evidence only; no new `docker ps` or network inspection was performed in this attempt. No command in this attempt changed the local stack.

## Files and configuration

This task created only `docs/CLOUD_RUNTIME_STARTUP_REPORT.md`. Application source, Compose files, `.env.cloud`, databases, Redis data, uploads, and certificates were not modified. No commit or push was performed.

## Required next decision

Before attempting startup, separately authorize a safe way to ensure the worker cannot process or dispatch outbox events during the cloud startup, or explicitly authorize those side effects. Then re-run the safety review. This report does not authorize either service to start.
