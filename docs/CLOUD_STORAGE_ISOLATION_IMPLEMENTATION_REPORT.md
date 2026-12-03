# Cloud Storage Isolation Implementation Report

## Status

Implemented source and Compose changes. Compose configuration validation passed. The full focused test files remain unrun; the isolated default-provider upload/serve test passed with the shared fixtures disabled. This report does not certify production readiness.

## Root cause

`LocalStorageProvider` previously initialized with its own relative `data/uploads` default, independent of `LOCAL_STORAGE_DIR`. The `/uploads` handler separately resolved `LOCAL_STORAGE_DIR` using the project-root `data` directory check and backend fallback. Depending on the process working directory and directory layout, the provider could write files somewhere other than the directory the API served.

The base Compose API also mounts `./data/uploads` at `/app/data/uploads`. Merely adding the CA mount in the cloud override did not remove that inherited mount, so a separate cloud API could share local uploads.

## Files changed

- `backend/app/core/config.py`
  - Added `resolve_local_storage_dir(path)`.
  - It preserves the former `/uploads` behavior: absolute paths remain unchanged; relative paths resolve under the project root when `ROOT_DIR/data` exists, otherwise under the backend directory.
- `backend/app/modules/storage/provider.py`
  - Initializes the default local provider using the shared resolver and `settings.LOCAL_STORAGE_DIR`.
  - Object-key validation and path-containment checks were not changed. S3 remains unselected and unmodified.
- `backend/app/main.py`
  - Uses the same resolver for `uploads_dir`; existing file-serving authorization and traversal checks remain unchanged.
- `compose.cloud.yaml`
  - Configures the API upload directory as `/app/data/cloud-uploads`.
  - Replaces the API volume list with the CA mount and a separate required `CLOUD_UPLOADS_HOST_PATH` bind mount. The inherited `/app/data/uploads` mount is absent.
  - Connects API and worker to the external `furrever_default` network, uses Redis database 1 and Mailpit, clears their local-service dependencies, and publishes only the API port on loopback `8001`.
  - Retains the existing Supabase URL interpolation, verified TLS settings, CA destination, and pool settings. The worker retains only its CA mount and has no upload mount.
- `backend/tests/unit/test_wave4_storage_and_pagination.py`
  - Added resolver tests for the root-data path, backend fallback, absolute custom path, default-provider configuration, and provider traversal rejection.
- `backend/tests/unit/test_upload_authorization.py`
  - The temporary-directory integration test uses the configured default `LocalStorageProvider` to write a public image and verifies the `/uploads` route serves the same bytes. The existing route traversal test remains.
- `docs/CLOUD_STORAGE_ISOLATION_IMPLEMENTATION_REPORT.md`
  - Added this report.

`compose.yaml` was not modified. No environment file contents were manually inspected or displayed; `.env.cloud` was consumed only by Compose configuration validation. No environment files, existing uploads, databases, Redis data, or MinIO data were changed.

## Tests and static checks

Added tests:

- `test_default_storage_provider_uses_resolved_local_storage_dir`
- `test_local_storage_dir_uses_project_root_when_data_exists`
- `test_local_storage_dir_uses_backend_fallback_when_project_data_is_absent`
- `test_local_storage_dir_preserves_absolute_custom_path`
- `test_local_storage_provider_rejects_path_traversal`
- `test_configured_default_provider_upload_is_served_by_upload_route`

The existing `test_path_traversal_forbidden` remains in place.

The full test files were not run because their shared fixtures can reach Redis, connect to/truncate a database, and write fixed paths under the configured upload directory. The new integration test was run separately with `--noconftest`, plugin autoload disabled, only `pytest-asyncio` enabled, dummy loopback database/Redis URLs, and `LOCAL_STORAGE_DIR` set to a unique temporary directory that was removed after the run. The test itself overrides the route's DB dependency and writes only beneath `tmp_path`.

**Result: 1 passed.** The first isolated invocation stopped during collection because the configured TLS CA file was unavailable. The passing invocation explicitly disabled DB TLS for the dummy, unreachable loopback URL and supplied an empty CA setting; it did not connect to a database or Redis. No other test was run.

Pylance diagnostics were checked on the modified Python files. It reported unresolved third-party imports (`pydantic`, `pydantic_settings`, `fastapi`, `sqlalchemy`, `starlette`, `redis`, `pytest`, and `httpx`) in the selected editor environment, plus existing unused-symbol warnings. It reported no new unresolved project symbols for the changes. `git diff --check` reported no whitespace errors; Git emitted only its existing LF-to-CRLF working-copy warnings.

