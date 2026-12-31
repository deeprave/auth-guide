"""Asynchronous HTTPS provider runtime owned by the server package."""

from __future__ import annotations

import asyncio
import signal
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import timedelta
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast
from urllib.parse import urlsplit

from uvicorn import Server

from auth_guide.accounts import AccountStore, AccountStoreError
from auth_guide.accounts.sessions import SessionService
from auth_guide.accounts.signup import load_signup_dictionary
from auth_guide.accounts.verification import EmailVerificationService
from auth_guide.certificate_operations import CertificateOperations
from auth_guide.email_delivery import EmailDelivery, resolve_smtp_configuration
from auth_guide.email_templates import EmailRenderer
from auth_guide.endpoint_paths import EndpointPaths
from auth_guide.management_api import create_management_application, create_management_server
from auth_guide.secrets import CSRF_SECRET_REFERENCE, PlatformSecretProvider, SecretProviderError
from auth_guide.server.lifecycle import begin_runtime, end_runtime, mark_ready, paths_for
from auth_guide.tls import CertificateAuthorityNotInitialisedError, LocalCertificateAuthority

if TYPE_CHECKING:
    from auth_guide.cli.config import SMTPConfiguration

_PACKAGE_NAME = "auth-guide"
_PACKAGE_VERSION = version(_PACKAGE_NAME)


async def create_email_delivery(
    configuration: SMTPConfiguration | None,
    secrets: PlatformSecretProvider,
    certificate_operations: CertificateOperations,
) -> EmailDelivery | None:
    """Prepare optional delivery with the provider's existing owned workers."""
    if configuration is None:
        return None
    return EmailDelivery(await resolve_smtp_configuration(configuration, secrets), certificate_operations)


class ServerRuntimeError(RuntimeError):
    """A safe, displayable provider-runtime lifecycle failure."""


class RuntimeConfiguration(Protocol):
    """The resolved configuration fields required by the server runtime."""

    @property
    def configuration_file(self) -> Path:
        """Return the selected configuration document."""

    @property
    def storage_root(self) -> Path:
        """Return the directory that owns persistent provider state."""

    @property
    def namespace(self) -> str:
        """Return the provider storage and secret namespace."""

    @property
    def listen(self) -> str:
        """Return the effective HTTPS listener address."""


@dataclass(frozen=True, slots=True)
class ServerSettings:
    """The configured runtime inputs retained across one server lifetime."""

    configuration: RuntimeConfiguration
    listen_override: str | None = None
    log_level_console_override: str | None = None
    log_level_override: str | None = None
    log_file_override: str | None = None
    log_syslog_override: bool | None = None
    cli_log_override: bool | None = None

    @property
    def config_dir(self) -> Path:
        """Return the directory that owns provider and lifecycle state."""
        return self.configuration.storage_root

    @property
    def namespace(self) -> str:
        """Return the namespace that owns provider secret entries and files."""
        return self.configuration.namespace


