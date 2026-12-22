# Add session and account application data

## Problem and outcome

Applications need a flexible server-side JSON store for temporary session state and durable user preferences. The current `SessionRecord` and `AccountRecord` associate identity and provider-managed state but do not expose an application-owned JSON object. Provide two separately scoped stores with identical access and update semantics, backed by the existing encrypted provider database and authenticated APIs.

## Scope and independence

Session data belongs to one session and ends with it; account data follows the account across sessions and is removed with the account. Both default to `{}` and are opaque to provider authentication and authorisation. Expose authenticated whole-object and multiple-field reads, with nested paths preserving the original JSON shape and null for missing fields; full replacement and atomic RFC 6902 patching use the same shared logic for both models. Field names cannot contain dots or commas. Successful writes return 204; invalid input or an unappliable patch returns 422 without partial changes. Concurrent patches use the latest object; the last applied PUT replaces it.

The existing provider session and account records and their bearer authentication are implemented. This change must be independently implementable using those interfaces, with no dependency on the separately queued `add-ui-session-support`. The previously discussed browser routes `/rest/v1/session/data` and `/rest/v1/accounts/me/data` and provider route `/api/v1/accounts/me/data` are integration context, not an assumption that the proposed browser boundary or path migration exists. Select the concrete standalone provider routes at design time from the interfaces then implemented; if the browser boundary is already implemented, integrate with it without requiring a future change. The internal session bearer and all provider-managed credentials remain outside application data.

If browser sessions are already implemented, provide a way for an active browser session to obtain its session-bound CSRF value when the authenticated CSRF cookie is missing. This lets the browser resume protected mutations and logout. Decide how to store and expose the value during planning; it belongs to the session, not account data, and retrieval must preserve the existing same-origin protections. This is a deferred finding from `add-ui-session-support`, not a dependency on that unimplemented change.

## Evidence and verification direction

`src/auth_guide/accounts/models.py` defines the existing account and session models; `src/auth_guide/accounts/sessions.py` and `src/auth_guide/management_api.py` implement session access and authorised account operations. `.specle/capability/provider-sessions.md` and `encrypted-account-store.md` describe the current provider contracts. No existing capability supplies the requested application data stores; this definition takes ownership of data-related scope removed from `add-ui-session-support`.

Test observable API behaviour for both stores, field selection and missing values, JSON Patch and validation, atomicity and concurrent updates, account and session isolation and lifetimes, account deletion, secret exclusion, at-rest storage and schema documentation. When browser sessions exist, test CSRF recovery for an active session and rejection for invalid or expired sessions. Use fresh initialisation; no upgrade or compatibility work is required.
