"""Behaviour tests for the provider account model and storage lifecycle."""

from base64 import b64encode
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from anyio import Path

from auth_guide.accounts import (
    AccountRecord,
    AccountStore,
    AccountStoreError,
    AccountTokenRecord,
    Grant,
    database_key_reference,
    generate_account_token,
    verify_account_token,
)
from auth_guide.accounts.models import normalise_account_email, normalise_grants
from auth_guide.secrets import MissingSecretError, PlatformSecretProvider

ORIGINAL_CREDENTIAL = "original password"
REPLACEMENT_CREDENTIAL = "replacement password"


@dataclass
class MemoryKeyring:
    """A keyring double for provider-owned database-key behaviour."""

    values: dict[tuple[str, str], str] = field(default_factory=dict)

    def get_password(self, service_name: str, username: str) -> str | None:
        return self.values.get((service_name, username))

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self.values[(service_name, username)] = password

    def delete_password(self, service_name: str, username: str) -> None:
        del self.values[(service_name, username)]


@pytest.mark.anyio
async def test_browser_session_survives_encrypted_store_restart(tmp_path):
    import httpx

    from auth_guide.accounts.sessions import SessionService
    from auth_guide.browser_csrf import issue_csrf_token
    from auth_guide.management_api import create_management_application

    keyring = MemoryKeyring()
    async with PlatformSecretProvider("auth-guide", keyring) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        account = AccountRecord(email="member@example.com", grants=[])
        await store.create_account(account, "a sufficiently long password")
        issued = await SessionService().create_browser(account)
        await store.aclose()
    async with PlatformSecretProvider("auth-guide", keyring) as secrets:
        async with AccountStore(tmp_path, secrets):
            sessions = SessionService()
            restored = await sessions.resolve_browser(issued.access_token)
            assert restored is not None
            assert restored.account_id == account.id
            assert restored.browser_api_token == issued.account_token
            app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="https://example.com"
            ) as client:
                client.cookies.set("__Host-session", issued.access_token)
                client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
                response = await client.get("/rest/v1/accounts/me")
                assert response.status_code == 200 and response.json()["id"] == str(account.id)


@pytest.mark.anyio
async def test_application_data_is_independent_and_survives_restart(tmp_path):
    from auth_guide.accounts.models import SessionRecord
    from auth_guide.accounts.sessions import SessionService

    keyring = MemoryKeyring()
    async with PlatformSecretProvider("auth-guide", keyring) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        account = AccountRecord(email="member@example.com", grants=[])
        other = AccountRecord(email="other@example.com", grants=[])
        await store.create_account(account, "a sufficiently long password")
        await store.create_account(other, "a sufficiently long password")
        issued = await SessionService().create_browser(account)
        session = await SessionRecord.get(id=issued.session_id)
        assert account.data == {} and other.data == {} and session.data == {}
        account.data = {"preferences": {"theme": "dark"}, "verified": None}
        await account.save()
        session.data = {"checkout": ["delivery", 1], "temporary": None}
        await session.save()
        await store.aclose()

    async with PlatformSecretProvider("auth-guide", keyring) as secrets:
        async with AccountStore(tmp_path, secrets):
            restored = await AccountRecord.get(id=account.id)
            assert restored.data == {"preferences": {"theme": "dark"}, "verified": None}
            restored_session = await SessionRecord.get(id=issued.session_id)
            assert restored_session.data == {"checkout": ["delivery", 1], "temporary": None}
            await restored.delete()
            assert (await AccountRecord.get(id=other.id)).data == {}
            assert not await SessionRecord.filter(id=issued.session_id).exists()


@pytest.mark.anyio
async def test_account_record_exposes_all_metadata_and_effective_grants() -> None:
    """An account record retains ordinary profile and lifecycle state."""
    account = AccountRecord(
        id=uuid4(),
        email="member@example.com",
        email_comparison="member@example.com",
        grants=[Grant.GUIDE_ADMIN, Grant.ACCOUNTS_MANAGE],
        password_hash="verifier",
        created_at=datetime.now(timezone.utc),
        expires_at=None,
        full_name="Ada Lovelace",
        must_change_password=False,
    )

    assert account.full_name == "Ada Lovelace"
    assert account.created_at.utcoffset() == timedelta(0)
    assert account.is_active
    assert account.has_grant(Grant.GUIDE_ADMIN)
    assert account.has_grant(Grant.ACCOUNTS_MANAGE)
    assert not account.has_grant(Grant.ACCOUNTS_READ)


