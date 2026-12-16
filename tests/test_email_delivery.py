"""Tests for namespace-scoped SMTP settings."""

import asyncio

import pytest
from test_secret_provider import MemoryKeyring

from auth_guide.certificate_operations import CertificateOperations
from auth_guide.cli.config import SMTPConfiguration
from auth_guide.email_delivery import resolve_smtp_configuration
from auth_guide.secrets import MissingSecretError, PlatformSecretProvider, SecretReference


def test_resolves_smtp_values_in_selected_namespace():
    async def exercise():
        backend = MemoryKeyring({("dev", "smtp-host"): "dev.example", ("test", "smtp-host"): "test.example"})
        config = SMTPConfiguration(SecretReference("smtp-host"), "sender@example.com", 587, "starttls", None, None, 30)
        async with PlatformSecretProvider("dev", backend) as provider:
            assert (await resolve_smtp_configuration(config, provider)).host == "dev.example"
        async with PlatformSecretProvider("test", backend) as provider:
            assert (await resolve_smtp_configuration(config, provider)).host == "test.example"

    asyncio.run(exercise())


def test_missing_smtp_reference_fails_safely():
    async def exercise():
        config = SMTPConfiguration(SecretReference("smtp-host"), "sender@example.com", 587, "starttls", None, None, 30)
        async with PlatformSecretProvider("dev", MemoryKeyring()) as provider:
            with pytest.raises(MissingSecretError):
                await resolve_smtp_configuration(config, provider)

    asyncio.run(exercise())


def test_delivery_requires_selected_tls_and_reports_partial_rejection(monkeypatch):
    from email.message import EmailMessage

    import auth_guide.email_delivery as delivery

    clients = []

    class SMTP:
        def __init__(self, **kwargs):
            self.options = kwargs
            self.closed = False
            clients.append(self)

        async def connect(self):
            return None

        async def send_message(self, message, *, sender, recipients):
            return ({"rejected@example.com": "refused"}, "partial")

        def close(self):
            self.closed = True

    monkeypatch.setattr(delivery.aiosmtplib, "SMTP", SMTP)

    async def exercise():
        async with CertificateOperations() as operations:
            await exercise_modes(operations)

    async def exercise_modes(operations):
        for mode in ("starttls", "implicit"):
            config = delivery.ResolvedSMTPConfiguration("host", "sender@example.com", 587, mode, None, None)
            with pytest.raises(delivery.EmailDeliveryError):
                await delivery.EmailDelivery(config, operations).send(EmailMessage(), ["rejected@example.com"])
        assert clients[0].options["start_tls"] is True
        assert clients[0].options["use_tls"] is False
        assert clients[1].options["start_tls"] is False
        assert clients[1].options["use_tls"] is True
        assert all(client.closed for client in clients)

    asyncio.run(exercise())


def test_delivery_sanitises_transport_failure_and_closes(monkeypatch):
    from email.message import EmailMessage

    import auth_guide.email_delivery as delivery

    class SMTP:
        closed = False

        def __init__(self, **kwargs):
            pass

        async def connect(self):
            raise RuntimeError("password-and-message-content")

        def close(self):
            self.closed = True

    client = SMTP()
    monkeypatch.setattr(delivery.aiosmtplib, "SMTP", lambda **kwargs: client)

    async def exercise():
        config = delivery.ResolvedSMTPConfiguration("host", "sender@example.com", 587, "starttls", None, None)
        async with CertificateOperations() as operations:
            with pytest.raises(delivery.EmailDeliveryError) as error:
                await delivery.EmailDelivery(config, operations).send(EmailMessage(), ["recipient@example.com"])
        assert "password-and-message-content" not in str(error.value)
        assert client.closed

    asyncio.run(exercise())


def test_runtime_creates_optional_delivery_with_selected_secret_provider():
    from auth_guide.server.runtime import create_email_delivery

    async def exercise():
        backend = MemoryKeyring({("dev", "smtp-host"): "smtp.dev"})
        config = SMTPConfiguration(SecretReference("smtp-host"), "sender@example.com", 587, "starttls", None, None, 30)
        async with PlatformSecretProvider("dev", backend) as secrets, CertificateOperations() as operations:
            assert await create_email_delivery(None, secrets, operations) is None
            service = await create_email_delivery(config, secrets, operations)
            assert service is not None

    asyncio.run(exercise())


