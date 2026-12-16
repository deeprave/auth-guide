# Add email verification

## Problem and outcome

Accounts need a reliable way to prove control of an email address. Send a confirmation URL containing a nonce and accept it once to mark the associated current address verified.

## Scope and dependencies

Depends on `add-email-delivery` for TLS-protected SMTP and `track-email-verification` for account state. Use a local verification table with per-record expiry. Nonce encoding, URL construction, resend and errors require a concrete API contract during design. No verification secret may appear in logs. Login policy is owned by `add-password-login`.

## Verification direction

Exercise send, resend, confirmation, replay, expiration, address changes, SMTP failure and automatic cleanup through public interfaces.
