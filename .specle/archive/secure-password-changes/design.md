# Design

## Overview

Extend the provider HTTPS API and existing CLI for three password-changing paths: self-service with current-password verification, authorised administrator reset, and unauthenticated email-code recovery. Authenticated paths preserve the caller's current session when it belongs to the affected account and revoke its other sessions and linked credentials; recovery revokes all. Independent tokens remain valid. Security emails are handed off without waiting, and a preserved session receives a session-scoped UI notification. No provider UI is rendered.

## Architecture

- Self-service request → authenticated account bearer → verify current password → validate and hash replacement → atomically update password and revoke other sessions, preserving the caller session → enqueue session notification and hand off security email.
- Administrator reset → require existing account-management grant → resolve target, including the administrator's own account → atomically update password and revoke target sessions other than an identified current session belonging to the target → hand off security email; current password is not required.
- Recovery request → establish ordering and create the eligible account recovery code without awaiting SMTP → hand off email delivery to a provider-owned background operation → return the same neutral response. Verification-email issuance follows the same ordering and asynchronous delivery approach; the login outcome must not claim SMTP acceptance.
- Recovery-link GET → transfer the code in a secure, browser-readable short-lived cookie → redirect to configured HTTPS UI reset location on the same hostname. GET never consumes the code or modifies an account.
- Recovery submission → validate policy and account-bound current-address recovery code → atomically consume the code, replace the password, mark the current email verified and revoke sessions → hand off security email. No login session is created.

Use existing owned async Argon2 and SMTP boundaries, session services, configuration and verification-link patterns. Keep password hashing outside database transactions; after hashing, atomically recheck relevant account, password and code state before committing password changes, code consumption and session revocation. A failure of any database mutation rolls back the security state. Security emails are handed off after commit to a provider-owned asynchronous component with an explicit lifecycle; do not block API responses or report SMTP outcomes. Log delivery failures without secrets. No durable or account-level notification queue is introduced. Coordinate session refresh and session issuance with revocation so a concurrent operation cannot retain a session created from credentials superseded by the password update.

## API and data

Extend `POST /v1/accounts/me/password` to accept `current_password` and the existing `password` replacement field. Preserve administrator reset routes and their existing `accounts:manage` authorisation and selectors, including self-targeting; no current password is required. Keep account response fields without an SMTP outcome. Identify the current session from the presented session-bound account token and preserve it only when it belongs to the affected account; independently issued bearer tokens do not identify a session. Update `auth-guide account password` to prompt for the current password and replacement without echoing either; administrative CLI reset remains separate.

Add `POST /v1/password-recovery` to accept an email and return a neutral 202 response, for example `{"status":"accepted"}`, regardless of whether the account is eligible or SMTP accepts the email. Do not claim that an email was sent. Record delivery failures in secret-safe server logs. Add a configurable provider recovery-link HTTPS URL and configurable HTTPS UI reset location, validated using existing same-host URL policy. A safe `GET /v1/password-recovery/confirm` transfers the code in a distinct short-lived Secure, browser-readable, host-only cookie, redirects without the code in the location, and sets no-store and no-referrer. Add `POST /v1/password-recovery/complete` with the code and replacement password; it returns the result without SMTP outcomes or session credentials.

Extend the existing verification table with an explicit purpose (`email_verification` or `password_recovery`) and preserve its one-record-per-account constraint. Migrate existing records as email verification without invalidating them. Store only a verifier for an opaque random code and the current email snapshot. The last eligible verification or recovery request replaces the previous code regardless of purpose, before delivery and even on delivery failure. Establish request ordering before background work and guard issuance so an older request cannot replace a newer request; wrong-password attempts must not invalidate a valid code. Out-of-order email delivery does not change validity. New verification and recovery codes expire after 60 minutes; existing cleanup covers both purposes. Matching requires account, purpose, current address, expiry and one-time consumption; a recovery code cannot verify through the email-verification login flow and vice versa. Email change invalidates outstanding codes.

Self-service and recovery clear `must_change_password`; administrator reset retains the established behaviour of setting it. Recovery verifies the current email as part of the same successful transaction.

## Error handling

Return generic authentication or code failures without secrets and reject unknown, inactive, expired, replayed, wrong-purpose or address-mismatched recovery attempts. Preserve the existing password minimum. Input validation for all affected password endpoints must not echo current or replacement passwords or codes, including when multiple fields are invalid. Do not expose credentials in logs, cookies beyond the deliberate short-lived code transfer, ordinary responses or notifications. Recovery-request failures are indistinguishable in the public response. A change that committed remains successful regardless of subsequent email delivery failure; API responses do not report delivery outcomes. Keep existing unrelated API semantics.

## Output

Responses are JSON except for the redirect hand-off. Successful password-change responses retain applicable account fields and do not report SMTP outcomes. Session data includes queued session-scoped notifications for the UI; they are removed when handed off and are deleted transactionally when the session is revoked. The public recovery request's neutral response does not identify the account or delivery status. Do not add UI pages or presentation rules.

## Test strategy

Use behavioural tests for schema migration preserving outstanding verification codes, last-request-wins across purposes, expiry, cleanup, replay, current-address and purpose binding, safe GET hand-off and configuration, neutral recovery outcomes including SMTP failures, ordered overlapping recovery and verification requests, 60-minute expiry for both purposes, asynchronous verification-email hand-off, and secret-safe validation. Exercise self-service correct/incorrect current password and policy, administrator authorisation and self-target reset, recovery without session, email verification, current-session preservation, revocation of other sessions and linked tokens with independent tokens retained, asynchronous notifications and delivery failures, concurrency at security state transitions, and CLI prompts. Run the project CI and pre-commit gates.

## Capability impact

- **MODIFIED: account-credentials** — current-password self-service, privileged resets, recovery, notification and flag state.
- **MODIFIED: provider-sessions** — preserve the affected current session when identified, revoke other sessions and linked tokens, and expose session-scoped UI notifications.
- **MODIFIED: provider-email-verification** — share purpose-marked one-per-account codes with recovery and last request wins across purposes.
- **MODIFIED: management-api** — secure password endpoints and unauthenticated recovery and link hand-off.
- **MODIFIED: provider-administration-cli** — require current password for self-service CLI change while retaining administrator reset.
