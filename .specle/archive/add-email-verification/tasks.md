# Tasks

- [x] 1. Add persistence tests for account-linked verification records, unique outstanding verification, 24-hour expiry and migration of existing databases; implement the model and migration in `src/auth_guide/accounts/`.
- [x] 2. Add verification-service tests for nonce generation, verifier-only persistence, configured provider URL and successful SMTP acceptance; implement asynchronous issuance using the existing email-delivery service.
- [x] 3. Add tests for resend and SMTP rejection or uncertain outcomes, including unconditional invalidation of the previous link; implement transactional replacement before delivery and secret-safe outcome reporting.
- [x] 4. Test and implement account-bound one-time confirmation, including wrong-account non-consumption, expiry, replay, address changes and concurrent confirmation or replacement.
- [x] 5. Test and implement a safe unauthenticated GET that transfers the code in a short-lived browser-readable cookie and redirects without consuming it, changing account state, or serving UI; retain secure configuration, query, header and logging protections.
- [x] 6. Add runtime tests for automatic expiry cleanup, start, reload and shutdown, plus unavailable SMTP or configuration; integrate the verification service and cleanup with the existing provider lifecycle.
- [x] 7. Add tests proving administrator account creation does not send verification email and that the verification service can be invoked by a trusted caller without login or signup implementation; preserve existing API behaviour.
- [x] 8. Update provider configuration, secret-bearing cookie and login integration documentation, including the separate UI boundary and delivery outcomes.
- [x] 9. Run focused and project CI checks and pre-commit gates; reconcile all requirements and record verification evidence.
- [x] 10. Require HTTPS for the configured login URL, including localhost; test HTTP rejection and HTTPS acceptance, and update operator documentation.
