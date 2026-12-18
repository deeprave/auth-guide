# Changelog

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
