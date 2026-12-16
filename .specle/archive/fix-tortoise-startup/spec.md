# Fix tortoise startup

Imported from OpenSpec; historical statements are source-reported.

## Why

A freshly bootstrapped provider can report HTTPS readiness but returns HTTP 500
for every bearer-authenticated management request. Detached runtime startup
loads Tortoise without finalising model query metadata, so token resolution
cannot filter by its persisted verifier.

## What Changes

- Make ordinary account-store startup prepare Tortoise query metadata before
  management handlers can authenticate bearer tokens.
- Preserve non-mutating startup: provider startup must neither create a
  database nor apply migrations.
- Cover a bootstrapped provider reopening through the runtime path and serving
  a valid authenticated HTTPS management request.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `encrypted-account-store`: ordinary startup must make an existing, migration-ready
  account store queryable without changing its explicit database or migration lifecycle.
- `provider-server-lifecycle`: a ready provider must make the existing HTTPS
  management API usable with its bootstrapped administrator credentials.

## Impact

- Affects `AccountStore.start()` and the runtime path that calls it.
- Adds regression coverage around a closed-and-reopened provider database and
  bearer-authenticated HTTPS management API access.
- Does not change management API routes, credentials, database schema, or
  dependencies.
