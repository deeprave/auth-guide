# Tasks

- [x] 1. Test migration of outstanding verification codes and implement a purpose field in the shared one-record-per-account table in `src/auth_guide/accounts/models.py` and `src/auth_guide/accounts/migrations/`.
- [x] 2. Test purpose isolation, cross-purpose last-request-wins, current-address binding and expiry cleanup; adapt verification issuance and confirmation in `src/auth_guide/accounts/verification.py`.
- [x] 3. Test account-wide session and linked-token revocation with the designated current session and user-generated tokens retained; implement transactional session operations in `src/auth_guide/accounts/sessions.py`.
- [x] 4. Test atomic self-service password verification, policy, password change, flag and revocation of other sessions, including stale account state; implement credential coordination in `src/auth_guide/accounts/`.
- [x] 5. Test self-service API authentication, safe validation, outcomes and account token compatibility; update `src/auth_guide/management_api.py`.
- [x] 6. Test administrator reset authorisation, self-targeting, flag, current-session preservation and revocation; integrate existing administrator API reset paths in `src/auth_guide/management_api.py` and `src/auth_guide/accounts/`.
- [x] 7. Test neutral unauthenticated recovery requests, account eligibility, replacement and SMTP failure; implement recovery issuance in `src/auth_guide/accounts/` and `src/auth_guide/management_api.py`.
- [x] 8. Test configured HTTPS recovery-link hand-off, secure cookie and no mutation on GET; implement provider routes and URL validation in `src/auth_guide/management_api.py` and `src/auth_guide/cli/config.py`.
- [x] 9. Test recovery submission with valid, invalid, expired, replayed, wrong-purpose and changed-address codes; implement atomic recovery, email verification and revocation in `src/auth_guide/accounts/` and `src/auth_guide/management_api.py`.
- [x] 10. Test asynchronous change-email hand-off and failure logging across all three password paths; integrate existing SMTP delivery in `src/auth_guide/` and wire the service in `src/auth_guide/server/runtime.py`.
- [x] 11. Test concurrent password change, login and refresh boundaries; close any session issuance or revocation race in `src/auth_guide/accounts/`.
- [x] 12. Test and update the self-service CLI to prompt for the current password while retaining administrator reset in `src/auth_guide/cli/`.
- [x] 13. Update public API and configuration documentation in `README.md`, and run the project quality gates.

- [x] 14. Test and implement preservation of the identified current session, including administrator self-reset, and revocation of all other affected sessions in `src/auth_guide/accounts/` and `src/auth_guide/management_api.py`.
- [x] 15. Test and implement a provider-owned asynchronous email hand-off with lifecycle and secret-safe failure logging; recovery requests and security notifications must not wait for SMTP in `src/auth_guide/server/runtime.py` and the relevant services.
- [x] 16. Test and implement session-scoped UI notification hand-off through session inspection, with no account-level persistence or transfer to a future session, in `src/auth_guide/accounts/` and `src/auth_guide/management_api.py`.
- [x] 17. Test and enforce mandatory session revocation in every account-store administrator reset; reject expired recovery codes before hashing and recheck expiry transactionally in `src/auth_guide/accounts/__init__.py`.
- [x] 18. Test actual recovery email hand-off and that notification delivery failure cannot undo a real password change; remove SMTP outcome fields and update docs in `tests/`, `src/auth_guide/management_api.py` and `README.md`.

- [x] 19. Test controlled interleavings of verification and recovery requests and implement shared request ordering so an older request cannot replace a newer code, while wrong credentials do not invalidate codes, in `src/auth_guide/accounts/verification.py` and `src/auth_guide/management_api.py`.
- [x] 20. Test newly issued verification and recovery codes expire after 60 minutes and verification-email SMTP is handed off without waiting or falsely reporting acceptance; update the existing login contract, relevant tests and documentation.

- [x] 21. Add regression tests and delete pending session-scoped notifications transactionally on individual and account-wide revocation in `src/auth_guide/accounts/sessions.py` and `tests/test_sessions.py`.
