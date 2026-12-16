# Tasks

- [x] 1. Add behavioural tests for optional SMTP configuration, literal and keyring-backed settings, invalid values and rejection of literal passwords; implement typed configuration and documented examples in `src/auth_guide/cli/config.py` and configuration tests.
- [x] 2. Add behavioural tests for resolving SMTP references in separate namespaces, missing values and safe failures; implement async settings resolution using `PlatformSecretProvider` in the email service and focused tests.
- [x] 3. Add CLI tests for creating, replacing and removing named keyring entries, hidden value entry, selected namespace and local help; implement reusable local commands in `src/auth_guide/cli/` and CLI tests, preserving SMTP-prefixed entry names.
- [x] 4. Add delivery tests for STARTTLS and implicit TLS with native system CA and hostname validation and authentication only after TLS; implement async SMTP delivery and dependency wiring in the email service and `pyproject.toml`.
- [x] 5. Add delivery tests for failed TLS upgrade, certificate errors, untrusted or environment-overridden roots, authentication errors, timeouts and recipient rejection including partial rejection; implement safe failure reporting and resource cleanup in the email service.
- [x] 6. Add lifecycle tests for optional SMTP configuration, configured secret resolution and runtime reload/shutdown; integrate the email service with `src/auth_guide/server/` without changing unconfigured provider behaviour.
- [x] 7. Add tests for secret-safe diagnostics and CLI output across configuration, keyring and SMTP failures; close any leaks and document operator configuration and keyring use.
- [x] 8. Run focused behavioural tests and project CI quality gates; reconcile requirement coverage and record evidence. Run the configured pre-commit gates before merge under the delivery workflow.

- [x] 9. Add a direct-caller regression test showing CA environment overrides cannot replace system trust, without invoking the CLI; implement system trust enforcement inside the SMTP boundary without mutating the process environment.
- [x] 10. Add a regression test showing an unsupported TLS mode fails before constructing or connecting an SMTP client; enforce the mode at the transport boundary.

- [x] 11. Add behavioural tests for empty resolved SMTP usernames and passwords, safe startup errors and omitted authentication; implement validation in the SMTP settings resolver.

- [x] 12. Add CLI regression tests for rejected non-SMTP names on create, set and delete, without prompting or mutating provider keys; restrict the local secret commands to `smtp-`-prefixed names.
- [x] 13. Add behavioural tests for keyring-backed SMTP port, TLS mode and timeout, namespace isolation, default port after mode resolution and invalid values; implement resolution and validation before startup.
- [x] 14. Add SMTP tests for definite rejection, partial recipient acceptance and connection loss after message submission; expose distinct safe outcomes without automatic retries or deduplication.
