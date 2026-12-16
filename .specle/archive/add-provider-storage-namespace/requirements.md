# Requirements

Imported OpenSpec change requirements; they describe the source change, not independent verification.

## Encrypted account store

### Explicit database lifecycle

The store SHALL use `{namespace}.sqlite3` under the selected provider storage
root and obtain its named key through the complete selected provider storage
identity: canonical namespace and storage root. It SHALL create a database only through explicit initialisation, reject an existing
database or key, and never create a replacement key at ordinary startup.
Migrations SHALL be an explicit administrative operation. Missing or pending
migrations SHALL be a fatal non-mutating readiness result with a plan available
to the administration CLI.

#### Scenario: A migration is pending
- **WHEN** readiness checks a database with unapplied migrations
- **THEN** it reports the pending state without modifying the database

#### Scenario: A separate storage root is initialised
- **WHEN** an operator initialises a provider with a storage root distinct from
  an existing provider
- **THEN** the store creates or examines only the distinct database and named key

## Local tls authority

### Local CA configuration and identity

The provider SHALL resolve its local CA state under the selected provider
storage root and use the selected provider namespace for its private-key
references. It SHALL accept an explicit library configuration root as an
override. The administration CLI SHALL expose that root through `--configdir`
and `AG_CONFIGDIR`. It SHALL retain public certificate lifecycle metadata in a
provider-owned `{namespace}-certificates.json` document under the selected
storage root.

#### Scenario: Default local identity is issued
- **WHEN** an operator initialises the local CA without an identity override
- **THEN** the active server certificate identifies localhost and its loopback
  addresses

#### Scenario: Configuration root is overridden
- **WHEN** a library caller supplies an explicit configuration root
- **THEN** public certificate metadata is written beneath that supplied root

#### Scenario: Certificate state is isolated
- **WHEN** a provider uses a distinct namespace and storage root from another
  provider
- **THEN** CA initialisation does not replace the other provider's metadata or
  private-key references

## Platform secret provider

### Asynchronous platform secret resolution

The service SHALL expose asynchronous resolution of secret references scoped by
the selected provider namespace through the current operating system's sensible
`keyring` default: normally macOS Keychain on macOS and Linux Freedesktop Secret
Service on Linux. Operators MAY configure a compatible non-default keyring
backend. It SHALL keep its serial keyring worker private to the provider and
stop it during provider shutdown.

#### Scenario: Referenced secret exists
- **WHEN** a configured reference resolves in the active platform store
- **THEN** the service receives its value without printing it

#### Scenario: Referenced secret is absent
- **WHEN** a configured reference cannot be resolved
- **THEN** startup fails with a secret-safe error

#### Scenario: Initial secret is created concurrently
- **WHEN** callers concurrently explicitly create an absent secret
- **THEN** exactly one creation succeeds and the other reports that the reference exists

#### Scenario: Provider is shut down
- **WHEN** the provider shutdown completes
- **THEN** its private keyring worker has stopped and accepts no new operations

#### Scenario: Concurrent shutdown
- **WHEN** more than one caller closes the provider and one caller is cancelled
- **THEN** every non-cancelled closer awaits the same completed shutdown and the
  worker still exits

#### Scenario: Distinct namespaces use distinct credential entries
- **WHEN** two providers resolve the same secret reference under distinct
  namespaces
- **THEN** each provider reads and mutates only its own platform credential entry

## Provider administration cli

### Separate listener and connection configuration

The CLI SHALL resolve the provider storage root through `--configdir`,
`AG_CONFIGDIR`, the parent of `--config` or `AG_CONFIG`, then the existing
default root. It SHALL resolve its configuration file through `--config`/`-C`,
`AG_CONFIG`, or `{configdir}/{namespace}-config.toml`, without changing an explicitly
selected file when the storage root is overridden. It SHALL resolve its
namespace through global `--namespace`, `AG_NAMESPACE`, then `auth-guide`.
It SHALL resolve listen and API connection addresses separately: `listen`
through `AG_LISTEN` or `--listen`/`-L` on `server start` and `server
foreground`, and `address` through `AG_ADDRESS` or `--address`/`-A`.
Precedence SHALL be command line, environment, configuration, then
`https://localhost:8443`.

#### Scenario: Container connection address differs from listener
- **WHEN** an operator configures a non-local connection address
- **THEN** CLI requests target it without changing the provider listener

#### Scenario: Global storage options select an isolated provider
- **WHEN** an operator supplies global `--namespace integration-test` and
  `--configdir .state/integration-test`
- **THEN** every command receives the selected namespace and storage root

## Provider server lifecycle

### Conventional PID-file lifecycle state

The server runtime SHALL record its PID as a decimal value in the selected
provider storage root as `{namespace}.pid` in both background and foreground
modes. It SHALL record the effective listener address in sibling
`{namespace}.meta.json` metadata.

