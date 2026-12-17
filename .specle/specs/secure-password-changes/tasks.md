# Tasks

- [x] 1. Test migration of outstanding verification codes and implement a purpose field in the shared one-record-per-account table in `src/auth_guide/accounts/models.py` and `src/auth_guide/accounts/migrations/`.
- [x] 2. Test purpose isolation, cross-purpose last-request-wins, current-address binding and expiry cleanup; adapt verification issuance and confirmation in `src/auth_guide/accounts/verification.py`.
- [x] 3. Test account-wide session and linked-token revocation while retaining user-generated tokens; implement transactional session operations in `src/auth_guide/accounts/sessions.py`.
- [x] 4. Test atomic self-service password verification, policy, password change, flag and session revocation, including stale account state; implement credential coordination in `src/auth_guide/accounts/`.
- [x] 5. Test self-service API authentication, safe validation, outcomes and account token compatibility; update `src/auth_guide/management_api.py`.
- [x] 6. Test administrator reset authorisation, self-targeting, flag and revocation; integrate existing administrator API reset paths in `src/auth_guide/management_api.py` and `src/auth_guide/accounts/`.
- [x] 7. Test neutral unauthenticated recovery requests, account eligibility, replacement and SMTP failure; implement recovery issuance in `src/auth_guide/accounts/` and `src/auth_guide/management_api.py`.
- [x] 8. Test configured HTTPS recovery-link hand-off, secure cookie and no mutation on GET; implement provider routes and URL validation in `src/auth_guide/management_api.py` and `src/auth_guide/cli/config.py`.
- [x] 9. Test recovery submission with valid, invalid, expired, replayed, wrong-purpose and changed-address codes; implement atomic recovery, email verification and revocation in `src/auth_guide/accounts/` and `src/auth_guide/management_api.py`.
- [x] 10. Test successful and failed change notifications across all three password paths; integrate existing SMTP delivery in `src/auth_guide/` and wire the service in `src/auth_guide/server/runtime.py`.
- [x] 11. Test concurrent password change, login and refresh boundaries; close any session issuance or revocation race in `src/auth_guide/accounts/`.
- [x] 12. Test and update the self-service CLI to prompt for the current password while retaining administrator reset in `src/auth_guide/cli/`.
- [x] 13. Update public API and configuration documentation in `README.md`, and run the project quality gates.
