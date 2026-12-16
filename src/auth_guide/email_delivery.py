"""Asynchronous SMTP delivery and namespace-scoped configuration."""

from __future__ import annotations

import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage, Message
from functools import partial
from pathlib import Path
from sys import platform as platform_name
from typing import TYPE_CHECKING

import aiosmtplib
import truststore

from auth_guide.certificate_operations import CertificateOperations
from auth_guide.secrets import PlatformSecretProvider, SecretReference

if TYPE_CHECKING:
    from auth_guide.cli.config import SMTPConfiguration


class EmailDeliveryError(Exception):
    """SMTP delivery failed without exposing server responses or message data."""


def _system_trust_context() -> ssl.SSLContext:
    """Build client trust without allowing process environment CA overrides."""
    if platform_name in ("darwin", "win32"):
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

    # On OpenSSL platforms truststore loads defaults at wrap time, when
    # SSL_CERT_FILE and SSL_CERT_DIR can replace system paths. Load the compiled
    # OpenSSL paths explicitly instead, with standard system locations as fallback.
    defaults = ssl.get_default_verify_paths()
    cafile = next(
        (
            path
            for path in (
                defaults.openssl_cafile,
                "/etc/ssl/cert.pem",
                "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
                "/etc/pki/tls/cert.pem",
                "/etc/ssl/certs/ca-certificates.crt",
                "/etc/ssl/ca-bundle.pem",
            )
            if path and Path(path).is_file()
        ),
        None,
    )
    capath = defaults.openssl_capath if defaults.openssl_capath and Path(defaults.openssl_capath).is_dir() else None
    if cafile is None and capath is None:
        raise EmailDeliveryError("System certificate trust is unavailable")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        context.load_verify_locations(cafile=cafile, capath=capath)
    except (OSError, ssl.SSLError):
        raise EmailDeliveryError("System certificate trust is unavailable") from None
    return context


class EmailDelivery:
    """Send messages over an authenticated, system-trusted TLS connection."""

    def __init__(
        self, configuration: "ResolvedSMTPConfiguration", certificate_operations: CertificateOperations
    ) -> None:
        self._configuration = configuration
        self._certificate_operations = certificate_operations

    async def send(self, message: EmailMessage | Message, recipients: list[str]) -> None:
        """Report success only when every intended recipient was accepted."""
        if not recipients:
            raise EmailDeliveryError("Email delivery requires at least one recipient")
        if self._configuration.tls not in ("starttls", "implicit"):
            raise EmailDeliveryError("Invalid SMTP TLS mode")
        await self._certificate_operations.call_async(partial(self._send, message, recipients))

    async def _send(self, message: EmailMessage | Message, recipients: list[str]) -> None:
        """Perform TLS and SMTP work under the owned certificate boundary."""
        config = self._configuration
        client = aiosmtplib.SMTP(
            hostname=config.host,
            port=config.port,
            username=config.username,
            password=config.password,
            timeout=config.timeout,
            use_tls=config.tls == "implicit",
            start_tls=config.tls == "starttls",
            tls_context=_system_trust_context(),
        )
        try:
            await client.connect()
            refused, _ = await client.send_message(message, sender=config.sender, recipients=recipients)
            if refused:
                raise EmailDeliveryError("SMTP server refused one or more recipients")
        except EmailDeliveryError:
            raise
        except Exception:
            raise EmailDeliveryError("SMTP delivery failed") from None
        finally:
            client.close()


@dataclass(frozen=True, slots=True)
class ResolvedSMTPConfiguration:
    """SMTP settings after resolving keyring references."""

    host: str
    sender: str
    port: int
    tls: str
    username: str | None
    password: str | None = field(repr=False)
    timeout: int = 30


async def resolve_smtp_configuration(
    configuration: SMTPConfiguration, secrets: PlatformSecretProvider
) -> ResolvedSMTPConfiguration:
    """Resolve configured values through the existing provider namespace."""

    async def resolve(value: str | SecretReference | None) -> str | None:
        return await secrets.resolve(value) if isinstance(value, SecretReference) else value

    host = await resolve(configuration.host)
    sender = await resolve(configuration.sender)
    if not host or not sender:
        raise ValueError("SMTP host and sender must not be empty")
    username = await resolve(configuration.username)
    password = await resolve(configuration.password)
    if (username is not None or password is not None) and (not username or not password):
        raise ValueError("SMTP authentication username and password must not be empty")
    return ResolvedSMTPConfiguration(
        host=host,
        sender=sender,
        port=configuration.port,
        tls=configuration.tls,
        username=username,
        password=password,
        timeout=configuration.timeout,
    )