#### Scenario: Metadata records the active listener
- **WHEN** the server runtime records its lifecycle state
- **THEN** `{namespace}.meta.json` in the selected storage root contains the
  effective `listen` address and a readiness `generation` counter

#### Scenario: Isolated provider lifecycle state is recorded
- **WHEN** a provider starts with a storage root distinct from a live provider
- **THEN** it does not read, replace, or remove the live provider's PID or
  metadata files

### Exclusive lifecycle-state mutation

The server runtime SHALL use `{namespace}.lifecycle.lock` in the selected
provider storage root to coordinate examination, creation, replacement, and
removal of its PID and metadata pair. Before startup, while holding that lock,
it SHALL reject a live existing PID without changing metadata, and remove stale
PID and orphan metadata files before creating its own state. It SHALL
exclusively create its PID file before atomically writing generation-0 metadata.

#### Scenario: A stale PID file is encountered
- **WHEN** the server runtime starts and the selected namespace PID is no longer live
- **THEN** it removes that namespace's stale PID and metadata files before recording its own state

#### Scenario: A live provider is already running
- **WHEN** a foreground or background runtime starts while the selected namespace PID file names a live process
- **THEN** startup is rejected without changing that PID file

#### Scenario: A concurrent start is attempted
- **WHEN** another runtime for the same namespace attempts to start while lifecycle state is being created, replaced, or removed
- **THEN** the second start is rejected without creating a second runtime

## Provider storage namespace

### Provider namespace selection

The provider SHALL resolve its namespace from global `--namespace`, then
`AG_NAMESPACE`, then `auth-guide`. A selected namespace MUST contain at least
one ASCII letter, number, hyphen, or underscore, and SHALL contain only those
characters. An invalid selected value SHALL fail before the provider accesses
persistent state.

#### Scenario: Command-line namespace overrides the environment
- **WHEN** an operator supplies `--namespace test-provider` and
  `AG_NAMESPACE=environment-provider`
- **THEN** the provider uses `test-provider` as its namespace

#### Scenario: Empty explicit namespace is rejected
- **WHEN** an operator supplies `--namespace ""`
- **THEN** the provider rejects the value before accessing persistent state

#### Scenario: Default namespace preserves existing instances
- **WHEN** neither a command-line nor environment namespace is supplied
- **THEN** the provider uses `auth-guide` as its namespace

### Provider storage-root and configuration selection

The provider SHALL resolve its storage root from `--configdir`, then
`AG_CONFIGDIR`, then the parent of an explicit `--config` or `AG_CONFIG` file,
then its existing default root. An explicit configuration file SHALL remain
selected when a storage-root override is supplied; otherwise the configuration
file SHALL be `{configdir}/{namespace}-config.toml`.

#### Scenario: Explicit storage root overrides a configuration file parent
- **WHEN** an operator supplies both `--config settings/custom.toml` and
  `--configdir state/test-provider`
- **THEN** the provider reads `settings/custom.toml` and uses
  `state/test-provider` as its storage root

#### Scenario: Storage root supplies the default configuration file
- **WHEN** an operator supplies `AG_CONFIGDIR=state/test-provider` without an
  explicit configuration file
- **THEN** the provider selects `state/test-provider/auth-guide-config.toml`

### Namespace-specific persistent filenames

The provider SHALL use `{namespace}.lifecycle.lock`, `{namespace}.sqlite3`,
`{namespace}.pid`, `{namespace}.meta.json`,
`{namespace}-certificates.json`, and `{namespace}-config.toml` for its
namespace-scoped filesystem state under the selected storage root.

#### Scenario: A named instance creates provider state
- **WHEN** a provider uses namespace `test-provider`
- **THEN** its filesystem state uses the `test-provider` filename prefix or
  basename according to the resource type

### Manual legacy filename migration

The provider SHALL not read or migrate legacy unprefixed `config.toml` or
`certificates.json` files. Operators SHALL manually rename existing persistent
files to their namespace-specific filenames before using this version.

#### Scenario: Only a legacy configuration file exists
- **WHEN** no explicit configuration file is selected and only `config.toml`
  exists in the selected storage root
- **THEN** the provider selects `{namespace}-config.toml` without reading the
  legacy file

### Isolated persistent provider state

The provider SHALL scope its platform credential-store entries by the selected
namespace and its certificate metadata, encrypted database, and lifecycle
state by the selected storage root. State selected by different namespace or
storage-root values SHALL not be read, replaced, or removed by another
instance.

#### Scenario: Isolated integration-test instance is initialised
- **WHEN** an integration-test instance uses a distinct namespace and storage
  root from a live provider
- **THEN** its initialisation does not replace the live provider's credentials,
  certificates, keys, database, or lifecycle state
