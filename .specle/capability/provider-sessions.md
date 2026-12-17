# Capability: Provider sessions

## Purpose

Provide revocable, account-bound sessions for management clients.

## Requirement: Manage server-side sessions

The provider SHALL create sessions internally for authenticated active accounts,
using opaque random access and refresh credentials with hashed verifiers and an
account reference. Access and refresh lifetimes default to 24 and 36 hours and
are configurable. Session data exposes identity and effective permissions without
exposing secrets.

### Scenario: A session is refreshed
- **WHEN** a valid refresh credential is used
- **THEN** session credentials and the linked account token rotate atomically

### Scenario: A refresh credential is reused
- **WHEN** a previously used refresh credential is presented
- **THEN** the entire associated session and its current credentials are revoked

### Scenario: A session ends
- **WHEN** the session is logged out, revoked or expires
- **THEN** its account token no longer authorises requests and expired state is cleaned up without deleting a still-valid refresh credential

## Requirement: Password-login session issuance

Successful password login invokes internal session creation after credentials and email verification. The returned session-specific account token is limited to the account's current grants. User-generated account tokens have an independent lifecycle.

### Scenario: Password login creates a session
- **WHEN** an eligible account successfully logs in with its password
- **THEN** the provider creates the configured session pair and session-bound account token and returns their raw credentials once

## Requirement: Password-change session lifecycle

Authenticated password changes SHALL preserve the identified current session only when it belongs to the affected account and revoke other affected sessions and their linked tokens. Recovery SHALL revoke all affected sessions. Independently generated account tokens retain their own lifecycle. A preserved session can receive a session-scoped UI notification, which SHALL be deleted on hand-off or session revocation and SHALL NOT transfer to future sessions.

### Scenario: Password changes
- **WHEN** a password is changed through any supported path
- **THEN** other sessions and their linked credentials are revoked, an identified current session is preserved, and independently generated tokens remain valid
