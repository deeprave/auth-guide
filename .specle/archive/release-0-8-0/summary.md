# Summary: Release 0.8.0

## Summary

Auth-guide 0.8.0 adds backend support for account sessions, password login, public signup, email verification and password recovery.

## Outcome

The release updates package metadata and documents the available API and changes since 0.7.1.

## What changed

- Added session, account verification, signup and recovery endpoints.
- Added SMTP email delivery and editable multipart templates.
- Updated password security behaviour, dependencies and API documentation.

## Key decisions and limits

Security email is handed off asynchronously when SMTP is configured; delivery is not guaranteed. This reference implementation does not provide an upgrade procedure.
