# Changelog

## v0.9.1 - 2026-12-31

### Breaking changes

- Request bodies are limited to 100,000 bytes by default; configure `request_body_limit_bytes` to allow a different size. Oversized requests receive HTTP 413.

### Fixed

- Prevent browser mutations rejected by CSRF validation from extending the session's inactivity timeout.
- Return the appropriate error when a managed account becomes unavailable during an account-data write, and report malformed PATCH bodies as `invalid_patch`.
- Include the authenticated session fields in the browser OpenAPI response description.
- Reject declared oversized requests before reading their bodies and close HTTP/1.1 connections when rejected request data remains unread.

## v0.9.0 - 2026-12-30

### Breaking changes

- Provider operations previously under `/v1/` now use `/api/v1/`; browser-facing verification and password-recovery hand-offs use `/rest/v1/`. `POST /v1/authenticate` remains available for Guide compatibility.
- The provider session login, inspection, refresh and logout endpoints have been removed. Browser clients use the new `/rest/v1/session` endpoints and no longer receive a refresh token.
- The old `/openapi.json` is replaced by separate `/api/openapi.json` and `/rest/openapi.json` descriptions.
- Existing v0.8.0 provider state has no supported in-place upgrade path. This release supports fresh provider initialisation, including the updated session schema and a dedicated CSRF signing secret.

### Added

- Same-origin browser sessions provide password login, session inspection, logout and acknowledgement of password-change notifications. The browser receives an opaque HttpOnly session cookie; its account API bearer stays in encrypted server-side storage.
- Applications can store separate encrypted JSON objects for an account and each browser session. Account data persists across sessions; session data ends with its session. Authenticated clients can read whole objects or selected fields, replace them, and apply atomic JSON Patch updates. Authorised administrators can access another account's data.
- Browser requests can use `/rest/v1/` to reach provider management operations with the session's server-held bearer and the provider's normal authorisation.

### Changed

- Browser sessions use a configurable sliding inactivity timeout, defaulting to 30 minutes. A browser without a valid session-bound CSRF cookie must log in again; state-changing browser requests require the matching CSRF header.
- Browser session and forwarded responses use `Cache-Control: no-store`, including errors. Forwarding preserves encoded paths and queries and translates provider-local redirects to the browser namespace.

## v0.8.0 - 2026-12-18

### Added

- Password login and account-bound sessions, with rotating access, refresh and session-specific account tokens: `POST /v1/sessions/login`, `GET` and `DELETE /v1/sessions/me`, and `POST /v1/sessions/refresh`.
- Optional public signup at `POST /v1/accounts/signup`, email verification at `GET /v1/email-verification/confirm`, and password recovery at `POST /v1/password-recovery`, `GET /v1/password-recovery/confirm` and `POST /v1/password-recovery/complete`.
- Encrypted SMTP delivery with system certificate trust, namespace-scoped secrets, and editable multipart email templates with local CSS.

### Changed

- Accounts expose email verification state. Self-service password changes require the current password; password changes and recovery revoke affected sessions and asynchronously hand off security email when SMTP is configured, without guaranteeing delivery.
- Session-bound account tokens follow the account's current grants, while independently issued tokens retain their own lifecycle.
- Updated runtime and development dependencies, and added required CI verification and GitHub Actions dependency locking.

### Fixed

- Reject login and avoid issuing verification links when an account becomes inactive or expires during authentication.
- Report current grants when listing session-bound account tokens.

## v0.7.1 - 2026-12-05

- Fix regression due to unexpected startup changes in tortoise-orm v1.1.9.

## v0.7.0 - 2026-12-05

- Maintenance release; dependency updates.

## v0.6.0 - 2026-11-13

### Breaking changes

- Provider state filenames are now namespace-specific. Before upgrading, manually
  rename `auth-guide.lifecycle.lock`, `auth-guide.sqlite3`, `auth-guide.pid`,
  `auth-guide.meta.json`, `certificates.json`, and `config.toml` to
  `{namespace}.lifecycle.lock`, `{namespace}.sqlite3`, `{namespace}.pid`,
  `{namespace}.meta.json`, `{namespace}-certificates.json`, and
  `{namespace}-config.toml`, respectively. Legacy filenames are not read.
