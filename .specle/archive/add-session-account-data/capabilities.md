# Proposed capability changes

These are proposed outcomes, not current capability records. Completion applies the final proposal after implementation and review.

## Added: Session and account application data

The provider SHALL attach independent JSON objects to accounts and sessions, initialise each to `{}`, store them under the existing encrypted-store protections and keep them opaque to authentication, authorisation and provider configuration. Neither object SHALL expose or contain the provider's internal session/account-token credentials as API-managed fields. Session data SHALL belong only to its session; account data SHALL persist across sessions and end with account deletion.

- **WHEN** an account or session starts with no application data, **THEN** its data is an empty JSON object independent of other records.
- **WHEN** a session is revoked, logged out or expires, **THEN** its application data is unavailable and is cleared or removed by the session revocation/cleanup lifecycle without affecting account data.
- **WHEN** an account is deleted, **THEN** its application data is deleted with the account.

### Requirement: Application-data reads

Authenticated current-account and current-session GET operations SHALL return the complete JSON object or selected top-level/nested fields. Comma-separated selections and dot-separated nesting SHALL preserve object hierarchy and return null for every missing selected field. A stored null is different from removal. Object field names at every nesting level SHALL NOT contain dots or commas. Slash-bearing names, including names beginning with a slash, are literal GET field names.

- **WHEN** a caller omits `fields`, **THEN** the provider returns the complete JSON object without provider-managed credentials or metadata.
- **WHEN** a caller selects nested and missing fields, **THEN** the provider reconstructs the requested hierarchy and supplies null for each missing field.
- **WHEN** application data is read through the current account and through another authorised session of the same account, **THEN** both see the same account data while each session retains its own session data.

### Requirement: Atomic application-data replacement and patching

PUT SHALL replace the complete object, and PATCH SHALL apply standard RFC 6902 JSON Patch. Shared logic SHALL apply both operations for accounts and sessions. Successful writes SHALL return 204 with an empty body. Concurrent PATCH operations SHALL apply atomically to the latest stored object so updates to distinct fields compose; the last successfully applied PUT SHALL replace the prior object. Non-finite numbers, invalid data or field names, and unappliable patches SHALL return secret-safe 422 errors and leave the stored object unchanged.

- **WHEN** concurrent patches add or replace different fields, **THEN** the committed object retains all successfully applied updates and no stale snapshot overwrites another writer.
- **WHEN** a patch removes a field whose value was null, **THEN** the field is removed rather than retained as null, and failure to apply any operation leaves the original object unchanged.
- **WHEN** a caller supplies a non-object PUT, a patch that introduces a dot/comma-bearing key or an unappliable patch, **THEN** the response identifies the error without echoing stored or submitted data values.

## Updated: Provider sessions

Source: `provider-sessions`.

Extend server-side session lifecycle with one application-data JSON object per session. Browser-cookie authentication SHALL resolve the current live session for session-data access; provider account tokens SHALL NOT select session data and no provider session-data management API SHALL be introduced. Preserve existing browser issuance, database-time sliding expiry, password-change revocation and independent-token contracts.

- **WHEN** a live browser session accesses its application data with its session cookie, **THEN** the operation targets only that associated live session.
- **WHEN** a session ends through logout, revocation or expiry, **THEN** its browser data route rejects further access and lifecycle cleanup removes its retained application data while account data remains available to authorised identities.

## Updated: Encrypted account store

Source: `encrypted-account-store`.

Store separate account and session application-data objects in the existing encrypted database using fresh-initialisation schema definitions and callable empty-object defaults. Account deletion SHALL cascade and permanently remove account data; revocation/expiry SHALL end session-data access and remove retained session data in accordance with session cleanup. Preserve existing account identity, expiry, migration, bearer and secret-hygiene requirements.

- **WHEN** an account is removed, **THEN** its application data is permanently deleted with the account and its associated sessions.
- **WHEN** a fresh provider is initialised, **THEN** the schema supports separate non-null account and session application-data objects whose initial values are `{}`.

## Updated: Async sqlcipher persistence

Source: `async-sqlcipher-persistence`.

Extend encrypted persistent account data to cover both application-data objects and their complete replacement/patch values. Preserve the existing database/key/storage-root lifecycle and internal session-bearer storage contract.

- **WHEN** the provider persists account or session application data, **THEN** the complete object is stored in the SQLCipher-protected database and its credentials remain separate provider-managed fields.

## Updated: Management API

Source: `management-api`.

Add authenticated core account-data GET, PUT and PATCH operations at `/api/v1/accounts/me/data`. Own-account operations need no scopes. Managed GET, PUT and PATCH at `/api/v1/accounts/{account_id}/data` allow reading and modification of another account when both the caller account and its presented token hold `guide:admin` or `accounts:manage`; deny unauthorised requests before target lookup and recheck authority at the write. Session application data SHALL NOT have a provider `/api` management route; its browser-cookie operations remain Svelte-facing `/rest` entry points. Preserve normal account identity, scope and operation-specific authorisation. Include current session data as `data` in authenticated `GET /rest/v1/session`. Publish core and browser operations only in their applicable schemas while retaining separate provider/browser domains and all unrelated API contracts.

- **WHEN** a client presents a valid account bearer to `/api/v1/accounts/me/data`, **THEN** shared logic operates on the authenticated account's application data.
- **WHEN** a caller holds an authorised cross-account grant, **THEN** managed GET, PUT and PATCH access the selected account’s data, while callers without that authority receive 403 before target lookup.
- **WHEN** an application submits a non-finite number, **THEN** the request receives a safe 422 and stored data remains unchanged.
- **WHEN** a GET selection names a slash-prefixed key, **THEN** the name is interpreted literally.
- **WHEN** a browser inspects a valid current session, **THEN** the session-status response includes that session's complete data object without its internal bearer or CSRF state.
- **WHEN** a caller requests `/api/v1/session/data`, **THEN** no provider session-data operation is exposed.

## Updated: Browser session and REST boundary

Source: `browser-session-rest-boundary`.

`/rest` SHALL provide Svelte-facing endpoints while `/api` SHALL provide core auth-guide data operations. Forward `/rest/v1/accounts/me/data` to core account data using the live session's internal bearer. Serve `/rest/v1/session/data` directly as a browser-session cookie-authenticated entry point using the shared data logic, without exposing provider session-data routes or selecting session data through an account token. Preserve normal unsafe-operation CSRF enforcement, no-store and separate OpenAPI contracts. A browser that lacks a valid session-bound authenticated CSRF cookie SHALL be treated as unauthenticated even if it has a session cookie; session inspection SHALL start the existing pre-login flow, and protected browser operations SHALL reject access without renewing the old session. No authenticated CSRF recovery endpoint is provided.

- **WHEN** the authenticated CSRF cookie is missing, **THEN** browser session inspection reports unauthenticated and protected operations reject access without renewing the session.
- **WHEN** the Svelte application accesses session data, **THEN** only the current cookie-authenticated session's object is read or changed.
- **WHEN** the Svelte application accesses account data, **THEN** browser forwarding reaches the core account operation with normal provider authorisation and no-store responses.
