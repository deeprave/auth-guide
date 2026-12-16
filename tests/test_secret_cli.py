"""Behaviour of local namespace-scoped keyring commands."""

from click.testing import CliRunner
from test_secret_provider import MemoryKeyring

import auth_guide.cli as cli_module
from auth_guide.secrets import PlatformSecretProvider


def test_keyring_commands_manage_selected_namespace_without_disclosing_values(monkeypatch):
    backend = MemoryKeyring()
    monkeypatch.setattr(
        cli_module, "PlatformSecretProvider", lambda namespace: PlatformSecretProvider(namespace, backend)
    )
    runner = CliRunner()
    for operation, value in (("create", "first-secret"), ("set", "second-secret")):
        result = runner.invoke(
            cli_module.cli, ["--namespace", "dev", "secret", operation, "smtp-password"], input=value + "\n"
        )
        assert result.exit_code == 0, result.output
        assert value not in result.output
        assert backend.values[("dev", "smtp-password")] == value
    result = runner.invoke(cli_module.cli, ["--namespace", "dev", "secret", "delete", "smtp-password"])
    assert result.exit_code == 0, result.output
    assert ("dev", "smtp-password") not in backend.values


def test_secret_help_is_local():
    result = CliRunner().invoke(cli_module.cli, ["secret", "create", "--help"])
    assert result.exit_code == 0


def test_keyring_backend_error_is_not_exposed(monkeypatch):
    from keyring.errors import KeyringError

    class FailingKeyring(MemoryKeyring):
        def set_password(self, service_name, username, password):
            raise KeyringError("secret backend details")

    backend = FailingKeyring()
    monkeypatch.setattr(
        cli_module, "PlatformSecretProvider", lambda namespace: PlatformSecretProvider(namespace, backend)
    )
    result = CliRunner().invoke(cli_module.cli, ["secret", "set", "smtp-password"], input="secret-value\n")
    assert result.exit_code == 1
    assert "secret backend details" not in result.output
    assert "secret-value" not in result.output
    assert result.exception is not None and "secret backend details" not in str(result.exception)


def test_keyring_commands_reject_non_smtp_names_before_prompt_or_mutation(monkeypatch):
    backend = MemoryKeyring({("dev", "auth-guide-database-key"): "existing-key"})
    monkeypatch.setattr(
        cli_module, "PlatformSecretProvider", lambda namespace: PlatformSecretProvider(namespace, backend)
    )
    runner = CliRunner()
    for operation in ("create", "set", "delete"):
        result = runner.invoke(cli_module.cli, ["--namespace", "dev", "secret", operation, "auth-guide-database-key"])
        assert result.exit_code != 0
        assert "Value:" not in result.output
        assert backend.values == {("dev", "auth-guide-database-key"): "existing-key"}
