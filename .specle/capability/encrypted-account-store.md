# Capability: Encrypted account store

## Purpose

Persist auth-guide accounts and recognised grants in its encrypted local
database with explicit database and migration lifecycle controls.

## Requirement: Account persistence

The store SHALL create, list, update, and permanently remove complete account records.

### Scenario: An account is removed
- **WHEN** an administrator removes an account
- **THEN** its record and grants are permanently deleted without retention

## Requirement: Protected browser session bearer

The encrypted account store SHALL persist a browser session's recoverable account API bearer in a dedicated session field, separate from application data and token verifiers. It SHALL remain available across provider restarts and SHALL NOT be exposed to the browser or diagnostics.

### Scenario: A provider restarts
- **WHEN** an unexpired browser session is restored from the encrypted store
- **THEN** the provider can continue authorising its requests with the retained internal bearer

## Requirement: Account identity and validation

An account SHALL have an immutable UUID4 identifier, unique syntax-valid email, validated recognised-grant set, UTC creation timestamp, and optional UTC expiry and full name. The store SHALL preserve local-part spelling, lowercase the domain, enforce case-insensitive uniqueness, reject an identifier over 254 octets, and validate email, expiry, and grants before persistence.

### Scenario: An invalid account is saved
- **WHEN** an account has an invalid email, expiry, or recognised-grant set
- **THEN** the store rejects it without persistence

## Requirement: Expired account availability

Expired accounts SHALL be unavailable for authentication and authorisation but returned by explicit administrative queries.

### Scenario: An account expires
- **WHEN** its expiry is at or before the current UTC time
- **THEN** ordinary queries omit it and authentication fails, while an explicit
  administrative query returns it

## Requirement: Explicit database lifecycle

The store SHALL use `{namespace}.sqlite3` under the selected provider storage
root and obtain its named key through the complete selected provider storage
identity: canonical namespace and storage root. It SHALL create a database only through explicit initialisation, reject an existing
database or key, and never create a replacement key at ordinary startup.
Migrations SHALL be an explicit administrative operation. Missing or pending
migrations SHALL be a fatal non-mutating readiness result with a plan available
to the administration CLI. Ordinary startup of an existing, migration-ready store
SHALL make its persisted account and token records queryable without applying migrations.

### Scenario: A migration is pending
- **WHEN** readiness checks a database with unapplied migrations
- **THEN** it reports the pending state without modifying the database

### Scenario: A separate storage root is initialised
- **WHEN** an operator initialises a provider with a storage root distinct from
  an existing provider
- **THEN** the store creates or examines only the distinct database and named key

### Scenario: An existing store starts
- **WHEN** an existing account store has no pending migrations and starts
- **THEN** account and token queries can use the persisted fields without
  creating or migrating the database

## Requirement: Maintenance-extension boundary

tortoise-sqlcipher snapshot and key-rotation extensions SHALL NOT be exposed or
used by this reference provider or its administration CLI.

### Scenario: Provider maintenance is requested
- **WHEN** an operator uses the reference provider or its administration CLI
- **THEN** backup, restore, and database-key rotation are not offered

## Requirement: Email verification state

The store SHALL persist verification state for the current email. Accounts
created with `guide:admin` and existing accounts holding that grant at migration
SHALL start verified; other accounts SHALL default to unverified. Adding the
grant later SHALL NOT verify an email. Changing the stored normalised email
SHALL clear verification atomically; an unchanged value preserves it.

### Scenario: An existing administrator is migrated
- **WHEN** an existing account holds `guide:admin` at migration
- **THEN** its current email is marked verified

### Scenario: An email changes
- **WHEN** the stored normalised email changes
- **THEN** its verification state is cleared

## Requirement: Account and session application data

The encrypted store SHALL persist separate non-null application-owned JSON objects for accounts and sessions, each initially empty. Account deletion removes account data; revocation clears session data and expiry cleanup removes it. Fresh initialisation creates the required fields.

### Scenario: Fresh application data is created
- **WHEN** a new account or session is created
- **THEN** its application data starts as an independent empty object
