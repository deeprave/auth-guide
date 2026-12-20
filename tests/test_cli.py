"""Behaviour tests for the administration CLI."""

import asyncio
import json
import logging
import os
import signal
import socket
import subprocess
import sys
from io import StringIO
from pathlib import Path
from platform import system

import anyio
import click
import pytest
from anyio import Path as AsyncPath
from click.testing import CliRunner
from rich.console import Console as RichConsole

import auth_guide.cli as cli_module
import auth_guide.cli.logging as logging_module
from auth_guide.accounts import AccountRecord, AccountStore, AccountTokenRecord, Grant, generate_account_token
from auth_guide.cli import cli
from auth_guide.cli.config import (
    CLIConfiguration,
    create_configuration_file,
    resolve_configuration,
    resolve_configuration_path,
    resolve_provider_paths,
)
from auth_guide.cli.logging import (
    configure_logging,
    configure_safe_console_logging,
    sanitise_access_target,
)
from auth_guide.management_api import create_management_application, create_management_server
from auth_guide.provider import DEFAULT_NAMESPACE
from auth_guide.secrets import PlatformSecretProvider
from auth_guide.server import ServerSettings
from auth_guide.system_trust import select_system_trust_store
from auth_guide.tls import LocalCertificateAuthority


class MemoryKeyring:
    """Hold test-only provider secrets outside the CLI process."""

    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    def get_password(self, service_name: str, username: str) -> str | None:
        """Return one stored provider secret."""
        return self.values.get((service_name, username))

    def set_password(self, service_name: str, username: str, password: str) -> None:
        """Store one provider secret."""
        self.values[(service_name, username)] = password

    def delete_password(self, service_name: str, username: str) -> None:
        """Remove one provider secret."""
        del self.values[(service_name, username)]


@pytest.fixture
def provider_logging_configuration(tmp_path):
    """Create one isolated provider logging configuration for a behaviour test."""

    def build(*, log_file: Path | None = None) -> CLIConfiguration:
        return CLIConfiguration(
            configuration_file=Path(tmp_path) / "config.toml",
            listen="https://localhost:8443",
            address="https://localhost:8443",
            log_level_console="INFO",
            log_level="DEBUG",
            log_file=str(log_file) if log_file is not None else None,
            log_syslog=False,
            cli_log=True,
            console_log_format="%(message)s",
            file_log_format="%(message)s",
            storage_root=Path(tmp_path),
        )

    return build


@pytest.mark.anyio
async def test_nested_help_is_local_without_provider_connection() -> None:
    """Nested help succeeds without resolving configuration or contacting a provider."""
    result = CliRunner().invoke(cli, ["token", "create", "--help"])

    assert result.exit_code == 0
    assert "Create a new account access token" in result.output


@pytest.mark.anyio
async def test_root_help_prioritises_the_operator_workflow() -> None:
    """Root help presents the primary administration commands in workflow order."""
    result = CliRunner().invoke(cli, ["--help"])

    assert result.exit_code == 0
    commands = result.output.split("Commands:\n", maxsplit=1)[1]
    positions = [commands.index(f"  {name}") for name in ("account", "token", "grant", "ca", "init")]
    assert positions == sorted(positions)


@pytest.mark.anyio
async def test_root_help_hides_bootstrap_when_an_operator_has_a_token(monkeypatch) -> None:
    """A provider-issued bearer establishes that first setup has completed."""
    monkeypatch.setenv("AUTH_GUIDE_TOKEN", "agt_example")

    result = CliRunner().invoke(cli, ["--help"])

    assert result.exit_code == 0
    commands = result.output.split("Commands:\n", maxsplit=1)[1]
    assert "  init" not in commands


@pytest.mark.anyio
@pytest.mark.parametrize("arguments", [[], ["--token"]])
async def test_bootstrap_rejects_an_operator_token_before_contacting_the_provider(
    monkeypatch, arguments: list[str]
) -> None:
    """Bootstrap fails locally when the invocation already carries a bearer."""
    if not arguments:
        monkeypatch.setenv("AUTH_GUIDE_TOKEN", "agt_example")

    result = CliRunner().invoke(cli, [*arguments, "init", "admin@example.test"])

    assert result.exit_code == 1
    assert "Initial setup cannot run while an operator token is configured" in result.output


