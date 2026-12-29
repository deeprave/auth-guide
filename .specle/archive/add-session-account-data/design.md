# Session and account application data design

## Overview

Add an application-owned JSON object to each `AccountRecord` and `SessionRecord`, with common behaviour for projection, validation, whole replacement and RFC 6902 patching. The objects are opaque data, not provider configuration or credentials. Both live in the existing SQLCipher-protected database and start as `{}` on fresh provider initialisation.

Expose account data through provider route `/api/v1/accounts/me/data`; the existing browser boundary forwards it as `/rest/v1/accounts/me/data` while supplying the current session's server-held account bearer. Expose session data only through the dedicated browser-session entry point `/rest/v1/session/data`, authenticated by the current session cookie; it is not a provider `/api` management operation and does not accept an account bearer as a session selector. Add the current session's complete data object to authenticated `GET /rest/v1/session` as `data`.

A browser without its authenticated CSRF cookie is unauthenticated, even when it retains a session cookie. Require login again; no authenticated-session CSRF recovery endpoint is provided.

Fresh initialisation includes the new fields. No migration of an existing installation is required.

## Architecture and call flow

Add `src/auth_guide/accounts/application_data.py` as the shared async application-data boundary:

1. The account route authenticates its account bearer; the dedicated browser session route resolves its current cookie-authenticated session without a caller-supplied account/session selector.
2. Each route passes its resolved model/record target to common logic.
3. The shared GET handler validates `fields`, loads the current JSON object and returns either the whole object or a nested projection.
4. The shared PUT and PATCH handlers validate the incoming representation and apply a compare-and-swap update against the latest stored object.
5. The shared update handler returns 204 only after the database confirms that its conditional update affected the row.

Browser account-data requests use the existing session bearer proxy to reach the core `/api/v1/accounts/me/data` handler. A dedicated browser-session router, registered before generic forwarding, supplies `/rest/v1/session/data` and resolves the session exactly as `GET /rest/v1/session` does. No `/api/v1/session/data` route exists for generic forwarding. Both browser mutation paths use existing session-bound CSRF protection. Authenticated `GET /rest/v1/session` passes the resolved session directly to the shared complete-data response builder.

Add `jsonpatch` as the maintained RFC 6902 implementation rather than implementing a partial patch grammar locally. Keep the shared service async; pure in-memory validation and patch application remain small synchronous operations within that async boundary. Database work uses native asynchronous Tortoise APIs; no thread offload is needed.

## API and data

### Record shapes

Add non-null `data = fields.JSONField(default=dict)` independently to both account and session models. The callable default prevents shared mutable defaults. Inline columns inherit the database's existing SQLCipher protection and account/session cascades. Store no provider-managed credentials, token verifiers, CSRF values, internal account bearers or authentication/authorisation settings in these objects. Application field names, at every object nesting level, must omit dots and commas.

Update fresh-initialisation migrations using the project's established migration convention, without adding an upgrade path for existing deployments. Revoke clears session data in the same transaction as credential revocation where supported by the current service; cleanup deletes revoked/expired records. Expired or revoked sessions are denied before data access even before cleanup. Account deletion removes account data with its record.

Account data survives logout and is available through the account's other live sessions and authorised independent account tokens. It is not copied into sessions. Session data belongs only to the issuing session, and newly created sessions start empty.

### Routes and authentication

| Methods | Domain | Route | Identity and implementation |
|---|---|---|---|
| GET, PUT, PATCH | Core auth-guide `/api` | `/api/v1/accounts/me/data` | The account authenticated by the presented independent or session-bound account token. Only the current account is addressable. |
| GET, PUT, PATCH | Core auth-guide `/api` | `/api/v1/accounts/{account_id}/data` | Target account by ID; own account needs no scopes. To read or modify another account, both the caller account and presented token must hold either `guide:admin` or `accounts:manage`. |
| GET, PUT, PATCH | Svelte-facing `/rest` account resource | `/rest/v1/accounts/me/data` | Existing browser forwarding supplies the live session's internal account bearer to the core account handler. No caller-selected bearer is retained. |
| GET, PUT, PATCH | Svelte-facing `/rest` session resource | `/rest/v1/session/data` | The current live browser session established from its session cookie, with its existing database-time validity and renewal checks. This is a dedicated browser-session entry point, not provider forwarding. |