## Compose validation

- Docker Compose reported version `v5.7.0`.
- `docker compose -p pawgangs-cloud --env-file .env.cloud -f compose.yaml -f compose.cloud.yaml config --quiet` passed.
- The merged configuration was also parsed and only an allowlisted, non-secret summary was emitted. The actual database URL and host certificate path were not displayed.
- Confirmed merged settings:
  - API and worker have a database URL configured, `verify-full` TLS, session pool mode, pool size 3, and overflow 2.
  - API storage path is `/app/data/cloud-uploads`.
  - API and worker use `redis://redis:6379/1` and `mailpit:1025`.
  - API mount targets are only `/run/certs/supabase-root-ca.pem` and `/app/data/cloud-uploads`; `/app/data/uploads` is absent.
  - Worker mount target is only `/run/certs/supabase-root-ca.pem`.
  - API and worker dependency counts are both zero.
  - API publishes `127.0.0.1:8001:8000`; worker publishes no ports.
  - Both services attach to external network `furrever_default`.

For validation only, `CLOUD_UPLOADS_HOST_PATH` was supplied as a temporary process environment value; no directory was created. `.env.cloud` was passed to Compose but its contents were not displayed or inspected. This validation therefore does **not** establish that the real launch environment provides `CLOUD_UPLOADS_HOST_PATH`. Set it to a distinct persistent host directory before launching.

Recommended persistent host directory: `D:\Data\pawgang-cloud-uploads`. Before starting the cloud stack, set `CLOUD_UPLOADS_HOST_PATH` in the cloud launch process or its environment, for example in PowerShell:

```powershell
$env:CLOUD_UPLOADS_HOST_PATH = 'D:\Data\pawgang-cloud-uploads'
```

This setting is not currently verified in the launch environment. Do not point it at the existing local uploads directory. No secrets belong in the report.

## Isolation and limitations

The cloud API no longer inherits the local uploads mount. Its upload bind mount targets `/app/data/cloud-uploads`, separate from the local API’s `/app/data/uploads`. The Compose override removes `db`, `redis`, and `minio` dependencies, so `up api worker` will not start duplicate local infrastructure. Redis database 1 and Mailpit are reached over the verified external network.

The host-side value and permissions for `CLOUD_UPLOADS_HOST_PATH` were not verified. Ensure it names a distinct directory, not the existing local uploads directory, and that the API container can write to it. No containers were started, and no external provider, database, or external service was contacted. The isolated test exercised only the local filesystem provider against `tmp_path`.

## Rollback

Review and revert only the changes listed above in the three Python source files, two test files, and `compose.cloud.yaml`. Preserve the existing `compose.yaml` and all local/cloud upload data. Restore the prior cloud override’s database/TLS settings if rolling back only the isolation changes. Do not delete either uploads directory or use a blanket worktree reset; leave the report available for reference.

## Post-implementation verification audit

### Diff and source review

- Reviewed exact zero-context Git diffs for the five tracked Python source/test files.
- `compose.cloud.yaml` is untracked, so Git has no index diff for it; its full contents were inspected. It contains the cloud-only network, dependency, port, Redis/SMTP, upload path, and volume overrides listed above. The previous database/TLS/CA settings remain.
- The resolver preserves the prior `main.py` branches: absolute path unchanged; relative path under `ROOT_DIR` when `ROOT_DIR/data` exists, otherwise under the backend directory. `BACKEND_DIR` is derived from `config.py`’s location.
- Import review found no cycle: `provider.py` imports `config.py`; `config.py` does not import the provider or `main.py`. `main.py` and the provider call the same resolver.
- The provider’s object-key validation and containment code and the serving route’s containment/authorization branches are unchanged.
- `test_configured_default_provider_upload_is_served_by_upload_route` now covers the full local integration path: it obtains the configured default provider, isolates its base directory and the route directory under `tmp_path`, uploads an allowed public PNG, and verifies the public `/uploads` response status, content type, and bytes. `test_path_traversal_forbidden` remains unchanged.

### Test safety and execution status

`backend/pyproject.toml` sets `testpaths = ["tests"]`, `asyncio_mode = "auto"`, and function-scoped async fixtures. `backend/tests/conftest.py` applies fixtures automatically to every test:

