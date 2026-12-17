# Capability: Provider email verification

## Purpose

Verify control of a provider account’s current email address.

## Requirement: Issue and consume verification links

The provider exposes an asynchronous verification service that creates an account-bound nonce verifier with a 24-hour expiry and emails a configurable provider confirmation URL. Issuing a replacement always invalidates the previous nonce, even if replacement delivery is rejected or uncertain. SMTP acceptance is reported truthfully and secrets do not appear in ordinary errors or logs. A trusted caller can atomically confirm a valid nonce only for the authenticated account and its associated current email, then consume the nonce; expired records are cleaned up automatically.

### Scenario: A replacement email fails

- **WHEN** a new verification link is issued and the email is rejected or its acceptance is uncertain
- **THEN** the previous link is invalid and the caller is not told that the new email was sent

### Scenario: A verification link is replayed

- **WHEN** an already consumed or expired nonce is presented
- **THEN** it cannot verify the email address

### Scenario: An email address changes

- **WHEN** a nonce issued for an earlier address is presented
- **THEN** it cannot verify the current address

## Requirement: Password-login verification

Password login verifies credentials before consuming a submitted code or issuing a verification email. Confirmation is bound to the authenticated account and its current email. An account that is expired or deactivated before issuance cannot produce a verification link.

### Scenario: Incorrect credentials accompany a code
- **WHEN** a login submits incorrect credentials and a verification code
- **THEN** the provider rejects login without consuming the code or issuing a verification email
