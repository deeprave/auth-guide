# Tasks

Completion marks below are reported by OpenSpec and have not been reassessed during conversion.

## 1. Load reusable declarative substitution rules

- [x] 1.1 Add a standard-library-only redaction component with ordered
  ed-like rule parsing, delimiter escaping, Python replacement references, and
  clear line-specific errors for malformed rules.
- [x] 1.2 Resolve optional `redactor_file` relative to the selected
  configuration file, retain pass-through behaviour when absent, and expose
  the loaded rules through CLI configuration.

## 2. Apply configured rules before handlers

- [x] 2.1 Replace the inert formatter hook with an idempotent wrapper around
  the current standard-library `LogRecordFactory`; verify repeated logging
  configuration does not stack wrappers and a non-propagating handler receives
  configured substitutions.
- [x] 2.2 Apply substitutions to rendered messages and standard exception text
  before formatter execution, without exposing raw arguments to independent
  handlers; verify surrounding text and capture-group replacements are kept.
- [x] 2.3 Exempt TRACE records from configured substitutions while retaining
  normal Uvicorn INFO access-target handling and dependency verbosity policy.

## 3. Integrate and validate the provider boundary

- [x] 3.1 Remove the no-op formatter abstraction, retain the established
  Uvicorn access filter, and keep foreground and persistent presentation
  unchanged.
- [x] 3.2 Exercise provider and non-propagating dependency handlers with a
  configured rules file, TRACE bypass, relative paths, missing files, malformed
  rules, and observed substitution examples.
- [x] 3.3 Run the full project quality gate, strict OpenSpec validation, and a
  focused review of the standalone redaction component.
- [x] 3.4 Apply configured substitutions to Uvicorn's textual access fields
  after structural sanitisation while retaining TRACE bypass, and preserve
  lifecycle startup recovery when orphan metadata cannot be decoded.