@pytest.mark.anyio
async def test_connection_failure_is_a_concise_cli_error() -> None:
    """An unavailable provider does not expose a transport traceback to operators."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    environment = dict(os.environ)
    environment["AUTH_GUIDE_TOKEN"] = "agt_example"
    result = await anyio.run_process(
        ["uv", "run", "auth-guide", "--address", f"https://127.0.0.1:{port}", "account", "me"],
        env=environment,
        check=False,
    )

    output = result.stderr.decode()
    assert result.returncode == 1
    assert f"Could not reach the management API at https://127.0.0.1:{port}" in output
    assert "Traceback" not in output


@pytest.mark.anyio
async def test_unavailable_persistent_log_path_is_a_concise_console_error(tmp_path) -> None:
    """Persistent-log setup failure leaves a usable Rich console error path."""
    log_file = tmp_path / "missing" / "auth-guide.log"

    result = await anyio.run_process(
        ["uv", "run", "auth-guide", "--log-file", str(log_file), "account", "me"],
        check=False,
    )

    output = result.stderr.decode()
    assert result.returncode == 1
    assert "Error: Unable to initialise persistent logging:" in output
    assert "Traceback" not in output


@pytest.mark.anyio
async def test_invalid_environment_log_level_is_a_concise_console_error(tmp_path) -> None:
    """Invalid non-CLI log configuration never exposes an exception traceback."""
    environment = dict(os.environ)
    environment["AG_LOGLEVEL"] = "INVALID"

    result = await anyio.run_process(
        ["uv", "run", "auth-guide", "--config", str(tmp_path / "config.toml"), "account", "me"],
        env=environment,
        check=False,
    )

    output = result.stderr.decode()
    assert result.returncode == 1
    assert "Error: Unable to initialise persistent logging: Log level must be" in output
    assert "Traceback" not in output


@pytest.mark.anyio
@pytest.mark.parametrize("configuration_content", ["not = [valid", "listen = 3"])
async def test_invalid_configuration_is_a_concise_console_error(tmp_path, configuration_content: str) -> None:
    """Unreadable configuration values do not become Click usage or tracebacks."""
    configuration_file = tmp_path / "config.toml"
    await AsyncPath(configuration_file).write_text(configuration_content, encoding="utf-8")

    result = CliRunner().invoke(cli, ["--config", str(configuration_file), "account", "me"])

    assert result.exit_code == 1
    assert "Error: Unable to load configuration:" in result.output
    assert "Usage:" not in result.output
    assert "Traceback" not in result.output


@pytest.mark.anyio
async def test_unreadable_configuration_is_a_concise_console_error(tmp_path) -> None:
    """Configuration I/O failures do not expose tracebacks before logging is configured."""
    configuration_file = tmp_path / "configuration-directory"
    await AsyncPath(configuration_file).mkdir()

    result = CliRunner().invoke(cli, ["--config", str(configuration_file), "account", "me"])

    assert result.exit_code == 1
    assert "Error: Unable to load configuration:" in result.output
    assert "Usage:" not in result.output
    assert "Traceback" not in result.output


@pytest.mark.anyio
@pytest.mark.parametrize(
    "command",
    [
        [],
        ["config"],
        ["config", "init"],
        ["config", "path"],
        ["ca"],
        ["ca", "init"],
        ["ca", "trust"],
        ["ca", "trust", "install"],
        ["ca", "trust", "remove"],
        ["init"],
        ["account"],
        ["account", "list"],
        ["account", "me"],
        ["account", "update"],
        ["account", "password"],
        ["account", "close"],
        ["account", "create"],
        ["account", "show"],
        ["account", "reactivate"],
        ["account", "reset-password"],
        ["account", "delete"],
        ["grant"],
        ["grant", "list"],
        ["grant", "set"],
        ["grant", "add"],
        ["grant", "remove"],
        ["token"],
        ["token", "list"],
        ["token", "create"],
        ["token", "relabel"],
        ["token", "revoke"],
        ["server"],
        ["server", "start"],
        ["server", "stop"],
        ["server", "status"],
        ["server", "restart"],
        ["server", "foreground"],
    ],
)
async def test_every_command_help_is_local(command: list[str]) -> None:
    """Every command surface provides help without resolving an operator bearer."""
    result = CliRunner().invoke(cli, [*command, "--help"])

    assert result.exit_code == 0
    assert "Usage:" in result.output


@pytest.mark.anyio
async def test_server_start_timeout_leaves_a_live_child_untouched(tmp_path, monkeypatch) -> None:
    """A slow detached child remains available for later status or stop operations."""
    configuration_file = Path(tmp_path) / "config.toml"
    await AsyncPath(configuration_file).write_text("", encoding="utf-8")

    class SlowChild:
        """Represent a child which is still starting when the parent deadline expires."""

        pid = 123

        def poll(self) -> None:
            """Report that the child remains live."""
            return None

        def wait(self, timeout: float | None = None) -> None:
            """Support the child protocol without waiting in this test."""
            del timeout

    child = SlowChild()
    monkeypatch.setattr(subprocess, "Popen", lambda *_args, **_kwargs: child)

    result = CliRunner().invoke(cli, ["--config", str(configuration_file), "server", "start"])

    assert result.exit_code == 1
    assert "Timed out waiting for auth-guide server readiness" in result.output


@pytest.mark.anyio
async def test_detached_child_continues_when_its_parent_has_timed_out(tmp_path, monkeypatch) -> None:
    """A late-ready child treats its closed parent pipe as a lost notification."""
    configuration_file = Path(tmp_path) / "config.toml"
    await AsyncPath(configuration_file).write_text("", encoding="utf-8")

    class ReadyRuntime:
        """Report readiness without binding a provider listener."""

        def __init__(self, _settings, *, foreground: bool) -> None:
            del foreground

        async def serve(self, on_ready) -> None:
            assert on_ready is not None
            await on_ready()

    monkeypatch.setattr(cli_module, "ProviderServerRuntime", ReadyRuntime)
    read_fd, write_fd = os.pipe()
    os.close(read_fd)
    try:
        await cli_module._serve_provider(ServerSettings(resolve_configuration(configuration_file)), write_fd)
    finally:
        try:
            os.close(write_fd)
        except OSError:
            pass


@pytest.mark.anyio
async def test_server_start_reports_child_error_without_waiting_for_cleanup(tmp_path, monkeypatch) -> None:
    """A child-provided error remains visible even when the child is still live."""
    configuration_file = Path(tmp_path) / "config.toml"
    await AsyncPath(configuration_file).write_text("", encoding="utf-8")

    class FailingChild:
        """Send a safe startup failure but never complete its simulated cleanup."""

        pid = 123

        def __init__(self, arguments, **_kwargs) -> None:
            readiness_fd = int(arguments[arguments.index("--ready-fd") + 1])
            os.write(readiness_fd, b"error:Provider startup failed\n")

        def poll(self) -> None:
            return None

        def wait(self, timeout: float | None = None) -> None:
            del timeout
            raise AssertionError("server start must not wait after an error outcome")

    monkeypatch.setattr(subprocess, "Popen", FailingChild)

    result = CliRunner().invoke(cli, ["--config", str(configuration_file), "server", "start"])

    assert result.exit_code == 1
    assert "Provider startup failed" in result.output


@pytest.mark.anyio
async def test_reconfiguring_persistent_logging_replaces_handlers(tmp_path, provider_logging_configuration) -> None:
    """An in-process restart writes each log record once to its configured file."""
    log_file = Path(tmp_path) / "provider.log"
    configuration = provider_logging_configuration(log_file=log_file)
    try:
        configure_logging(configuration, cli_only=False).info("before restart")
        logging.getLogger("uvicorn.error").info("before restart server operation")
        configure_logging(configuration, cli_only=False).info("after restart")
        logging.getLogger("uvicorn.error").info("after restart server operation")
        contents = await AsyncPath(log_file).read_text(encoding="utf-8")
    finally:
        configure_safe_console_logging()

    assert contents.splitlines().count("before restart") == 1
    assert contents.splitlines().count("after restart") == 1
    assert contents.splitlines().count("before restart server operation") == 1
    assert contents.splitlines().count("after restart server operation") == 1


@pytest.mark.anyio
async def test_reconfiguring_logging_preserves_a_host_uvicorn_handler(tmp_path, provider_logging_configuration) -> None:
    """Provider reconfiguration leaves a host Uvicorn handler available."""
    stream = StringIO()
    host_handler = logging.StreamHandler(stream)
    uvicorn_logger = logging.getLogger("uvicorn.error")
    original_level = uvicorn_logger.level
    original_propagate = uvicorn_logger.propagate
    uvicorn_logger.addHandler(host_handler)
    uvicorn_logger.setLevel(logging.INFO)
    try:
        configure_logging(provider_logging_configuration(log_file=Path(tmp_path) / "provider.log"), cli_only=False)
        configure_logging(provider_logging_configuration(), cli_only=True)
        uvicorn_logger.info("host Uvicorn record")
    finally:
        uvicorn_logger.removeHandler(host_handler)
        uvicorn_logger.setLevel(original_level)
        uvicorn_logger.propagate = original_propagate
        configure_safe_console_logging()

    assert "host Uvicorn record" in stream.getvalue()


@pytest.mark.anyio
async def test_cli_reconfiguration_restores_uvicorn_logger_propagation(
    tmp_path, provider_logging_configuration
) -> None:
    """A later CLI configuration returns Uvicorn records to the host logging policy."""
    stream = StringIO()
    root_logger = logging.getLogger()
    root_handler = logging.StreamHandler(stream)
    uvicorn_logger = logging.getLogger("uvicorn.error")
    original_level = uvicorn_logger.level
    original_propagate = uvicorn_logger.propagate
    root_logger.addHandler(root_handler)
    uvicorn_logger.setLevel(logging.INFO)
    uvicorn_logger.propagate = True
    try:
        configure_logging(provider_logging_configuration(log_file=Path(tmp_path) / "provider.log"), cli_only=False)
        configure_logging(provider_logging_configuration(), cli_only=True)
        uvicorn_logger.info("propagated Uvicorn record")
    finally:
        root_logger.removeHandler(root_handler)
        uvicorn_logger.setLevel(original_level)
        uvicorn_logger.propagate = original_propagate
        configure_safe_console_logging()

    assert "propagated Uvicorn record" in stream.getvalue()


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        (
            "/api/v1/accounts?email=john.smith%40hobnobs.com",
            "/api/v1/accounts?email=j***h@h***s.com",
        ),
        (
            "/api/v1/accounts?email=john%40hobnobs.com%0Aforged",
            "/api/v1/accounts?email=[invalid]",
        ),
        (
            "/api/v1/accounts?account_id=123e4567e89b12d3a456426614174000",
            "/api/v1/accounts?account_id=123e****************************4000",
        ),
        (
            "/api/v1/accounts/123e4567e89b12d3a456426614174000",
            "/api/v1/accounts/123e****************************4000",
        ),
        (
            "/api/v1/accounts?account_id=not-a-uuid",
            "/api/v1/accounts?account_id=[invalid]",
        ),
    ],
)
def test_sanitise_access_target_marks_invalid_selectors(target: str, expected: str) -> None:
    """Selector masking retains valid structure and rejects invalid input."""
    assert sanitise_access_target(target) == expected


@pytest.mark.anyio
async def test_uvicorn_access_records_use_provider_handlers_and_mask_selectors(
    tmp_path, monkeypatch, provider_logging_configuration
) -> None:
    """Provider-owned access logging preserves target shape without leaking selectors."""
    log_file = Path(tmp_path) / "provider.log"
    console_output = StringIO()
    monkeypatch.setattr(
        logging_module,
        "Console",
        lambda **_kwargs: RichConsole(file=console_output, force_terminal=False, color_system=None, width=300),
    )
    configuration = provider_logging_configuration(log_file=log_file)
    account_id = "123e4567-e89b-12d3-a456-426614174000"
    email = "john.smith@hobnobs.com"
    target = f"/api/v1/accounts/{account_id}?email={email}&account_id={account_id}&page=1"
    try:
        configure_logging(configuration, cli_only=False, foreground=True)
        logging.getLogger("auth_guide").info("Provider server record")
        access_logger = logging.getLogger("uvicorn.access")
        access_logger.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", target, "1.1", 200)
        access_logger.info('%s - "%s %s HTTP/%s" %d', "spoofed@example.test", "GET", target, "1.1", 200)
        configure_logging(configuration, cli_only=False, foreground=True)
        access_logger.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", target, "1.1", 200)
        contents = await AsyncPath(log_file).read_text(encoding="utf-8")
    finally:
        configure_safe_console_logging()

    masked_uuid = "123e****************************4000"
    assert email not in contents
    assert account_id not in contents
    assert (
        f"GET /api/v1/accounts/{masked_uuid}?email=j***h@h***s.com&account_id={masked_uuid}&page=*** HTTP/1.1"
        in contents
    )
    assert contents.count("GET /api/v1/accounts/") == 3
    assert "spoofed@example.test" not in contents
    assert '[invalid] - "GET /api/v1/accounts/' in contents
    assert "INFO" not in console_output.getvalue()
    assert "• Provider server record" in console_output.getvalue()
    assert "• GET /api/v1/accounts/" in console_output.getvalue()


@pytest.mark.anyio
async def test_detached_uvicorn_access_records_bypass_console_and_redact_malformed_targets(
    tmp_path, monkeypatch, provider_logging_configuration
) -> None:
    """Detached access logs use persistent handlers only and fail closed for malformed targets."""
    log_file = Path(tmp_path) / "provider.log"
    console_output = StringIO()
    monkeypatch.setattr(
        logging_module,
        "Console",
        lambda **_kwargs: RichConsole(file=console_output, force_terminal=False, color_system=None, width=300),
    )
    configuration = provider_logging_configuration(log_file=log_file)
    raw_target = "/api/v1/accounts?email=john.smith%40hobnobs.com&broken"
    try:
        configure_logging(configuration, cli_only=False, foreground=False)
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", raw_target, "1.1", 200
        )
        logging.getLogger("uvicorn.access").info("unexpected access target: %s", raw_target)
        contents = await AsyncPath(log_file).read_text(encoding="utf-8")
    finally:
        configure_safe_console_logging()

    assert raw_target not in contents
    assert "john.smith@hobnobs.com" not in contents
    assert "GET <redacted-target> HTTP/1.1" in contents
    assert "<redacted-access-record>" in contents
    assert console_output.getvalue() == ""


@pytest.mark.anyio
async def test_server_restart_rejects_a_starting_runtime_without_signalling_it(tmp_path) -> None:
    """A generation-zero runtime is allowed to finish initial startup without a restart signal."""
    configuration_file = Path(tmp_path) / "config.toml"
    await AsyncPath(configuration_file).write_text("", encoding="utf-8")
    child = await anyio.open_process([sys.executable, "-c", "import time; time.sleep(30)"])
    lifecycle_dir = AsyncPath(tmp_path)
    try:
        await (lifecycle_dir / "auth-guide.pid").write_text(f"{child.pid}\n", encoding="ascii")
        await (lifecycle_dir / "auth-guide.meta.json").write_text(
            json.dumps({"listen": "https://localhost:8443", "generation": 0}), encoding="utf-8"
        )

        result = await anyio.run_process(
            [sys.executable, "-m", "auth_guide", "--config", str(configuration_file), "server", "restart"],
            check=False,
        )

        assert result.returncode == 1
        assert b"auth-guide server is still starting" in result.stderr
        assert child.returncode is None
    finally:
        if child.returncode is None:
            child.send_signal(signal.SIGTERM)
        await child.wait()


@pytest.mark.anyio
async def test_configuration_uses_cli_then_environment_then_toml_then_default(tmp_path, monkeypatch) -> None:
    """Each setting has independent, predictable configuration precedence."""
    configuration_file = tmp_path / "config.toml"
    await AsyncPath(configuration_file).write_text(
        'listen = "https://file-listen.example:9443"\n'
        'address = "https://file-address.example:9444"\n'
        'log_level_console = "WARN"\n'
        'log_level = "INFO"\nlog_file = "/tmp/auth-guide.log"\nlog_syslog = true\nlog_cli = false\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("AG_LISTEN", "https://environment-listen.example:9445")
    monkeypatch.setenv("AG_LOGCONSOLE", "DEBUG")

    configuration = resolve_configuration(
        configuration_file,
        listen="https://command-line-listen.example:9446",
    )

    assert configuration.listen == "https://command-line-listen.example:9446"
    assert configuration.address == "https://file-address.example:9444"
    assert configuration.log_level_console == "DEBUG"
    assert configuration.log_level == "INFO"
    assert configuration.log_file == "/tmp/auth-guide.log"
    assert configuration.log_syslog is True
    assert configuration.cli_log is False


@pytest.mark.anyio
async def test_configuration_file_selection_prefers_command_line_then_environment(tmp_path) -> None:
    """Selecting configuration itself follows the documented explicit precedence."""
    command_line = tmp_path / "command-line.toml"
    environment = tmp_path / "environment.toml"

    selected = resolve_configuration_path(command_line, environ={"AG_CONFIG": str(environment)})

    assert selected == command_line
    assert resolve_configuration_path(environ={"AG_CONFIG": str(environment)}) == environment


@pytest.mark.anyio
async def test_provider_paths_resolve_namespace_storage_root_and_configuration_file(tmp_path) -> None:
    """Global provider options select isolated state without replacing an explicit config file."""
    configuration_file = tmp_path / "settings" / "provider.toml"
    storage_root = tmp_path / "state"

    resolved = resolve_provider_paths(
        configuration_file,
        config_dir=storage_root,
        namespace="command-line",
        environ={"AG_CONFIGDIR": str(tmp_path / "environment"), "AG_NAMESPACE": "environment"},
    )

    assert resolved.configuration_file == configuration_file
    assert resolved.storage_root == storage_root
    assert resolved.namespace == "command-line"

    defaults = resolve_provider_paths(environ={"AG_CONFIGDIR": str(storage_root)})

    assert defaults.storage_root == storage_root
    assert defaults.namespace == DEFAULT_NAMESPACE
    assert defaults.configuration_file == storage_root / "auth-guide-config.toml"

    environment_file = tmp_path / "environment" / "provider.toml"
    from_environment = resolve_provider_paths(
        environ={"AG_CONFIG": str(environment_file), "AG_NAMESPACE": "environment"}
    )

    assert from_environment.configuration_file == environment_file
    assert from_environment.storage_root == environment_file.parent
    assert from_environment.namespace == "environment"


@pytest.mark.anyio
async def test_global_namespace_and_configdir_options_select_default_configuration_file(tmp_path) -> None:
    """Global storage options are available before every command group."""
    storage_root = tmp_path / "isolated"

    result = CliRunner().invoke(
        cli,
        ["--namespace", "test-provider", "--configdir", str(storage_root), "config", "path"],
    )

    assert result.exit_code == 0
    assert result.output.strip() == str(storage_root / "test-provider-config.toml")


@pytest.mark.anyio
@pytest.mark.parametrize("namespace", ["../other", ""])
async def test_global_namespace_option_rejects_unsafe_values(tmp_path, namespace) -> None:
    """A command-line namespace cannot escape its selected storage directory."""
    result = CliRunner().invoke(
        cli,
        ["--namespace", namespace, "--configdir", str(tmp_path), "config", "path"],
    )

    assert result.exit_code != 0
    assert "Provider namespace must use only ASCII" in result.output
    assert "hyphens, and underscores" in result.output


@pytest.mark.anyio
@pytest.mark.parametrize("namespace", ["../other", "/other", "auth/guide", " ", ""])
async def test_provider_paths_reject_unsafe_environment_namespaces(namespace) -> None:
    """An environment namespace cannot select files outside its storage directory."""
    with pytest.raises(ValueError, match="Provider namespace must use only ASCII"):
        resolve_provider_paths(environ={"AG_NAMESPACE": namespace})


@pytest.mark.anyio
@pytest.mark.parametrize(("namespace", "expected"), [("Test-Provider", "test-provider"), ("AUTH", "auth")])
async def test_provider_paths_canonicalise_namespace_case(namespace, expected) -> None:
    """Case variants select one canonical provider namespace."""
    resolved = resolve_provider_paths(namespace=namespace, environ={})

    assert resolved.namespace == expected


@pytest.mark.anyio
async def test_detached_server_child_receives_resolved_storage_selection(tmp_path) -> None:
    """A child runtime receives the parent's complete storage selection explicitly."""
    configuration = resolve_configuration(
        tmp_path / "provider.toml",
        storage_root=tmp_path / "state",
        namespace="isolated-guide",
    )
    context = click.Context(cli)
    context.obj = {
        "configuration": configuration,
        "configuration_overrides": {
            "log_level_console": None,
            "log_level": None,
            "log_file": None,
            "log_syslog": None,
            "cli_log": None,
        },
    }

    arguments = cli_module._server_child_arguments(context, None, 42)

    assert arguments[:9] == [
        sys.executable,
        "-m",
        "auth_guide",
        "--config",
        str(tmp_path / "provider.toml"),
        "--configdir",
        str(tmp_path / "state"),
        "--namespace",
        "isolated-guide",
    ]


