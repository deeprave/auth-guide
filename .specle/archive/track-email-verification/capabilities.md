# Proposed capability changes

These are proposed changes, not current behaviour.

## Updated: Encrypted account store

Persist `email_verified` for the current account email. New accounts default to false except accounts created with `guide:admin`; migrate existing accounts with that grant to true and others to false. A changed stored normalised email clears verification; an unchanged value preserves it. Subsequent administrator grant additions do not verify an address.

### Scenario: Existing administrator is migrated

- **WHEN** an existing account holds `guide:admin` at migration
- **THEN** its current email is marked verified

### Scenario: An email changes

- **WHEN** an account's normalised stored email changes
- **THEN** its verification state is cleared atomically

## Updated: Management API

Return email verification state with account responses and preserve existing email validation and normalisation. Client account requests cannot set verification directly.

### Scenario: Account state is read

- **WHEN** an authorised caller reads an account
- **THEN** the response includes whether the current email is verified
