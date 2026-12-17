# Design

## Overview

Extend the provider HTTPS API and existing CLI for three password-changing paths: self-service with current-password verification, authorised administrator reset, and unauthenticated email-code recovery. All successful paths revoke the affected account's sessions and session-bound tokens, preserve independently generated account tokens, and send a password-change notification. SMTP notification failure does not roll back a completed password change. No provider UI is rendered.

## Architecture

- Self-service request → authenticated account bearer → verify current password → validate and hash replacement → atomically update password and revoke sessions → send notification.
- Administrator reset → require existing account-management grant → resolve target, including the administrator's own account → atomically update password and revoke target sessions → send notification; current password is not required.
- Recovery request → normalise email → replace the account's outstanding purpose-marked code and send the recovery link when eligible → return the same neutral response for all account and delivery outcomes.
- Recovery-link GET → transfer the code in a secure, browser-readable short-lived cookie → redirect to configured HTTPS UI reset location on the same hostname. GET never consumes the code or modifies an account.
- Recovery submission → validate policy and account-bound current-address recovery code → atomically consume the code, replace the password, mark the current email verified and revoke sessions → send notification. No login session is created.

Use existing owned async Argon2 and SMTP boundaries, session services, configuration and verification-link patterns. Keep password hashing outside database transactions; after hashing, atomically recheck relevant account, password and code state before committing password changes, code consumption and session revocation. A failure of any database mutation rolls back the security state. Notifications occur after commit; report their outcome without rolling back. Coordinate session refresh and session issuance with revocation so a concurrent operation cannot retain a session created from credentials superseded by the password update.

## API and data

Extend `POST /v1/accounts/me/password` to accept `current_password` and the existing `password` replacement field. Preserve administrator reset routes and their existing `accounts:manage` authorisation and selectors, including self-targeting; no current password is required. Keep account response fields and add an explicit notification outcome distinguishing SMTP acceptance from failure. Update `auth-guide account password` to prompt for the current password and replacement without echoing either; administrative CLI reset remains separate.

Add `POST /v1/password-recovery` to accept an email and return a neutral 202 response, for example `{"status":"accepted"}`, regardless of whether the account is eligible or SMTP accepts the email. Do not claim that an email was sent. Record delivery failures in secret-safe server logs. Add a configurable provider recovery-link HTTPS URL and configurable HTTPS UI reset location, validated using existing same-host URL policy. A safe `GET /v1/password-recovery/confirm` transfers the code in a distinct short-lived Secure, browser-readable, host-only cookie, redirects without the code in the location, and sets no-store and no-referrer. Add `POST /v1/password-recovery/complete` with the code and replacement password; it returns the result and notification outcome, not session credentials.

Extend the existing verification table with an explicit purpose (`email_verification` or `password_recovery`) and preserve its one-record-per-account constraint. Migrate existing records as email verification without invalidating them. Store only a verifier for an opaque random code and the current email snapshot. The last verification or recovery request replaces the previous code regardless of purpose, before delivery and even on delivery failure; out-of-order email delivery does not change validity. Recovery codes expire after 24 hours; existing cleanup covers both purposes. Matching requires account, purpose, current address, expiry and one-time consumption; a recovery code cannot verify through the email-verification login flow and vice versa. Email change invalidates outstanding codes.

Self-service and recovery clear `must_change_password`; administrator reset retains the established behaviour of setting it. Recovery verifies the current email as part of the same successful transaction.

## Error handling

Return generic authentication or code failures without secrets and reject unknown, inactive, expired, replayed, wrong-purpose or address-mismatched recovery attempts. Preserve the existing password minimum. Input validation for all affected password endpoints must not echo current or replacement passwords or codes, including when multiple fields are invalid. Do not expose credentials in logs, cookies beyond the deliberate short-lived code transfer, ordinary responses or notifications. Recovery-request failures are indistinguishable in the public response. A change that committed but whose notification fails remains successful, with a truthful notification outcome. Keep existing unrelated API semantics.

## Output

Responses are JSON except for the redirect hand-off. Successful password-change responses retain applicable account fields and report notification acceptance or failure. The public recovery request's neutral response does not identify the account or delivery status. Do not add UI pages or presentation rules.

## Test strategy

Use behavioural tests for schema migration preserving outstanding verification codes, last-request-wins across purposes, expiry, cleanup, replay, current-address and purpose binding, safe GET hand-off and configuration, neutral recovery outcomes including SMTP failures, and secret-safe validation. Exercise self-service correct/incorrect current password and policy, administrator authorisation and self-target reset, recovery without session, email verification, all-session and linked-token revocation with independent tokens retained, notifications and delivery failures, concurrency at security state transitions, and CLI prompts. Run the project CI and pre-commit gates.

## Capability impact

- **MODIFIED: account-credentials** — current-password self-service, privileged resets, recovery, notification and flag state.
- **MODIFIED: provider-sessions** — revoke all account sessions and linked tokens after each password-changing path.
- **MODIFIED: provider-email-verification** — share purpose-marked one-per-account codes with recovery and last request wins across purposes.
- **MODIFIED: management-api** — secure password endpoints and unauthenticated recovery and link hand-off.
- **MODIFIED: provider-administration-cli** — require current password for self-service CLI change while retaining administrator reset.