def test_starttls_unavailable_does_not_send_authentication_or_mail():
    from email.message import EmailMessage

    from auth_guide.email_delivery import EmailDelivery, EmailDeliveryError, ResolvedSMTPConfiguration

    async def exercise():
        received = []

        async def smtp(reader, writer):
            writer.write(b"220 localhost ESMTP\r\n")
            await writer.drain()
            while line := await reader.readline():
                received.append(line.decode("ascii").strip())
                if line.upper().startswith(b"EHLO"):
                    writer.write(b"250 localhost\r\n")
                else:
                    writer.write(b"500 unexpected\r\n")
                await writer.drain()
            writer.close()
            await writer.wait_closed()

        server = await asyncio.start_server(smtp, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        try:
            async with CertificateOperations() as operations:
                config = ResolvedSMTPConfiguration(
                    "127.0.0.1", "sender@example.com", port, "starttls", "user", "password"
                )
                with pytest.raises(EmailDeliveryError):
                    await EmailDelivery(config, operations).send(EmailMessage(), ["recipient@example.com"])
            assert received and received[0].startswith("EHLO")
            assert not any(command.upper().startswith(("AUTH", "MAIL", "RCPT", "DATA")) for command in received)
        finally:
            server.close()
            await server.wait_closed()

    asyncio.run(exercise())


@pytest.mark.parametrize("mode", ["implicit", "starttls"])
@pytest.mark.parametrize(
    "certificate_case",
    ["valid", "untrusted", "wrong-host", "untrusted-system", "untrusted-env", "system-trusted-env", "auth-rejected"],
)
def test_tls_delivery_validates_server_certificate(tmp_path, monkeypatch, mode, certificate_case):
    import datetime
    import ipaddress
    import ssl
    from email.message import EmailMessage

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    import auth_guide.email_delivery as delivery

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address("127.0.0.2" if certificate_case == "wrong-host" else "127.0.0.1"))]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_file, key_file = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_tls.load_cert_chain(cert_file, key_file)
    client_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if certificate_case not in ("untrusted", "untrusted-system", "untrusted-env"):
        client_tls.load_verify_locations(cafile=str(cert_file))
    if certificate_case == "untrusted-env":
        monkeypatch.setenv("SSL_CERT_FILE", str(cert_file))
        monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path))
        monkeypatch.setattr(delivery, "platform_name", "linux", raising=False)
        monkeypatch.setattr(delivery.truststore, "SSLContext", lambda _protocol: ssl.create_default_context())
    if certificate_case == "system-trusted-env":
        paths = ssl.get_default_verify_paths()._replace(
            openssl_cafile=str(cert_file), openssl_capath=str(tmp_path / "absent")
        )
        monkeypatch.setattr(ssl, "get_default_verify_paths", lambda: paths)
        monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "absent"))
        monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path / "absent"))
        monkeypatch.setattr(delivery, "platform_name", "linux")
    if certificate_case not in ("untrusted-system", "untrusted-env", "system-trusted-env"):
        monkeypatch.setattr(delivery, "platform_name", "linux")
        monkeypatch.setattr(delivery, "_system_trust_context", lambda: client_tls)

    async def exercise():
        accepted = []
        authenticated = []

        async def smtp(reader, writer):
            encrypted = mode == "implicit"
            writer.write(b"220 localhost ESMTP\r\n")
            await writer.drain()
            while line := await reader.readline():
                command = line.upper()
                if command.startswith(b"EHLO"):
                    capabilities = (
                        b"250-localhost\r\n250-AUTH PLAIN\r\n250 OK\r\n"
                        if encrypted
                        else b"250-localhost\r\n250 STARTTLS\r\n"
                    )
                    writer.write(capabilities)
                elif command.startswith(b"STARTTLS") and not encrypted:
                    writer.write(b"220 Ready\r\n")
                    await writer.drain()
                    await writer.start_tls(server_tls)
                    encrypted = True
                elif command.startswith(b"AUTH") and encrypted:
                    if certificate_case == "auth-rejected":
                        writer.write(b"535 Authentication failed\r\n")
                    else:
                        authenticated.append(True)
                        writer.write(b"235 Authenticated\r\n")
                elif command.startswith((b"MAIL", b"RCPT")) and encrypted:
                    writer.write(b"250 OK\r\n")
                elif command.startswith(b"DATA"):
                    writer.write(b"354 Continue\r\n")
                    await writer.drain()
                    content = await reader.readuntil(b"\r\n.\r\n")
                    accepted.append(content)
                    writer.write(b"250 Accepted\r\n")
                else:
                    writer.write(b"500 Unexpected\r\n")
                await writer.drain()
            writer.close()
            await writer.wait_closed()

        server = await asyncio.start_server(smtp, "127.0.0.1", 0, ssl=server_tls if mode == "implicit" else None)
        try:
            port = server.sockets[0].getsockname()[1]
            config = delivery.ResolvedSMTPConfiguration(
                "127.0.0.1", "sender@example.com", port, mode, "user", "password"
            )
            message = EmailMessage()
            message.set_content("Hello")
            async with CertificateOperations() as operations:
                if certificate_case in ("valid", "system-trusted-env"):
                    await delivery.EmailDelivery(config, operations).send(message, ["recipient@example.com"])
                else:
                    with pytest.raises(delivery.EmailDeliveryError):
                        await delivery.EmailDelivery(config, operations).send(message, ["recipient@example.com"])
            if certificate_case in ("valid", "system-trusted-env"):
                assert authenticated and len(accepted) == 1 and b"Hello" in accepted[0]
            else:
                assert not authenticated and not accepted
        finally:
            server.close()
            await server.wait_closed()

    asyncio.run(exercise())


