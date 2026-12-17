# Secure password changes and recovery

## Problem and outcome

The existing authenticated self-service endpoint accepts a replacement password without requiring the current password, revoking sessions or sending a notification. Provide distinct provider API support for authenticated self-service changes, authorised administrator resets of another account, and email-based recovery when the current password is unknown.

## Scope and boundaries

- Self-service password changes require the account's current password and an authenticated account bearer.
- An authorised administrator can reset another account's password, or their own through the administrator reset operation, without supplying the current password. Preserve the separate administrator reset operation and its authorisation.
- A public, unauthenticated recovery request sends a separate, single-use, expiring password-recovery link to an eligible account's registered email address. Use one shared table for email-verification and password-recovery codes, with an explicit purpose that prevents one type being used as the other. New verification and recovery codes expire after 60 minutes, are cleaned up automatically, and the most recent verification or recovery request invalidates the previous code regardless of purpose, even if delivery fails. Only one code may be outstanding per account; eligible requests are ordered across both purposes and out-of-order processing or delivery cannot make an earlier request win. Verification and recovery email delivery are handed off without waiting for SMTP. The request returns the same neutral response whether or not an eligible account exists, without waiting for SMTP; it does not claim an email was sent, and delivery failures are recorded in secret-safe server logs. A valid recovery code authenticates setting a new password without an existing session or the previous password; an email-verification code cannot be used for recovery. Successful recovery marks the associated current email verified and does not create a login session.
- The provider supplies API requests, responses and email delivery. UI pages, forms and other UI components are outside this change. The provider handles a recovery-link HTTPS GET by transferring its code in a short-lived browser-readable secure cookie and redirecting to a configurable HTTPS UI password-reset location on the same hostname. The UI submits the code and replacement password to the provider; retrieving the link does not change a password or consume the code.
- The existing session and SMTP services are implemented prerequisites. Authenticated changes preserve the caller's current session only if it belongs to the affected account and revoke that account's other sessions; recovery revokes all sessions. Independently user-generated tokens remain valid. All three paths hand off security email without waiting or reporting SMTP outcomes. The UI can receive a notification scoped to a preserved current session; notifications are not retained for future sessions.

## Decisions to resolve during design

Determine the remaining API contract. Specify how callers, including the existing CLI, adapt to the self-service contract.

## Verification direction

Exercise the three caller and authentication paths, password validation, code expiry and replay, account-enumeration resistance, secret-safe errors, self-service session revocation and preservation of user-generated tokens, administrator authorisation, notification outcomes, and compatibility of existing public interfaces.
