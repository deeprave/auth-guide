# Tasks

Each slice starts with observable-behaviour tests, followed by implementation. Run pytest in the foreground and await completion.

- [x] 1. Initialise the CSRF signing secret.
  - [x] 1.1 Add tests for namespaced fresh setup, missing secrets, failed initialisation cleanup and restart (`tests/test_bootstrap.py`, `tests/test_secret_provider.py`).
  - [x] 1.2 Generate and resolve the dedicated secret through the existing provider lifecycle (`src/auth_guide/bootstrap.py`, `src/auth_guide/secrets.py`, runtime wiring).
- [x] 2. Establish browser session persistence.
  - [x] 2.1 Add tests for browser bearer persistence, no refresh credential and cleanup (`tests/test_sessions.py`, `tests/test_account_store.py`).
  - [x] 2.2 Update the session model, fresh initialisation schema, session creation and cleanup (`src/auth_guide/accounts/`).
- [x] 3. Implement sliding session expiry and revocation.
  - [x] 3.1 Test active renewal, expired and revoked rejection, concurrent request/logout ordering and independently issued tokens (`tests/test_sessions.py`).
  - [x] 3.2 Add transactional browser session resolution, extension and revocation (`src/auth_guide/accounts/sessions.py`, runtime configuration).
- [x] 4. Separate provider and browser API domains.
  - [x] 4.1 Test forwarding browser `/rest/v1/...` paths to corresponding existing `/api/v1/...` provider paths, including methods, payloads, responses, provider permissions, existing public hand-offs, alternate supplied prefixes and versions, and separate schemas (`tests/test_management_api.py`, `tests/test_endpoint_domains.py`, new browser API tests).
  - [x] 4.2 Remove the obsolete provider session login and refresh endpoints, and move their relevant behavioural coverage to browser session entry points.
  - [x] 4.3 Compose the browser boundary with the existing routers and in-process async forwarding, preserving public hand-offs and deriving paths from supplied composition values (`src/auth_guide/management_api.py`, browser API module, `src/auth_guide/server/runtime.py`).
- [x] 5. Establish browser login and CSRF.
  - [x] 5.1 Test pre-login two-cookie binding, signature and expiry checks, CSRF rejection, same-origin policy, verification-required outcome, successful login and session secret isolation (new browser API and browser integration tests).
  - [x] 5.2 Implement inspection, pre-login issuance, browser login, CSRF validation and cookie attributes (`src/auth_guide/`, browser API module).
- [x] 6. Complete browser session lifecycle.
  - [x] 6.1 Test active status contents, renewal and idle expiry, logout success and failure, stale cookies, restart and storage unavailability (new browser API and integration tests).
  - [x] 6.2 Implement status, cookie renewal, logout and failure mapping (`src/auth_guide/`, browser API module).
- [x] 7. Verify security and update documentation.
  - [x] 7.1 Test token and cookie redaction, independent token issuance, external-link navigation and both OpenAPI security contracts (`tests/test_log_redaction.py`, browser and API tests).
  - [x] 7.2 Update redaction, operator documentation, CLI-relevant documentation and UI hand-off for the browser contract (`src/auth_guide/`, `README.md`, relevant documentation).
- [x] 8. Run the applicable project checks and reconcile the final capability proposal.
  - [x] 8.1 Run focused and broader foreground pytest, Ruff, ty, Bandit and package build, plus configured pre-commit checks as applicable.
  - [x] 8.2 Address failures, check scope and document verification evidence for the verification stage.
- [x] 9. Resolve accepted browser routing review findings.
  - [x] 9.1 Test provider-local trailing-slash redirects under default and alternate namespaces, including query preservation and external redirect destinations.
  - [x] 9.2 Translate provider-local redirect locations into the browser namespace on the public origin without changing external redirects.
  - [x] 9.3 Test and remove obsolete provider session inspection and logout routes and their browser schema entries; preserve browser session inspection and logout.
  - [x] 9.4 Update documentation and existing tests, then run relevant project checks and reconcile the capability proposal.
- [x] 10. Use database time for browser session expiry.
  - [x] 10.1 Add deterministic tests for database-time issuance, renewal, expiry, linked token authorisation and cleanup, including a request delayed before its database check; do not sleep or depend on timing windows.
  - [x] 10.2 Implement the database-time expiry and atomic renewal using the supported SQLCipher/Tortoise boundary; preserve correct timestamp representation and return the stored expiry.
  - [x] 10.3 Run the relevant project checks and reconcile verification evidence.
