# Add email verification

## Problem and outcome

Accounts need a reliable way to prove control of an email address. Send a provider URL containing a nonce. A safe GET transfers the code to a short-lived browser-readable cookie and redirects to login without changing account state. A trusted caller can consume the code once for the matching account and current address.

## Scope and dependencies

Depends on `add-email-delivery` for TLS-protected SMTP and `track-email-verification` for account state. Use a local verification table with per-record expiry. A replacement link always invalidates its predecessor, including when replacement delivery fails or is uncertain. The verification-link destination and login-page location are configurable HTTPS URLs on the same hostname; HTTP login URLs are unsupported. Password login validates credentials before consuming a submitted code; it and the UI are separate work. The separate UI work presents success and error messages below the login entry with white text on green and red backgrounds respectively, in light and dark modes. Nonce encoding, URL construction and error contracts require design. Administrator-created accounts wait for a login attempt with the correct password before their first verification email. No verification secret may appear in logs. Login policy is owned by `add-password-login`.

## Verification direction

Exercise send, resend, confirmation, replay, expiration, address changes, SMTP failure and automatic cleanup through public interfaces.
