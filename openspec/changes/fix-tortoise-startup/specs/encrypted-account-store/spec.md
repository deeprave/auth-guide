# Spec Delta

## MODIFIED Requirements

### Requirement: Explicit database lifecycle
The store SHALL use `auth-guide.sqlite3` under the provider configuration root.
It SHALL create a database only through explicit initialisation, reject an
existing database or key, and never create a replacement key at ordinary
startup. Migrations SHALL be an explicit administrative operation. Missing or
pending migrations SHALL be a fatal non-mutating readiness result with a plan
available to the administration CLI. Ordinary startup of an existing,
migration-ready store SHALL make its persisted account and token records
queryable without applying migrations.

#### Scenario: A migration is pending
- **WHEN** readiness checks a database with unapplied migrations
- **THEN** it reports the pending state without modifying the database

#### Scenario: An existing store starts
- **WHEN** an existing account store has no pending migrations and starts
- **THEN** account and token queries can use the persisted fields without
  creating or migrating the database