def test_smtp_timeout_reports_safe_failure():
    from email.message import EmailMessage

    from auth_guide.email_delivery import EmailDelivery, EmailDeliveryError, ResolvedSMTPConfiguration

    async def exercise():
        async def smtp(reader, writer):
            await reader.read()
            writer.close()
            await writer.wait_closed()

        server = await asyncio.start_server(smtp, "127.0.0.1", 0)
        try:
            port = server.sockets[0].getsockname()[1]
            config = ResolvedSMTPConfiguration("127.0.0.1", "sender@example.com", port, "starttls", None, None, 1)
            async with CertificateOperations() as operations:
                with pytest.raises(EmailDeliveryError, match="SMTP delivery failed"):
                    await EmailDelivery(config, operations).send(EmailMessage(), ["recipient@example.com"])
        finally:
            server.close()
            await server.wait_closed()

    asyncio.run(exercise())


def test_invalid_tls_mode_fails_before_client_creation(monkeypatch):
    from email.message import EmailMessage

    import auth_guide.email_delivery as delivery

    created = []
    monkeypatch.setattr(delivery.aiosmtplib, "SMTP", lambda **kwargs: created.append(kwargs))

    async def exercise():
        config = delivery.ResolvedSMTPConfiguration("host", "sender@example.com", 587, "plaintext", "user", "password")
        async with CertificateOperations() as operations:
            with pytest.raises(delivery.EmailDeliveryError):
                await delivery.EmailDelivery(config, operations).send(EmailMessage(), ["recipient@example.com"])
        assert not created

    asyncio.run(exercise())


@pytest.mark.parametrize("username,password", [("", "private-password"), ("private-user", "")])
def test_empty_resolved_authentication_fails_safely(username, password):
    async def exercise():
        backend = MemoryKeyring({("dev", "smtp-user"): username, ("dev", "smtp-password"): password})
        config = SMTPConfiguration(
            "smtp.example.com",
            "sender@example.com",
            587,
            "starttls",
            SecretReference("smtp-user"),
            SecretReference("smtp-password"),
            30,
        )
        async with PlatformSecretProvider("dev", backend) as provider:
            with pytest.raises(ValueError) as error:
                await resolve_smtp_configuration(config, provider)
        assert "private-user" not in str(error.value)
        assert "private-password" not in str(error.value)

    asyncio.run(exercise())


def test_smtp_authentication_can_be_omitted():
    async def exercise():
        config = SMTPConfiguration("smtp.example.com", "sender@example.com", 587, "starttls", None, None, 30)
        async with PlatformSecretProvider("dev", MemoryKeyring()) as provider:
            settings = await resolve_smtp_configuration(config, provider)
        assert settings.username is None and settings.password is None

    asyncio.run(exercise())


def test_runtime_rejects_empty_smtp_password():
    from auth_guide.server.runtime import create_email_delivery

    async def exercise():
        backend = MemoryKeyring({("dev", "smtp-password"): ""})
        config = SMTPConfiguration(
            "smtp.example.com",
            "sender@example.com",
            587,
            "starttls",
            "user@example.com",
            SecretReference("smtp-password"),
            30,
        )
        async with PlatformSecretProvider("dev", backend) as provider, CertificateOperations() as operations:
            with pytest.raises(ValueError, match="must not be empty"):
                await create_email_delivery(config, provider, operations)

    asyncio.run(exercise())
