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
