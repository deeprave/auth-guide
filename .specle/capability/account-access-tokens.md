# Capability: Account access tokens

## Purpose

Issue, delegate, list, label, and revoke opaque account-bound bearer tokens.

## Requirement: Opaque non-expiring tokens

The provider SHALL issue `agt_`-prefixed opaque 256-bit bearers, persist only a
SHA-256 verifier and non-secret metadata in the token record. User-generated token values are returned only on creation; a browser session's internal bearer is also retained in its dedicated encrypted session field and is not returned to the browser. User-generated tokens SHALL not expire and remain valid until revoked or their owner
becomes inactive. Session-specific tokens SHALL follow their associated session lifecycle.

### Scenario: A token is issued
- **WHEN** the provider creates an access token
- **THEN** the token record contains only its verifier and non-secret metadata; an independently issued raw bearer is returned exactly once

### Scenario: A token owner becomes inactive
- **WHEN** a token's owning account becomes inactive
- **THEN** the provider rejects the token without mutation

## Requirement: Token lifecycle

Accounts MAY hold multiple labelled tokens. Labels are required and are the only
mutable property; scopes, verifiers, and raw values are immutable. Revocation
SHALL permanently delete a token. For user-generated tokens replacement is create-then-revoke and SHALL
not be atomic. Listings SHALL return all visible non-secret metadata; session-bound
token scopes reflect current account grants while independent tokens retain stored scopes.

### Scenario: A token is revoked
- **WHEN** its owner or an authorised manager revokes it
- **THEN** the provider permanently deletes its record

## Requirement: Constrained token issuance

Active accounts SHALL issue their own token; callers with `tokens:manage` SHALL
issue for another active account. Requested scopes SHALL be a subset of both
the presenting token's scopes and the receiving account's current grants.
An explicit account selector, including one identifying the presenting account,
SHALL require `tokens:manage` before the provider resolves it.

### Scenario: A broader token is requested
- **WHEN** an issuer requests an unavailable scope
- **THEN** the provider rejects the request without creating a token

### Scenario: An unauthorised explicit selector is supplied
- **WHEN** a caller without `tokens:manage` supplies an account UUID or email
  selector for token listing or issuance
- **THEN** the provider rejects the request without resolving that selector

## Requirement: Session-bound account tokens

Session-specific account tokens SHALL use the account’s current grants and SHALL
be rejected when their associated session is missing, expired or revoked. A browser session's token remains unchanged during that session and is revoked with it; user-generated tokens remain independent.

### Scenario: A session-bound token is used after session expiry
- **WHEN** a session-specific account token is presented after its session ends
- **THEN** the provider rejects it independently of cleanup timing

### Scenario: An independent token is used
- **WHEN** a user-generated account token is presented
- **THEN** its independent validation and revocation behaviour remains in force
