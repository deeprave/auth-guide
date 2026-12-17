# Proposed capability changes

## Updated: account-credentials

Retain existing Argon2id and password policy requirements. Require current-password verification for the self-service route; retain privileged administrator reset without current password, including self-targeting. Permit a valid purpose-bound recovery code to change a password and verify the current email without a session. Clear the password-change flag on self-service and recovery; set it on administrator reset. Hand off an email after each successful password change without waiting for SMTP or returning a delivery outcome.

### Scenario: Recovery code changes a password
- **WHEN** an eligible account presents its current, unexpired and unused password-recovery code with a valid new password
- **THEN** the provider consumes the code, updates the password, verifies the current email and creates no session

## Updated: provider-sessions

Preserve existing lifecycle and user-generated token independence. Authenticated changes preserve the identified current session if it belongs to the affected account and revoke its other sessions and linked tokens; recovery revokes all. A preserved session can receive a session-scoped UI notification which is not retained for future sessions.

### Scenario: Password changes
- **WHEN** a password is changed through any supported path
- **THEN** other session and refresh credentials and linked tokens fail, an identified current session is preserved, and independently generated tokens remain valid

## Updated: provider-email-verification

Preserve email-verification one-time use and cleanup, and change newly issued verification and recovery codes to a 60-minute expiry. Share the existing table with purpose-marked recovery codes, allowing one outstanding code per account across both purposes. Each new eligible request invalidates the previous code regardless of purpose and delivery outcome; coordinate requests so an earlier request cannot replace a later one. Verification and recovery email delivery are handed off without waiting for SMTP. Existing verification codes survive migration and remain verification-only.

### Scenario: Recovery replaces verification
- **WHEN** a recovery code is requested while an email-verification code is outstanding
- **THEN** the prior verification code is invalidated and only the recovery code can be used for its own purpose

## Updated: management-api

Preserve existing routes, administrator authorisation, session management and verification hand-off except for the explicitly changed self-service password request. Add current-password verification for self-service and public recovery request, safe cookie-and-redirect hand-off, and recovery completion. Return neutral recovery-request outcomes independent of account existence and email delivery; verification login outcomes must not claim SMTP acceptance. Protect secrets in validation errors and omit SMTP outcomes from password-change responses; email is handed off without waiting.

### Scenario: Recovery is requested
- **WHEN** any caller requests recovery for an email address
- **THEN** the response is the same regardless of eligibility or SMTP delivery, and does not claim that an email was sent

### Scenario: Administrator resets own password
- **WHEN** an authorised administrator targets their own account through an administrator reset route
- **THEN** the reset does not require the current password

## Updated: provider-administration-cli

Preserve existing administration commands. The self-service password command prompts privately for current and replacement passwords; the authorised administrator reset command remains separate.

### Scenario: CLI self-service change
- **WHEN** an account holder changes their password using the CLI
- **THEN** the CLI supplies the current password and replacement to the self-service API without echoing either

Sources: `requirements.md`, `design.md`, `tasks.md`; current capability records named above.