Managed account-data GET, PUT and PATCH also use the corresponding browser forwarding route. Check cross-account authorisation before target lookup and enforce it again atomically during writes, including token, grant, caller and session validity; preserve normal self-service access. There is no `/api/...` session-data operation. Account tokens, session-bound or independent, never select session data; session identity comes only from the browser's current session cookie. Keep concrete paths derived from the composed endpoint namespaces and version. Register the session-data entry point with other session entry points before generic `/rest/v1/...` forwarding. Account-data browser requests reuse that generic forwarding. Unsafe browser operations on either resource retain existing session-bound CSRF enforcement and no-store responses.

`GET /rest/v1/session`, when authenticated, retains its existing keys and adds `data` containing the current session object's complete JSON value. It performs no filtering unless separately requested through the session-data route and continues to expose no internal bearer or credential fields.

### Reads and field projection

GET without `fields` returns the stored JSON object directly. `fields` is a comma-separated list of non-empty dot paths. For example, `?fields=theme,preferences.format` returns:

```json
{
  "theme": "dark",
  "preferences": {
    "format": "compact"
  }
}
```

Every selected path is present in the result. Missing leaves, including paths beneath absent or scalar intermediates, use JSON `null`; a concrete stored null is preserved as null. Nested object shape is reconstructed from the requested paths. If one path is a prefix of another, selecting the whole object at that prefix includes the complete stored value; otherwise merge sibling projections without duplication. Reject empty dot components and ambiguous dot/comma-bearing key selections with 422. A slash, including a leading slash, is a literal character in a field name; GET selections are not JSON Pointers. Arrays remain values; this query syntax selects object fields, not array indices.

### Writes and concurrency

PUT requires a JSON object body and replaces the entire stored object. PATCH accepts a standard RFC 6902 JSON Patch array, normally with `application/json-patch+json`, and uses the `jsonpatch` package for JSON Pointer, `add`, `remove`, `replace`, `move`, `copy` and `test` behaviour. Removed keys are absent; stored null values are retained and distinguishable from absence. Successful writes return 204 with an empty body.

Reject non-finite numbers in request JSON and in the resulting object, including NaN, Infinity and numeric overflow, with a safe 422 before persistence. Validate every object key in the replacement or resulting patched object before persistence. A rejected update does not modify the stored object. Patch failure messages, including failed `test` operations, are converted to safe 422 responses rather than exposing library exception strings or input values.

SQLite does not provide useful row-level `SELECT ... FOR UPDATE` exclusion for this workload. Use optimistic compare-and-swap updates in both shared write paths:

1. Read the target row and current object through the async ORM.
2. Compute the full replacement or patched result from that exact value and validate it.
3. Issue one conditional async ORM update matching the stable record ID and exact previously read JSON value.
4. Commit only if that update reports the row changed; if another writer won the race, reload and recompute against the latest object.
5. Retry bounded contention rather than applying a stale patch. A still-contended request fails using the existing retryable server failure convention and never reports success for an unapplied update.

PUT retries its whole replacement against the latest identity/version check, so the last successfully applied PUT wins without reviving removed keys. PATCH retries by applying the operation list to each newly observed value, preserving concurrent patches to different fields and applying removal/test operations to the value actually current at commit. Reuse a normalised JSON representation for comparison consistent with Tortoise's JSONField encoding. Do not hold a transaction open across arbitrary client work or treat `select_for_update()` as sufficient protection on SQLite.

### Missing authenticated CSRF cookie

Before resolving or renewing a cookie-authenticated browser session, require a valid CSRF cookie signed for that session. A pre-login or invalid cookie cannot restore access to the prior session. If it is missing, treat the browser as unauthenticated: session inspection reports unauthenticated and starts the existing pre-login flow, while protected data, notification, logout and forwarded endpoints reject the session. Do not issue a replacement authenticated CSRF cookie or expose a recovery endpoint. Keep the current pre-login CSRF binding and the header-and-cookie validation for unsafe operations. Clear stale browser session cookies through the existing invalid-session handling; do not infer that the server-side session has been revoked merely because the browser lost its cookie.

## Error handling and output rendering

