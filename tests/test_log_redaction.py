"""Behaviour tests for the reusable logging-substitution boundary."""

import logging
from io import StringIO
from pathlib import Path

import pytest

from auth_guide.log_redaction import install_record_redaction, load_rules


@pytest.fixture(autouse=True)
def restore_record_factory():
    """Leave the process-wide logging hook unchanged for unrelated tests."""
    original = logging.getLogRecordFactory()
    yield
    logging.setLogRecordFactory(original)


def test_rules_apply_in_order_and_preserve_surrounding_text(tmp_path) -> None:
    """A captured prefix remains while only its matched value is replaced."""
    rules_file = Path(tmp_path) / "redaction.rules"
    rules_file.write_text("s|([?&]token=)[^&\\s]*|\\g<1>***|g\n", encoding="utf-8")

    rules = load_rules(rules_file)

    assert rules.apply("before?token=XYZ&next=value after") == "before?token=***&next=value after"


def test_rules_support_an_escaped_delimiter_in_pattern_and_replacement(tmp_path) -> None:
    """A rule can choose a delimiter that appears in its substitution text."""
    rules_file = Path(tmp_path) / "redaction.rules"
    rules_file.write_text(r"s|ready\|waiting|masked\|state|g" + "\n", encoding="utf-8")

    rules = load_rules(rules_file)

    assert rules.apply("ready|waiting") == "masked|state"


def test_rules_preserve_significant_whitespace_in_fields(tmp_path) -> None:
    """Rule parsing leaves whitespace in patterns and replacements untouched."""
    rules_file = Path(tmp_path) / "redaction.rules"
    rules_file.write_text("s|token=secret |token=*** |g\n", encoding="utf-8")

    rules = load_rules(rules_file)

    assert rules.apply("token=secret next") == "token=*** next"


def test_configured_rules_reach_a_non_propagating_handler(tmp_path) -> None:
    """The record factory protects a dependency handler before it formats records."""
    rules_file = Path(tmp_path) / "redaction.rules"
    rules_file.write_text("s|secret=[^\\s]+|secret=***|g\n", encoding="utf-8")
    install_record_redaction(load_rules(rules_file))
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger("dependency.redaction-test")
    original_level = logger.level
    original_propagate = logger.propagate
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    try:
        logger.info("connection secret=raw-value complete")
    finally:
        logger.removeHandler(handler)
        logger.setLevel(original_level)
        logger.propagate = original_propagate

    assert stream.getvalue() == "connection secret=*** complete\n"


def test_trace_level_bypasses_configured_rules(tmp_path) -> None:
    """TRACE remains available for explicit debugging without substitutions."""
    rules_file = Path(tmp_path) / "redaction.rules"
    rules_file.write_text("s|secret=[^\\s]+|secret=***|g\n", encoding="utf-8")
    install_record_redaction(load_rules(rules_file), bypass_levels=(5,))
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger("dependency.trace-test")
    original_level = logger.level
    original_propagate = logger.propagate
    logger.addHandler(handler)
    logger.setLevel(5)
    logger.propagate = False
    try:
        logger.log(5, "connection secret=raw-value complete")
    finally:
        logger.removeHandler(handler)
        logger.setLevel(original_level)
        logger.propagate = original_propagate

    assert stream.getvalue() == "connection secret=raw-value complete\n"


def test_reconfiguring_record_redaction_does_not_stack_factories(tmp_path) -> None:
    """A later configuration updates the process-wide boundary in place."""
    rules_file = Path(tmp_path) / "redaction.rules"
    rules_file.write_text("s|secret=[^\\s]+|secret=***|g\n", encoding="utf-8")
    rules = load_rules(rules_file)

    install_record_redaction(rules)
    configured_factory = logging.getLogRecordFactory()
    install_record_redaction(rules)

    assert logging.getLogRecordFactory() is configured_factory


def test_configured_rules_redact_standard_exception_text(tmp_path) -> None:
    """A later standard formatter cannot render raw exception text."""
    rules_file = Path(tmp_path) / "redaction.rules"
    rules_file.write_text("s|secret=[^\\s]+|secret=***|g\n", encoding="utf-8")
    install_record_redaction(load_rules(rules_file))
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger("dependency.exception-test")
    original_level = logger.level
    original_propagate = logger.propagate
    logger.addHandler(handler)
    logger.setLevel(logging.ERROR)
    logger.propagate = False
    try:
        try:
            raise ValueError("connection secret=raw-value failed")
        except ValueError:
            logger.exception("operation failed")
    finally:
        logger.removeHandler(handler)
        logger.setLevel(original_level)
        logger.propagate = original_propagate

    assert "secret=raw-value" not in stream.getvalue()
    assert "secret=***" in stream.getvalue()


def test_configured_rules_redact_cached_exception_text(tmp_path) -> None:
    """Cached traceback text supplied by an earlier factory remains protected."""
    rules_file = Path(tmp_path) / "redaction.rules"
    rules_file.write_text("s|secret=[^\\s]+|secret=***|g\n", encoding="utf-8")
    original_factory = logging.getLogRecordFactory()

    def cached_exception_factory(*args: object, **kwargs: object) -> logging.LogRecord:
        record = original_factory(*args, **kwargs)
        record.exc_text = "connection secret=raw-value failed"
        return record

    logging.setLogRecordFactory(cached_exception_factory)
    install_record_redaction(load_rules(rules_file))
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger("dependency.cached-exception-test")
    original_level = logger.level
    original_propagate = logger.propagate
    logger.addHandler(handler)
    logger.setLevel(logging.ERROR)
    logger.propagate = False
    try:
        logger.error("operation failed")
    finally:
        logger.removeHandler(handler)
        logger.setLevel(original_level)
        logger.propagate = original_propagate

    assert "secret=raw-value" not in stream.getvalue()
    assert "secret=***" in stream.getvalue()


def test_unrenderable_message_falls_back_to_safe_record(tmp_path) -> None:
    """Formatting failures do not escape the logging boundary."""
    rules_file = Path(tmp_path) / "redaction.rules"
    rules_file.write_text("s|secret=[^\\s]+|secret=***|g\n", encoding="utf-8")
    install_record_redaction(load_rules(rules_file))
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger("dependency.unrenderable-message-test")
    original_level = logger.level
    original_propagate = logger.propagate
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    try:
        logger.info("connection secret=%(secret)s", {})
    finally:
        logger.removeHandler(handler)
        logger.setLevel(original_level)
        logger.propagate = original_propagate

    assert stream.getvalue() == "<unrenderable redacted log record>\n"


def test_malformed_rule_identifies_its_source_line(tmp_path) -> None:
    """An operator can repair an invalid explicit policy without guesswork."""
    rules_file = Path(tmp_path) / "redaction.rules"
    rules_file.write_text("not a substitution\n", encoding="utf-8")

    with pytest.raises(ValueError, match=r"redaction.rules:1"):
        load_rules(rules_file)


@pytest.mark.parametrize("replacement", [r"\g<1>", r"\g<missing>", r"\q"])
def test_invalid_replacement_identifies_its_source_line(tmp_path, replacement) -> None:
    """Replacement syntax and references are checked while loading policy."""
    rules_file = Path(tmp_path) / "redaction.rules"
    rules_file.write_text(f"s|secret|{replacement}|g\n", encoding="utf-8")

    with pytest.raises(ValueError, match=r"redaction.rules:1"):
        load_rules(rules_file)