def test_run_provider_uses_the_shared_async_entry(monkeypatch, tmp_path) -> None:
    """Foreground and detached commands delegate through one provider boundary."""
    settings = ServerSettings(resolve_configuration(Path(tmp_path) / "provider.toml"))
    calls: list[tuple[object, tuple[object, ...]]] = []

    def record_run(function: object, *arguments: object) -> None:
        """Capture the async handoff without starting a provider."""
        calls.append((function, arguments))

    monkeypatch.setattr(cli_module.anyio, "run", record_run)

    cli_module.run_provider(settings, 42)

    assert calls == [(cli_module._serve_provider, (settings, 42))]


def test_config_init_creates_an_absent_non_secret_scaffold(tmp_path) -> None:
    """Configuration creation is explicit and never overwrites an existing file."""
    configuration_file = Path(tmp_path) / "config.toml"

    create_configuration_file(configuration_file)

    content = configuration_file.read_text(encoding="utf-8")
    assert "redactor_file" in content
    assert "log_cli = true" in content
    with pytest.raises(FileExistsError):
        create_configuration_file(configuration_file)


def test_relative_redactor_file_resolves_from_the_selected_configuration_file(tmp_path) -> None:
    """Rules travel with the selected configuration rather than the process directory."""
    configuration_file = Path(tmp_path) / "provider.toml"
    configuration_file.write_text('redactor_file = "logging.rules"\n', encoding="utf-8")

    configuration = resolve_configuration(configuration_file)

    assert configuration.redactor_file == Path(tmp_path) / "logging.rules"


