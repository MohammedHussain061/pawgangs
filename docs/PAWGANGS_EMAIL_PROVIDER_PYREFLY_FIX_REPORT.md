# Pawgangs — Email Provider Tests Pyrefly Diagnostics Fix Report

**Date:** 2026-12-06
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`
**Primary File:** `D:\Furrever\backend\tests\unit\test_email_provider.py`

## 1. Root Cause of `Pyrefly(bad-index)` & `Pyrefly(missing-attribute)` (`get_body`)

1. **Duplicate Test Blocks:** `test_email_provider.py` contained 2 accidental duplicate copies of an 8-test block (at lines 229–605 and 668–1044), which tripled the diagnostic locations (lines 342–419, 781–858, and 1384–1461). All 24 unique test functions were preserved while removing the duplicate copies.
2. **`msg: object` & Untyped `sent_messages = []`:** Fake SMTP classes (`FakeSMTP`, `CapturingSMTP`, `FailingSendSMTP`, `FakeGmailSMTP`, `FakeMailpitSMTP`, `FailingAuthSMTP`, `DisconnectingSMTP`) declared `def send_message(self, msg: object) -> None:` and `sent_messages = []`. That caused `sent_messages` to be inferred as `list[object]` (or `list[Any]`), so:
   - Indexing `msg["Subject"]` failed with `Pyrefly(bad-index): Cannot index into object`.
   - Calling `msg.get_body(...)` failed with `Pyrefly(missing-attribute): Object of class object has no attribute get_body`.
   - Calling `.get_content()` directly on `msg.get_body(...)` also lacked narrowing because `EmailMessage.get_body(...)` returns `Message | None` in typeshed.

## 2. How Email Message Types & MIME Parsing Were Corrected

- Annotated all `sent_messages` lists as `list[EmailMessage] = []` and all fake `send_message` methods as `def send_message(self, msg: EmailMessage) -> None:` (matching `SmtpEmailProvider._send_sync(self, msg: EmailMessage)`).
- Added a typed helper `_extract_body_text(msg: EmailMessage, subtype: str) -> str` that calls `msg.get_body(preferencelist=(subtype,))`, narrows with `assert isinstance(part, EmailMessage)`, and returns `str(part.get_content())`.
- Removed the obsolete `# type: ignore[arg-type]` on `set_email_provider(None)` (whose parameter is `EmailProvider | None`).
- Updated `Settings(...)` calls passing string `SMTP_PASSWORD=""` or `_env_file=None` to `Settings.model_validate(...)` / `Settings(FRONTEND_BASE_URL=...)` so `mypy` passes with zero errors.

## 3. Corrections to Literal-String Comparisons (Lines 79–81)

- In `test_in_memory_email_provider()`, asserting `provider.latest_otp == "123456"` and `provider.latest_reset_token == "token-abc"` narrowed both attributes to `Literal['123456']` and `Literal['token-abc']` in control-flow analysis, so after `provider.clear()`, Pyrefly flagged `provider.latest_otp is None` and `provider.latest_reset_token is None` as `'123456' is None` / `'token-abc' is None`.
- Extracted `_assert_in_memory_cleared(provider: InMemoryEmailProvider) -> None` so the post-`clear()` assertions evaluate against the declared `str | None` attribute types without stale flow narrowing, preserving the exact runtime test behavior.

## 4. Verification Results

- **IDE Pyrefly Language Server Diagnostics:** **NOT TESTED (Blocked by Environment)** — This agent environment has no IDE Problems-panel / Pyrefly-LSP inspection tool, and `pyrefly` CLI is not installed on `PATH`. Therefore, the 32 original Pyrefly diagnostics (`Pyrefly(bad-index)`, `Pyrefly(missing-attribute)`, `Pyrefly(unnecessary-comparison)`) have **not** been directly inspected inside the IDE Pyrefly LSP after the fix; please restart/refresh the Pyrefly language server on `backend/tests/unit/test_email_provider.py` in the IDE to confirm `0` diagnostics.
- **Duplicate Removal & Test Preservation (AST Check):** **PASS** — `Total test functions: 24`, `Unique test functions: 24`, `Duplicates: []`. All 24 unique test functions and their assertions remain intact.
- **`git diff --check -- backend/tests/unit/test_email_provider.py`:** **PASS** (exit code `0`, no whitespace/trailing-space/conflict issues).
- **Mypy (`python -m mypy tests/unit/test_email_provider.py --follow-imports=silent`):** **PASS** — `Success: no issues found in 1 source file`.
- **Ruff (`python -m ruff check tests/unit/test_email_provider.py`):** **PASS** — `All checks passed!`.
- **Pytest (`pytest tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py -v`, `DB_SSL_MODE=disable`):** **PASS** — **31 passed, 0 failed, 0 skipped** (`143.06s`).

