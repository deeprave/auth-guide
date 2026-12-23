# Summary: Browser-facing server-side sessions

## Summary

Auth-guide provides browser-facing sessions with an opaque HttpOnly session cookie and keeps the session-bound API bearer in encrypted server-side storage.

## Outcome

Browser requests use `/rest/v1/...` and are forwarded to provider operations with the session bearer. Sessions survive provider restarts, use database-clock sliding inactivity expiry, and revoke their linked token on logout or expiry.

## What changed

The browser boundary supports password login, session inspection, CSRF-protected notification acknowledgement and logout. It preserves encoded path and query boundaries, translates provider-local redirects and prevents caching. Fresh provider initialisation creates a namespaced CSRF signing secret. Obsolete provider session endpoints are removed.

## Key decisions and limits

The browser does not receive the session's API bearer or a refresh token. Independently issued API tokens remain available through token management. Recovery of missing authenticated CSRF state is deferred to `add-session-account-data`.
