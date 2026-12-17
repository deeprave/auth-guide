# Proposed capability changes

## Updated: management-api

Retain all existing management and verification-link requirements. Add an unauthenticated HTTPS password-login operation that validates credentials and verified email before creating an internal session, returns session and account credentials with `must_change_password`, and protects secrets in responses, validation errors and logs. The flag is advisory to the UI and does not restrict provider access.

### Scenario: Password login succeeds

- **WHEN** an active account supplies valid credentials and its email is verified or an accompanying account-bound verification code is valid
- **THEN** the provider returns session credentials, the associated account token and the password-change flag without a redirect

### Scenario: A verification email is needed

- **WHEN** a correctly authenticated account remains active, has an unverified email and submits no verification code
- **THEN** the provider creates no session and reports that a replacement email was sent only after SMTP acceptance

### Scenario: A verification code is rejected

- **WHEN** the submitted code is invalid, expired, already used or belongs to another account or address
- **THEN** login is denied even if the email is already verified

## Updated: provider-sessions

Retain session management and lifecycle requirements. Password login invokes internal session creation after authentication and email verification; the returned session-specific account token is limited to current account grants. User-generated tokens remain independent.

### Scenario: Password login creates a session

- **WHEN** an eligible account successfully logs in with its password
- **THEN** the provider creates the configured session pair and session-bound account token and returns their raw credentials once

## Updated: provider-email-verification

Retain all existing issuance, replacement and confirmation requirements. Password login verifies credentials before consuming a submitted code or issuing an email; confirmation is bound to the authenticated account and its current email. An account that is expired or deactivated before issuance cannot produce a verification link.

### Scenario: Incorrect credentials accompany a code

- **WHEN** a login submits incorrect credentials and a verification code
- **THEN** the provider rejects the login without consuming the code or issuing a verification email

Sources: `requirements.md`, `design.md`, `tasks.md`; current `management-api`, `provider-sessions` and `provider-email-verification` capabilities.
