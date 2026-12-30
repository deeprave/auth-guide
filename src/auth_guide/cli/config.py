"""Synchronous command-line configuration resolution."""

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from auth_guide.config_paths import get_auth_config_dir
from auth_guide.endpoint_paths import EndpointPaths
from auth_guide.provider import DEFAULT_NAMESPACE, validate_namespace
from auth_guide.secrets import SecretReference

DEFAULT_ADDRESS = "https://localhost:8443"
DEFAULT_CONSOLE_LOG_FORMAT = "%(message)s"
DEFAULT_FILE_LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
CONFIGURATION_SCAFFOLD = """# auth-guide administration configuration
# listen = \"https://localhost:8443\"
# address = \"https://localhost:8443\"
# log_level_console = \"INFO\"
# console_log_format = \"%(message)s\"
# log_level = \"DEBUG\"
# log_file = \"\"
# log_syslog = false
# log_cli = true  # Set false to suppress file and syslog handlers for CLI commands.
# file_log_format = \"%(asctime)s - %(name)s - %(levelname)s - %(message)s\"
# redactor_file = \"\"  # Optional path to ordered logging-redaction substitutions.
# session_access_seconds = 86400
# session_refresh_seconds = 129600
# browser_session_idle_seconds = 1800
# request_body_limit_bytes = 100000
# signup_enabled = false
# email_template_dir = ""  # Optional local email template overrides.
# verification_public_url = "https://localhost:8443/rest/v1/email-verification/confirm"
# login_url = "https://localhost:3000/login"
# [smtp]
# host = { keyring = "smtp-host" }  # A literal hostname is also supported.
# port = 587
# sender = "service@example.com"
# tls = "starttls"  # Or "implicit".
# username = { keyring = "smtp-username" }  # A literal username is also supported.
# password = { keyring = "smtp-password" }
# timeout = 30
"""


@dataclass(frozen=True, slots=True)
class SMTPConfiguration:
    """Non-secret SMTP settings and references to namespace-owned values."""

    host: str | SecretReference
    sender: str | SecretReference
    port: int | SecretReference | None
    tls: str | SecretReference
    username: str | SecretReference | None
    password: SecretReference | None
    timeout: int | SecretReference


@dataclass(frozen=True, slots=True)
class CLIConfiguration:
    """Resolved non-secret administration CLI settings."""

    configuration_file: Path
    listen: str
    address: str
    log_level_console: str
    log_level: str
    log_file: str | None
    log_syslog: bool
    cli_log: bool
    console_log_format: str
    file_log_format: str
    storage_root: Path
    namespace: str = DEFAULT_NAMESPACE
    redactor_file: Path | None = None
    session_access_seconds: int = 86400
    session_refresh_seconds: int = 129600
    browser_session_idle_seconds: int = 1800
    request_body_limit_bytes: int = 100_000
    smtp: SMTPConfiguration | None = None
    verification_public_url: str | None = None
    login_url: str | None = None
    recovery_public_url: str | None = None
    reset_url: str | None = None
    signup_enabled: bool = False
    email_template_dir: Path | None = None
    endpoint_paths: EndpointPaths = EndpointPaths()


@dataclass(frozen=True, slots=True)
class ProviderPaths:
    """Resolved persistent provider locations for one CLI invocation."""

    configuration_file: Path
    storage_root: Path
    namespace: str


