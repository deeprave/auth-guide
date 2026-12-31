# Proposed capability changes

## Updated: browser-session-rest-boundary

For unsafe browser requests with a valid session-bound CSRF cookie, validate the matching CSRF header before renewing the server-side session. Invalid session identities remain 401; invalid or missing CSRF headers on otherwise valid sessions remain 403. Safe requests do not require the header.

- **WHEN** an unsafe request with an active session has an invalid CSRF header, **THEN** return 403 without renewing its idle expiry.

## Updated: management-api

The API SHALL limit incoming request bodies to a configurable number of bytes, defaulting to 100,000, and return 413 for oversized requests. This does not impose a limit on stored document size or patch expansion. The browser session OpenAPI response SHALL describe both authenticated and unauthenticated shapes.

- **WHEN** a request body exceeds the configured limit, **THEN** reject it with 413 without executing the requested operation. A valid oversized Content-Length is rejected before the body is read; HTTP/1.1 connections with unread rejected data are closed.
- **WHEN** a client reads the browser OpenAPI schema, **THEN** the documented session responses include the fields actually returned.

## Updated: session-account-application-data

A managed write SHALL distinguish invalid caller identity (401), insufficient authority (403) and a deleted or expired target account (404). Malformed PATCH bodies SHALL report `invalid_patch`; malformed PUT bodies SHALL report `invalid_data`.

- **WHEN** an authorised managed target disappears during a write, **THEN** return 404 rather than falsely reporting an invalid caller or denied authority.
- **WHEN** a PATCH body is malformed, **THEN** return 422 with `invalid_patch` without changing data.
