# Summary: Password login

## Summary

The provider accepts account credentials over HTTPS and creates account-bound sessions after email verification.

## Outcome

The UI receives session credentials, a session-bound account token and the advisory password-change flag. Unverified accounts receive a verification email only after password authentication.

## What changed

Login integrates existing account password verification, email verification and session services. Invalid credentials or verification codes do not create sessions. Expired and deactivated accounts cannot receive verification links.

## Key decisions and limits

The provider serves no login UI and does not enforce the password-change flag. Public signup and UI navigation remain separate work.
