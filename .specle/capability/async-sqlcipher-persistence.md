# Capability: Async sqlcipher persistence

## Purpose

Ensure the reference provider's persistent account data is protected at rest.

## Requirement: Encrypted persistent database

The reference provider SHALL store persistent account data in an encrypted database.

### Scenario: Account data is persisted

- **WHEN** the reference provider writes persistent account data
- **THEN** it is stored in the encrypted database

### Scenario: A browser session retains its API bearer

- **WHEN** the provider persists the session-bound bearer required for browser forwarding
- **THEN** the bearer is stored in a dedicated field in the encrypted database

## Requirement: Protected application data

The provider SHALL persist account and session application-data objects and their updates in the SQLCipher-protected database, separate from provider credentials.

### Scenario: Application data is persisted
- **WHEN** an application writes account or session data
- **THEN** the complete object is protected by the encrypted database
