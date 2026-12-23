# Capability: Provider administration cli

## Purpose

Provide a secret-safe local administrator client that initialises its local
provider once, then invokes the provider management API for management work.

## Requirement: Authenticated management client

The CLI SHALL perform account, password, and grant operations solely through
the authenticated HTTPS management API under `/api/v1/...`, using the supplied prefix and version. First-administrator initialisation
and SMTP keyring management are explicit local operations.

### Scenario: Administrator creates an account
- **WHEN** an authenticated CLI request creates an account
- **THEN** the provider management API performs the mutation

### Scenario: Database access is unavailable
- **WHEN** the CLI runs without a database path or driver
- **THEN** its supported management operations remain API based

## Requirement: Local SMTP keyring management

The CLI SHALL create, replace and remove only `smtp-`-prefixed keyring entries
in the selected provider namespace without requiring an API connection. It
SHALL acquire values through a hidden prompt or controlled channel and SHALL
not expose them in ordinary output or logs.

### Scenario: An operator stores an SMTP keyring entry
- **WHEN** an operator supplies a value for an `smtp-`-prefixed reference
- **THEN** the CLI stores it under the selected provider namespace without printing the value

## Requirement: Local command help

The CLI SHALL provide `--help` for its root command, every command group, and
every concrete subcommand without connecting to the provider or resolving
operator credentials.

### Scenario: A nested command help page is requested
- **WHEN** an operator runs `auth-guide token create --help`
- **THEN** the CLI displays local help without an HTTPS request or token prompt

### Scenario: Persistent logging is misconfigured
- **WHEN** an operator requests local help while persistent logging cannot start
- **THEN** the CLI displays the requested help without initialising it

## Requirement: Local first-administrator initialisation

The CLI SHALL initialise the local provider only while its database and named key are absent: create the database and key, generate a dedicated namespaced CSRF signing secret, apply migrations, create the first administrator from a validated email, issue its initial token, and display the generated password and token once through an interactive terminal. A failure SHALL remove only state created by that invocation.

### Scenario: Initialisation has already completed
- **WHEN** an operator invokes first-administrator setup while its database or named key exists
- **THEN** the CLI reports the existing state without replacing it

## Requirement: Orphan-key recovery boundary

The CLI SHALL expose `--remove-orphan-key` only with first-administrator setup. It SHALL remove only the named key when the database is absent and the key exists, then continue initialisation. The CLI SHALL NOT expose a generic `--force` option or a database-reset operation.

### Scenario: An operator acknowledges an orphaned key
- **WHEN** an operator invokes setup with `--remove-orphan-key`
- **THEN** the CLI performs key-only recovery without exposing key material

## Requirement: Explicit local-service preparation

The CLI SHALL expose separate CA initialisation and system-trust installation or
removal commands. Its first-administrator `init` SHALL not require a running
provider and SHALL fail without mutation if setup has already completed.

### Scenario: Setup is repeated
- **WHEN** an operator runs `init` after provider setup completed
- **THEN** the CLI reports the provider state error without replacing state

## Requirement: Native system-trust HTTPS client

The CLI SHALL make management-API requests through native system TLS trust. It
SHALL ignore `SSL_CERT_FILE` and `SSL_CERT_DIR` so they cannot replace that
trust.

### Scenario: Trusted local provider connection
- **WHEN** the local provider CA is installed in system trust and those variables
  are supplied by the caller
- **THEN** the CLI can connect through its HTTPS address

## Requirement: Secret-safe interaction

The CLI SHALL acquire passwords through a prompt or controlled input channel.
It SHALL read an operator bearer from `AUTH_GUIDE_TOKEN` or a hidden `--token`
prompt, never accept secrets in ordinary arguments, and display bootstrap
credentials only once through an interactive terminal. Password-changing
commands SHALL obtain the bearer and validate locally knowable input before
prompting, and re-prompt a password shorter than the API minimum.

### Scenario: Password is set
- **WHEN** an administrator supplies a password through the controlled channel
- **THEN** normal command output does not contain that password

## Requirement: Human account selectors

The CLI SHALL accept an account UUID or validated email wherever a command
targets an account. It SHALL send exactly one selector, trim surrounding
whitespace, and send UUID selectors canonically. The provider SHALL authorise
and resolve that selector according to the target operation's access rules.

### Scenario: An email target is supplied
- **WHEN** an operator supplies a syntactically valid account email
- **THEN** the CLI sends it as an email selector

## Requirement: Explicit empty grant replacement

The CLI SHALL require `--clear` before sending an empty complete grant set.