def test_configured_redactor_file_applies_to_a_dependency_handler(tmp_path) -> None:
    """CLI logging loads relative rules before a dependency handler formats records."""
    configuration_file = Path(tmp_path) / "provider.toml"
    rules_file = Path(tmp_path) / "logging.rules"
    configuration_file.write_text('redactor_file = "logging.rules"\n', encoding="utf-8")
    rules_file.write_text("s|token=[^\\s]+|token=***|g\n", encoding="utf-8")
    configuration = resolve_configuration(configuration_file)
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger("dependency.configured-redaction-test")
    original_level = logger.level
    original_propagate = logger.propagate
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    try:
        configure_logging(configuration, cli_only=True)
        logger.info("request token=raw-value complete")
    finally:
        logger.removeHandler(handler)
        logger.setLevel(original_level)
        logger.propagate = original_propagate
        configure_safe_console_logging()

    assert stream.getvalue() == "request token=*** complete\n"


def test_configured_redactor_applies_to_structurally_sanitised_access_targets(tmp_path) -> None:
    """Access targets retain structural masking before configured substitution."""
    configuration_file = Path(tmp_path) / "provider.toml"
    rules_file = Path(tmp_path) / "logging.rules"
    configuration_file.write_text('redactor_file = "logging.rules"\n', encoding="utf-8")
    rules_file.write_text(
        "s|127\\.0\\.0\\.1|client|g\ns|GET|METHOD|g\ns|secret-value|***|g\ns|1\\.1|2.0|g\n",
        encoding="utf-8",
    )
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.addHandler(handler)
    try:
        configure_logging(resolve_configuration(configuration_file), cli_only=False, foreground=False)
        access_logger.info(
            '%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", "/api/v1/secret-value?token=raw", "1.1", 200
        )
    finally:
        access_logger.removeHandler(handler)
        configure_safe_console_logging()

    assert "secret-value" not in stream.getvalue()
    assert 'client:5000 - "METHOD /api/v1/***?token=*** HTTP/2.0" 200' in stream.getvalue()


