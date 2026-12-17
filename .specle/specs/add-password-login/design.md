# Design

## Overview

Add an unauthenticated HTTPS password-login operation to the existing management API. It authenticates credentials, handles the existing account-bound email verification flow and invokes internal session creation. It returns the session credentials, the session-bound account token and `must_change_password`. The UI decides whether to navigate to its password-change screen; the provider does not enforce the flag as an access restriction. Public signup and the UI remain outside this change.

## Architecture

`POST /v1/sessions/login` → normalised email lookup → existing password verifier → optional account-bound verification confirmation or password-gated verification email → existing session service → JSON response.

Reuse `AccountStore.verify_password`, `EmailVerificationService` and `SessionService`, and the runtime's existing service wiring. Session creation remains internal: this endpoint requires credentials, not an existing account token. Coordinate current account state at issuance so an inactive account or an unverified current email cannot receive a session. A submitted code is checked even if the email is already verified. Preserve the existing session lifecycle, current-grant authorisation and independently managed user tokens.

## API and data

Accept a JSON object with `email`, `password` and optional `verification_code`. Normalise and validate email with the existing account rules. A successful response is JSON containing `access_token`, `refresh_token`, `account_token`, `access_expires_at`, `refresh_expires_at` and Boolean `must_change_password`; use `Cache-Control: no-store`. Token lifetimes follow session configuration, defaulting to 24 and 36 hours, and account token scopes follow current account grants. Do not redirect or render a provider UI. Existing session and Guide endpoints retain their contracts.

When no code is supplied for a correctly authenticated unverified account, issue a replacement verification email and return a distinct `verification_email_sent` outcome only after SMTP accepts it; no session is created. The existing verification service invalidates any previous code on replacement and codes expire after 24 hours. A provided code must be valid for the authenticated account and its current email; confirmation consumes it before session issuance. An invalid code denies login, including for an already verified account. Password verification always precedes confirmation or delivery. Recheck the current active state inside the verification issuance transaction before creating a link; reject an account that is deactivated or expired before issuance.

## Error handling

Return a generic 401 for unknown or inactive accounts, incorrect passwords and invalid verification codes, without identifying the account. Use a safe, non-secret error when delivery is rejected or uncertain, and never claim it was sent. If the account is deleted during login, map a missing-account lookup to generic 401; handle unavailable services without leaking internal exceptions. Ensure malformed request validation never echoes passwords or codes, including when multiple fields are invalid. Never log passwords, codes or bearer credentials.

## Test strategy

Use observable HTTPS API and service tests: success and current grants; true and false password-change flags without provider enforcement; unknown, inactive and wrong-password failures; valid, invalid, expired, replayed and wrong-account codes; wrong passwords do not consume codes; verified and unverified paths; replacement email, SMTP acceptance and failure; malformed secret-bearing requests; account expiry or deactivation before link issuance; deletion during login; absence of session records after rejected or verification-required attempts; token and session lifecycle compatibility. Exercise the repository's documented test and CI quality gates.

## Capability impact

- **MODIFIED: management-api** — add the password-login contract and safe responses while retaining internal-only session creation.
- **MODIFIED: provider-sessions** — document password login as an authenticated caller of internal session issuance and the credentials returned.
- **MODIFIED: provider-email-verification** — document password-gated code confirmation and resend integration; retain existing link and nonce semantics.