### Scenario: Every grant is cleared
- **WHEN** an operator runs `auth-guide grant set ACCOUNT --clear` with no grants
- **THEN** the CLI sends an explicit empty complete grant set

## Requirement: Separate listener and connection configuration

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

### Scenario: Container connection address differs from listener
- **WHEN** an operator configures a non-local connection address
- **THEN** CLI requests target it without changing the provider listener

### Scenario: Global storage options select an isolated provider
- **WHEN** an operator supplies global `--namespace integration-test` and
  `--configdir .state/integration-test`
- **THEN** every command receives the selected namespace and storage root

## Requirement: Explicit configuration-file creation

The CLI SHALL provide `config init` to create a commented non-secret file only
when absent, and `config path` to display its path without creating it. Root
help SHALL omit first-administrator `init` when an operator bearer is present;
after configuration exists, `config --help` SHALL omit `init` while retaining
`path`.

### Scenario: Existing configuration is initialised
- **WHEN** an operator runs `config init` for an existing file
- **THEN** the CLI reports that it exists without changing it

## Requirement: Configurable secret-safe logging

The provider SHALL expose Python's standard DEBUG, INFO, WARNING, ERROR, and
CRITICAL levels plus TRACE, accepting WARN as an alias. Non-secret operational
status and failures SHALL use the configured logger; direct output is reserved
for structured data, prompts, and once-only credentials. Click usage output is
reserved for syntax errors. Console output SHALL be colourised Rich output at
INFO by default with no timestamp or visible level name, independently resolved
through `--log-console`, `AG_LOGCONSOLE`, and `log_level_console`. File and
syslog handlers SHALL be opt-in and suppressible for CLI-only commands. Their
level resolves through `--log-level`, `AG_LOGLEVEL`, and `log_level`, defaulting
to DEBUG. The generated configuration SHALL include `log_cli` and an optional
`redactor_file` path. A relative `redactor_file` SHALL resolve from the
selected configuration file's directory. When configured, the provider SHALL
apply its substitution rules to every non-TRACE standard-library logging record
before handler selection or propagation, including records emitted by
dependencies with non-propagating handlers. `uvicorn.access` SHALL first apply
its existing structural access-target policy, then apply configured substitutions
to each resulting textual tuple field while retaining Uvicorn's positional
access tuple. When absent, it SHALL leave records unchanged. An unreadable or malformed configured rules file SHALL fail
logging configuration. Raw passwords and issued tokens SHALL never reach any
logger.

### Scenario: Console verbosity is raised independently
- **WHEN** an operator supplies `--log-console DEBUG`
- **THEN** DEBUG records are emitted without changing persistent-handler levels

### Scenario: An operational command fails
- **WHEN** a configured command encounters a provider or connection failure
- **THEN** it reports the non-secret failure through the configured logger

### Scenario: Command syntax is invalid
- **WHEN** an operator supplies invalid command syntax
- **THEN** the CLI uses Click's usage output to explain it

### Scenario: A dependency uses its own handler
- **WHEN** a dependency emits a standard logging record through a non-propagating handler while `redactor_file` is configured
- **THEN** its configured substitutions are applied before its handler receives it

### Scenario: No redactor file is configured
- **WHEN** an operator omits `redactor_file`
- **THEN** logging remains pass-through

### Scenario: A TRACE record is emitted
- **WHEN** a provider or dependency emits a TRACE record while `redactor_file` is configured
- **THEN** configured substitutions do not alter that record

### Scenario: A configured rule matches an access field
- **WHEN** a non-TRACE Uvicorn access record has a structurally sanitised textual field matching a configured substitution
- **THEN** the rendered access record contains the substituted field

## Requirement: Secret-safe operational and console output

Non-secret operational status and failures SHALL use the configured logger; direct output is reserved for structured data, prompts, and once-only credentials. Click usage output is reserved for syntax errors. Console output SHALL be colourised Rich output at INFO by default with no timestamp or visible level name, independently resolved through `--log-console`, `AG_LOGCONSOLE`, and `log_level_console`.

### Scenario: An operational command fails
- **WHEN** a configured command encounters a provider or connection failure
- **THEN** it reports the non-secret failure through the configured logger

## Requirement: Persistent secret-safe logging

File and syslog handlers SHALL be opt-in and suppressible for CLI-only commands. Their level resolves through `--log-level`, `AG_LOGLEVEL`, and `log_level`, defaulting to DEBUG. They SHALL use Guide's timestamped formatter and an inert redaction extension point. The generated configuration SHALL include `log_cli` and an inert `redactor_file` pointer; raw passwords and issued tokens SHALL never reach any logger.

