# Tasks

Each slice starts with observable-behaviour tests, followed by implementation. Run pytest in the foreground and await completion.

- [ ] 1. Initialise the CSRF signing secret.
  - [ ] 1.1 Add tests for namespaced fresh setup, missing secrets, failed initialisation cleanup and restart (`tests/test_bootstrap.py`, `tests/test_secret_provider.py`).
  - [ ] 1.2 Generate and resolve the dedicated secret through the existing provider lifecycle (`src/auth_guide/bootstrap.py`, `src/auth_guide/secrets.py`, runtime wiring).
- [ ] 2. Establish browser session persistence.
  - [ ] 2.1 Add tests for browser bearer persistence, no refresh credential and cleanup (`tests/test_sessions.py`, `tests/test_account_store.py`).
  - [ ] 2.2 Update the session model, fresh initialisation schema, session creation and cleanup (`src/auth_guide/accounts/`).
- [ ] 3. Implement sliding session expiry and revocation.
  - [ ] 3.1 Test active renewal, expired and revoked rejection, concurrent request/logout ordering and independently issued tokens (`tests/test_sessions.py`).
  - [ ] 3.2 Add transactional browser session resolution, extension and revocation (`src/auth_guide/accounts/sessions.py`, runtime configuration).
- [ ] 4. Separate provider and browser API domains.
  - [ ] 4.1 Test forwarding browser `/rest/v1/...` paths to the corresponding existing `/api/v1/...` provider paths, including methods, payloads, responses, provider permission decisions and separate schema contents (`tests/test_management_api.py`, new browser API tests).
  - [ ] 4.2 Compose provider and browser applications and in-process async forwarding (`src/auth_guide/management_api.py`, browser API module, `src/auth_guide/server/runtime.py`).
- [ ] 5. Establish browser login and CSRF.
  - [ ] 5.1 Test pre-login two-cookie binding, signature and expiry checks, CSRF rejection, same-origin policy, verification-required outcome, successful login and session secret isolation (new browser API and browser integration tests).
  - [ ] 5.2 Implement inspection, pre-login issuance, browser login, CSRF validation and cookie attributes (`src/auth_guide/`, browser API module).
- [ ] 6. Complete browser session lifecycle.
  - [ ] 6.1 Test active status contents, renewal and idle expiry, logout success and failure, stale cookies, restart and storage unavailability (new browser API and integration tests).
  - [ ] 6.2 Implement status, cookie renewal, logout and failure mapping (`src/auth_guide/`, browser API module).
- [ ] 7. Verify security and update documentation.
  - [ ] 7.1 Test token and cookie redaction, independent token issuance, external-link navigation and both OpenAPI security contracts (`tests/test_log_redaction.py`, browser and API tests).
  - [ ] 7.2 Update redaction, operator documentation, CLI-relevant documentation and UI hand-off for the browser contract (`src/auth_guide/`, `README.md`, relevant documentation).
- [ ] 8. Run the applicable project checks and reconcile the final capability proposal.
  - [ ] 8.1 Run focused and broader foreground pytest, Ruff, ty, Bandit and package build, plus configured pre-commit checks as applicable.
  - [ ] 8.2 Address failures, check scope and document verification evidence for the verification stage.
