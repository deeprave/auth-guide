# Design

## Overview and capability impact

Add a provider-owned email verification service, an encrypted verification record, and an unauthenticated HTTPS confirmation endpoint. The endpoint transfers the emailed nonce to a browser cookie and redirects to a configured login page without changing account or nonce state. Add **Provider email verification**; update **Management API** with the confirmation endpoint and **Provider server lifecycle** with verification cleanup. Preserve existing **Account email verification state** and **Provider email delivery** behaviour.

The management UI is a separate project and does not yet have a login page. This change provides the provider request and redirect response; rendering the requested messages belongs to the separate UI work. The future password-login and signup changes invoke the service; neither is a prerequisite for the provider work.

## Architecture and data

A public async verification service receives an account from a trusted internal caller and uses the existing provider-owned SMTP service. Generate a high-entropy, URL-safe nonce and persist only its verifier, the account reference, the current email snapshot and a 24-hour expiry in the encrypted account store. A migration adds the verification table and ensures only the current outstanding verification for an account is usable.

Issue and replacement atomically invalidate any prior nonce and create the new record before attempting SMTP. This invalidation applies even when SMTP rejects the message or its acceptance is uncertain. Do not hold a database transaction open during SMTP. Return or propagate distinct safe delivery outcomes, and report that an email was sent only after confirmed acceptance; keep the newly issued nonce usable until expiry or replacement if acceptance is uncertain.

Confirmation consumes the nonce at most once. In a database transaction, validate its verifier and expiry against the trusted caller’s authenticated account and that account’s current email snapshot, set `email_verified` only if the account and address match, and delete the nonce on successful use. A wrong-account attempt must not consume the nonce. Invalid, expired, replayed and address-mismatched values do not verify an address. Concurrent confirmations, resends and email changes must not make an old nonce valid again or allow more than one successful consumption. Expired entries are removed by an owned asynchronous cleanup task under the provider runtime, with the same lifecycle discipline as session cleanup.

## HTTPS and UI contract

The emailed URL points to a configured, externally reachable provider HTTPS URL with the nonce encoded as a query value. A GET must be safe: it neither confirms the code nor modifies account or nonce state. It sets a short-lived, host-only browser-readable cookie containing the code and redirects to the configured login page. It never puts the code or account details in the redirect URL and serves no UI. The provider and UI use HTTPS and share a hostname; ports may differ. Reject HTTP login URLs, including localhost; preserve configured login query parameters.

Use a `verification_code` cookie with a five-minute maximum age, `Secure`, `SameSite=Lax`, path `/`, no Domain attribute, and no `HttpOnly`, so the Svelte UI can transfer it into a hidden login field and clear it. This cookie contains a secret: it grants verification authority for its account when combined with correct credentials. Do not log it or expose it in ordinary errors. The provider response uses no-store and no-referrer protections; access logs must redact query values. No authentication or verification decision is based on the cookie alone.

The separate password-login change validates credentials first. If a code was submitted, it calls the account-bound verification service and creates a session only if the code is valid for that account; an invalid code denies login even for an already-verified account. With no submitted code, an unverified account is denied login and follows the existing password-gated verification email flow. A verified account without a code may log in. The UI displays outcomes beneath the login entry, using white text on green for success and white text on red for errors in light and dark modes. The provider presents no UI and exposes no public endpoint to consume a code independently of login.

Creating an account through the existing administrator API does not send a verification email. The separate password-login change verifies the password before requesting an email for an unverified account without a submitted code; it issues no session and, only on confirmed SMTP acceptance, returns an outcome for the login page to say the email was sent. Wrong credentials do not send email. The separate public-signup change already specifies verification initiation at signup.

## Errors and testing

When SMTP is absent or fails, expose a safe failure to the caller without claiming success. Distinguish an uncertain SMTP outcome using the existing delivery exceptions; do not log nonce values, message contents or credentials. Do not add unauthenticated resend-by-email or account-enumerating endpoints.

Test the service, persistence and HTTPS endpoint through observable behaviour: creation and 24-hour expiry, replacement even on failed or uncertain send, single-use and concurrent confirmation, changed addresses, cleanup, SMTP outcomes, missing configuration, and safe redirects and nonce-cookie handling without secret leakage. Verify the existing administrator API does not send email at account creation. Exercise the UI outcome contract and record the separate UI implementation boundary. Run the repository's CI and pre-commit gates.
