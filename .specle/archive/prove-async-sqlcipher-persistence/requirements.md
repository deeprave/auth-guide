# Requirements

Imported OpenSpec change requirements; they describe the source change, not independent verification.

## Async sqlcipher persistence

### Encrypted persistent database

The reference provider SHALL store persistent account data in an encrypted database.

#### Scenario: Account data is persisted
- **WHEN** the reference provider writes persistent account data
- **THEN** it is stored in the encrypted database
