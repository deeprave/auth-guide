# Proposed capability changes

## Updated: account-credentials

Retain existing Argon2id and password policy requirements. Require current-password verification for the self-service route; retain privileged administrator reset without current password, including self-targeting. Permit a valid purpose-bound recovery code to change a password and verify the current email without a session. Clear the password-change flag on self-service and recovery; set it on administrator reset. Send a notification after each successful password change without rolling back on SMTP failure.

### Scenario: Recovery code changes a password
- **WHEN** an eligible account presents its current, unexpired and unused password-recovery code with a valid new password
- **THEN** the provider consumes the code, updates the password, verifies the current email and creates no session

## Updated: provider-sessions

Preserve existing lifecycle and user-generated token independence. Each successful self-service change, recovery or administrator reset atomically revokes all account sessions and their linked account tokens.

### Scenario: Password changes
- **WHEN** a password is changed through any supported path
- **THEN** existing session and refresh credentials and their linked account tokens fail, while independently generated account tokens remain valid

## Updated: provider-email-verification

Preserve email-verification semantics and existing 24-hour expiry, one-time use, cleanup and replacement behaviour. Share the existing table with purpose-marked recovery codes, allowing one outstanding code per account across both purposes. Each new request invalidates the previous code regardless of purpose and delivery outcome. Existing verification codes survive migration and remain verification-only.

### Scenario: Recovery replaces verification
- **WHEN** a recovery code is requested while an email-verification code is outstanding
- **THEN** the prior verification code is invalidated and only the recovery code can be used for its own purpose

## Updated: management-api

Preserve existing routes, administrator authorisation, session management and verification hand-off except for the explicitly changed self-service password request. Add current-password verification for self-service and public recovery request, safe cookie-and-redirect hand-off, and recovery completion. Return neutral recovery-request outcomes independent of account existence and email delivery, protect secrets in validation errors, and distinguish notification failure after successful password changes.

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
