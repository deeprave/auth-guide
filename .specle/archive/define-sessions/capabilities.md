# Proposed capability changes

These are proposed changes, not current behaviour. Sources: this change's requirements and design.

## Added: Provider sessions

### Requirement: Manage server-side sessions

The provider creates sessions internally for already authenticated active accounts, using opaque random access and refresh credentials with hashed verifiers and an account reference. There is no public session-creation endpoint. Access and refresh lifetimes default to 24 and 36 hours and are configurable. Session data exposes account identity and effective permissions without exposing secrets.

#### Scenario: Refresh a session

- **WHEN** a valid refresh credential is used
- **THEN** the provider atomically rotates session credentials and the linked session-specific account token, invalidating the previous credentials

#### Scenario: Reuse a refresh credential

- **WHEN** a previously used refresh credential is presented
- **THEN** the provider revokes the complete associated session and current credentials

#### Scenario: End a session

- **WHEN** the session is logged out, revoked or expires
- **THEN** its session-specific account token no longer authorises requests, and expired state is cleaned up automatically without prematurely deleting a session with a valid refresh credential

## Updated: Account access tokens

Preserve the existing opaque non-expiring contract and lifecycle for user-generated account tokens. Add session-specific account tokens whose effective scopes are the account’s current grants. Token listings show current account grants for session-bound tokens while retaining stored scopes for independent tokens. Every use of such a token checks its associated session; missing, expired or revoked session state fails closed.

#### Scenario: Use a token from an ended session

- **WHEN** a session-specific account token is presented after its session access expires or is revoked
- **THEN** the provider rejects it independently of cleanup timing

#### Scenario: Use an independent token

- **WHEN** a user-generated account token is presented
- **THEN** its existing independent validation and revocation behaviour remains in force

## Updated: Management API and provider lifecycle

Add session inspection, refresh and logout operations over HTTPS with generic credential errors and no-store responses containing issued tokens. No public session-creation operation is added. Configure session lifetimes in the provider and run asynchronous expiry cleanup under the provider runtime, preserving explicit database migration and startup behaviour.

#### Scenario: Malformed refresh credential

- **WHEN** a refresh credential is supplied as a non-string JSON value
- **THEN** the provider responds with a generic 401 without echoing the credential, even when other request validation errors are present

#### Scenario: Concurrent refresh

- **WHEN** the same refresh credential is presented concurrently
- **THEN** at most one rotation succeeds and reuse revokes the associated session
