# Design

## Context

`AccountStore.start()` configures Tortoise with connection initialisation
disabled so that runtime startup does not implicitly create or migrate an
encrypted database. In the installed Tortoise version, that path does not
finalise model query metadata. The server then checks migration readiness and
starts Uvicorn, but the first bearer-token lookup cannot filter by `verifier`.

## Goals / Non-Goals

**Goals:**

- Initialise the existing account store sufficiently for normal model queries.
- Retain explicit database creation and migration controls.
- Prove a reopened, bootstrapped provider can authenticate through HTTPS.

**Non-Goals:**

- Changing the database schema, migration files, tokens, or API routes.
- Applying pending migrations at runtime.
- Altering detached-process lifecycle mechanics.

## Decisions

### Use complete Tortoise initialisation for ordinary runtime startup

Initialise the configured Tortoise connection during `AccountStore.start()` so
the ORM finalises model metadata before a handler issues a query. Tortoise
connection initialisation is lazy with respect to opening the database and is
separate from its explicit database-creation option; it does not replace the
existing migration-readiness check.

The alternative—retaining connection-less initialisation and invoking internal
metadata-finalisation APIs—would couple auth-guide to non-public ORM internals
and duplicate Tortoise setup behaviour.

### Exercise a reopened provider rather than only an initialising store

The regression test will bootstrap a provider, close the initialising store,
then construct the runtime-facing store and management server. It will send a
trusted HTTPS request with the initial bearer token and assert successful
authentication. This covers the lifecycle boundary where the defect occurs.

The existing in-process management test is not sufficient because it serves
from the same store instance used to initialise the database.

## Risks / Trade-offs

- [Opening the configured database reveals a missing or invalid prerequisite
  earlier] → Existing startup error handling reports the failure and the
  migration-readiness check remains non-mutating.
- [ORM initialisation behaviour changes in a future dependency version] → The
  reopened-provider regression test protects the required observable outcome.

## Migration Plan

Deploy as an application update. No database migration or operator data change
is required. If a regression is observed, roll back the application update;
the change does not mutate database schema or migration state.
