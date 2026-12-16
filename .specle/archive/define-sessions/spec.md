# Define sessions

## Problem and outcome

The management UI needs revocable, time-limited browser credentials. Existing account tokens are opaque, non-expiring credentials and their behaviour must be preserved. Establish a separate session-token pair backed by local provider persistence.

## Scope and boundaries

Issue, validate, refresh and revoke sessions; return sufficient authenticated account and permission information for the UI; clean up expired session records automatically. Use separate opaque, cryptographically random access and refresh tokens, storing their hashed verifiers in a local session table in the existing provider persistence. Tokens contain no embedded account information or other credentials. Each session stores a reference to its account; presenting the access token retrieves the session data on the server and resolves that account for authorisation using its current grants. Each session is linked to a session-specific account access token used by the UI to call auth-guide APIs. The raw account token is returned to the UI and is not stored recoverably in the session. Session-specific account tokens follow the session lifecycle; user-generated account tokens remain independent. Session creation is an internal operation called after password credentials are verified; do not expose a standalone session-creation endpoint. Password login and its public credential exchange belong to `add-password-login`. The session lifecycle can be exercised through its public service interface independently of that later change. Password-change-driven revocation belongs to `secure-password-changes`.

The UI intends to store its token in browser session storage. Exact API shapes, token encoding, cleanup scheduling and failure contracts remain design decisions. Preserve existing account-token and Guide authentication behaviour.

## Verification direction

Exercise issuance through the service interface and authentication, expiry, refresh, rotation, revocation, permissions and automatic cleanup through applicable public interfaces, including rejected expired, revoked and replayed credentials.

## Security considerations for design

A session-specific account token is a bearer credential: API access must check the associated server-side session, not merely rely on the UI session gate. Browser-accessible storage exposes credentials to injected scripts; assess storage and transport with the UI design. Refresh rotation and reuse detection must not allow two successful uses: presenting a previously used refresh token revokes the whole session, including its current credentials, even for a duplicate retry. Keep tokens out of URLs, logs and error messages. Reject a refresh credential with a non-string JSON type with a generic 401, even when other request validation errors are present. Session-specific account tokens have the account’s current grants, and no others; token listings display those current grants for session-bound tokens while preserving independent token scopes.
