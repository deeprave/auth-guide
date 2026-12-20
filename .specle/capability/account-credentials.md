# Capability: Account credentials

## Purpose

Protect account passwords with fixed Argon2id verifiers and define their
management lifecycle.

## Requirement: Password verifier protection

The provider SHALL persist only Argon2id password verifiers, never plaintext
passwords or bearer values. Verifiers SHALL use 64 MiB memory, three
iterations, parallelism four, a 16-byte salt, and a 32-byte hash. It SHALL not
automatically rehash. Missing, inactive, and passwordless accounts SHALL use
the same unknown-password verification path.

### Scenario: Credential storage is inspected
- **WHEN** stored account data is examined through the supported test interface
- **THEN** it contains neither plaintext passwords nor bearer values

## Requirement: Password replacement policy

Account creation, self-service replacement, and administrator reset SHALL
require at least 12 password characters without maximum or composition rule. A
failed initial verifier operation SHALL leave no account record.
`must_change_password` SHALL default false, be set for bootstrap and resets,
and clear after successful self-service replacement.

### Scenario: A user replaces a password
- **WHEN** an active account replaces its own password
- **THEN** the verifier is stored and `must_change_password` is cleared

## Requirement: Authenticated password changes and recovery

Self-service password changes SHALL require the current password. An authorised administrator SHALL be able to reset a password without the current password, including their own. A valid purpose-bound recovery code SHALL allow a password change without a session and verify the current email. Recovery links use the `/rest/v1/password-recovery/confirm` hand-off. Self-service and recovery SHALL clear the password-change flag; administrator resets SHALL set it. Each successful change SHALL hand off a security email without waiting for SMTP or returning a delivery outcome.

### Scenario: Recovery code changes a password
- **WHEN** an eligible account presents its current, unexpired and unused password-recovery code with a valid new password
- **THEN** the provider consumes the code, updates the password, verifies the current email and creates no session

## Requirement: Public signup password policy

Public signup SHALL require a password of at least 12 characters containing uppercase and lowercase letters, a digit and a permitted special character. It SHALL reject a whole dictionary word after case-folding and removing digits and punctuation, using a bundled word list. These extra rules SHALL NOT change privileged administrator account creation or password reset.

### Scenario: A dictionary word is decorated
- **WHEN** a public signup password becomes a dictionary word after digits and punctuation are removed
- **THEN** signup is rejected

## Requirement: Password-change notification rendering

Password-change security email SHALL use the shared provider renderer without altering the password, session or asynchronous notification lifecycle.

### Scenario: A password changes
- **WHEN** a password-change security notification is prepared
- **THEN** the notification is rendered as a multipart email and handed off using the existing lifecycle