def test_trace_access_targets_bypass_configured_redaction(tmp_path) -> None:
    """TRACE access diagnostics remain verbatim after their structural policy runs."""
    configuration_file = Path(tmp_path) / "provider.toml"
    rules_file = Path(tmp_path) / "logging.rules"
    configuration_file.write_text('redactor_file = "logging.rules"\n', encoding="utf-8")
    rules_file.write_text("s|secret-value|***|g\n", encoding="utf-8")
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.setLevel(logging_module.TRACE)
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.addHandler(handler)
    try:
        configure_logging(resolve_configuration(configuration_file), cli_only=False, foreground=False)
        access_logger.log(
            logging_module.TRACE,
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:5000",
            "GET",
            "/api/v1/secret-value?token=raw",
            "1.1",
            200,
        )
    finally:
        access_logger.removeHandler(handler)
        configure_safe_console_logging()

    assert "/api/v1/secret-value?token=***" in stream.getvalue()


def test_missing_configured_redactor_file_fails_logging_configuration(tmp_path) -> None:
    """An explicit operator policy cannot silently degrade to pass-through."""
    configuration_file = Path(tmp_path) / "provider.toml"
    configuration_file.write_text('redactor_file = "missing.rules"\n', encoding="utf-8")

    with pytest.raises(ValueError, match="Unable to read redactor file"):
        configure_logging(resolve_configuration(configuration_file), cli_only=True)


