# Capability: Provider sessions

## Purpose

Provide revocable, account-bound sessions for management clients.

## Requirement: Manage server-side sessions

The provider SHALL create browser sessions internally for authenticated active accounts, with an opaque access credential verifier, an account reference and a dedicated protected field for the actual session-bound account bearer. Browser sessions use a configurable sliding inactivity expiry, defaulting to 30 minutes, and do not use a refresh credential. Issuance, conditional renewal, linked bearer authorisation and expiry cleanup use database time.

### Scenario: A session is renewed
- **WHEN** a live browser session is used
- **THEN** its expiry is extended without rotating its linked account token

### Scenario: A session ends
- **WHEN** the session is logged out, revoked or expires
- **THEN** its account token no longer authorises requests and expired state is cleaned up

## Requirement: Password-login session issuance

Successful browser password login invokes internal session creation after credentials and email verification. The session-specific account token follows the account's current grants and remains server-side. User-generated account tokens have an independent lifecycle.

### Scenario: Password login creates a session
- **WHEN** an eligible account successfully logs in with its password
- **THEN** the provider creates the browser session and session-bound account token, returning only the opaque session identifier in an HttpOnly cookie

## Requirement: Password-change session lifecycle

Authenticated password changes SHALL preserve the identified current session only when it belongs to the affected account and revoke other affected sessions and their linked tokens. Recovery SHALL revoke all affected sessions. Independently generated account tokens retain their own lifecycle. A preserved session can receive a session-scoped UI notification, which SHALL remain until explicit acknowledgement or session revocation and SHALL NOT transfer to future sessions.

### Scenario: Password changes
- **WHEN** a password is changed through any supported path
- **THEN** other sessions and their linked credentials are revoked, an identified current session is preserved, and independently generated tokens remain valid

## Requirement: Session application data

Each session SHALL hold its own application-owned JSON object. The browser SHALL access only its current session's object; an account token SHALL NOT select session data, and no provider session-data route is exposed. Revocation clears the data; expiry prevents access and cleanup removes it.

### Scenario: A session ends with application data
- **WHEN** a session is logged out, revoked or expires
- **THEN** its application data is unavailable and is cleared or removed without affecting account data
