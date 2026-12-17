# Secure password changes and recovery

## Problem and outcome

The existing authenticated self-service endpoint accepts a replacement password without requiring the current password, revoking sessions or sending a notification. Provide distinct provider API support for authenticated self-service changes, authorised administrator resets of another account, and email-based recovery when the current password is unknown.

## Scope and boundaries

- Self-service password changes require the account's current password and an authenticated account bearer.
- An authorised administrator can reset another account's password, or their own through the administrator reset operation, without supplying the current password. Preserve the separate administrator reset operation and its authorisation.
- A public, unauthenticated recovery request sends a separate, single-use, expiring password-recovery link to an eligible account's registered email address. Use one shared table for email-verification and password-recovery codes, with an explicit purpose that prevents one type being used as the other. Recovery codes expire after 24 hours, are cleaned up automatically, and the most recent verification or recovery request invalidates the previous code regardless of purpose, even if delivery fails. Only one code may be outstanding per account; out-of-order delivery does not change validity. The request returns the same neutral response whether or not an eligible account exists, including on SMTP failure; it does not claim an email was sent, and delivery failures are recorded in secret-safe server logs. A valid recovery code authenticates setting a new password without an existing session or the previous password; an email-verification code cannot be used for recovery. Successful recovery marks the associated current email verified and does not create a login session.
- The provider supplies API requests, responses and email delivery. UI pages, forms and other UI components are outside this change. The provider handles a recovery-link HTTPS GET by transferring its code in a short-lived browser-readable secure cookie and redirecting to a configurable HTTPS UI password-reset location on the same hostname. The UI submits the code and replacement password to the provider; retrieving the link does not change a password or consume the code.
- The existing session and SMTP services are implemented prerequisites. A successful self-service change, email recovery or administrator reset revokes all of the affected account's sessions and their associated credentials, but not independently user-generated account tokens. Successful self-service changes, email recovery and administrator resets send a password-change notification and are not rolled back solely because notification fails.

## Decisions to resolve during design

Determine the remaining API contract. Specify how callers, including the existing CLI, adapt to the self-service contract.

## Verification direction

Exercise the three caller and authentication paths, password validation, code expiry and replay, account-enumeration resistance, secret-safe errors, self-service session revocation and preservation of user-generated tokens, administrator authorisation, notification outcomes, and compatibility of existing public interfaces.