@pytest.mark.anyio
async def test_expired_account_retains_its_record_but_has_no_effective_grant() -> None:
    """Expiry affects access only; it does not remove account metadata."""
    account = AccountRecord(
        id=uuid4(),
        email="expired@example.com",
        email_comparison="expired@example.com",
        grants=[Grant.ACCOUNTS_READ],
        password_hash="verifier",
        created_at=datetime.now(timezone.utc),
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        full_name=None,
    )

    assert not account.is_active
    assert not account.has_grant(Grant.ACCOUNTS_READ)
    assert account.email == "expired@example.com"


@pytest.mark.anyio
async def test_email_normalisation_preserves_the_local_part_and_normalises_domain() -> None:
    """Account model validation is syntax-only and does not alter local spelling."""
    values = await normalise_account_email("e\u0301xample@EXAMPLE.com")

    assert values == {
        "email": "e\u0301xample@example.com",
        "email_comparison": "e\u0301xample@example.com",
    }


@pytest.mark.anyio
async def test_grant_sets_accept_only_recognised_unique_values() -> None:
    """Grant persistence preserves a complete, valid capability set."""
    assert await normalise_grants([Grant.GUIDE_ADMIN, "tokens:manage"]) == [
        "guide:admin",
        "tokens:manage",
    ]

    with pytest.raises(ValueError, match="unknown grant"):
        await normalise_grants(["future:capability"])

    with pytest.raises(ValueError, match="must not contain duplicates"):
        await normalise_grants(["accounts:read", "accounts:read"])


@pytest.mark.anyio
async def test_account_token_record_keeps_only_non_secret_token_metadata() -> None:
    """The persisted token record contains a verifier but never its raw bearer."""
    token = AccountTokenRecord(
        id=uuid4(),
        account_id=uuid4(),
        label="laptop",
        verifier="0" * 64,
        scopes=[Grant.ACCOUNTS_READ],
        created_at=datetime.now(timezone.utc),
    )

    assert token.label == "laptop"
    assert token.verifier == "0" * 64
    assert token.scopes == [Grant.ACCOUNTS_READ]
    assert not hasattr(token, "token")


@pytest.mark.anyio
async def test_generated_account_token_is_opaque_and_verifies_only_its_own_value() -> None:
    """A raw token is prefixed, 256-bit opaque material with verifier-only storage."""
    token = await generate_account_token()

    assert token.raw_value.startswith("agt_")
    assert len(token.raw_value.removeprefix("agt_")) == 43
    assert len(token.verifier) == 64
    assert await verify_account_token(token.raw_value, token.verifier)
    assert not await verify_account_token(f"{token.raw_value}x", token.verifier)


@pytest.mark.anyio
async def test_existing_database_without_its_key_fails_without_replacement(tmp_path) -> None:
    """A missing platform key does not silently strand an existing database."""
    database_path = Path(tmp_path) / "account-store.sqlite3"
    await database_path.write_bytes(b"existing encrypted database")
    async with PlatformSecretProvider("account-store", MemoryKeyring()) as secrets:
        store = AccountStore(Path(tmp_path), secrets)

        with pytest.raises(MissingSecretError, match="database-key"):
            await store.start()


@pytest.mark.anyio
async def test_readiness_does_not_create_a_missing_database(tmp_path) -> None:
    """Readiness leaves first-time database creation to explicit migration."""
    database_path = Path(tmp_path) / "account-store.sqlite3"
    async with PlatformSecretProvider("account-store", MemoryKeyring()) as secrets:
        reference = await database_key_reference(Path(tmp_path), "account-store")
        await secrets.store(reference, b64encode(b"0" * 32).decode("ascii"))
        async with AccountStore(Path(tmp_path), secrets) as store:
            assert await store.migration_required()

    assert not await database_path.exists()