| Failure | Response and state |
|---|---|
| Missing, expired, revoked or otherwise invalid account/session identity | Existing 401 authentication response; no data read or mutation. Browser cookie handling retains current behaviour. |
| Valid identity without a required cross-account grant | 403 before target lookup. Own-account access needs no scope. |
| PUT body is not an object, patch representation is malformed or selection syntax is invalid | 422 identifying `invalid_data`, `invalid_patch` or `invalid_fields` without echoing submitted or stored values. |
| A replacement/patch introduces a dot or comma in any object key | 422 with safe field validation detail; object unchanged. |
| A syntactically valid patch cannot be applied, including failed `test` | 422 with safe patch failure detail; object unchanged. |
| Successful PUT/PATCH | 204, empty body. |
| Valid identity persists but the update remains contended after bounded retries | Retryable server failure, not false success; latest stored data remains intact. |
| Storage or backend state cannot be established | Existing service-unavailable/error mapping with secret-safe diagnostics and no data values in errors or logs. |
| Authenticated CSRF cookie missing | Session inspection returns unauthenticated and prepares the existing pre-login flow; protected browser operations return 401 without renewing the prior session. |

Sanitise route validation errors for these operations instead of accepting default validation responses that may include input values. Never include stored data in error messages or logs. Reads return the JSON object itself; field projection returns only its nested object hierarchy. Successful mutations do not echo the object.

## Capability impact (proposed)

- **ADDED — `session-account-application-data`:** Define the newly shared account/session application-data lifecycle, field projection, validation, replacement, patching and concurrency contract.
- **MODIFIED — `provider-sessions`:** Associate application data with each session, terminate its access with the session and remove retained data during revocation/cleanup.
- **MODIFIED — `encrypted-account-store`:** Add account/session JSON objects to fresh encrypted persistence and account/session deletion behaviour.
- **MODIFIED — `async-sqlcipher-persistence`:** Record application data as protected at-rest persistent data.
- **MODIFIED — `management-api`:** Add the authenticated core account-data provider route, shared semantics and session-status response data, without adding a provider session-data route.
- **MODIFIED — `browser-session-rest-boundary`:** Forward browser account data to core auth-guide operations, serve session data directly against the current cookie session, and treat a missing authenticated CSRF cookie as unauthenticated.

Existing account-token lifecycle and password-login contracts remain unchanged; the design uses the established identity for each route rather than introducing a new token type.

## Test strategy

Use test-first slices against the real public APIs and existing asynchronous test fixtures, with focused new application-data tests plus integration coverage in the account-store, sessions, management-API, password-login and endpoint-domain suites.

- **Both models:** Assert `{}` defaults, whole reads, one/multiple top-level selections, nested selection, missing intermediates/leaves, stored null, prefix merging and invalid selectors.
- **Replacement:** Exercise complete PUT replacement, non-object and recursive invalid-key rejection, null values, no partial changes and 204 responses.
- **Patching:** Exercise complete supported RFC 6902 behaviour, JSON Pointer escaping, invalid pointers/types, failed `test`, recursive key rejection, safe 422 errors and atomic failures without leakage of stored data.
- **Concurrency:** Overlap public PATCH requests for different keys and prove all updates remain. Interleave whole replacements and patches deterministically to prove latest-value patch application, no stale writes and last-successful-PUT semantics.
- **Managed account data:** Exercise own-account access without scopes, managed reads and writes with each authorised grant held by both account and token, missing or mismatched grants, 403 before target lookup, revocation and grant changes during writes, and browser forwarding.
- **Strict JSON:** Reject non-finite numeric constants and overflow in PUT and PATCH, including nested values; preserve stored data and return safe 422 errors.
- **Field names:** Select literal slash-prefixed and nested slash-bearing keys without treating them as JSON Pointers.
- **Identity and isolation:** Accept independent and session-bound account tokens for core account data, require current cookie/session identity for session data, prevent unauthorised cross-account and cross-session access, and reject expired/revoked sessions even before cleanup.
- **Lifecycle:** Prove account data across multiple sessions and logout, session-data isolation between successive sessions, revocation/expiry cleanup and account-deletion removal.
- **Security:** Assert internal account/session credentials and CSRF values never occur in application data responses, provider responses, logs or errors. Retain SQLCipher restart/persistence evidence and secret-redaction coverage.
- **HTTP/schema:** Verify forwarded account-data and direct cookie-session GET/PUT/PATCH operations, normal account authorisation, absence of `/api` session-data operations, applicable provider and browser OpenAPI documents, cookie/CSRF behaviour on writes, no-store responses and route inventories.
- **Missing CSRF:** Remove the authenticated CSRF cookie while retaining the session cookie. Assert unauthenticated inspection, 401 on direct and forwarded protected routes, no renewal of the old session, and successful re-entry to the existing login flow.

Run focused and full foreground pytest using the project's source-environment command, then Ruff lint/format checks, ty, Bandit, package build and configured pre-commit checks before declared verification. Reconcile the proposed capability impacts against implemented behaviour before archival.