@pytest.mark.anyio
async def test_config_init_command_does_not_overwrite_existing_file(tmp_path) -> None:
    """The CLI reports an existing configuration without changing it."""
    configuration_file = tmp_path / "config.toml"
    await AsyncPath(configuration_file).write_text("address = 'https://example.test'\n", encoding="utf-8")

    result = CliRunner().invoke(cli, ["--config", str(configuration_file), "config", "init"])

    assert result.exit_code != 0
    assert await AsyncPath(configuration_file).read_text(encoding="utf-8") == "address = 'https://example.test'\n"


@pytest.mark.anyio
async def test_config_help_hides_only_inapplicable_initialisation(tmp_path) -> None:
    """The config group retains path discovery after configuration exists."""
    configuration_file = tmp_path / "config.toml"
    runner = CliRunner()

    absent = runner.invoke(cli, ["--config", str(configuration_file), "config", "--help"])
    await AsyncPath(configuration_file).write_text('address = "https://example.test"\n', encoding="utf-8")
    existing = runner.invoke(cli, ["--config", str(configuration_file), "config", "--help"])
    path = runner.invoke(cli, ["--config", str(configuration_file), "config", "path"])

    assert absent.exit_code == 0
    assert "init" in absent.output
    assert "path" in absent.output
    assert existing.exit_code == 0
    assert "init" not in existing.output
    assert "path" in existing.output
    assert path.exit_code == 0
    assert path.output.strip() == str(configuration_file)


@pytest.mark.anyio
async def test_nested_help_ignores_invalid_persistent_logging_configuration(tmp_path) -> None:
    """Nested help remains available to diagnose persistent logging configuration."""
    configuration_file = tmp_path / "config.toml"
    await AsyncPath(configuration_file).write_text('log_level = "INVALID"\n', encoding="utf-8")

    result = CliRunner().invoke(cli, ["--config", str(configuration_file), "token", "create", "--help"])

    assert result.exit_code == 0
    assert "Create a new account access token" in result.output
    assert "Unable to initialise persistent logging" not in result.output


@pytest.mark.anyio
async def test_cli_only_log_suppression_does_not_create_a_persistent_handler(tmp_path) -> None:
    """The CLI-only logging switch preserves console output but suppresses file logging."""
    log_file = tmp_path / "auth-guide.log"
    configuration = resolve_configuration(tmp_path / "config.toml", log_file=str(log_file), cli_log=False)

    logger = configure_logging(configuration, cli_only=True)
    logger.info("ordinary message")

    assert not await AsyncPath(log_file).exists()


@pytest.mark.anyio
async def test_file_logging_uses_the_configured_persistent_level_and_formatter(tmp_path) -> None:
    """An explicitly configured persistent handler writes ordinary records only."""
    log_file = tmp_path / "auth-guide.log"
    configuration = resolve_configuration(tmp_path / "config.toml", log_file=str(log_file), log_level="INFO")

    logger = configure_logging(configuration, cli_only=True)
    logger.info("ordinary message")
    for handler in logger.handlers:
        handler.flush()

    assert "ordinary message" in await AsyncPath(log_file).read_text(encoding="utf-8")


@pytest.mark.anyio
async def test_setup_help_exposes_only_explicit_orphan_key_recovery() -> None:
    """Setup documents its narrow recovery switch and no general reset control."""
    result = CliRunner().invoke(cli, ["init", "--help"])

    assert result.exit_code == 0
    assert "--remove-orphan-key" in result.output
    assert "--force" not in result.output


@pytest.mark.anyio
async def test_secret_generating_commands_require_terminal_output() -> None:
    """Generated credentials are never written to a redirected ordinary stream."""
    runner = CliRunner()

    setup = runner.invoke(cli, ["init", "admin@example.com"])
    token = runner.invoke(cli, ["token", "create", "laptop"])

    assert setup.exit_code != 0
    assert "terminal stdout" in setup.output
    assert token.exit_code != 0
    assert "terminal stdout" in token.output


def test_cli_allows_empty_privilege_lists(monkeypatch, tmp_path) -> None:
    """Account and token creation accept ordinary authenticated access."""
    monkeypatch.setenv("AUTH_GUIDE_TOKEN", "agt_example")
    requests: list[dict[str, object] | None] = []

    def request(
        address: str,
        token: str | None,
        method: str,
        path: str,
        json_body: dict[str, object] | None = None,
    ) -> object:
        """Record a CLI request without making a network connection."""
        assert (address, token, method, path) == (
            "https://127.0.0.1:1",
            "agt_example",
            "POST",
            "/api/v1/accounts",
        )
        requests.append(json_body)
        return {"id": "created"}

    monkeypatch.setattr(cli_module, "_prompt_password", lambda _: "initial password")
    monkeypatch.setattr(cli_module, "_request", request)
    runner = CliRunner()
    configuration = ["--config", str(Path(tmp_path) / "config.toml")]
    account = runner.invoke(
        cli,
        [*configuration, "--address", "https://127.0.0.1:1", "account", "create", "member@example.com"],
    )
    token = runner.invoke(cli, [*configuration, "token", "create", "laptop"])

    assert account.exit_code == 0
    assert requests == [{"email": "member@example.com", "grants": [], "password": "initial password"}]
    assert token.exit_code != 0
    assert "Missing option '--scope'" not in token.output
    assert "terminal stdout" in token.output