def resolve_provider_paths(
    configuration_file: Path | None = None,
    *,
    config_dir: Path | None = None,
    namespace: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> ProviderPaths:
    """Resolve provider configuration, storage, and secret namespaces together."""
    environment = os.environ if environ is None else environ
    selected_namespace = validate_namespace(
        namespace if namespace is not None else environment.get("AG_NAMESPACE", DEFAULT_NAMESPACE)
    )
    selected_file = configuration_file or _environment_path(environment, "AG_CONFIG")
    storage_root = config_dir or _environment_path(environment, "AG_CONFIGDIR")
    if storage_root is None:
        storage_root = selected_file.parent if selected_file is not None else get_auth_config_dir()
    return ProviderPaths(
        configuration_file=selected_file or storage_root / f"{selected_namespace}-config.toml",
        storage_root=storage_root,
        namespace=selected_namespace,
    )


def resolve_configuration_path(
    configuration_file: Path | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> Path:
    """Resolve the explicit configuration file before loading any settings."""
    return resolve_provider_paths(configuration_file, environ=environ).configuration_file


def _environment_path(environment: Mapping[str, str], name: str) -> Path | None:
    """Return a configured path only when the environment value is non-empty."""
    return Path(value) if (value := environment.get(name)) else None


def resolve_configuration(
    configuration_file: Path,
    *,
    listen: str | None = None,
    address: str | None = None,
    log_level_console: str | None = None,
    log_level: str | None = None,
    log_file: str | None = None,
    log_syslog: bool | None = None,
    cli_log: bool | None = None,
    storage_root: Path | None = None,
    namespace: str = DEFAULT_NAMESPACE,
    environ: Mapping[str, str] | None = None,
    endpoint_paths: EndpointPaths | None = None,
) -> CLIConfiguration:
    """Resolve settings from arguments, environment, TOML, then defaults."""
    environment = os.environ if environ is None else environ
    values = _read_configuration_file(configuration_file)
    route_paths = endpoint_paths or EndpointPaths()
    verification_public_url, login_url = _verification_locations(
        values, expected_path=f"{route_paths.browser}/email-verification/confirm"
    )
    recovery_public_url, reset_url = _verification_locations(
        values, "recovery_public_url", "reset_url", f"{route_paths.browser}/password-recovery/confirm"
    )
    return CLIConfiguration(
        configuration_file=configuration_file,
        listen=_resolve_string(listen, environment.get("AG_LISTEN"), values.get("listen"), DEFAULT_ADDRESS),
        address=_resolve_string(address, environment.get("AG_ADDRESS"), values.get("address"), DEFAULT_ADDRESS),
        log_level_console=_resolve_string(
            log_level_console,
            environment.get("AG_LOGCONSOLE"),
            values.get("log_level_console"),
            "INFO",
        ),
        log_level=_resolve_string(log_level, environment.get("AG_LOGLEVEL"), values.get("log_level"), "DEBUG"),
        log_file=_resolve_optional_string(log_file, environment.get("AG_LOGFILE"), values.get("log_file")),
        log_syslog=_resolve_boolean(log_syslog, environment.get("AG_LOGSYSLOG"), values.get("log_syslog"), False),
        cli_log=_resolve_boolean(cli_log, environment.get("AG_CLILOG"), values.get("log_cli"), True),
        console_log_format=_resolve_string(None, None, values.get("console_log_format"), DEFAULT_CONSOLE_LOG_FORMAT),
        file_log_format=_resolve_string(None, None, values.get("file_log_format"), DEFAULT_FILE_LOG_FORMAT),
        redactor_file=_resolve_optional_config_path(values.get("redactor_file"), configuration_file),
        session_access_seconds=_positive_seconds(values, "session_access_seconds", 86400),
        session_refresh_seconds=_positive_seconds(values, "session_refresh_seconds", 129600),
        browser_session_idle_seconds=_positive_seconds(values, "browser_session_idle_seconds", 1800),
        request_body_limit_bytes=_positive_seconds(values, "request_body_limit_bytes", 100_000),
        smtp=_smtp_configuration(values.get("smtp")),
        verification_public_url=verification_public_url,
        login_url=login_url,
        recovery_public_url=recovery_public_url,
        reset_url=reset_url,
        signup_enabled=_signup_enabled(values),
        email_template_dir=_resolve_optional_config_path(values.get("email_template_dir"), configuration_file),
        storage_root=storage_root or configuration_file.parent,
        namespace=namespace,
        endpoint_paths=route_paths,
    )


def _signup_enabled(values: dict) -> bool:
    value = values.get("signup_enabled", False)
    if not isinstance(value, bool):
        raise ValueError("signup_enabled must be a boolean")
    return value


def _verification_locations(
    values: dict[str, object],
    public_key: str = "verification_public_url",
    destination_key: str = "login_url",
    expected_path: str = f"{EndpointPaths().browser}/email-verification/confirm",
) -> tuple[str | None, str | None]:
    public = values.get(public_key)
    login = values.get(destination_key)
    if public is None and login is None:
        return None, None
    if not isinstance(public, str) or not isinstance(login, str):
        raise ValueError("Both verification and login URLs are required")
    try:
        provider_url, login_url = urlsplit(public), urlsplit(login)
        if (
            provider_url.scheme != "https"
            or login_url.scheme != "https"
            or not provider_url.hostname
            or provider_url.hostname != login_url.hostname
            or provider_url.username is not None
            or login_url.username is not None
            or provider_url.fragment
            or login_url.fragment
            or provider_url.path != expected_path
            or provider_url.query
            or provider_url.port == 0
            or login_url.port == 0
            or any(c.isspace() for c in public + login)
        ):
            raise ValueError
        _ = provider_url.port, login_url.port
    except ValueError:
        raise ValueError("Invalid verification or login URL configuration") from None
    return public, login


def _smtp_value(value: object, name: str, *, reference_only: bool = False) -> str | SecretReference:
    if isinstance(value, dict) and set(value) == {"keyring"}:
        reference = value["keyring"]
        if (
            isinstance(reference, str)
            and reference.startswith("smtp-")
            and len(reference) > 5
            and reference.strip() == reference
        ):
            return SecretReference(reference)
    if not reference_only and isinstance(value, str) and value.strip():
        return value
    raise ValueError(f"Invalid SMTP {name}")


def _smtp_configuration(value: object) -> SMTPConfiguration | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("SMTP configuration must be a table")
    mode = _smtp_value(value.get("tls", "starttls"), "TLS mode")
    if isinstance(mode, str) and mode not in ("starttls", "implicit"):
        raise ValueError("Invalid SMTP TLS mode")
    port = value.get("port")
    if isinstance(port, dict):
        port = _smtp_value(port, "port", reference_only=True)
    if (
        port is not None
        and not isinstance(port, SecretReference)
        and (isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535)
    ):
        raise ValueError("Invalid SMTP port")
    timeout = value.get("timeout", 30)
    if isinstance(timeout, dict):
        timeout = _smtp_value(timeout, "timeout", reference_only=True)
    if not isinstance(timeout, SecretReference) and (
        isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0
    ):
        raise ValueError("Invalid SMTP timeout")
    username, password = value.get("username"), value.get("password")
    if (username is None) != (password is None):
        raise ValueError("SMTP authentication requires username and password")
    password_reference = None if password is None else _smtp_value(password, "password", reference_only=True)
    assert password_reference is None or isinstance(password_reference, SecretReference)
    return SMTPConfiguration(
        host=_smtp_value(value.get("host"), "host"),
        sender=_smtp_value(value.get("sender"), "sender"),
        port=port,
        tls=mode,
        username=None if username is None else _smtp_value(username, "username"),
        password=password_reference,
        timeout=timeout,
    )


def _read_configuration_file(configuration_file: Path) -> dict[str, object]:
    """Read the optional non-secret TOML configuration document."""
    if not configuration_file.exists():
        return {}
    with configuration_file.open("rb") as stream:
        parsed = tomllib.load(stream)
    return dict(parsed)


def _resolve_string(
    command_line: str | None,
    environment: str | None,
    configuration: object | None,
    default: str,
) -> str:
    """Return the first configured string in the documented precedence order."""
    value = command_line or environment or configuration or default
    if not isinstance(value, str):
        raise ValueError("Configuration value must be a string")
    return value


def _resolve_optional_string(
    command_line: str | None,
    environment: str | None,
    configuration: object | None,
) -> str | None:
    """Return an optional configured string, treating an empty value as absent."""
    value = command_line or environment or configuration
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValueError("Configuration value must be a string")
    return value


def _resolve_optional_config_path(configuration: object | None, configuration_file: Path) -> Path | None:
    """Resolve an optional path from the selected configuration file."""
    if configuration in (None, ""):
        return None
    if not isinstance(configuration, str):
        raise ValueError("Configuration value must be a string")
    path = Path(configuration)
    return path if path.is_absolute() else configuration_file.parent / path


def _resolve_boolean(
    command_line: bool | None,
    environment: str | None,
    configuration: object | None,
    default: bool,
) -> bool:
    """Return a strict boolean using the documented precedence order."""
    if command_line is not None:
        return command_line
    if environment is not None:
        return _parse_boolean(environment)
    if configuration is None:
        return default
    if not isinstance(configuration, bool):
        raise ValueError("Configuration value must be true or false")
    return configuration


def _parse_boolean(value: str) -> bool:
    """Parse an environment boolean without accepting ambiguous values."""
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    raise ValueError("Environment boolean must be true or false")


def create_configuration_file(configuration_file: Path) -> None:
    """Create the documented non-secret configuration scaffold exactly once."""
    configuration_file.parent.mkdir(parents=True, exist_ok=True)
    with configuration_file.open("x", encoding="utf-8") as stream:
        stream.write(CONFIGURATION_SCAFFOLD)


def _positive_seconds(values: dict, name: str, default: int) -> int:
    value = values.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value
