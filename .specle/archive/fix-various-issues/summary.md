# Summary: Release feedback fixes

## Summary

Browser session mutations, account-data errors and request-body handling now follow the intended API behaviour, with complete browser-session response descriptions.

## What changed

- CSRF-rejected browser mutations no longer renew a session.
- Managed account-data writes distinguish caller and target failures; malformed PATCH requests receive the appropriate error code.
- Request bodies have a configurable 100,000-byte default limit. Oversized declarations are rejected before reading and unfinished HTTP/1.1 requests close the connection.
- Browser session OpenAPI descriptions include authenticated and unauthenticated response fields.

## Key decisions and limits

The request-body limit does not limit stored document size or JSON Patch expansion. Safe browser requests do not require a CSRF header.