@pytest.mark.anyio
async def test_authenticated_command_requires_an_explicit_operator_bearer() -> None:
    """A command fails locally rather than issuing an unauthenticated request."""
    result = CliRunner().invoke(cli, ["account", "me"])

    assert result.exit_code != 0
    assert "AUTH_GUIDE_TOKEN or --token is required" in result.output


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("command", "prompt"),
    [
        (["account", "create", "member@example.com"], "Initial password"),
        (["account", "password"], "New password"),
        (["account", "reset-password", "member@example.com"], "New password"),
    ],
)
async def test_password_commands_authenticate_before_prompting(command: list[str], prompt: str) -> None:
    """Password entry is not requested before a required operator bearer exists."""
    result = CliRunner().invoke(cli, command)

    assert result.exit_code != 0
    assert "AUTH_GUIDE_TOKEN or --token is required" in result.output
    assert prompt not in result.output


@pytest.mark.anyio
async def test_account_creation_rejects_naive_expiry_before_prompting(monkeypatch) -> None:
    """A locally invalid expiry does not collect an initial password."""
    monkeypatch.setenv("AUTH_GUIDE_TOKEN", "agt_example")

    result = CliRunner().invoke(
        cli,
        ["account", "create", "member@example.com", "--expires-at", "2030-01-01T00:00:00"],
    )

    assert result.exit_code != 0
    assert "Account expiry must include a timezone" in result.output
    assert "Initial password" not in result.output


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("command", "prompt"),
    [
        (["account", "create", "not-an-email"], "Initial password"),
        (["account", "reset-password", "   "], "New password"),
    ],
)
async def test_password_commands_validate_locally_before_prompting(
    monkeypatch, command: list[str], prompt: str
) -> None:
    """Locally invalid account input does not consume a password prompt."""
    monkeypatch.setenv("AUTH_GUIDE_TOKEN", "agt_example")

    result = CliRunner().invoke(cli, command)

    assert result.exit_code == 1
    assert "Account email identifier is invalid" in result.output
    assert prompt not in result.output


@pytest.mark.anyio
async def test_empty_grant_replacement_requires_explicit_flag() -> None:
    """Clearing every grant must be requested with the documented explicit flag."""
    result = CliRunner().invoke(cli, ["grant", "set", "member@example.com"])
    help_result = CliRunner().invoke(cli, ["grant", "set", "--help"])

    assert result.exit_code != 0
    assert "Clearing every grant requires --clear" in result.output
    assert "Usage:" not in result.output
    assert help_result.exit_code == 0
    assert "omitted grants clear it with --clear" in help_result.output


@pytest.mark.anyio
@pytest.mark.parametrize(
    "command", [["token", "relabel", "../accounts/example", "new label"], ["token", "revoke", "../accounts/example"]]
)
async def test_token_commands_reject_non_uuid_record_identifiers(command: list[str]) -> None:
    """Token operations do not permit path segments in record identifiers."""
    result = CliRunner().invoke(cli, command)

    assert result.exit_code != 0
    assert "Token identifier must be a UUID" in result.output
    assert "Usage:" not in result.output
    assert "Traceback" not in result.output