## 5. Modified & Created Files

- **[test_email_provider.py](file:///D:/Furrever/backend/tests/unit/test_email_provider.py)** *(modified)*
- **[PAWGANGS_EMAIL_PROVIDER_PYREFLY_FIX_REPORT.md](file:///D:/Furrever/docs/PAWGANGS_EMAIL_PROVIDER_PYREFLY_FIX_REPORT.md)** *(created)*


---

# Part 2 — Provider MIME Typing Fix (`backend/app/modules/email/provider.py`)

**Date:** 2026-12-06
**Target File:** `D:\Furrever\backend\app\modules\email\provider.py`

## 6. Root Cause of the Two Provider Pyrefly Errors
1. **`Pyrefly(bad-index)` on `msg.get_payload()[-1]`:**
   `EmailMessage.get_payload()` is typed in typeshed as returning `Message | str | list[Message]` (where `Message.__getitem__` expects `str` header names, not integer indices). Applying `[-1]` without narrowing `isinstance(payload, list)` triggered `Argument 'Literal[-1]' is not assignable to parameter 'name' with type 'str'`.
2. **`Pyrefly(missing-attribute)` on `html_part.add_related(...)`:**
   Even when `get_payload()` returns a list, its elements are typed as `email.message.Message`, not `email.message.EmailMessage`. Only `EmailMessage` defines `.add_related()`.

## 7. Exact MIME Typing & Payload-Access Corrections
- Added `_attach_inline_paw_badge(msg: EmailMessage) -> None` and `_build_smtp_message(...) -> EmailMessage` in `backend/app/modules/email/provider.py` with zero `type: ignore`, zero `Any`, and zero unsafe casts:
  - Calls `payload = msg.get_payload()`.
  - If `isinstance(payload, str)`: handles single-part HTML `EmailMessage` safely (`if msg.get_content_type() == "text/html": msg.add_related(...)`) and returns safely for plain-text string payloads.
  - If `isinstance(payload, list)`: iterates in reverse, narrows each part with `isinstance(part, EmailMessage) and part.get_content_type() == "text/html"`, and calls `part.add_related(..., cid=f"<{PAW_BADGE_CID}>", disposition="inline", filename=PAW_BADGE_ASSET_PATH.name)`.
- Updated `SmtpEmailProvider._send_mail()` to use `_build_smtp_message(...)`.

## 8. Resulting MIME Structure
- **Plain-text + HTML + inline CID:** `multipart/alternative` -> `[text/plain, multipart/related -> [text/html, image/png (inline, Content-ID: <pawgangs-paw-badge>)]]`.
- **HTML-only + inline CID:** `multipart/related` -> `[text/html, image/png (inline, Content-ID: <pawgangs-paw-badge>)]`.
- **Plain-text + HTML (no CID):** `multipart/alternative` -> `[text/plain, text/html]`.
- **Plain-text only:** `text/plain` with string payload.

## 9. Validation Results (Part 2)
- **Pyrefly CLI (`pyrefly check app/modules/email/provider.py`):** **NOT RUN (Blocked by Environment)** — `pyrefly` is not installed on `PATH`, in `.venv`, or in pip (`WARNING: Package(s) not found: pyrefly`). Configured in `backend/pyproject.toml` (`[tool.pyrefly]`) for IDE extension execution; please verify in the IDE Problems panel that `backend/app/modules/email/provider.py` shows `0` Pyrefly diagnostics.
- **Mypy (`mypy app/modules/email/provider.py`):** **PASS** — `Success: no issues found in 1 source file`.
- **Ruff (`python -m ruff check app/modules/email/provider.py tests/unit/test_email_provider.py`):** **PASS** — `All checks passed!`.
- **Compileall (`python -m compileall -q app`):** **PASS** (exit `0`).
- **Docker `api` container pytest (`docker compose exec -T api pytest ...`):** Not available in runtime image (`pytest: executable file not found in $PATH`).
- **Host Backend Pytest (`pytest tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py -v`, `DB_SSL_MODE=disable`):** **PASS** — **36 passed, 0 failed, 0 skipped** in `120.47s`, including the new `test_smtp_mime_construction_variants_and_string_payload_safety`.