@pytest.mark.anyio
async def test_distinct_storage_roots_use_distinct_database_keys(tmp_path) -> None:
    """Separate storage roots cannot create or remove each other's database keys."""
    keyring = MemoryKeyring()
    async with PlatformSecretProvider("isolated-guide", keyring) as secrets:
        first = AccountStore(Path(tmp_path) / "first", secrets)
        await first.initialise()
        await first.aclose()

        second = AccountStore(Path(tmp_path) / "second", secrets)
        await second.initialise()
        await second.aclose()

    assert len(keyring.values) == 2


@pytest.mark.anyio
async def test_initialise_refuses_to_replace_an_existing_database(tmp_path) -> None:
    """Database creation is an explicit one-time initialisation operation."""
    database_path = Path(tmp_path) / "account-store.sqlite3"
    await database_path.write_bytes(b"existing encrypted database")
    async with PlatformSecretProvider("account-store", MemoryKeyring()) as secrets:
        store = AccountStore(Path(tmp_path), secrets)

        with pytest.raises(AccountStoreError, match="database already exists"):
            await store.initialise()


@pytest.mark.anyio
async def test_sessions_persist_in_migrated_encrypted_account_store(tmp_path) -> None:
    """The session migration creates usable records in the actual encrypted store."""
    from auth_guide.accounts.sessions import SessionService

    async with PlatformSecretProvider("account-store", MemoryKeyring()) as secrets:
        store = AccountStore(Path(tmp_path), secrets)
        await store.initialise()
        try:
            account = AccountRecord(id=uuid4(), email="member@example.com", grants=[])
            await store.create_account(account, "a sufficiently long password")
            service = SessionService()
            issued = await service.create(account)
            assert await service.resolve_access(issued.access_token) is not None
            assert await service.refresh(issued.refresh_token) is not None
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_migration_verifies_only_existing_administrators(tmp_path) -> None:
    """Upgrade an encrypted pre-verification store, including inactive accounts."""
    from tortoise import Tortoise
    from tortoise.connection import get_connection
    from tortoise.migrations.api import migrate

    from auth_guide.accounts.models import EmailVerificationRecord

    keyring = MemoryKeyring()
    namespace = "account-store"
    key = b"0" * 32
    config = {
        "use_tz": True,
        "timezone": "UTC",
        "connections": {
            "default": {
                "engine": "tortoise_sqlcipher.sqlite_sqlcipher",
                "credentials": {
                    "file_path": str(tmp_path / f"{namespace}.sqlite3"),
                    "encryption_key": key,
                },
            }
        },
        "apps": {
            "accounts": {"models": ["auth_guide.accounts.models"], "migrations": "auth_guide.accounts.migrations"}
        },
    }
    async with PlatformSecretProvider(namespace, keyring) as secrets:
        await secrets.store(await database_key_reference(tmp_path, namespace), b64encode(key).decode("ascii"))
        await migrate(config=config, target="accounts.0002_sessions")
        connection = get_connection("default")
        for email, grants, expiry in [
            ("admin@example.com", '["guide:admin"]', None),
            ("expired-admin@example.com", '["guide:admin"]', "2000-01-01T00:00:00+00:00"),
            ("member@example.com", "[]", None),
        ]:
            await connection.execute_query(
                "INSERT INTO accounts (id,email,email_comparison,grants,password_hash,created_at,expires_at,must_change_password) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [str(uuid4()), email, email, grants, "existing-verifier", "2025-01-01T00:00:00+00:00", expiry, False],
            )
        await Tortoise.close_connections()
        store = AccountStore(tmp_path, secrets)
        await store.start()
        try:
            assert await store.migration_required()
            await store.apply_migrations()
        finally:
            await store.aclose()
        store = AccountStore(tmp_path, secrets)
        await store.start()
        try:
            assert not await store.migration_required()
            accounts = await AccountRecord.including_inactive().order_by("email")
            assert {account.email: account.email_verified for account in accounts} == {
                "admin@example.com": True,
                "expired-admin@example.com": True,
                "member@example.com": False,
            }
            member = next(account for account in accounts if account.email == "member@example.com")
            record = await EmailVerificationRecord.create(
                id=uuid4(),
                account=member,
                email=member.email,
                verifier="a" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
            )
            assert (await EmailVerificationRecord.get(id=record.id)).account_id == member.id
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_account_creation_initialises_verification_from_initial_grants(tmp_path) -> None:
    async with PlatformSecretProvider("account-store", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            admin = AccountRecord(id=uuid4(), email="admin@example.com", grants=[Grant.GUIDE_ADMIN])
            member = AccountRecord(id=uuid4(), email="member@example.com", grants=[])
            await store.create_account(admin, "a sufficiently long password")
            await store.create_account(member, "a sufficiently long password")
            assert (await AccountRecord.get(id=admin.id)).email_verified is True
            assert (await AccountRecord.get(id=member.id)).email_verified is False
            member.grants = [Grant.GUIDE_ADMIN]
            await member.save(update_fields=["grants"])
            assert (await AccountRecord.get(id=member.id)).email_verified is False
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_email_change_resets_verification_only_after_valid_change(tmp_path) -> None:
    from tortoise.exceptions import IntegrityError

    async with PlatformSecretProvider("account-store", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(id=uuid4(), email="Admin@example.com", grants=[Grant.GUIDE_ADMIN])
            await store.create_account(account, "a sufficiently long password")
            account.email = "Admin@EXAMPLE.COM"
            await account.save(update_fields=["email"])
            assert (await AccountRecord.get(id=account.id)).email_verified is True
            account.email = "not-an-email"
            with pytest.raises(ValueError):
                await account.save(update_fields=["email"])
            assert (await AccountRecord.get(id=account.id)).email_verified is True
            other = AccountRecord(id=uuid4(), email="other@example.com", grants=[])
            await store.create_account(other, "a sufficiently long password")
            account.email = "other@example.com"
            with pytest.raises(IntegrityError):
                await account.save(update_fields=["email"])
            assert (await AccountRecord.get(id=account.id)).email_verified is True
            account.email = "admin@example.com"
            await account.save(update_fields=["email"])
            changed = await AccountRecord.get(id=account.id)
            assert changed.email == "admin@example.com"
            assert changed.email_verified is False
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_migration_preserves_existing_email_verification_code(tmp_path) -> None:
    """A pre-purpose code remains usable as email verification after upgrade."""
    from tortoise import Tortoise
    from tortoise.connection import get_connection
    from tortoise.migrations.api import migrate

    from auth_guide.accounts.models import EmailVerificationRecord

    keyring = MemoryKeyring()
    namespace = "migration-purpose"
    key = b"0" * 32
    config = {
        "use_tz": True,
        "timezone": "UTC",
        "connections": {
            "default": {
                "engine": "tortoise_sqlcipher.sqlite_sqlcipher",
                "credentials": {
                    "file_path": str(tmp_path / f"{namespace}.sqlite3"),
                    "encryption_key": key,
                },
            }
        },
        "apps": {
            "accounts": {"models": ["auth_guide.accounts.models"], "migrations": "auth_guide.accounts.migrations"}
        },
    }
    async with PlatformSecretProvider(namespace, keyring) as secrets:
        await secrets.store(await database_key_reference(tmp_path, namespace), b64encode(key).decode("ascii"))
        await migrate(config=config, target="accounts.0004_email_verification_nonces")
        connection = get_connection("default")
        account_id, verification_id = str(uuid4()), str(uuid4())
        await connection.execute_query(
            "INSERT INTO accounts (id,email,email_comparison,grants,password_hash,created_at,must_change_password,email_verified) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                account_id,
                "member@example.com",
                "member@example.com",
                "[]",
                "existing",
                "2025-01-01T00:00:00+00:00",
                False,
                False,
            ],
        )
        await connection.execute_query(
            "INSERT INTO email_verifications (id,account_id,email,verifier,expires_at) VALUES (?, ?, ?, ?, ?)",
            [verification_id, account_id, "member@example.com", "a" * 64, "2099-01-01T00:00:00+00:00"],
        )
        await Tortoise.close_connections()
        store = AccountStore(tmp_path, secrets)
        await store.start()
        try:
            await store.apply_migrations()
            record = await EmailVerificationRecord.get(id=verification_id)
            assert record.verifier == "a" * 64
            assert record.purpose == "email_verification"
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_self_service_password_change_requires_current_and_revokes_sessions(tmp_path):
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    async with PlatformSecretProvider("change-password-test", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="admin@example.com", grants=[Grant.GUIDE_ADMIN])
            await store.create_account(account, "original password")
            sessions = SessionService()
            issued = await sessions.create(account)
            assert not await store.change_password(account, "wrong password", "replacement password", sessions)
            assert await store.verify_password(account, "original password")
            assert await sessions.resolve_access(issued.access_token) is not None
            assert await store.change_password(account, "original password", "replacement password", sessions)
            current = await AccountRecord.get(id=account.id)
            assert await store.verify_password(current, "replacement password")
            assert not current.must_change_password
            assert await sessions.resolve_access(issued.access_token) is None
            assert await sessions.refresh(issued.refresh_token) is None
            assert await resolve_account_token(issued.account_token) is None
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_administrator_reset_revokes_sessions_and_sets_flag(tmp_path):
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    async with PlatformSecretProvider("admin-reset-test", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="admin@example.com", grants=[Grant.GUIDE_ADMIN])
            await store.create_account(account, "original password")
            service = SessionService()
            session = await service.create(account)
            await store.reset_password(account, "replacement password", sessions=service)
            assert account.must_change_password
            assert await store.verify_password(account, "replacement password")
            assert await service.refresh(session.refresh_token) is None
            assert await resolve_account_token(session.account_token) is None
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_recovery_code_changes_password_once_and_revokes_sessions(tmp_path):
    from hashlib import sha256

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.sessions import SessionService

    async with PlatformSecretProvider("recover-test", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="member@example.com", grants=[])
            await store.create_account(account, "original password")
            sessions = SessionService()
            old = await sessions.create(account)
            record = await EmailVerificationRecord.create(
                account=account,
                email=account.email,
                verifier=sha256(b"code").hexdigest(),
                purpose="password_recovery",
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            )
            assert await store.recover_password("wrong", "replacement password", sessions) is None
            recovered = await store.recover_password("code", "replacement password", sessions)
            assert recovered is not None and recovered.email_verified and not recovered.must_change_password
            assert await store.verify_password(recovered, "replacement password")
            assert await sessions.refresh(old.refresh_token) is None
            assert not await EmailVerificationRecord.filter(id=record.id).exists()
            assert await store.recover_password("code", "another valid password", sessions) is None
        finally:
            await store.aclose()


@pytest.mark.anyio
@pytest.mark.parametrize("case", ["expired", "wrong_purpose", "old_email"])
async def test_recovery_rejects_invalid_code_state(tmp_path, case):
    from hashlib import sha256

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.sessions import SessionService

    async with PlatformSecretProvider("recover-invalid", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="member@example.com", grants=[])
            await store.create_account(account, "original password")
            await EmailVerificationRecord.create(
                account=account,
                email="old@example.com" if case == "old_email" else account.email,
                verifier=sha256(b"code").hexdigest(),
                purpose="email_verification" if case == "wrong_purpose" else "password_recovery",
                expires_at=datetime.now(timezone.utc) + timedelta(hours=-1 if case == "expired" else 1),
            )
            assert await store.recover_password("code", "replacement password", SessionService()) is None
            assert await store.verify_password(account, "original password")
            assert not (await AccountRecord.get(id=account.id)).email_verified
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_reset_invalidates_concurrent_refresh_and_stale_login(tmp_path):
    import asyncio

    from auth_guide.accounts.sessions import SessionService

    async with PlatformSecretProvider("reset-concurrency", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="admin@example.com", grants=[Grant.GUIDE_ADMIN])
            await store.create_account(account, "original password")
            stale = await AccountRecord.get(id=account.id)
            sessions = SessionService()
            old = await sessions.create(account)
            refreshed, _ = await asyncio.gather(
                sessions.refresh(old.refresh_token),
                store.reset_password(account, "replacement password", sessions=sessions),
            )
            if refreshed is not None:
                assert await sessions.resolve_access(refreshed.access_token) is None
                assert await sessions.refresh(refreshed.refresh_token) is None
            with pytest.raises(ValueError):
                await sessions.create(stale, authenticated_login=True)
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_self_service_preserves_current_session(tmp_path):
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    async with PlatformSecretProvider("preserve-session", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="admin@example.com", grants=[Grant.GUIDE_ADMIN])
            await store.create_account(account, "original password")
            service = SessionService()
            current, other = await service.create(account), await service.create(account)
            token = await resolve_account_token(current.account_token)
            assert token is not None
            assert await store.change_password(
                account, "original password", "replacement password", service, preserve_token_id=token.id
            )
            assert await service.resolve_access(current.access_token) is not None
            assert await service.resolve_access(other.access_token) is None
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_admin_reset_requires_revocation_and_can_preserve_current_session(tmp_path):
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    async with PlatformSecretProvider("admin-preserve", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="admin@example.com", grants=[Grant.GUIDE_ADMIN])
            await store.create_account(account, "original password")
            service = SessionService()
            current, other = await service.create(account), await service.create(account)
            token = await resolve_account_token(current.account_token)
            assert token is not None
            await store.reset_password(account, "replacement password", sessions=service, preserve_token_id=token.id)
            assert await service.resolve_access(current.access_token) is not None
            assert await service.resolve_access(other.access_token) is None
            with pytest.raises(TypeError):
                await store.reset_password(account, "another valid password")  # ty: ignore[missing-argument]
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_expired_recovery_code_does_not_hash_password(tmp_path, monkeypatch):
    from hashlib import sha256

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.sessions import SessionService

    async with PlatformSecretProvider("expired-recovery", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="member@example.com", grants=[])
            await store.create_account(account, "original password")
            await EmailVerificationRecord.create(
                account=account,
                email=account.email,
                verifier=sha256(b"code").hexdigest(),
                purpose="password_recovery",
                expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            )

            async def fail_hash(password):
                pytest.fail("expired recovery code must not hash a password")

            monkeypatch.setattr(store._passwords, "hash", fail_hash)
            assert await store.recover_password("code", "replacement password", SessionService()) is None
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_password_change_preserves_current_session_and_notifies_ui(tmp_path):
    import httpx

    from auth_guide.accounts.models import SessionNotificationRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.browser_csrf import issue_csrf_token
    from auth_guide.management_api import create_management_application

    async with PlatformSecretProvider("session-notification", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="admin@example.com", grants=[Grant.GUIDE_ADMIN])
            await store.create_account(account, "original password")
            sessions = SessionService()
            current, other = await sessions.create_browser(account), await sessions.create_browser(account)
            app = create_management_application(store, sessions, csrf_signing_key="test-key")
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="https://example.com"
            ) as client:
                result = await client.post(
                    "/api/v1/accounts/me/password",
                    headers={"Authorization": f"Bearer {current.account_token}"},
                    json={"current_password": ORIGINAL_CREDENTIAL, "password": REPLACEMENT_CREDENTIAL},
                )
                other_notice = await SessionNotificationRecord.create(
                    session_id=other.session_id, kind="password_changed"
                )
                client.cookies.set("__Host-session", current.access_token)
                csrf = issue_csrf_token("test-key", current.access_token, "session")
                client.cookies.set("__Host-csrf", csrf)
                first = await client.get("/rest/v1/session")
                second = await client.get("/rest/v1/session")
                notification_id = first.json()["notifications"][0]["id"]
                newer = await SessionNotificationRecord.create(session_id=current.session_id, kind="password_changed")
                acknowledgement = {
                    "ids": [notification_id, str(other_notice.id), str(uuid4())],
                }
                forbidden = await client.post("/rest/v1/session/notifications/acknowledge", json=acknowledgement)
                acknowledged = await client.post(
                    "/rest/v1/session/notifications/acknowledge",
                    json=acknowledgement,
                    headers={"X-CSRF-Token": csrf},
                )
                remaining = await client.get("/rest/v1/session")
            await app.state.delivery_dispatcher.aclose()
            assert result.status_code == 200
            assert first.status_code == second.status_code == 200
            expected = [
                {"id": str(notification_id), "type": "password_changed"},
            ]
            assert first.json()["notifications"] == second.json()["notifications"] == expected
            assert forbidden.status_code == 403
            assert acknowledged.status_code == 204
            assert remaining.json()["notifications"] == [{"id": str(newer.id), "type": "password_changed"}]
            assert await SessionNotificationRecord.filter(id=other_notice.id).exists()
            assert await sessions.resolve_access(other.access_token) is None
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_recovery_password_survives_async_notification_failure(tmp_path):
    from hashlib import sha256

    import httpx

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.verification import EmailVerificationService
    from auth_guide.email_delivery import EmailDeliveryError
    from auth_guide.management_api import create_management_application

    class Delivery:
        sender = "provider@example.com"
        attempted = False
        content_type = None

        async def send(self, message, recipients):
            self.attempted = True
            self.content_type = message.get_content_type()
            raise EmailDeliveryError("delivery failed")

    async with PlatformSecretProvider("recover-notice-failure", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="member@example.com", grants=[])
            await store.create_account(account, "original password")
            await EmailVerificationRecord.create(
                account=account,
                email=account.email,
                verifier=sha256(b"code").hexdigest(),
                purpose="password_recovery",
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            )
            delivery = Delivery()
            app = create_management_application(store, SessionService(), EmailVerificationService(delivery, None))
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="https://example.com"
            ) as client:
                response = await client.post(
                    "/api/v1/password-recovery/complete", json={"code": "code", "password": REPLACEMENT_CREDENTIAL}
                )
            await app.state.delivery_dispatcher.aclose()
            assert response.status_code == 200
            assert delivery.attempted
            assert delivery.content_type == "multipart/alternative"
            assert await store.verify_password(await AccountRecord.get(id=account.id), "replacement password")
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_admin_reset_own_account_preserves_only_current_session(tmp_path):
    import httpx

    from auth_guide.accounts.sessions import SessionService
    from auth_guide.browser_csrf import issue_csrf_token
    from auth_guide.management_api import create_management_application

    async with PlatformSecretProvider("admin-own-session", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="admin@example.com", grants=[Grant.GUIDE_ADMIN, Grant.ACCOUNTS_MANAGE])
            await store.create_account(account, "original password")
            sessions = SessionService()
            current, other = await sessions.create_browser(account), await sessions.create_browser(account)
            app = create_management_application(store, sessions, csrf_signing_key="test-key")
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="https://example.com"
            ) as client:
                response = await client.post(
                    f"/api/v1/accounts/{account.id}/password",
                    headers={"Authorization": f"Bearer {current.account_token}"},
                    json={"password": REPLACEMENT_CREDENTIAL},
                )
                client.cookies.set("__Host-session", current.access_token)
                client.cookies.set("__Host-csrf", issue_csrf_token("test-key", current.access_token, "session"))
                info = await client.get("/rest/v1/session")
            await app.state.delivery_dispatcher.aclose()
            assert response.status_code == 200
            notification = info.json()["notifications"][0]
            assert notification["type"] == "password_changed"
            assert UUID(notification["id"])
            assert await sessions.resolve_access(other.access_token) is None
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_public_signup_creates_unverified_account_without_forced_password_change(tmp_path):
    async with PlatformSecretProvider("public-signup", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="signup@example.com", grants=[])
            await store.create_signup_account(account, "initial credential")
            saved = await AccountRecord.get(id=account.id)
            assert saved.grants == []
            assert not saved.email_verified
            assert not saved.must_change_password
            assert await store.verify_password(saved, "initial credential")
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_signup_api_validates_and_creates_unverified_account(tmp_path):
    import httpx

    from auth_guide.accounts.models import EmailVerificationRecord, SessionRecord
    from auth_guide.accounts.verification import EmailVerificationService
    from auth_guide.management_api import create_management_application

    class Delivery:
        sender = "sender@example.com"
        messages = []

        async def send(self, message, recipients):
            self.messages.append((message, recipients))

    valid_credential = "AUniquePhrase123!"
    async with PlatformSecretProvider("signup-api", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            delivery = Delivery()
            verification = EmailVerificationService(delivery, "https://example.com/rest/v1/email-verification/confirm")
            app = create_management_application(
                store, verification_service=verification, signup_enabled=True, signup_dictionary={"wonderful"}
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="https://example.com"
            ) as client:
                invalid = await client.post(
                    "/api/v1/accounts/signup", json={"email": "invalid", "password": valid_credential}
                )
                result = await client.post(
                    "/api/v1/accounts/signup",
                    json={"email": "member@example.com", "password": valid_credential, "full_name": "Ada Smith"},
                )
                duplicate = await client.post(
                    "/api/v1/accounts/signup", json={"email": "member@example.com", "password": valid_credential}
                )
                extra = await client.post(
                    "/api/v1/accounts/signup",
                    json={"email": "other@example.com", "password": valid_credential, "grants": ["guide:admin"]},
                )
            await app.state.delivery_dispatcher.aclose()
            assert invalid.status_code == duplicate.status_code == extra.status_code == 422
            assert invalid.json() == duplicate.json() == extra.json()
            assert result.json() == {"status": "verification_requested"}
            account = await AccountRecord.get(email="member@example.com")
            assert account.grants == [] and not account.email_verified and not account.must_change_password
            assert await SessionRecord.all().count() == 0
            assert await EmailVerificationRecord.filter(account=account).count() == 1
            assert len(delivery.messages) == 1
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_signup_disabled_rejects_even_invalid_request():
    import httpx

    from auth_guide.management_api import create_management_application

    app = create_management_application()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        result = await client.post("/api/v1/accounts/signup", content=b"not json")
    assert result.status_code == 403


@pytest.mark.anyio
async def test_signup_delivery_failure_can_be_retried_by_login(tmp_path):
    import httpx

    from auth_guide.accounts.verification import EmailVerificationService
    from auth_guide.email_delivery import EmailDeliveryError
    from auth_guide.management_api import create_management_application

    class Delivery:
        sender = "sender@example.com"
        attempts = 0

        async def send(self, message, recipients):
            self.attempts += 1
            if self.attempts == 1:
                raise EmailDeliveryError("unavailable")

    credential = "AnotherUnique123!"
    async with PlatformSecretProvider("signup-retry", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            delivery = Delivery()
            verification = EmailVerificationService(delivery, "https://example.com/rest/v1/email-verification/confirm")
            app = create_management_application(
                store,
                verification_service=verification,
                signup_enabled=True,
                signup_dictionary=set(),
                csrf_signing_key="test-key",
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="https://example.com"
            ) as client:
                signup = await client.post(
                    "/api/v1/accounts/signup", json={"email": "member@example.com", "password": credential}
                )
                await app.state.delivery_dispatcher.aclose()
                await client.get("/rest/v1/session")
                csrf = client.cookies.get("__Host-csrf")
                assert csrf
                login = await client.post(
                    "/rest/v1/session/login",
                    json={"email": "member@example.com", "password": credential},
                    headers={"X-CSRF-Token": csrf},
                )
                await app.state.delivery_dispatcher.aclose()
            assert signup.status_code == 202 and login.status_code == 202
            assert signup.json() == login.json() == {"status": "verification_requested"}
            assert delivery.attempts == 2
            assert not (await AccountRecord.get(email="member@example.com")).email_verified
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_concurrent_signup_only_creates_one_account(tmp_path):
    import asyncio

    import httpx

    from auth_guide.accounts.verification import EmailVerificationService
    from auth_guide.management_api import create_management_application

    class Delivery:
        sender = "sender@example.com"

        async def send(self, message, recipients):
            pass

    credential = "AnotherUnique123!"
    async with PlatformSecretProvider("signup-race", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            verification = EmailVerificationService(
                Delivery(), "https://example.com/rest/v1/email-verification/confirm"
            )
            app = create_management_application(
                store, verification_service=verification, signup_enabled=True, signup_dictionary=set()
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="https://example.com"
            ) as client:
                responses = await asyncio.gather(
                    *[
                        client.post(
                            "/api/v1/accounts/signup", json={"email": "member@example.com", "password": credential}
                        )
                        for _ in range(2)
                    ]
                )
            await app.state.delivery_dispatcher.aclose()
            assert sorted(response.status_code for response in responses) == [202, 422]
            assert await AccountRecord.including_inactive().filter(email="member@example.com").count() == 1
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_signup_unavailable_when_verification_is_not_configured(tmp_path):
    import httpx

    from auth_guide.management_api import create_management_application

    async with PlatformSecretProvider("signup-unavailable", MemoryKeyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            app = create_management_application(store, signup_enabled=True, signup_dictionary=set())
            credential = "AnotherUnique123!"
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="https://example.com"
            ) as client:
                result = await client.post(
                    "/api/v1/accounts/signup", json={"email": "member@example.com", "password": credential}
                )
            assert result.status_code == 503
            assert await AccountRecord.including_inactive().count() == 0
        finally:
            await store.aclose()
