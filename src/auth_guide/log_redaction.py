"""Reusable standard-library logging substitutions."""

from __future__ import annotations

import logging
import re
import traceback
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class SubstitutionRule:
    """One compiled substitution from an operator-maintained rules file."""

    pattern: re.Pattern[str]
    replacement: str

    def apply(self, value: str) -> str:
        """Replace every non-overlapping match in one rendered value."""
        return self.pattern.sub(self.replacement, value)


@dataclass(frozen=True, slots=True)
class RedactionRules:
    """Apply ordered, declarative text substitutions without app-specific policy."""

    rules: tuple[SubstitutionRule, ...]

    def apply(self, value: str) -> str:
        """Apply configured substitutions in their file order."""
        for rule in self.rules:
            value = rule.apply(value)
        return value


def load_rules(path: Path) -> RedactionRules:
    """Load ed-like substitutions from one UTF-8 rule file."""
    try:
        content = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ValueError(f"Unable to read redactor file {path}: {error}") from error
    rules: list[SubstitutionRule] = []
    for line_number, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        pattern, replacement = _parse_rule(line, path, line_number)
        try:
            compiled = re.compile(pattern)
        except re.error as error:
            raise ValueError(f"Invalid redactor rule at {path}:{line_number}: {error}") from error
        try:
            compiled.sub(replacement, "")
        except (re.error, IndexError) as error:
            raise ValueError(f"Invalid redactor rule at {path}:{line_number}: {error}") from error
        rules.append(SubstitutionRule(compiled, replacement))
    return RedactionRules(tuple(rules))


def install_record_redaction(
    rules: RedactionRules | None,
    *,
    bypass_levels: Iterable[int] = (),
    bypass_record: Callable[[logging.LogRecord], bool] | None = None,
) -> None:
    """Install or update one idempotent record-factory redaction boundary."""
    current = logging.getLogRecordFactory()
    if isinstance(current, RedactingRecordFactory):
        current.configure(rules, bypass_levels, bypass_record)
        return
    factory = RedactingRecordFactory(current)
    factory.configure(rules, bypass_levels, bypass_record)
    logging.setLogRecordFactory(factory)


class RedactingRecordFactory:
    """Apply optional substitutions before standard handlers see a log record."""

    def __init__(self, factory: Callable[..., logging.LogRecord]) -> None:
        """Keep the previously installed record factory intact."""
        self._factory = factory
        self._rules: RedactionRules | None = None
        self._bypass_levels: frozenset[int] = frozenset()
        self._bypass_record: Callable[[logging.LogRecord], bool] | None = None

    def configure(
        self,
        rules: RedactionRules | None,
        bypass_levels: Iterable[int],
        bypass_record: Callable[[logging.LogRecord], bool] | None,
    ) -> None:
        """Replace this boundary's policy without stacking record factories."""
        self._rules = rules
        self._bypass_levels = frozenset(bypass_levels)
        self._bypass_record = bypass_record

    def __call__(self, *args: Any, **kwargs: Any) -> logging.LogRecord:
        """Create and, when configured, redact one standard logging record."""
        record = self._factory(*args, **kwargs)
        rules = self._rules
        if (
            rules is None
            or record.levelno in self._bypass_levels
            or self._bypass_record
            and self._bypass_record(record)
        ):
            return record
        try:
            record.msg = rules.apply(record.getMessage())
            record.args = ()
            _redact_exception(record, rules)
            if record.stack_info:
                record.stack_info = rules.apply(record.stack_info)
        except Exception:
            record.msg = "<unrenderable redacted log record>"
            record.args = ()
            record.exc_info = None
            record.exc_text = None
            record.stack_info = None
        return record


def _parse_rule(line: str, path: Path, line_number: int) -> tuple[str, str]:
    """Parse one `s<delimiter>pattern<delimiter>replacement<delimiter>g` line."""
    if len(line) < 5 or line[0] != "s":
        raise ValueError(f"Invalid redactor rule at {path}:{line_number}: expected substitution")
    delimiter = line[1]
    fields = _split_substitution(line[2:], delimiter)
    if len(fields) != 3 or fields[2] != "g":
        raise ValueError(f"Invalid redactor rule at {path}:{line_number}: expected final delimiter and g flag")
    return fields[0], _unescape_replacement_delimiter(fields[1], delimiter)


def _split_substitution(value: str, delimiter: str) -> list[str]:
    """Split three substitution fields without consuming escaped delimiters."""
    fields: list[str] = []
    field: list[str] = []
    escaped = False
    for character in value:
        if character == delimiter and not escaped:
            fields.append("".join(field))
            field.clear()
        else:
            field.append(character)
        escaped = False if character != "\\" else character == "\\" and not escaped
    fields.append("".join(field))
    return fields


def _unescape_replacement_delimiter(value: str, delimiter: str) -> str:
    """Turn an escaped delimiter into its literal replacement text."""
    return value.replace(f"\\{delimiter}", delimiter)


def _redact_exception(record: logging.LogRecord, rules: RedactionRules) -> None:
    """Render exception text once so later standard formatters cannot expose it."""
    if record.exc_text:
        record.exc_text = rules.apply(record.exc_text)
    if not record.exc_info:
        return
    rendered = "".join(traceback.format_exception(*record.exc_info))
    record.exc_text = rules.apply(rendered)
    record.exc_info = None
