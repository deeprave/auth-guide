# Capability: Provider email verification

## Purpose

Verify control of a provider account’s current email address.

## Requirement: Issue and consume verification links

The provider exposes an asynchronous verification service that creates an account-bound nonce verifier with a 60-minute expiry and emails a configurable provider confirmation URL whose hand-off path is `/rest/v1/email-verification/confirm`. Issuing a replacement always invalidates the previous nonce, even if replacement delivery is rejected or uncertain. Email delivery is handed off without waiting for SMTP; responses do not claim delivery and secrets do not appear in ordinary errors or logs. A trusted caller can atomically confirm a valid nonce only for the authenticated account and its associated current email, then consume the nonce; expired records are cleaned up automatically.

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

## Requirement: Shared verification and recovery codes

Verification and password-recovery codes SHALL share one table and carry distinct purposes. Only one code may be outstanding per account across both purposes. Each new eligible request invalidates the previous code regardless of purpose or delivery outcome; requests are coordinated so an earlier request cannot replace a later one. Existing verification codes survive migration and remain verification-only.

### Scenario: Recovery replaces verification
- **WHEN** a recovery code is requested while an email-verification code is outstanding
- **THEN** the prior verification code is invalidated and only the recovery code can be used for its own purpose

## Requirement: Public signup verification

Public signup SHALL initiate email verification immediately using asynchronous delivery hand-off, without claiming delivery. A subsequent valid login for an unverified account can request a replacement link.

### Scenario: Verification delivery fails
- **WHEN** a signup verification email is not delivered and the user later submits valid login credentials
- **THEN** the account remains unverified and the provider requests a replacement verification email

## Requirement: Verification and recovery message rendering

Verification and recovery email SHALL use the shared provider renderer and provide the action link in both plain-text and HTML alternatives. Code issuance, replacement, expiration and asynchronous hand-off remain unchanged.

### Scenario: A verification message is rendered
- **WHEN** the provider prepares verification email
- **THEN** its HTML and plain-text alternatives carry the same verification link
