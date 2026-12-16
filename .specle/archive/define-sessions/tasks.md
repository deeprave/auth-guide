# Tasks

Each implementation slice starts with observable failing tests; run pytest in the foreground.

- [x] 1. Add session persistence and migration (`accounts/models.py`, `accounts/migrations/`, account-store tests).
  - [x] 1.1 Test persisted account/session linkage, verifier-only storage and separation of user-generated and session-specific account tokens.
  - [x] 1.2 Implement models, migration and lifecycle-safe referential integrity.
- [x] 2. Add internal session issuance (`accounts/`, session service tests).
  - [x] 2.1 Test issuance for an active account, distinct random credentials, scoped account token and failure rollback.
  - [x] 2.2 Implement trusted internal issuance; expose no standalone creation endpoint.
- [x] 3. Add session access and account-token enforcement (`accounts/tokens.py`, session service, API tests).
  - [x] 3.1 Test valid, expired, revoked and missing session links, current-grant changes and the independent-token path; assert successful account retrieval after grants are restored and verify token listing scopes for session-bound and independent tokens.
  - [x] 3.2 Implement server-side session resolution and fail-closed linked-token authorisation; display current grants in session-bound token metadata.
- [x] 4. Add atomic refresh and replay revocation (`accounts/`, session service tests).
  - [x] 4.1 Test rotation, expired refresh, replay, lost-response retry, transaction rollback and simultaneous refresh claims.
  - [x] 4.2 Implement atomic claim, replay history, token replacement and full-session revocation on reuse.
- [x] 5. Add session inspection, refresh and logout interfaces (`management_api.py`, API tests).
  - [x] 5.1 Test authentication, distinct credential use, safe errors, non-secret outputs and no-store credential responses, including generic 401 without echo for a non-string refresh credential combined with other validation errors.
  - [x] 5.2 Implement inspection, refresh and logout without an HTTP creation endpoint; prioritise generic 401 for a non-string refresh credential even when other validation errors exist.
- [x] 6. Add configured lifetimes (`cli/config.py`, server runtime, configuration tests).
  - [x] 6.1 Test default 24/36-hour lifetimes, explicit positive settings, invalid configuration and runtime configuration reload, including lifetimes issued before and after reload.
  - [x] 6.2 Wire lifetime configuration into the session service.
- [x] 7. Add owned cleanup lifecycle (`server/runtime.py`, session service, runtime tests).
  - [x] 7.1 Test expiry independent of cleanup, retention of valid refresh credentials, replay-history cleanup and retry. Exercise runtime shutdown/restart, confirming persisted session access and that each generation owns and stops its cleanup worker.
  - [x] 7.2 Implement periodic asynchronous cleanup and deterministic task shutdown.
- [x] 8. Document and verify the full lifecycle (`README.md`, public-interface tests).
  - [x] 8.1 Test session-bound token expiry, logout, refresh reuse, account inactivity, grant removal and no raw tokens in persistence, logs or errors.
  - [x] 8.2 Document session configuration, endpoint contracts and independent account-token behaviour; run applicable project quality gates.
