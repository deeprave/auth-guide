"""Behaviour of SMTP configuration supplied to the provider."""

import pytest

from auth_guide.cli.config import resolve_configuration
from auth_guide.secrets import SecretReference


def test_smtp_configuration_is_optional(tmp_path):
    assert resolve_configuration(tmp_path / "config.toml").smtp is None


def test_smtp_configuration_supports_literals_and_keyring_references(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text("""[smtp]
host = { keyring = "smtp-host" }
port = 587
sender = "service@example.com"
tls = "starttls"
username = { keyring = "smtp-username" }
password = { keyring = "smtp-password" }
""")
    smtp = resolve_configuration(config).smtp
    assert smtp is not None
    assert smtp.host == SecretReference("smtp-host")
    assert smtp.sender == "service@example.com"
    assert smtp.password == SecretReference("smtp-password")


@pytest.mark.parametrize(
    "extra",
    [
        f"password = {chr(34)}example{chr(34)}\nusername = {chr(34)}user{chr(34)}",
        'password = { keyring = "smtp-password" }',
        'tls = "none"',
        "port = 0",
    ],
)
def test_invalid_smtp_configuration_fails(tmp_path, extra):
    config = tmp_path / "config.toml"
    config.write_text('[smtp]\nhost = "smtp.example.com"\nsender = "sender@example.com"\n' + extra + "\n")
    with pytest.raises(ValueError):
        resolve_configuration(config)


def test_recovery_urls_require_same_host_and_https(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text(
        'recovery_public_url = "https://provider.example/rest/v1/password-recovery/confirm"\nreset_url = "https://provider.example:3000/reset"\n'
    )
    resolved = resolve_configuration(config)
    assert resolved.reset_url == "https://provider.example:3000/reset"
    config.write_text(
        'recovery_public_url = "https://provider.example/rest/v1/password-recovery/confirm"\nreset_url = "http://provider.example/reset"\n'
    )
    with pytest.raises(ValueError):
        resolve_configuration(config)