### Scenario: Persistent logging is configured
- **WHEN** an operator configures a file or syslog handler
- **THEN** it uses the configured persistent level without logging raw passwords or issued tokens

### Scenario: Command syntax is invalid
- **WHEN** an operator supplies invalid command syntax
- **THEN** the CLI uses Click's usage output to explain it

## Requirement: Provider-managed HTTP logging

The provider's HTTP server and access records SHALL use provider-managed logging policies rather than a framework-default configuration.

### Scenario: Provider server starts
- **WHEN** the provider HTTP server starts, stops, or reports an operational error
- **THEN** the record uses the provider's configured logging policy rather than a framework-default handler

## Requirement: Secret-safe HTTP access targets

The provider SHALL record HTTP access requests through its configured logging policy. It SHALL preserve the request method, route shape, and query parameter names, but SHALL not record raw query values. It SHALL structurally mask email and UUID identifiers wherever they appear in an access target.

### Scenario: Email selector is accessed
- **WHEN** an access request contains `email` or `account_email`
- **THEN** the log retains the parameter name and a structurally masked email value rather than the original email

### Scenario: UUID selector is accessed
- **WHEN** an access request contains a UUID in its path or query value
- **THEN** the log retains only the identifier's first and last four characters and masks its intervening characters

### Scenario: Unknown query value is accessed
- **WHEN** an access request contains a query parameter without an explicitly approved safe value format
- **THEN** the log retains the parameter name and replaces its value with `***`

## Requirement: Foreground HTTP access presentation

The foreground provider server SHALL present HTTP access records using a concise console format separate from ordinary operational records. Detached provider operation SHALL route access records only to configured persistent handlers.

### Scenario: Foreground access request
- **WHEN** a request reaches a foreground provider server
- **THEN** the console shows the sanitised access record without the ordinary console timestamp or level columns

### Scenario: Detached access request
- **WHEN** a request reaches a detached provider server
- **THEN** the sanitised access record is written only to configured persistent handlers

## Requirement: Declarative redaction rules

The redactor rules file SHALL contain ordered ed-like substitution lines in the
form `s<delimiter><pattern><delimiter><replacement><delimiter>g`. Blank lines and lines
starting with `#` SHALL be ignored. A delimiter escaped with a backslash SHALL
remain literal within a pattern or replacement.

### Scenario: A rule contains its delimiter
- **WHEN** a pattern or replacement needs the chosen delimiter literally
- **THEN** the operator escapes it with a backslash

## Requirement: Ordered rule application

The provider SHALL apply configured rules in file order to every non-overlapping
match in a rendered non-TRACE logging record. Each replacement SHALL change
only its complete matched span and leave surrounding text intact. Replacement
references SHALL use Python `\g<index>` or `\g<name>` syntax.

### Scenario: A rule preserves a captured prefix
- **WHEN** a rule captures a non-sensitive prefix and replaces the remainder of its match
- **THEN** its replacement can retain the prefix through `\g<1>` without changing surrounding text

## Requirement: Self-service password change

The self-service password command SHALL privately prompt for the current and replacement passwords and supply them to the self-service API. The authorised administrator reset command remains separate.

### Scenario: CLI self-service change
- **WHEN** an account holder changes their password using the CLI
- **THEN** the CLI supplies the current password and replacement to the self-service API without echoing either

## Requirement: Public signup configuration

Provider configuration SHALL include a public signup setting that is disabled by default. Existing privileged account operations remain available independently of that setting.

### Scenario: Signup has not been enabled
- **WHEN** an operator runs the provider with default signup configuration
- **THEN** the public signup operation rejects requests as disabled

## Requirement: Email template overrides

The optional TOML setting `email_template_dir` SHALL resolve relative to the selected configuration file. Individual files in that directory override packaged defaults; missing files fall back individually. Startup and reload invalidate cached assets, and the next use loads the current files.

### Scenario: An override is changed
- **WHEN** an operator edits an override and reloads the provider
- **THEN** the next message loads and uses the refreshed asset

## Requirement: Browser hand-off URL configuration

Configured verification and recovery public URLs SHALL use `/rest/v1/email-verification/confirm` and `/rest/v1/password-recovery/confirm` respectively with the default route composition. The existing HTTPS, same-host and URL safety rules remain in force; alternate supplied browser prefixes and versions determine their corresponding paths.

### Scenario: A public hand-off URL is configured
- **WHEN** an operator supplies a URL with the appropriate composed path and it satisfies the existing URL rules
- **THEN** configuration accepts it without rewriting the operator-supplied URL
