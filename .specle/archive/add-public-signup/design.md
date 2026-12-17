# Design

## Overview and architecture

Add a configurable public signup operation to the HTTPS management API, disabled by default. Reuse account email normalisation, password hashing, verification issuance and provider-owned background email dispatch. Keep the privileged account-creation and password-reset contracts unchanged. Load a fixed bundled English word list once at provider startup using an asynchronous file interface; retain it in memory for signup validation. Bundle provenance, version and licence and verify the installed package includes it. Do not use the host dictionary or network at runtime.

`configuration → provider runtime → signup API → input validation → account store → verification preparation → background email`

Add a dedicated account-store creation path or explicit creation policy so public accounts persist `must_change_password=false` atomically, while existing administrator-created accounts continue to require a change. Reuse unique normalised-email enforcement and handle duplicate races as the same validation rejection. Prepare a verification code for an accepted account and hand off the prepared email without waiting for SMTP. A delivery failure leaves the account unverified; the existing login flow issues a replacement after valid credentials. No session or account token is created.

## API and data

Use `POST /v1/accounts/signup`, accepting only `email`, `password` and optional `full_name`. Apply existing email normalisation and check the 12-character minimum, upper and lower case, a digit and a character in the agreed special-character set. For the dictionary comparison, trim surrounding whitespace, remove digits and punctuation throughout, then case-fold and compare the resulting whole value to the bundled list; do not reject merely because a word occurs inside a longer value. Accept an empty name; for a non-empty name, require an alphabetic character and permit only Unicode alphabetic characters, spaces, apostrophes, hyphens and periods.

Return the same 422 `{"detail":"Invalid signup request"}` for malformed bodies, unexpected fields, invalid input and duplicate emails, without echoing submitted values. Return 403 when disabled. On acceptance, return `{"status":"verification_requested"}` without account details, credentials or delivery claims. Operational errors remain distinct from validation rejection and must not expose secrets.

Use a boolean `signup_enabled` configuration value defaulting to false, in the existing configuration file and runtime wiring. Validate enabled signup's verification prerequisites before accepting registrations so misconfiguration does not leave an account created without a usable verification flow. Treat background delivery failure separately from request validation. Preserve the existing 60-minute code lifecycle and login-based replacement.

## Capability impact

- **Updated: management-api** — configurable public signup with uniform rejection and an accepted response without credentials.
- **Updated: account-credentials** — signup-only complexity and bundled dictionary validation; existing administrative rules remain intact.
- **Updated: provider-email-verification** — public signup initiates verification with existing hand-off and login retry semantics.
- **Updated: provider-administration-cli** — provider configuration exposes the disabled-by-default signup setting.

## Testing

Use behavioural tests for configuration, exact response equivalence, email normalisation, name rules, all password boundaries and word-list normalisation, existing administrator password policy, duplicate races, no grants, no session and verification hand-off. Exercise SMTP failure followed by a valid login retry; inspect installed package resources and run configured CI-equivalent and pre-commit gates. Do not assert literal production word-list contents; use injected test dictionaries and representative observable cases.
