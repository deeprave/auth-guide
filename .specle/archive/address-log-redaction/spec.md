# Address log redaction

Imported from OpenSpec; historical statements are source-reported.

## Why

The current logging redaction hook is an inert formatter scaffold. Operators
need to add narrowly targeted substitutions for concrete log messages without
having to modify logging handlers or application code.

## What Changes

- Activate `redactor_file` as an optional, config-relative, line-oriented
  substitution-rules file.
- Apply configured substitutions through an idempotent process-wide
  `LogRecordFactory` boundary before standard handlers can format a record.
- Preserve pass-through behaviour when no rules file is configured, and exempt
  TRACE records from configured substitutions.
- Replace the inert formatter abstraction without changing the established
  Uvicorn access-target policy.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `provider-administration-cli`: replace the inert logging extension point
  with a process-wide dependency-safe redaction boundary.

## Impact

- Affects `auth_guide.cli.redaction`, logging setup, and Uvicorn access-log
  integration.
- Affects any non-TRACE standard logging record emitted in the provider process
  when an operator configures a rules file.
- `auth_guide.log_redaction` is deliberately independent of CLI configuration
  so it can be extracted into mcp-guide without application coupling.
