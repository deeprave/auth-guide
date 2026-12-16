# Design

## Overview

Add a provider-owned asynchronous session service backed by the existing encrypted account database. It issues opaque session access and refresh credentials and a linked account token, rotates them atomically, and revokes the session on refresh reuse. Password login is outside this change. There is no standalone HTTP session-creation endpoint.

## Architecture

```text
Authenticated caller inside provider (future password login)
  -> session service: create for verified active account, current grants
  -> encrypted account store: session + linked account token
  <- raw session access, refresh and account tokens (one-time result)

UI -> session endpoints: access token for inspection/logout; refresh token for rotation
UI -> existing management API: linked account token
  -> token resolver -> active session and account/grant checks -> handler
```

Creation is an internal service operation with an explicit trusted-caller contract, not an HTTP route. Focused tests invoke that service directly. The future login change is a consumer, not a prerequisite. Existing account-token-based clients and Guide authentication remain supported.

## Data and credentials

Add a migrated session record in the account database with an account reference, hashed session access and refresh verifiers, access and refresh expiries, lifecycle state, and a link to the session-specific account-token record. Associate used refresh verifiers with the session in persistent replay history so an old verifier can still identify an active successor session. Keep these hashes until the session ends; remove them with expired or revoked session data. Do not store raw session or account tokens.

Generate independent CSPRNG secrets using the existing `secrets.token_urlsafe(32)` pattern, with distinct type prefixes and SHA-256 verifiers. Only the generated credential is returned at issuance or refresh. Persist a durable distinction between user-generated and session-specific account tokens. A session-specific token with a missing, invalid or expired session must fail closed and must never be treated as an independent user token. Referential integrity and deletion ordering must preserve this invariant.

Session access and linked account-token use expire after the configured access lifetime; the refresh credential remains usable until its separate expiry. Default lifetimes are 24 and 36 hours respectively, configured in the existing provider TOML and validated as positive durations. The running provider passes the resolved settings into the service; restart/reload follows existing configuration lifecycle.

## Operations and API

- Internal creation accepts an already authenticated active account. It creates the session and session-specific account token in one transaction and returns all three credentials. Session-specific token authorisation always reflects the account’s current grants, including additions and removals; callers cannot select scopes.
- `GET /v1/sessions/me` accepts a session access bearer and returns non-secret session expiry, account identity and current effective permissions. Invalid, expired or revoked credentials return 401; a valid credential lacking permission receives 403 where an operation requires it.
- `POST /v1/sessions/refresh` accepts the refresh credential in a JSON body over HTTPS and returns a new access, refresh and linked account token, with their expiries. It needs no access token, because the access token may have expired. Responses containing credentials must use `Cache-Control: no-store`.
- `DELETE /v1/sessions/me` accepts the session access bearer and revokes that session, its refresh credential and linked account token. The API does not expose credentials in URLs.
- Each use of a session-specific account token in the existing management API resolves and validates its linked session and active account, then applies token scopes and current account grants. Independent account tokens retain their current path. Token metadata displays current account grants for session-bound tokens and persisted scopes for independent tokens.

Exact JSON field names can be selected during task planning while maintaining distinct names for each credential; the endpoint paths above are the proposed contract. Existing Guide decision behaviour for independent account tokens remains unchanged.

## Rotation, replay and cleanup

Within a database transaction, atomically claim the current refresh verifier, mark it used, replace both session verifiers and expiry values, revoke the old linked account token, and create its replacement. Only one claimant may succeed. A transaction rollback must leave the prior usable set intact. Concurrent or subsequent presentation of a recorded used verifier revokes the entire associated session and current linked account token. A duplicate retry after a lost response therefore signs the user out; do not return the prior raw credentials or silently allow reuse. Distinguish an unknown or expired token without logging it.

Use a runtime-owned asynchronous cleanup task with a bounded periodic interval and explicit startup/shutdown lifecycle. Delete revoked records, or records whose access and refresh lifetimes have both expired, including replay history and linked session-specific account tokens. An expired access credential alone must not remove a session with a still-valid refresh credential. Authorisation checks expiry immediately and never relies on cleanup timing. Restart and shutdown must not leave an orphan task; cleanup failures are reported without secrets and retried on a later pass.

## Errors and security

Return generic 401 errors for malformed, unknown, expired, revoked or reused credentials, including a refresh credential supplied with a non-string JSON type even when other request validation errors are present; do not expose token values or account-existence details. Return 403 for valid credentials without required permissions. Storage or configuration failures follow existing service-unavailable/error conventions without leaking details. Fail closed when session state cannot be validated. All bearer and refresh exchanges require HTTPS. Browser-accessible credential storage is exposed to injected scripts and must be assessed with the UI; no token goes in URLs, logs or error bodies.

## Capability impact

- **Added:** session lifecycle and session-specific account-token binding.
- **Modified:** account access-token validation and management API authentication to enforce a linked session when applicable; preserve the existing independent-token contract and Guide decision.
- **Modified:** provider runtime/configuration for lifetimes and cleanup; preserve explicit database migration and startup invariants.

## Test strategy

Exercise the public service creation interface and HTTPS endpoints against the real account store. Cover access and refresh expiry separately, rotation and replay (including deterministic concurrent claim and duplicate retry), all-credential revocation, session-token and account-token cross-use, missing session linkage, grant removal, account inactivity, cleanup and runtime restart. Verify independent account tokens remain usable and raw credentials never appear in persisted records, logs or errors. Run the project's foreground pytest and configured quality gates.
