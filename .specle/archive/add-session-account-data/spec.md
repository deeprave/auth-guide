# Add session and account application data

## Problem and outcome

Applications need a flexible server-side JSON store for temporary session state and durable user preferences. The current `SessionRecord` and `AccountRecord` associate identity and provider-managed state but do not expose an application-owned JSON object. Provide two separately scoped stores with identical access and update semantics, backed by the existing encrypted provider database and authenticated APIs.

## Scope and independence

Session data belongs to one session and ends with it; account data follows the account across sessions and is removed with the account. Both default to `{}` and are opaque to provider authentication and authorisation. Expose authenticated whole-object and multiple-field reads, with nested paths preserving the original JSON shape and null for missing fields; full replacement and atomic RFC 6902 patching use the same shared logic for both models. Field names cannot contain dots or commas; slash-prefixed names in GET selections are literal keys. Requests containing non-finite numbers are rejected without modifying stored data. Successful writes return 204; invalid input or an unappliable patch returns 422 without partial changes. Concurrent patches use the latest object; the last applied PUT replaces it.

The provider session and account records, account bearer authentication and browser-session cookie boundary are implemented. `/rest/...` paths serve Svelte-facing session resources, while `/api/...` paths serve core auth-guide data operations. Session data belongs only at `/rest/v1/session/data`, authenticated by the current session cookie, and must not have a provider `/api` counterpart. Account data belongs at core `/api/v1/accounts/me/data`; `/rest/v1/accounts/me/data` forwards that operation through the browser boundary using the session's server-held account bearer. Account holders may access and modify their own account data without scopes. Managed GET, PUT and PATCH operations at `/api/v1/accounts/{account_id}/data` also allow reading and modification of another account’s data when both the caller account and presented token hold either `guide:admin` or `accounts:manage`; browser forwarding provides the corresponding `/rest` operations. The internal session bearer and all provider-managed credentials remain outside application data.

A browser missing a valid session-bound authenticated CSRF cookie is no longer authenticated and must log in again, even if its session cookie survives. Do not renew or recover that session through browser routes; preserve the existing pre-login CSRF flow and protected-mutation checks. This supersedes the earlier deferred recovery approach from `add-ui-session-support`.

## Evidence and verification direction

`src/auth_guide/accounts/models.py` defines the existing account and session models; `src/auth_guide/accounts/sessions.py` and `src/auth_guide/management_api.py` implement session access and authorised account operations. `.specle/capability/provider-sessions.md` and `encrypted-account-store.md` describe the current provider contracts. No existing capability supplies the requested application data stores; this definition takes ownership of data-related scope removed from `add-ui-session-support`.

Test observable API behaviour for both stores, field selection and missing values, JSON Patch and validation, atomicity and concurrent updates, account and session isolation and lifetimes, account deletion, secret exclusion, at-rest storage and schema documentation. Test that browsers missing the authenticated CSRF cookie cannot use or renew a session and can begin login again. Use fresh initialisation; no upgrade or compatibility work is required.
