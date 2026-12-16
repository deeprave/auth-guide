"""Behaviour tests for the provider configuration directory."""

from pathlib import Path

import pytest
from pytest import MonkeyPatch

from auth_guide.config_paths import get_auth_config_dir


@pytest.mark.anyio
async def test_get_auth_config_dir_uses_guide_xdg_layout(monkeypatch: MonkeyPatch, tmp_path: Path) -> None:
    """The default location shares Guide's XDG configuration root."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))

    assert get_auth_config_dir() == tmp_path / "xdg" / "mcp-guide" / "auth"


@pytest.mark.anyio
async def test_get_auth_config_dir_uses_the_session_isolated_xdg_root(
    isolated_configuration_root: Path,
) -> None:
    """The ordinary suite never resolves the user's provider configuration root."""
    assert get_auth_config_dir() == isolated_configuration_root / "mcp-guide" / "auth"


@pytest.mark.anyio
async def test_get_auth_config_dir_ignores_a_relative_xdg_root(monkeypatch: MonkeyPatch) -> None:
    """A relative XDG root cannot make provider state depend on the working directory."""
    monkeypatch.setenv("XDG_CONFIG_HOME", "relative-config")

    config_dir = get_auth_config_dir()

    assert config_dir.is_absolute()
    assert config_dir.parts[-2:] == ("mcp-guide", "auth")


@pytest.mark.anyio
async def test_get_auth_config_dir_accepts_an_explicit_root(tmp_path: Path) -> None:
    """An explicit configuration root takes precedence over environment defaults."""
    config_dir = tmp_path / "provider-config"

    assert get_auth_config_dir(config_dir) == config_dir


@pytest.mark.anyio
async def test_session_lifetimes_are_configurable_and_positive(tmp_path: Path) -> None:
    from auth_guide.cli.config import resolve_configuration

    config = tmp_path / "config.toml"
    default = resolve_configuration(config, environ={})
    assert default.session_access_seconds == 86400
    assert default.session_refresh_seconds == 129600
    config.write_text("session_access_seconds = 120\nsession_refresh_seconds = 240\n")
    configured = resolve_configuration(config, environ={})
    assert configured.session_access_seconds == 120
    assert configured.session_refresh_seconds == 240
    config.write_text("session_access_seconds = 0\n")
    with pytest.raises(ValueError):
        resolve_configuration(config, environ={})
