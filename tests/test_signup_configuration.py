"""Configuration behaviour for public signup."""

import pytest

from auth_guide.cli.config import resolve_configuration


def test_signup_is_disabled_by_default_and_can_be_enabled(tmp_path):
    config = tmp_path / "config.toml"
    assert resolve_configuration(config).signup_enabled is False
    config.write_text("signup_enabled = true\n")
    assert resolve_configuration(config).signup_enabled is True
    config.write_text("signup_enabled = false\n")
    assert resolve_configuration(config).signup_enabled is False


def test_signup_configuration_rejects_non_boolean(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text('signup_enabled = "true"\n')
    with pytest.raises(ValueError):
        resolve_configuration(config)
