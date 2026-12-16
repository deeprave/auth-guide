# Requirements

Imported OpenSpec change requirements; they describe the source change, not independent verification.

## Provider administration cli

### Configurable secret-safe logging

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

#### Scenario: Console verbosity is raised independently
- **WHEN** an operator supplies `--log-console DEBUG`
- **THEN** DEBUG records are emitted without changing persistent-handler levels

#### Scenario: An operational command fails
- **WHEN** a configured command encounters a provider or connection failure
- **THEN** it reports the non-secret failure through the configured logger

#### Scenario: Command syntax is invalid
- **WHEN** an operator supplies invalid command syntax
- **THEN** the CLI uses Click's usage output to explain it

#### Scenario: A dependency uses its own handler
- **WHEN** a dependency emits a standard logging record through a non-propagating handler while `redactor_file` is configured
- **THEN** its configured substitutions are applied before its handler receives it

#### Scenario: No redactor file is configured
- **WHEN** an operator omits `redactor_file`
- **THEN** logging remains pass-through

#### Scenario: A TRACE record is emitted
- **WHEN** a provider or dependency emits a TRACE record while `redactor_file` is configured
- **THEN** configured substitutions do not alter that record

#### Scenario: A configured rule matches an access field
- **WHEN** a non-TRACE Uvicorn access record has a structurally sanitised textual field matching a configured substitution
- **THEN** the rendered access record contains the substituted field

### Declarative redaction rules

The redactor rules file SHALL contain ordered ed-like substitution lines in the
form `s<delimiter><pattern><delimiter><replacement><delimiter>g`. Blank lines and lines
starting with `#` SHALL be ignored. A delimiter escaped with a backslash SHALL
remain literal within a pattern or replacement.

#### Scenario: A rule contains its delimiter
- **WHEN** a pattern or replacement needs the chosen delimiter literally
- **THEN** the operator escapes it with a backslash

### Ordered rule application

The provider SHALL apply configured rules in file order to every non-overlapping
match in a rendered non-TRACE logging record. Each replacement SHALL change
only its complete matched span and leave surrounding text intact. Replacement
references SHALL use Python `\g<index>` or `\g<name>` syntax.

#### Scenario: A rule preserves a captured prefix
- **WHEN** a rule captures a non-sensitive prefix and replaces the remainder of its match
- **THEN** its replacement can retain the prefix through `\g<1>` without changing surrounding text
