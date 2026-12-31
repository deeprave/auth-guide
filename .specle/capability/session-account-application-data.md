# Capability: Session and account application data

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

PUT SHALL replace the complete object, and PATCH SHALL apply standard RFC 6902 JSON Patch. Shared logic SHALL apply both operations for accounts and sessions. Successful writes SHALL return 204 with an empty body. Concurrent PATCH operations SHALL apply atomically to the latest stored object so updates to distinct fields compose; the last successfully applied PUT SHALL replace the prior object. Non-finite numbers, invalid data or field names, and unappliable patches SHALL return secret-safe 422 errors and leave the stored object unchanged. Undecodable PATCH JSON SHALL report `invalid_patch`, while undecodable PUT JSON SHALL report `invalid_data`; non-finite values remain `invalid_data`.

- **WHEN** concurrent patches add or replace different fields, **THEN** the committed object retains all successfully applied updates and no stale snapshot overwrites another writer.
- **WHEN** a patch removes a field whose value was null, **THEN** the field is removed rather than retained as null, and failure to apply any operation leaves the original object unchanged.
- **WHEN** a caller supplies a non-object PUT, a patch that introduces a dot/comma-bearing key or an unappliable patch, **THEN** the response identifies the error without echoing stored or submitted data values.

### Requirement: Managed account-data write failures

A managed write SHALL distinguish an invalid caller identity (401), insufficient authority (403) and an unavailable target account (404).

- **WHEN** an authorised managed target is deleted or expires during a write, **THEN** the provider reports the unavailable target rather than treating the caller as unauthenticated or unauthorised.
