# Changelog

## v0.7.1 - 2026-12-05

- Fix regression due to unexpected startup changes in tortoise-orm v1.1.9.

## v0.7.0 - 2026-12-05

- Maintenance release; dependency updates.

## v0.6.0 - 2026-11-13

### Breaking changes

- Provider state filenames are now namespace-specific. Before upgrading, manually
  rename `auth-guide.lifecycle.lock`, `auth-guide.sqlite3`, `auth-guide.pid`,
  `auth-guide.meta.json`, `certificates.json`, and `config.toml` to
  `{namespace}.lifecycle.lock`, `{namespace}.sqlite3`, `{namespace}.pid`,
  `{namespace}.meta.json`, `{namespace}-certificates.json`, and
  `{namespace}-config.toml`, respectively. Legacy filenames are not read.
