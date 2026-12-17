# Tasks

- [x] 1. Add public API tests for valid credentials, unknown, inactive and wrong-password accounts; implement email lookup and generic credential rejection in `src/auth_guide/management_api.py` using `src/auth_guide/accounts/__init__.py`.
- [x] 2. Add API tests for session credentials, expiry fields, current grant scopes and both values of `must_change_password`; implement successful session issuance and no-store response using `src/auth_guide/management_api.py` and `src/auth_guide/accounts/sessions.py`.
- [x] 3. Add tests for valid, invalid, expired, replayed and wrong-account verification codes, including verified accounts and wrong passwords; integrate account-bound verification before session creation in `src/auth_guide/management_api.py` and `src/auth_guide/accounts/verification.py` as needed.
- [x] 4. Add tests for unverified login, password-gated first and replacement emails, SMTP acceptance and failure; integrate existing delivery service and truthful outcomes in `src/auth_guide/management_api.py`.
- [x] 5. Add tests for account state changes during login and prevent issuing a session for an inactive account or unverified current email; coordinate account, verification and session operations in `src/auth_guide/accounts/` and `src/auth_guide/management_api.py`.
- [x] 6. Add tests for malformed and mixed-invalid secret-bearing requests, generic errors and secret-safe logging; implement safe validation and error handling in `src/auth_guide/management_api.py`.
- [x] 7. Add compatibility tests for existing Guide authentication and session refresh/logout; preserve their contracts in `src/auth_guide/management_api.py` and existing test modules.
- [x] 8. Document the HTTPS login request, response, verification outcomes, session lifecycle and UI password-change flag in the relevant API documentation; run the project quality gates.

- [x] 9. Add a failing API regression test for account deactivation or expiry after password verification and before verification issuance; recheck account activity in the issuance transaction and return generic login failure without creating a link in `src/auth_guide/accounts/verification.py` and `src/auth_guide/management_api.py`.
- [x] 10. Add failing API regression tests for account deletion before each subsequent lookup; map missing-account outcomes to the generic authentication failure in `src/auth_guide/management_api.py` and the existing services.
- [x] 11. Add observable session-record assertions for rejected and verification-required login outcomes in `tests/test_password_login.py`.
