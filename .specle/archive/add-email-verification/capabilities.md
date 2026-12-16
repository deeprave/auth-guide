# Proposed capability changes

These are proposed changes, not current behaviour. Sources: this change's requirements and design.

## Added: Provider email verification

### Requirement: Issue and consume verification links

The provider exposes an asynchronous verification service that creates an account-bound nonce verifier with a 24-hour expiry and emails a configurable provider confirmation URL. Issuing a replacement always invalidates the previous nonce, even if replacement delivery is rejected or uncertain. SMTP acceptance is reported truthfully and secrets do not appear in ordinary errors or logs. A trusted caller can atomically confirm a valid nonce only for the authenticated account and its associated current email, then consume the nonce; expired records are cleaned up automatically.

#### Scenario: A replacement email fails

- **WHEN** a new verification link is issued and the email is rejected or its acceptance is uncertain
- **THEN** the previous link is invalid and the caller is not told that the new email was sent

#### Scenario: A verification link is replayed

- **WHEN** an already consumed or expired nonce is presented
- **THEN** it cannot verify the email address

#### Scenario: An email address changes

- **WHEN** a nonce issued for an earlier address is presented
- **THEN** it cannot verify the current address

## Updated: Management API

Add a safe unauthenticated HTTPS GET that transfers the verification code in a short-lived, browser-readable secure cookie and redirects to the configured HTTPS login page on the same hostname without consuming the code or changing account state. Reject HTTP login URLs, including localhost. The redirect never includes the code or account details and uses no-store and no-referrer protections. Password login owns credential validation and code consumption. Preserve existing account, authentication, session and access-control requirements. Administrator account creation does not automatically send verification mail.

#### Scenario: An automated client follows the verification link

- **WHEN** a client follows the verification GET without submitting a password login
- **THEN** the account remains unverified and the code remains usable

## Updated: Provider server lifecycle

Add owned asynchronous cleanup of expired verification records to the provider lifecycle, preserving existing session cleanup, startup and reload behaviour.

#### Scenario: A verification nonce expires

- **WHEN** the provider's cleanup runs after its expiry
- **THEN** the expired verification record is deleted
