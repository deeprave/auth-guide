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
