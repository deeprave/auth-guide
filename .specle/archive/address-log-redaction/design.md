# Design

## Context

See `proposal.md` for motivation and the delta specification for the required
observable behaviour. The current formatter-level hook is a pass-through, so
it only observes records that reach auth-guide-owned handlers. The current
Uvicorn access filter is useful structural logic but is too late to protect a
separate dependency-owned handler.

Inspection of installed runtime dependencies establishes the concrete targets:

- the administration CLI is the only production caller of HTTPX; HTTPX logs an
  outbound method and complete URL at INFO;
- Uvicorn logs access records as a five-item tuple containing the raw request
  target;
- Tortoise's SQLite client logs parameterised query text and bound values via
  `tortoise.db_client` at DEBUG; tortoise-sqlcipher uses that Tortoise client
  boundary;
- HTTPcore traces, keyring diagnostics, and Uvicorn error/ASGI messages remain
  ordinary standard-library logging records.

## Goals / Non-Goals

**Goals:**

- Sanitise standard logging records before propagation or handler dispatch.
- Retain useful structure for the dependency patterns actually used here.
- Remove the misleading inert redactor configuration and formatter layer.
- Preserve the existing foreground and persistent logging presentation.

**Non-Goals:**

- Promise detection of arbitrary personally identifiable information.
- Enable dependency DEBUG logging as a side effect of auth-guide verbosity.
- Parse arbitrary SQL dialects or unparameterised application SQL.
- Intercept records emitted before auth-guide establishes its logging boundary,
  records manually constructed outside normal logging APIs, or arbitrary
  sensitive values placed in third-party handler-specific `extra` fields.

## Decisions

### Make redaction policy opt-in and observation-led

`redactor_file` SHALL name the declarative ordered pattern-match and
replacement rules used for redaction. When it is absent, logging SHALL remain a
pass-through: auth-guide SHALL not ship a speculative default collection of
regular expressions or artificial masking values. Rules are added in response
to concrete observed log messages, with a regression test for each pattern.

The rules file SHALL use a simple line-oriented substitution syntax rather
than TOML. Each non-empty, non-comment line is an ed-like substitution:
`s<delimiter><pattern><delimiter><replacement><delimiter>g`. The delimiter is
the character immediately following `s`, allowing a rule to choose a delimiter
that does not occur in its pattern or replacement. Rules apply in file order;
there are no entry names or other per-rule metadata. Inline regular-expression
flags, such as `(?i)`, keep the line grammar deliberately small.

A backslash escapes a delimiter while the rule line is parsed. In a pattern,
`\|` is preserved for Python regular expressions, where it matches a literal
pipe. In a replacement, `\|` becomes a literal pipe before substitution.
Replacement references use Python's unambiguous `\g<1>` or `\g<name>` form;
`<1>` on its own is ordinary text. The final `g` requests replacement of every
non-overlapping match in the rendered record. A substitution replaces only its
complete matched span; text before and after that span remains unchanged.

`redactor_file` resolves relative paths against the containing directory of the
selected configuration file. Absolute paths remain absolute, so an operator can
share a rules file deliberately when required.

### Chain one process-wide record factory

Install an idempotent wrapper around the currently installed
`logging.LogRecordFactory` while establishing safe console logging. The wrapper
first delegates to the prior factory, then sanitises the completed record before
any logger's propagation or handlers execute. Reconfiguration detects the
wrapper and does not stack it.

This is preferred to a root logger filter because ancestor logger filters do
not receive propagated child records. It is also preferred to attaching filters
only to provider handlers because dependency handlers with `propagate = False`
would bypass them. A process-wide hook is appropriate because auth-guide is a
standalone CLI/provider process.

### Apply configured rules without application policy

The standalone component parses and compiles only the configured substitutions.
It has no auth-guide token, email, UUID, HTTPX, SQL, or Tortoise-specific
patterns. The record factory renders a non-TRACE record's message once, applies
the configured rules in order, and replaces the record's message and arguments
with the result so downstream standard handlers cannot format the pre-redacted
arguments. It applies the same rules to standard exception and stack text.

The existing Uvicorn access filter first applies the established INFO-level
access-target policy, then applies configured substitutions to every textual
tuple field while preserving Uvicorn's positional access tuple for foreground
and persistent formatters. The numeric status remains an integer for Uvicorn's
formatter. TRACE access records bypass this second stage. The no-op
`RedactingFormatter` is removed; ordinary formatters remain responsible only for
presentation.

### Exempt TRACE diagnostics

TRACE records bypass configured substitutions entirely. TRACE exists for
developer debugging and is not a production logging level, so this exception
is deliberate. The reusable component accepts its bypass level set as an input
rather than importing auth-guide's logging constants; auth-guide supplies its
TRACE level and mcp-guide can supply its own equivalent.

### Keep dependency verbosity independent

Auth-guide's configured verbosity continues to govern only its owned logging
namespaces. The change does not lower effective levels for HTTPX, HTTPcore,
Tortoise, keyring, or Uvicorn ASGI diagnostics. If a deployer or future code
enables one, the record factory still sanitises its records.

### Sequence after the current Uvicorn logging change

`implement-uvicorn-logging` currently introduces the access-target helpers this
change relocates. Complete, merge, sync, and archive that change first; then
apply this change as its focused successor. This avoids competing edits to the
same logging boundary and specification requirement.

## Risks / Trade-offs

- [A prior factory has application-specific behaviour] → delegate to it before
  sanitising and install exactly one wrapper.
- [A rule changes an unintended substring] → rules are opt-in, ordered, and
  introduced only with an observed-message regression test.
- [An explicitly configured rules file cannot load] → fail logging
  configuration instead of silently falling back to pass-through behaviour.
- [Exception rendering loses original `exc_info` semantics] → retain the normal
  formatted traceback text after substitution and do not expose raw exception
  arguments to a later standard formatter.
- [The hook affects unrelated in-process handlers] → auth-guide owns the CLI
  and provider process; the cross-cutting protection is intentional.

## Migration Plan

1. Complete and archive `implement-uvicorn-logging` first.
2. Deploy without a `redactor_file` to retain pass-through behaviour, or point
   it at an observed-message rule set.
3. Verify provider and dependency diagnostics with both owned and
   non-propagating test handlers.
4. Roll back to the prior release if a third-party logger relies on raw message
   arguments; no database or API migration is required.
