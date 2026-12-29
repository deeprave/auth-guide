"""Behaviour tests for email verification persistence and workflow."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from tortoise import Tortoise
from tortoise.exceptions import IntegrityError

from auth_guide.accounts.models import AccountRecord

PASSWORD_HASH = "$argon2id$v=19$m=65536,t=3,p=4$MDEyMzQ1Njc4OWFiY2RlZg$PjSoTrIgSEYn0GfJ1m5dwCJmQtOaMjFFTIwHP6GJwrs"


@pytest.fixture(autouse=True)
async def database():
    await Tortoise.init(db_url="sqlite://:memory:", modules={"accounts": ["auth_guide.accounts.models"]})
    await Tortoise.generate_schemas()
    try:
        yield
    finally:
        await Tortoise.close_connections()


@pytest.mark.anyio
async def test_verification_record_is_account_bound_and_unique():
    from auth_guide.accounts.models import EmailVerificationRecord

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    expiry = datetime.now(timezone.utc) + timedelta(hours=24)
    record = await EmailVerificationRecord.create(
        id=uuid4(), account=account, email=account.email, verifier="a" * 64, expires_at=expiry
    )
    stored = await EmailVerificationRecord.get(id=record.id).select_related("account")
    assert stored.account.id == account.id
    assert stored.email == "member@example.com"
    assert stored.verifier == "a" * 64
    assert stored.expires_at == expiry
    with pytest.raises(IntegrityError):
        await EmailVerificationRecord.create(
            id=uuid4(), account=account, email=account.email, verifier="b" * 64, expires_at=expiry
        )


@pytest.mark.anyio
async def test_issuance_sends_link_and_stores_only_its_verifier():
    from hashlib import sha256
    from urllib.parse import parse_qs, urlsplit

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.verification import EmailVerificationService

    class Delivery:
        sender = "provider@example.com"

        async def send(self, message, recipients):
            self.message = message
            self.recipients = recipients

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    delivery = Delivery()
    service = EmailVerificationService(delivery, "https://example.com/rest/v1/email-verification/confirm")
    before = datetime.now(timezone.utc)
    await service.issue(account)
    assert delivery.message.get_content_type() == "multipart/alternative"
    link = next(
        line
        for line in delivery.message.get_body(preferencelist=("plain",)).get_content().splitlines()
        if line.startswith("https://")
    )
    nonce = parse_qs(urlsplit(link).query)["nonce"][0]
    record = await EmailVerificationRecord.get(account_id=account.id)
    assert delivery.recipients == [account.email]
    assert record.verifier == sha256(nonce.encode()).hexdigest()
    assert record.verifier != nonce
    assert before + timedelta(minutes=60) <= record.expires_at <= datetime.now(timezone.utc) + timedelta(minutes=60)


@pytest.mark.anyio
@pytest.mark.parametrize("failure_name", ["EmailDeliveryRejectedError", "EmailDeliveryUncertainError", "unavailable"])
async def test_replacement_invalidates_old_link_even_when_delivery_fails(failure_name):
    from auth_guide import email_delivery
    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.verification import EmailVerificationService

    class Delivery:
        sender = "provider@example.com"

        async def send(self, message, recipients):
            if failure_name != "unavailable":
                raise getattr(email_delivery, failure_name)("Delivery failed")

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    await EmailVerificationRecord.create(
        id=uuid4(),
        account=account,
        email=account.email,
        verifier="a" * 64,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    service = EmailVerificationService(
        None if failure_name == "unavailable" else Delivery(), "https://example.com/verify"
    )
    error = (
        email_delivery.EmailDeliveryError if failure_name == "unavailable" else getattr(email_delivery, failure_name)
    )
    with pytest.raises(error):
        await service.issue(account)
    assert (await EmailVerificationRecord.get(account_id=account.id)).verifier != "a" * 64


@pytest.mark.anyio
async def test_confirmation_is_single_use_and_rejects_expired_and_changed_addresses():
    import asyncio
    from hashlib import sha256

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.verification import EmailVerificationService

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = EmailVerificationService(None, "https://example.com/verify")

    async def add(nonce, expiry):
        await EmailVerificationRecord.create(
            id=uuid4(),
            account=account,
            email=account.email,
            verifier=sha256(nonce.encode()).hexdigest(),
            expires_at=expiry,
        )

    future = datetime.now(timezone.utc) + timedelta(hours=24)
    await add("valid", future)
    other = await AccountRecord.create(id=uuid4(), email="other@example.com", grants=[], password_hash=PASSWORD_HASH)
    assert not await service.confirm(other, "valid")
    assert not (await AccountRecord.get(id=other.id)).email_verified
    assert await EmailVerificationRecord.filter(account_id=account.id).exists()
    assert sorted(await asyncio.gather(service.confirm(account, "valid"), service.confirm(account, "valid"))) == [
        False,
        True,
    ]
    assert (await AccountRecord.get(id=account.id)).email_verified
    assert not await service.confirm(account, "invalid")
    await add("expired", datetime.now(timezone.utc) - timedelta(seconds=1))
    assert not await service.confirm(account, "expired")
    await EmailVerificationRecord.all().delete()
    await add("old", future)
    account.email = "new@example.com"
    await account.save(update_fields=["email"])
    account.email = "member@example.com"
    await account.save(update_fields=["email"])
    assert not await service.confirm(account, "old")
    assert not (await AccountRecord.get(id=account.id)).email_verified


@pytest.mark.anyio
async def test_verification_get_transfers_code_without_consuming_or_verifying():
    from hashlib import sha256
    from urllib.parse import unquote

    import httpx

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.verification import EmailVerificationService
    from auth_guide.management_api import create_management_application

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    await EmailVerificationRecord.create(
        id=uuid4(),
        account=account,
        email=account.email,
        verifier=sha256(b"secret-nonce").hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    service = EmailVerificationService(None, "https://example.com/rest/v1/email-verification/confirm")
    app = create_management_application(
        verification_service=service, login_url="https://example.com:3000/login?next=home"
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        for _ in range(2):
            response = await client.get("/rest/v1/email-verification/confirm", params={"nonce": "secret-nonce"})
            assert response.status_code == 303
            assert response.headers["location"] == "https://example.com:3000/login?next=home"
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["referrer-policy"] == "no-referrer"
            cookie = response.headers["set-cookie"]
            assert "HttpOnly" not in cookie and "Secure" in cookie and "SameSite=lax" in cookie
            assert "Max-Age=300" in cookie and "Path=/" in cookie and "Domain=" not in cookie
            assert unquote(response.cookies["verification_code"]) == "secret-nonce"
            assert not (await AccountRecord.get(id=account.id)).email_verified
            assert await EmailVerificationRecord.filter(account_id=account.id).exists()
        assert await service.confirm(account, "secret-nonce")


@pytest.mark.anyio
async def test_verification_configuration_requires_matching_hosts(tmp_path):
    from auth_guide.cli.config import resolve_configuration

    path = tmp_path / "config.toml"
    path.write_text(
        'verification_public_url = "https://provider.example/rest/v1/email-verification/confirm"\nlogin_url = "https://other.example/login"\n'
    )
    with pytest.raises(ValueError):
        resolve_configuration(path)
    path.write_text(
        'verification_public_url = "https://provider.example/rest/v1/email-verification/confirm"\nlogin_url = "https://provider.example:3000/login?next=home"\n'
    )
    config = resolve_configuration(path)
    assert config.login_url == "https://provider.example:3000/login?next=home"


@pytest.mark.anyio
async def test_cleanup_removes_expired_records_but_retains_current_ones():
    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.verification import EmailVerificationService

    first = await AccountRecord.create(id=uuid4(), email="first@example.com", grants=[], password_hash=PASSWORD_HASH)
    second = await AccountRecord.create(id=uuid4(), email="second@example.com", grants=[], password_hash=PASSWORD_HASH)
    for account, expiry, verifier in [(first, -1, "a" * 64), (second, 1, "b" * 64)]:
        await EmailVerificationRecord.create(
            id=uuid4(),
            account=account,
            email=account.email,
            verifier=verifier,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=expiry),
        )
    await EmailVerificationService(None, None).cleanup()
    assert await EmailVerificationRecord.all().count() == 1
    assert await EmailVerificationRecord.filter(account_id=second.id).exists()


@pytest.mark.anyio
async def test_replacement_during_delivery_invalidates_first_link():
    import asyncio
    from urllib.parse import parse_qs, urlsplit

    from auth_guide.accounts.verification import EmailVerificationService

    class Delivery:
        sender = "provider@example.com"

        def __init__(self):
            self.messages = []
            self.first_started = asyncio.Event()
            self.release_first = asyncio.Event()

        async def send(self, message, recipients):
            self.messages.append(message)
            if len(self.messages) == 1:
                self.first_started.set()
                await self.release_first.wait()

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    delivery = Delivery()
    service = EmailVerificationService(delivery, "https://example.com/verify")
    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(service.issue(account))
        await asyncio.wait_for(delivery.first_started.wait(), timeout=5)
        await asyncio.wait_for(service.issue(account), timeout=5)
        delivery.release_first.set()
    links = [
        next(
            line
            for line in msg.get_body(preferencelist=("plain",)).get_content().splitlines()
            if line.startswith("https://")
        )
        for msg in delivery.messages
    ]
    nonces = [parse_qs(urlsplit(link).query)["nonce"][0] for link in links]
    assert not await service.confirm(account, nonces[0])
    assert await service.confirm(account, nonces[1])


@pytest.mark.anyio
async def test_access_log_redacts_verification_nonce():
    from auth_guide.cli.logging import sanitise_access_target

    assert "secret-nonce" not in sanitise_access_target("/rest/v1/email-verification/confirm?nonce=secret-nonce")


@pytest.mark.anyio
@pytest.mark.parametrize("hostname", ["localhost", "provider.example"])
async def test_verification_configuration_rejects_http_login_url(tmp_path, hostname):
    from auth_guide.cli.config import resolve_configuration

    path = tmp_path / "config.toml"
    path.write_text(
        f'verification_public_url = "https://{hostname}/rest/v1/email-verification/confirm"\n'
        f'login_url = "http://{hostname}:3000/login"\n'
    )
    with pytest.raises(ValueError, match="Invalid verification or login URL"):
        resolve_configuration(path)


@pytest.mark.anyio
async def test_recovery_and_verification_replace_each_other_by_purpose():
    from urllib.parse import parse_qs, urlsplit

    from auth_guide.accounts.verification import EmailVerificationService

    class Delivery:
        sender = "provider@example.com"

        async def send(self, message, recipients):
            self.message = message

    account = await AccountRecord.create(email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    delivery = Delivery()
    service = EmailVerificationService(delivery, "https://example.com/verify", "https://example.com/recover")
    await service.issue(account)
    first = next(
        line
        for line in delivery.message.get_body(preferencelist=("plain",)).get_content().splitlines()
        if line.startswith("https://")
    )
    old = parse_qs(urlsplit(first).query)["nonce"][0]
    await service.issue(account, purpose="password_recovery")
    second = next(
        line
        for line in delivery.message.get_body(preferencelist=("plain",)).get_content().splitlines()
        if line.startswith("https://")
    )
    recovery = parse_qs(urlsplit(second).query)["nonce"][0]
    assert not await service.confirm(account, old)
    assert not await service.confirm(account, recovery)
    assert not (await AccountRecord.get(id=account.id)).email_verified
    await service.issue(account)
    from auth_guide.accounts.models import EmailVerificationRecord

    assert (await EmailVerificationRecord.get(account_id=account.id)).purpose == "email_verification"


@pytest.mark.anyio
@pytest.mark.parametrize("new_purpose", ["email_verification", "password_recovery"])
async def test_earlier_request_cannot_replace_newer_cross_purpose_code(new_purpose):
    from hashlib import sha256

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.verification import EmailVerificationService

    class Delivery:
        sender = "provider@example.com"
        messages = []

        async def send(self, message, recipients):
            self.messages.append(message)

    account = await AccountRecord.create(email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    delivery = Delivery()
    service = EmailVerificationService(delivery, "https://example.com/verify", "https://example.com/recover")
    older = service.reserve_request()
    newer = service.reserve_request()
    old_purpose = "password_recovery" if new_purpose == "email_verification" else "email_verification"
    await service.issue(account, purpose=new_purpose, request_order=newer)
    record = await EmailVerificationRecord.get(account_id=account.id)
    original_verifier = record.verifier
    await service.issue(account, purpose=old_purpose, request_order=older)
    record = await EmailVerificationRecord.get(account_id=account.id)
    assert record.purpose == new_purpose
    assert record.verifier == original_verifier
    assert len(delivery.messages) == 1
    assert record.verifier != sha256(b"irrelevant").hexdigest()


@pytest.mark.anyio
@pytest.mark.parametrize("purpose", ["email_verification", "password_recovery"])
async def test_new_codes_expire_after_one_hour(purpose):
    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.verification import EmailVerificationService

    class Delivery:
        sender = "provider@example.com"

        async def send(self, message, recipients):
            pass

    account = await AccountRecord.create(email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = EmailVerificationService(Delivery(), "https://example.com/verify", "https://example.com/recover")
    before = datetime.now(timezone.utc)
    await service.issue(account, purpose=purpose)
    record = await EmailVerificationRecord.get(account_id=account.id)
    assert before + timedelta(minutes=60) <= record.expires_at <= datetime.now(timezone.utc) + timedelta(minutes=60)


@pytest.mark.anyio
async def test_verification_preparation_does_not_render_before_handoff():
    from email.message import EmailMessage

    from auth_guide.accounts.verification import EmailVerificationService

    class Delivery:
        sender = "sender@example.com"

        async def send(self, message, recipients):
            self.sent = True

    class Renderer:
        called = False

        async def render(self, *args, **kwargs):
            self.called = True
            return EmailMessage()

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    delivery = Delivery()
    renderer = Renderer()
    service = EmailVerificationService(delivery, "https://example.com/verify", renderer=renderer)
    prepared = await service.prepare_issue(account)
    assert prepared is not None
    assert not renderer.called
    await service.send_prepared(prepared)
    assert renderer.called and delivery.sent
