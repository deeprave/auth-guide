# Add password login

## Problem and outcome

The provider verifies passwords internally, but `POST /v1/authenticate` requires an existing bearer and is a Guide-facing decision endpoint. Provide a public password-to-session contract for the management UI.

## Scope and dependencies

Depends on `define-sessions` for the session pair and on `add-email-verification` for the verified-email prerequisite. After verifying the password, validate any submitted verification code for that same account and current email before issuing a session; an invalid code denies login even when the account is already verified. Without a code, login is denied while the account email is unverified. For an unverified account without a code, initiate a fresh verification email (the first for an administrator-created account) and return an outcome for the login page; report it as sent only after SMTP acceptance. Wrong credentials do not trigger the email, and accounts deactivated or expired before issuance must not generate a link. Account deletion during login returns a generic authentication failure. Successful login returns `must_change_password` for the UI to handle, without enforcing password change as an access restriction. The identifier, response shape and exact failure semantics need a contract; preserve existing Guide authentication.

## Verification direction

Exercise successful login and generic rejection for wrong credentials, unknown and inactive accounts; account-bound verification code submission after correct credentials, invalid and replayed code rejection, password-gated resend for an unverified account and safe SMTP failures; verify session issuance and secret-safe logging.