class ProviderServerRuntime:
    """Own one provider HTTPS runtime and its lifecycle files."""

    def __init__(self, settings: ServerSettings, *, foreground: bool = True) -> None:
        self._settings = settings
        self._foreground = foreground
        self._paths = paths_for(settings.config_dir, settings.namespace)
        self._generation = 0
        self._shutdown_requested = asyncio.Event()
        self._reload_requested = asyncio.Event()
        self._reload_after_ready = False

    async def serve(self, on_ready: Callable[[], Awaitable[None]] | None = None) -> None:
        """Serve HTTPS until SIGTERM/SIGINT, including SIGHUP rebuilds."""
        self._install_signal_handlers()
        claimed = False
        try:
            await begin_runtime(self._paths, self._settings.configuration.listen)
            claimed = True
            while not self._shutdown_requested.is_set():
                try:
                    await self._serve_generation(on_ready if self._generation == 0 else None)
                except ServerRuntimeError as error:
                    if self._generation == 0:
                        raise
                    from auth_guide.cli.logging import get_logger

                    get_logger("auth_guide").error("Server rebuild failed: %s", error)
                    raise
                if self._shutdown_requested.is_set():
                    return
                if not self._reload_requested.is_set() and not self._reload_after_ready:
                    return
                self._reload_requested = asyncio.Event()
                self._reload_after_ready = False
                try:
                    self._reload_configuration()
                except Exception as error:
                    from auth_guide.cli.logging import get_logger

                    get_logger("auth_guide").error("Server rebuild failed: %s", _safe_failure_reason(error))
                    raise ServerRuntimeError("Provider server rebuild failed") from error
        finally:
            self._remove_signal_handlers()
            if claimed:
                if self._generation > 0:
                    from auth_guide.cli.logging import get_logger

                    get_logger("auth_guide").info("auth-guide %s has shut down.", _PACKAGE_VERSION)
                await end_runtime(self._paths)

    async def _serve_generation(self, on_ready: Callable[[], Awaitable[None]] | None) -> None:
        """Build and serve one generation until it is stopped or restarted."""
        from auth_guide.cli.config import CLIConfiguration
        from auth_guide.cli.logging import configure_logging

        try:
            configuration = self._settings.configuration
            host, port = _listen_host_port(configuration.listen)
            logger = configure_logging(
                cast(CLIConfiguration, configuration), cli_only=False, foreground=self._foreground
            )
            if self._generation == 0:
                logger.info("Starting auth-guide %s.", _PACKAGE_VERSION)
            async with PlatformSecretProvider(self._settings.namespace) as secrets:
                async with (
                    CertificateOperations() as certificate_operations,
                    LocalCertificateAuthority(self._settings.config_dir, secrets, certificate_operations) as authority,
                ):
                    store = AccountStore(self._settings.config_dir, secrets)
                    cleanup_tasks = []
                    application = None
                    email_renderer = None
                    try:
                        await store.start()
                        if await store.migration_required():
                            raise ServerRuntimeError("Account store migration is required")
                        csrf_signing_key = await secrets.resolve(CSRF_SECRET_REFERENCE)
                        sessions = SessionService(
                            timedelta(seconds=getattr(configuration, "session_access_seconds", 86400)),
                            timedelta(seconds=getattr(configuration, "session_refresh_seconds", 129600)),
                            timedelta(seconds=getattr(configuration, "browser_session_idle_seconds", 1800)),
                        )
                        cleanup_tasks.append(asyncio.create_task(sessions.run_cleanup()))
                        delivery = await create_email_delivery(
                            getattr(configuration, "smtp", None), secrets, certificate_operations
                        )
                        email_renderer = EmailRenderer(overrides=getattr(configuration, "email_template_dir", None))
                        await email_renderer.__aenter__()
                        verification = EmailVerificationService(
                            delivery,
                            getattr(configuration, "verification_public_url", None),
                            getattr(configuration, "recovery_public_url", None),
                            email_renderer,
                        )
                        cleanup_tasks.append(asyncio.create_task(verification.run_cleanup()))
                        signup_enabled = getattr(configuration, "signup_enabled", False)
                        signup_dictionary = await load_signup_dictionary() if signup_enabled else None
                        route_paths = getattr(configuration, "endpoint_paths", EndpointPaths())
                        application = create_management_application(
                            store,
                            sessions,
                            verification,
                            getattr(configuration, "login_url", None),
                            getattr(configuration, "reset_url", None),
                            signup_enabled=signup_enabled,
                            signup_dictionary=signup_dictionary,
                            api_prefix=route_paths.api_prefix,
                            browser_prefix=route_paths.browser_prefix,
                            api_version=route_paths.version,
                            csrf_signing_key=csrf_signing_key,
                            request_body_limit_bytes=getattr(configuration, "request_body_limit_bytes", 100_000),
                        )
                        application.state.email_delivery = delivery
                        application.state.email_verification = verification
                        server = await create_management_server(
                            application,
                            authority,
                            host=host,
                            port=port,
                            install_signal_handlers=False,
                        )
                        serving = asyncio.create_task(server.serve())
                        while not server.started:
                            if serving.done():
                                await serving
                                raise ServerRuntimeError("HTTPS server stopped before becoming ready")
                            await asyncio.sleep(0.01)
                        self._generation += 1
                        await mark_ready(self._paths, configuration.listen, self._generation)
                        if on_ready is not None:
                            await on_ready()
                        if self._reload_after_ready:
                            server.should_exit = True
                        await self._wait_for_server_exit(server, serving)
                    finally:
                        for cleanup_task in cleanup_tasks:
                            cleanup_task.cancel()
                        for cleanup_task in cleanup_tasks:
                            with suppress(asyncio.CancelledError):
                                await cleanup_task
                        if application is not None:
                            await application.state.delivery_dispatcher.aclose()
                        if email_renderer is not None:
                            await email_renderer.aclose()
                        await store.aclose()
        except (
            AccountStoreError,
            CertificateAuthorityNotInitialisedError,
            SecretProviderError,
            ValueError,
        ) as error:
            raise ServerRuntimeError(str(error)) from error
        except ServerRuntimeError:
            raise
        except Exception as error:
            from auth_guide.cli.logging import get_logger

            get_logger("auth_guide").error("Provider server startup failed: %s", _safe_failure_reason(error))
            raise ServerRuntimeError("Provider server startup failed") from error

    async def _wait_for_server_exit(self, server: Server, serving: asyncio.Task[None]) -> None:
        """Request Uvicorn shutdown once a lifecycle signal arrives."""
        while not serving.done():
            if self._shutdown_requested.is_set() or self._reload_requested.is_set():
                server.should_exit = True
            await asyncio.sleep(0.02)
        await serving

    def _install_signal_handlers(self) -> None:
        """Route Unix lifecycle signals into this running event loop."""
        loop = asyncio.get_running_loop()
        loop.add_signal_handler(signal.SIGTERM, self._shutdown_requested.set)
        loop.add_signal_handler(signal.SIGINT, self._shutdown_requested.set)
        loop.add_signal_handler(signal.SIGHUP, self._handle_reload_signal)

    def _remove_signal_handlers(self) -> None:
        """Remove process signal handlers installed for this runtime."""
        loop = asyncio.get_running_loop()
        for value in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            loop.remove_signal_handler(value)

    def _handle_reload_signal(self) -> None:
        """Queue a HUP received before readiness or request a live rebuild."""
        if self._generation == 0:
            self._reload_after_ready = True
            return
        self._reload_requested.set()

    def _reload_configuration(self) -> None:
        """Re-read TOML while retaining this process's CLI listen override."""
        from auth_guide.cli.config import resolve_configuration

        current = self._settings.configuration
        refreshed = resolve_configuration(
            current.configuration_file,
            listen=self._settings.listen_override,
            log_level_console=self._settings.log_level_console_override,
            log_level=self._settings.log_level_override,
            log_file=self._settings.log_file_override,
            log_syslog=self._settings.log_syslog_override,
            cli_log=self._settings.cli_log_override,
            storage_root=current.storage_root,
            namespace=current.namespace,
            endpoint_paths=getattr(current, "endpoint_paths", EndpointPaths()),
        )
        self._settings = ServerSettings(
            refreshed,
            self._settings.listen_override,
            self._settings.log_level_console_override,
            self._settings.log_level_override,
            self._settings.log_file_override,
            self._settings.log_syslog_override,
            self._settings.cli_log_override,
        )


def _listen_host_port(listen: str) -> tuple[str, int]:
    """Parse the supported HTTPS listener form into Uvicorn bind arguments."""
    parsed = urlsplit(listen)
    if parsed.scheme != "https" or parsed.hostname is None or parsed.path not in {"", "/"}:
        raise ServerRuntimeError("Provider listen address must be an HTTPS host and port")
    if parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise ServerRuntimeError("Provider listen address must be an HTTPS host and port")
    return parsed.hostname, parsed.port or 443


def _safe_failure_reason(error: Exception) -> str:
    """Return a useful diagnostic without reflecting paths, credentials, or configuration values."""
    if isinstance(error, ValueError):
        return str(error)
    return type(error).__name__