@pytest.mark.anyio
@pytest.mark.platform_integration
@pytest.mark.skipif(system() not in {"Darwin", "Linux"}, reason="requires a supported system trust store")
async def test_cli_uses_only_the_trusted_https_management_api(tmp_path, monkeypatch) -> None:
    """The installed CLI manages a system-trusted disposable provider without database access."""
    trust_store = await select_system_trust_store()
    if trust_store.name not in {"macos", "debian"}:
        pytest.skip("requires macOS or a Debian-family system trust store")
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    async with PlatformSecretProvider("cli-api-test", MemoryKeyring()) as secrets:
        async with LocalCertificateAuthority(AsyncPath(tmp_path) / "tls", secrets) as authority:
            await authority.initialise()
            store = AccountStore(AsyncPath(tmp_path) / "accounts", secrets)
            await store.initialise()
            administrator = AccountRecord(
                email="admin@example.com",
                email_comparison="admin@example.com",
                grants=[Grant.GUIDE_ADMIN, Grant.ACCOUNTS_READ, Grant.ACCOUNTS_MANAGE, Grant.TOKENS_MANAGE],
            )
            await store.create_account(administrator, "a sufficiently long initial password")
            issued_administrator = await generate_account_token()
            await AccountTokenRecord.create(
                account=administrator,
                label="admin",
                verifier=issued_administrator.verifier,
                scopes=[Grant.ACCOUNTS_READ, Grant.ACCOUNTS_MANAGE, Grant.TOKENS_MANAGE],
            )
            server = await create_management_server(
                create_management_application(store), authority, host="127.0.0.1", port=port
            )
            await authority.install_system_trust(trust_store)
            serving = asyncio.create_task(server.serve(sockets=[listener]))
            while not server.started:
                await asyncio.sleep(0)
            try:
                base_url = f"https://localhost:{port}"
                bearer = issued_administrator.raw_value

                environment = {
                    **os.environ,
                    "AUTH_GUIDE_TOKEN": bearer,
                    "SSL_CERT_FILE": str(tmp_path / "untrusted-certificate.pem"),
                    "SSL_CERT_DIR": str(tmp_path / "untrusted-certificates"),
                }
                own_account = await anyio.run_process(
                    ["uv", "run", "auth-guide", "--address", base_url, "account", "me"],
                    env=environment,
                    check=False,
                )
                created_account = await anyio.run_process(
                    [
                        "uv",
                        "run",
                        "auth-guide",
                        "--address",
                        base_url,
                        "account",
                        "create",
                        "member@example.com",
                        "--grant",
                        "accounts:read",
                    ],
                    input=b"initial password\ninitial password\n",
                    env=environment,
                    check=False,
                )
                cleared_grants = await anyio.run_process(
                    [
                        "uv",
                        "run",
                        "auth-guide",
                        "--address",
                        base_url,
                        "grant",
                        "set",
                        "member@example.com",
                        "--clear",
                    ],
                    env=environment,
                    check=False,
                )
                read_account = await anyio.run_process(
                    ["uv", "run", "auth-guide", "--address", base_url, "account", "show", "member@example.com"],
                    env=environment,
                    check=False,
                )
                member = await AccountRecord.get(email="member@example.com")
                padded_uuid = await anyio.run_process(
                    [
                        "uv",
                        "run",
                        "auth-guide",
                        "--address",
                        base_url,
                        "account",
                        "show",
                        f" {member.id} ",
                    ],
                    env=environment,
                    check=False,
                )
                unauthenticated_environment = dict(environment)
                unauthenticated_environment.pop("AUTH_GUIDE_TOKEN")
                unauthenticated = await anyio.run_process(
                    ["uv", "run", "auth-guide", "--address", base_url, "account", "me"],
                    env=unauthenticated_environment,
                    check=False,
                )
                issued_limited = await generate_account_token()
                administrator = await AccountRecord.get(email="admin@example.com")
                await AccountTokenRecord.create(
                    account=administrator,
                    label="limited",
                    verifier=issued_limited.verifier,
                    scopes=[],
                )
                limited_environment = dict(environment)
                limited_environment["AUTH_GUIDE_TOKEN"] = issued_limited.raw_value
                forbidden = await anyio.run_process(
                    ["uv", "run", "auth-guide", "--address", base_url, "account", "list"],
                    env=limited_environment,
                    check=False,
                )
                invalid_password = await anyio.run_process(
                    ["uv", "run", "auth-guide", "--address", base_url, "account", "password"],
                    input=b"too short\ntoo short\n",
                    env=environment,
                    check=False,
                )

                assert own_account.returncode == 0
                assert created_account.returncode == 0
                assert cleared_grants.returncode == 0
                assert read_account.returncode == 0
                assert padded_uuid.returncode == 0
                assert b"admin@example.com" in own_account.stdout
                assert b"member@example.com" in created_account.stdout
                assert b"member@example.com" in read_account.stdout
                assert b"member@example.com" in padded_uuid.stdout
                assert (await AccountRecord.get(email="member@example.com")).grants == []
                assert bearer.encode() not in own_account.stdout + own_account.stderr
                assert b"initial password" not in created_account.stdout + created_account.stderr
                assert unauthenticated.returncode != 0
                assert forbidden.returncode != 0
                assert invalid_password.returncode != 0
                assert issued_limited.raw_value.encode() not in forbidden.stdout + forbidden.stderr
                assert b"too short" not in invalid_password.stdout + invalid_password.stderr
                assert (await AccountRecord.get(email="admin@example.com")).must_change_password is True
            finally:
                server.should_exit = True
                await serving
                await store.aclose()
                await authority.remove_system_trust(trust_store)


def test_password_command_sends_current_and_new_password(monkeypatch):
    from auth_guide import cli as cli_module

    requests = []
    old_credential = "old password value"
    new_credential = "new password value"
    monkeypatch.setenv("AUTH_GUIDE_TOKEN", "agt_example")
    monkeypatch.setattr(cli_module, "_request", lambda address, token, method, path, body: requests.append(body) or {})
    result = CliRunner().invoke(
        cli, ["account", "password"], input="old password value\nnew password value\nnew password value\n"
    )
    assert result.exit_code == 0
    assert requests == [{"current_password": old_credential, "password": new_credential}]
    assert "old password value" not in result.output
    assert "new password value" not in result.output


def test_cli_uses_supplied_provider_prefix_and_version(monkeypatch, tmp_path):
    from dataclasses import replace

    from auth_guide.endpoint_paths import EndpointPaths

    original_resolve = cli_module.resolve_configuration
    monkeypatch.setattr(
        cli_module,
        "resolve_configuration",
        lambda *args, **kwargs: replace(
            original_resolve(*args, **kwargs), endpoint_paths=EndpointPaths("/provider", "/browser", "v9")
        ),
    )
    calls = []
    monkeypatch.setattr(cli_module, "_request", lambda address, token, method, path: calls.append((method, path)) or [])
    monkeypatch.setenv("AUTH_GUIDE_TOKEN", "agt_test")
    result = CliRunner().invoke(cli, ["account", "list"])
    assert result.exit_code == 0, result.output
    assert calls == [("GET", "/provider/v9/accounts")]


@pytest.mark.parametrize(
    "arguments",
    [
        ["account", "reactivate", "user@example.com"],
        ["grant", "set", "user@example.com", "accounts:read"],
        ["grant", "add", "user@example.com", "accounts:read"],
        ["grant", "remove", "user@example.com", "accounts:read"],
    ],
)
def test_account_update_commands_use_supplied_provider_route(monkeypatch, arguments):
    from dataclasses import replace

    from auth_guide.endpoint_paths import EndpointPaths

    original_resolve = cli_module.resolve_configuration
    monkeypatch.setattr(
        cli_module,
        "resolve_configuration",
        lambda *args, **kwargs: replace(
            original_resolve(*args, **kwargs), endpoint_paths=EndpointPaths("/provider", "/browser", "v9")
        ),
    )
    calls = []
    monkeypatch.setattr(cli_module, "_request", lambda address, token, method, path, body: calls.append(path) or {})
    monkeypatch.setenv("AUTH_GUIDE_TOKEN", "agt_test")
    result = CliRunner().invoke(cli, arguments)
    assert result.exit_code == 0, repr(result.exception)
    assert calls == ["/provider/v9/accounts?email=user%40example.com"]
