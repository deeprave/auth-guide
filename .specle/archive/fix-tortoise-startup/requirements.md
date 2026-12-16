# Requirements

Imported OpenSpec change requirements; they describe the source change, not independent verification.

## Encrypted account store

### Explicit database lifecycle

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

## Provider server lifecycle

### Provider service lifecycle

The provider CLI SHALL start the configured local provider as a background
service, stop it, report its status, restart it, and offer a foreground mode
for development or external supervision. Background startup SHALL use a
detached self-executing child rather than directly forking an active async
runtime. A successful start SHALL make the existing HTTPS management API
available using the configured TLS authority and account store, including
bearer authentication with credentials issued during explicit provider setup.

#### Scenario: Provider starts in the background
- **WHEN** an operator starts a configured provider without foreground mode
- **THEN** the CLI returns after the provider is ready and the HTTPS management
  API accepts trusted connections

#### Scenario: Provider runs in the foreground
- **WHEN** an operator requests foreground mode
- **THEN** the provider remains attached to the operator terminal until stopped

#### Scenario: A bootstrapped administrator authenticates after startup
- **WHEN** a provider starts after explicit setup and receives its initial
  administrator bearer over trusted HTTPS
- **THEN** its management API authenticates that bearer successfully
