# Pawgangs Cloud Pre-Launch Verification Report

**Project:** `D:\Furrever`
**Execution timestamp:** 2026-12-01T01:18:57.927+05:30
**Status:** Process-scoped Compose revalidation passed with both host-path variables set to the intended paths. The values were set only in the verification PowerShell process and do not persist into the user's interactive launch process. No cloud services were started.

## Safety scope

No containers were started, stopped, recreated, or removed. No Supabase, database, Redis, SMTP, payment, WhatsApp, or other external provider connection was made. No migrations, SQL statements, or data operations were run. No project code was changed. No environment files or certificates were edited, and no secret values or certificate contents were printed. `pre-restructure-changes.patch` was not opened or read.

The Compose configuration was parsed locally only. The resolved JSON was held in memory and summarized using non-secret allowlisted checks.

## Isolated storage tests

Only the five requested test node IDs were run. The command used `--noconftest`, disabled plugin autoload, explicitly loaded `pytest_asyncio.plugin`, set `LOCAL_STORAGE_DIR` to a unique temporary directory, and used unreachable loopback database and Redis URLs with `DB_SSL_MODE=disable` and an empty CA setting. This bypassed the repository autouse fixtures that flush Redis and connect to/truncate the test database. The test-stage temporary storage directory was removed after execution.

| Test | Result |
|---|---|
| `test_default_storage_provider_uses_resolved_local_storage_dir` | Passed |
| `test_local_storage_dir_uses_project_root_when_data_exists` | Passed |
| `test_local_storage_dir_uses_backend_fallback_when_project_data_is_absent` | Passed |
| `test_local_storage_dir_preserves_absolute_custom_path` | Passed |
| `test_local_storage_provider_rejects_path_traversal` | Passed |

**Result: 5 passed, 0 failed, 0 skipped (2.14s).** No database or Redis connections were made. The previously reported isolated upload/serve test result (`1 passed`) is historical and was not rerun in this task.

## Cloud launch prerequisites

| Check | Result |
|---|---|
| `D:\Furrever\.env.cloud` exists | Passed |
| `.env.cloud` is Git-ignored | Passed |
| Requested certificate `D:\Data\pawgang-secrets\prod-ca-2021.crt` exists | Passed |
| Requested certificate can be opened read-only | Passed; contents were not read |
| `D:\Data\pawgang-cloud-uploads` exists | Passed |
| Cloud upload path is distinct from local `D:\Furrever\data\uploads` | Passed |
| Unique upload-directory probe could be created and verified | Passed |
| Probe file was deleted | Passed |

The upload probe used a unique temporary filename, verified only the probe bytes, and deleted only that probe.

The verification process set and checked both `CLOUD_UPLOADS_HOST_PATH=D:\Data\pawgang-cloud-uploads` and `SUPABASE_CA_HOST_PATH=D:\Data\pawgang-secrets\prod-ca-2021.crt`. The variables matched the intended paths, and both host paths were confirmed to exist and be readable. These assignments applied only to the PowerShell process running the validation; they did not alter or persist into the user's interactive PowerShell/Kiro launch process. Set both variables in that actual launch process before any separately authorized startup.

## Merged Compose validation

`docker compose -p pawgangs-cloud --env-file .env.cloud -f compose.yaml -f compose.cloud.yaml config --quiet` **passed** with the required upload-path variable set in the same verification process. The merged JSON was parsed without printing resolved secrets.

| Merged setting | Result |
|---|---|
| API published only on `127.0.0.1:8001:8000` | Passed |
| Worker has no published ports | Passed |
| API and worker have zero startup dependencies | Passed |
| Both use the external `furrever_default` network | Passed; Compose network key `furrever-local` maps to the external network |
| Both use Redis logical database 1 | Passed |
| Both use the existing Mailpit endpoint | Passed |
| API storage directory is `/app/data/cloud-uploads` | Passed |
| API mounts only the CA and cloud upload directories | Passed |
| Worker mounts only the CA | Passed |
| Inherited `/app/data/uploads` mount is absent | Passed |
| `DB_SSL_MODE=verify-full` and container CA path `/run/certs/supabase-root-ca.pem` | Passed for API and worker |
| CA bind mounts are read-only | Passed |
| Session pool mode, pool size 3, max overflow 2 | Passed for API and worker |
| Database URL configuration present | Passed; values suppressed |
| API cloud-upload bind source matches the requested host directory | Passed |
| API and worker CA host sources both resolve to the requested certificate | Passed |

The earlier pre-launch check found an unresolved CA host source because the verification process did not provide the intended value. In this revalidation, both API and worker CA source paths resolved to the requested readable certificate; both mounts were read-only and retained the container CA path `/run/certs/supabase-root-ca.pem` with `verify-full` TLS. No environment file was changed.

An initial attempt to produce the sanitized Compose summary had a PowerShell parser error before running its checks. The corrected command subsequently passed the quiet validation and all listed non-secret Compose checks. No database URL or other resolved secret was printed.

## Local stack and network preservation

Read-only `docker ps` showed these six `furrever` containers, each `Up` and `(healthy)`:

- `furrever-api-1`
- `furrever-worker-1`
- `furrever-mailpit-1`
- `furrever-db-1`
- `furrever-redis-1`
- `furrever-minio-1`

No running container had the `pawgangs-cloud` Compose project label or name prefix. The `furrever_default` bridge network exists and has six attached containers. No container lifecycle command was used.

`git diff --check` passed; Git emitted only LF-to-CRLF working-copy warnings. `compose.yaml` has no diff and remains unchanged.

## Git working tree

`git status --short` at 2026-12-01T01:18:57.927+05:30 reported:

```text
 M backend/app/core/config.py
 M backend/app/main.py
 M backend/app/modules/storage/provider.py
 M backend/tests/unit/test_upload_authorization.py
 M backend/tests/unit/test_wave4_storage_and_pagination.py
?? .agents/
?? .github/skills/
?? .kiro/
?? compose.cloud.yaml
?? docs/CLOUD_PRELAUNCH_VERIFICATION_REPORT.md
?? docs/CLOUD_STORAGE_ISOLATION_IMPLEMENTATION_REPORT.md
?? pre-restructure-changes.patch
?? skills-lock.json
```

These are the worktree entries observed before this report update; no listed source, test, Compose, or environment file was changed by this task. The excluded patch was not inspected. This task updated only this report. `.env.cloud` remains ignored and did not appear in status.

## Verification classification and limitations

- **Verified by execution:** five isolated storage tests; Compose `config --quiet`; sanitized merged-config checks; both host environment variables and their paths; requested certificate and upload directory existence/readability checks; temporary upload probe; local container and network state; Git diff check; unchanged `compose.yaml`.
- **Previously verified:** the isolated default-provider upload/serve test passed once in the preceding task. It was not rerun here.
- **Not tested:** Supabase connectivity, certificate handshake/hostname verification against a live database, API or worker startup, migrations, production readiness, or provider behavior.
- **Process limitation:** Both variables were set and verified in the Compose-validation PowerShell process only; they are not persisted to the user's interactive launch environment.

## Actions requiring separate approval

1. Set `SUPABASE_CA_HOST_PATH=D:\Data\pawgang-secrets\prod-ca-2021.crt` and `CLOUD_UPLOADS_HOST_PATH=D:\Data\pawgang-cloud-uploads` in the actual cloud launch process; rerun Compose-only validation there if desired.
2. Separately authorize any cloud API/worker startup or Supabase connectivity test. No startup or connectivity is authorized or verified by this report.
