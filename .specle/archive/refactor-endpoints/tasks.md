# Tasks

Each implementation slice starts with behavioural tests. Run every pytest invocation in a foreground terminal and wait for its complete result.

- [x] 1. Establish the current route inventory and target domains.
  - [x] 1.1 Add route-inventory tests covering every current method and path, the provider/browser classification, `POST /v1/authenticate` as the sole Guide compatibility endpoint and absence of other old `/v1/...` aliases (`tests/test_management_api.py`).
  - [x] 1.2 Relocate registered provider operations to `/api/v1/...` and the two browser hand-offs to `/rest/v1/...` using supplied namespace prefixes and version and preserving the fixed Guide endpoint without redirects, without changing handlers or their contracts (`src/auth_guide/management_api.py`).
- [x] 2. Preserve path-sensitive validation and redaction.
  - [x] 2.1 Add behavioural tests for malformed login, refresh, password and recovery requests and secret-safe responses or logs at new paths (`tests/test_management_api.py`, `tests/test_password_login.py`, `tests/test_log_redaction.py`).
  - [x] 2.2 Update path-sensitive validation and any affected structural redaction to match the new routes (`src/auth_guide/management_api.py`, logging components as needed).
- [x] 3. Publish separate OpenAPI descriptions.
  - [x] 3.1 Test both schema endpoints and alternate supplied prefix/version values against actual registered operations, methods and security, and verify the old schema is not an alias and interactive documentation remains disabled (`tests/test_management_api.py`).
  - [x] 3.2 Generate `/api/openapi.json` and `/rest/openapi.json` from the corresponding registered route sets (`src/auth_guide/management_api.py`).
- [x] 4. Move verification and recovery hand-off URLs.
  - [x] 4.1 Test new public URL validation, generated link targets, and existing cookie, redirect and no-store/no-referrer behaviour (`tests/test_email_verification.py`, `tests/test_smtp_configuration.py`, `tests/test_management_api.py`).
  - [x] 4.2 Update configured expected hand-off paths and provider-owned link examples without silently rewriting operator-supplied URLs (`src/auth_guide/cli/config.py`, relevant provider files).
- [x] 5. Update provider CLI requests.
  - [x] 5.1 Test account and token CLI operations against their new provider routes while preserving selectors and request semantics (`tests/test_cli.py`, `tests/test_cli_client.py`).
  - [x] 5.2 Move provider-owned CLI request paths to `/api/v1/...` (`src/auth_guide/cli/__init__.py`, related client code).
- [x] 6. Verify provider operation behaviour at new routes.
  - [x] 6.1 Adapt and run behavioural tests for signup, login and refresh, Guide authentication including `POST /v1/authenticate` and the canonical provider path, account and token operations, permissions, HTTPS and existing lifecycle outcomes; verify the existing mcp-guide request contract remains interoperable without changing that client (`tests/test_password_login.py`, `tests/test_sessions.py`, `tests/test_management_api.py`, `tests/test_server_lifecycle.py`).
  - [x] 6.2 Correct any route-specific integration uncovered while preserving existing semantics (`src/auth_guide/`, relevant tests).
- [x] 7. Update integration guidance and complete verification preparation.
  - [x] 7.1 Exercise representative caller and link configuration behaviour and confirm examples describe the new domains without asserting literal documentation or template contents (`tests/`, `README.md`).
  - [x] 7.2 Update provider documentation and examples for the intentionally breaking change (`README.md`, project-owned guidance as applicable).
- [x] 8. Run the applicable quality gates.
  - [x] 8.1 Run focused and broader foreground pytest, Ruff, ty, Bandit and the package build; run configured pre-commit checks as applicable.
  - [x] 8.2 Address any failures and capture verification evidence for the next lifecycle stage.