- `cleanup_connections` calls `flushdb()` on the configured Redis client before and after each test.
- `cleanup_db` creates `TEST_DATABASE_URL`, attempts a database connection, and truncates tables if the database is reachable. Its database-name check does not prove that the host is local or disposable.
- `override_get_db` also depends on that database probe.

Additionally, `test_upload_authorization.py`’s `temp_upload_assets` fixture writes fixed names beneath the application’s `uploads_dir`, including `public/test_banner.png` and `private/secret.key`, then unlinks those paths. It is not isolated by its `tmp_path` argument. `test_wave4_storage_and_pagination.py` also contains an upload endpoint test that writes through the configured provider and does not clean up the resulting file.

**Verdict: full-file pytest execution is blocked.** Running either file normally can contact and flush the configured Redis database, connect to and truncate a database, or overwrite/delete files in the configured uploads directory. The new test was run alone with `--noconftest` and plugin autoload disabled; it passed (`1 passed`). Its `get_db` dependency is overridden with a no-op, it exercises only the explicit-public route branch, and the provider and serving directories are redirected to temporary storage. The database and Redis URLs were dummy loopback endpoints; no connections were made. The project-configured `.venv/Scripts/python.exe` was not found by workspace search; Pylance also cannot resolve pytest and project dependencies in the selected editor environment.

A later, narrower check of the additional path/storage cases can avoid the autouse fixtures and local upload paths by using `--noconftest`, scratch storage, dummy loopback endpoints, and an OS-enforced sandbox with external networking disabled. From `D:\Furrever\backend`, after activating an existing environment that already has the project dependencies:

```powershell
$testStorage = Join-Path $env:TEMP ("pawgangs-upload-tests-" + [guid]::NewGuid().ToString("N"))
$env:LOCAL_STORAGE_DIR = $testStorage
$env:DATABASE_URL = "postgresql+asyncpg://test:unused@127.0.0.1:1/furever_test"
$env:REDIS_URL = "redis://127.0.0.1:1/15"
$env:DB_SSL_MODE = "disable"
$env:DB_SSL_CA_FILE = ""
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = "1"
try {
  python -m pytest -p pytest_asyncio.plugin --noconftest -q `
  tests/unit/test_wave4_storage_and_pagination.py::test_default_storage_provider_uses_resolved_local_storage_dir `
  tests/unit/test_wave4_storage_and_pagination.py::test_local_storage_dir_uses_project_root_when_data_exists `
  tests/unit/test_wave4_storage_and_pagination.py::test_local_storage_dir_uses_backend_fallback_when_project_data_is_absent `
  tests/unit/test_wave4_storage_and_pagination.py::test_local_storage_dir_preserves_absolute_custom_path `
  tests/unit/test_wave4_storage_and_pagination.py::test_local_storage_provider_rejects_path_traversal `
  tests/unit/test_wave4_storage_and_pagination.py::test_pet_photo_upload_endpoint_success `
  tests/unit/test_upload_authorization.py::test_configured_default_provider_upload_is_served_by_upload_route `
  tests/unit/test_upload_authorization.py::test_path_traversal_forbidden
  $testExit = $LASTEXITCODE
} finally {
  if (Test-Path -LiteralPath $testStorage) {
    Remove-Item -LiteralPath $testStorage -Recurse -Force
  }
}
if ($testExit -ne 0) { exit $testExit }
```

This is a proposed safe subset, not a command executed here. It does not substitute for running the entire files with properly isolated fixtures.

### Compose and runtime checks

- **Passed:** Compose v5.7.0 parsed the merged files using `config --quiet`; the separately inspected merged summary showed zero API/worker dependencies, the external `furrever_default` network, API-only loopback port 8001, no worker ports, and only the intended API/worker mount targets. No resolved database URL or certificate host path was printed.
- **Passed:** `compose.yaml` has no Git diff and remains unchanged.
- **Unrun:** No container lifecycle commands were run; no containers were started, and no external services or databases were contacted.
- **Unverified requirement:** `CLOUD_UPLOADS_HOST_PATH` is mandatory in `compose.cloud.yaml`. Validation supplied a temporary process-level value, so it did not verify that the actual launch environment defines this variable. Recommended value: `D:\Data\pawgang-cloud-uploads`. Set it in the cloud launch process or environment before starting the stack, and ensure the directory is distinct from local uploads and writable by the API container.
