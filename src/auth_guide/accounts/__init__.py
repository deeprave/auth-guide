"""Encrypted asynchronous provider account persistence."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from anyio import Path as AsyncPath
from tortoise import Tortoise
from tortoise.connection import get_connection
from tortoise.migrations.api import migrate
from tortoise.migrations.executor import MigrationExecutor
from tortoise.transactions import in_transaction

from auth_guide.accounts.models import AccountRecord, AccountTokenRecord, EmailVerificationRecord, Grant
from auth_guide.accounts.passwords import PasswordOperations
from auth_guide.accounts.tokens import (
    NewAccountToken,
    generate_account_token,
    resolve_account_token,
    verify_account_token,
)
from auth_guide.config_paths import get_auth_config_dir
from auth_guide.provider import validate_namespace
from auth_guide.secrets import (
    MissingSecretError,
    PlatformSecretProvider,
    SecretAlreadyExistsError,
    SecretReference,
)

DATABASE_KEY_REFERENCE = SecretReference("auth-guide-database-key")


async def database_key_reference(config_dir: str | Path | AsyncPath, namespace: str) -> SecretReference:
    """Return the database-key reference for one complete provider storage identity."""
    resolved_root = await AsyncPath(config_dir).resolve()
    default_root = await AsyncPath(get_auth_config_dir()).resolve()
    if resolved_root == default_root:
        return DATABASE_KEY_REFERENCE
    identity = f"{validate_namespace(namespace)}\0{resolved_root}".encode("utf-8")
    digest = hashlib.sha256(identity).hexdigest()
    return SecretReference(f"auth-guide-database-key-{digest}")


__all__ = [
    "AccountRecord",
    "AccountTokenRecord",
    "AccountStore",
    "AccountStoreError",
    "database_key_reference",
    "Grant",
    "NewAccountToken",
    "generate_account_token",
    "resolve_account_token",
    "verify_account_token",
]


class AccountStoreError(RuntimeError):
    """Base error for account-store lifecycle and persistence failures."""


class AccountStore:
    """Own the encrypted Tortoise connection and account-password operations."""

    def __init__(self, config_dir: str | Path | AsyncPath, secrets_provider: PlatformSecretProvider) -> None:
        self._config_dir = AsyncPath(config_dir)
        self._secrets = secrets_provider
        self._passwords = PasswordOperations()
        self._database_key: bytes | None = None
        self._started = False
        self._migrated = False
        self._initialised_here = False

    async def __aenter__(self) -> "AccountStore":
        await self.start()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def start(self) -> None:
        """Configure encrypted storage without applying database migrations."""
        if self._started:
            return
        await self._config_dir.mkdir(parents=True, exist_ok=True)
        self._database_key = await self._resolve_database_key()
        await self._passwords.start()
        try:
            await Tortoise.init(
                config=self._tortoise_config(),
                _enable_global_fallback=True,
            )
            self._started = True
        except BaseException:
            await self._passwords.aclose()
            self._database_key = None
            raise

    async def initialise(self) -> None:
        """Explicitly create a new encrypted account database from user migrations."""
        if self._started:
            raise AccountStoreError("Account store is already started")
        await self._config_dir.mkdir(parents=True, exist_ok=True)
        if await self._database_path.exists():
            raise AccountStoreError("Account database already exists")
        if not await self._has_user_migrations():
            raise AccountStoreError("Account store migration is required")
        key = secrets.token_bytes(32)
        try:
            creation_cancelled = await self._create_database_key(key)
        except SecretAlreadyExistsError as error:
            raise AccountStoreError("Account database key already exists") from error
        try:
            created_database_key = True
            if creation_cancelled:
                raise asyncio.CancelledError
            self._database_key = key
            await self._passwords.start()
            await Tortoise.init(config=self._tortoise_config(), init_connections=False)
            self._started = True
            await migrate(config=self._tortoise_config())
            await Tortoise.init(config=self._tortoise_config(), _enable_global_fallback=True)
            self._migrated = True
            self._initialised_here = True
        except BaseException:
            await self._cleanup_failed_initialisation(created_database_key)
            raise

    async def remove_orphan_database_key(self) -> None:
        """Remove a present database key only when no database exists."""
        if await self._database_path.exists():
            raise AccountStoreError("Account database already exists")
        if self._started:
            await self.aclose()
            self._database_key = None
            self._passwords = PasswordOperations()
        try:
            await self._secrets.resolve(await self._database_key_reference())
        except MissingSecretError as error:
            raise AccountStoreError("Account database key does not exist") from error
        await self._secrets.delete(await self._database_key_reference())

    async def rollback_initialisation(self) -> None:
        """Remove only database state created by this store's initialisation."""
        if not self._initialised_here:
            raise AccountStoreError("Account store has no initialisation to roll back")
        await self._cleanup_failed_initialisation(created_database_key=True)

    async def aclose(self) -> None:
        """Close database connections owned by this store."""
        if self._started:
            await Tortoise.close_connections()
            await self._passwords.aclose()
            self._started = False
            self._migrated = False

    async def apply_migrations(self) -> None:
        """Explicitly apply the deploying user's native Tortoise migrations."""
        await self._require_started()
        if not await self._database_path.exists():
            raise AccountStoreError("Account database is not initialised")
        if not await self._has_user_migrations():
            raise AccountStoreError("Account store migration is required")
        await migrate(config=self._tortoise_config())
        await Tortoise.init(config=self._tortoise_config())
        self._migrated = True

    async def migration_required(self) -> bool:
        """Report whether native migrations are pending without applying them."""
        await self.pending_migration_plan()
        return not self._migrated

    async def pending_migration_plan(self) -> tuple[str, ...]:
        """Return a silent, display-ready plan of unapplied native migrations."""
        await self._require_started()
        if not await self._has_user_migrations():
            self._migrated = False
            return ()
        if not await self._database_path.exists():
            self._migrated = False
            return ()
        config = self._tortoise_config()
        connection = get_connection("default")
        await connection.create_connection(with_db=True)
        executor = MigrationExecutor(connection, config["apps"])
        steps = await executor.plan()
        migration_plan = tuple(
            f"{'-' if step.backward else '+'} {step.migration.app_label}.{step.migration.name}" for step in steps
        )
        self._migrated = not migration_plan
        return migration_plan

    async def list_accounts(self, *, include_inactive: bool = False) -> list[AccountRecord]:
        """Return complete account records, excluding inactive accounts by default."""
        await self._require_migrated()
        accounts = AccountRecord.including_inactive() if include_inactive else AccountRecord.all()
        return await accounts.order_by("email_comparison")

    async def set_password(self, account: AccountRecord, password: str) -> None:
        """Persist a fixed-policy Argon2id verifier on an account record."""
        await self._require_migrated()
        account.password_hash = await self._passwords.hash(password)
        account.must_change_password = False
        await account.save(update_fields=["password_hash", "must_change_password"])

    async def change_password(
        self,
        account: AccountRecord,
        current_password: str,
        password: str,
        sessions: Any,
        *,
        preserve_token_id: UUID | None = None,
    ) -> bool:
        """Verify and atomically replace a password and revoke account sessions."""
        await self._require_migrated()
        if len(password) < 12:
            raise ValueError("Password is too short")
        if not await self.verify_password(account, current_password):
            return False
        new_hash = await self._passwords.hash(password)
        async with in_transaction() as connection:
            current = await AccountRecord.including_inactive().using_db(connection).filter(id=account.id).first()
            if current is None or not current.is_active or current.password_hash != account.password_hash:
                return False
            current.password_hash = new_hash
            current.must_change_password = False
            await current.save(using_db=connection, update_fields=["password_hash", "must_change_password"])
            await sessions.revoke_all(
                current, connection=connection, preserve_token_id=preserve_token_id, notify_preserved=True
            )
        account.password_hash = current.password_hash
        account.must_change_password = current.must_change_password
        return True

    async def recover_password(self, code: str, password: str, sessions: Any) -> AccountRecord | None:
        """Consume a recovery code and update credentials and sessions atomically."""
        await self._require_migrated()
        if len(password) < 12:
            raise ValueError("Password is too short")
        verifier = hashlib.sha256(code.encode("utf-8")).hexdigest()
        if not await EmailVerificationRecord.filter(
            verifier=verifier, purpose="password_recovery", expires_at__gt=datetime.now(timezone.utc)
        ).exists():
            return None
        new_hash = await self._passwords.hash(password)
        async with in_transaction() as connection:
            record = (
                await EmailVerificationRecord.filter(verifier=verifier, purpose="password_recovery")
                .using_db(connection)
                .first()
            )
            if record is None or record.expires_at <= datetime.now(timezone.utc):
                return None
            account = await AccountRecord.including_inactive().using_db(connection).filter(id=record.account_id).first()
            if account is None or not account.is_active or account.email != record.email:
                return None
            account.password_hash = new_hash
            account.must_change_password = False
            account.email_verified = True
            await account.save(
                using_db=connection, update_fields=["password_hash", "must_change_password", "email_verified"]
            )
            await sessions.revoke_all(account, connection=connection)
            await record.delete(using_db=connection)
        return account

    async def create_account(self, account: AccountRecord, password: str) -> None:
        """Persist a newly provisioned account and its initial password together."""
        await self._require_migrated()
        account.password_hash = await self._passwords.hash(password)
        account.must_change_password = True
        await account.save()

    async def create_signup_account(self, account: AccountRecord, password: str) -> None:
        """Persist a self-registered account without granting privileges."""
        await self._require_migrated()
        account.grants = []
        account.email_verified = False
        account.must_change_password = False
        account.password_hash = await self._passwords.hash(password)
        await account.save()

    async def reset_password(
        self, account: AccountRecord, password: str, *, sessions: Any, preserve_token_id: UUID | None = None
    ) -> None:
        """Replace a managed password and revoke sessions when supplied."""
        await self._require_migrated()
        new_hash = await self._passwords.hash(password)
        async with in_transaction() as connection:
            current = await AccountRecord.including_inactive().using_db(connection).get(id=account.id)
            current.password_hash = new_hash
            current.must_change_password = True
            await current.save(using_db=connection, update_fields=["password_hash", "must_change_password"])
            await sessions.revoke_all(
                current, connection=connection, preserve_token_id=preserve_token_id, notify_preserved=True
            )
        account.password_hash = current.password_hash
        account.must_change_password = True

    async def verify_password(self, account: AccountRecord | None, password: str) -> bool:
        """Verify an active account password against its fixed Argon2id policy."""
        await self._require_migrated()
        if account is None or account.password_hash is None:
            await self._passwords.verify_unknown(password)
            return False
        if not account.is_active:
            await self._passwords.verify_unknown(password)
            return False
        if not await self._passwords.verify(account.password_hash, password):
            return False
        current_account = await AccountRecord.get_or_none(id=account.id)
        return (
            current_account is not None
            and current_account.is_active
            and current_account.password_hash == account.password_hash
        )

    async def _cleanup_failed_initialisation(self, created_database_key: bool) -> None:
        """Close partial state and remove a key created by this failed invocation."""
        try:
            if self._started:
                await self.aclose()
            else:
                await self._passwords.aclose()
        finally:
            self._started = False
            self._migrated = False
            self._initialised_here = False
            self._database_key = None
            for database_path in self._database_files:
                if await database_path.exists():
                    await database_path.unlink()
            if created_database_key:
                await self._secrets.delete(await self._database_key_reference())

    async def _create_database_key(self, key: bytes) -> bool:
        """Create a key to completion and report whether the caller cancelled."""
        creation = asyncio.create_task(
            self._secrets.create(await self._database_key_reference(), base64.b64encode(key).decode("ascii"))
        )
        cancelled = False
        while not creation.done():
            try:
                await asyncio.shield(creation)
            except asyncio.CancelledError:
                cancelled = True
        await creation
        return cancelled

    async def _resolve_database_key(self) -> bytes:
        encoded_key = await self._secrets.resolve(await self._database_key_reference())
        try:
            key = base64.b64decode(encoded_key, validate=True)
        except ValueError as error:
            raise AccountStoreError("Stored database key is invalid") from error
        if len(key) != 32:
            raise AccountStoreError("Stored database key is invalid")
        return key

    async def _require_started(self) -> None:
        if not self._started:
            raise AccountStoreError("Account store is not started")

    async def _require_migrated(self) -> None:
        await self._require_started()
        if not self._migrated:
            raise AccountStoreError("Account store migration is required")

    async def _has_user_migrations(self) -> bool:
        """Report whether the deploying user has supplied a native migration."""
        migrations_path = AsyncPath(__file__).parent / "migrations"
        async for path in migrations_path.iterdir():
            if path.suffix == ".py" and path.name != "__init__.py" and not path.name.startswith("_"):
                return True
        return False

    @property
    def _database_path(self) -> AsyncPath:
        """Return the configured encrypted database path."""
        return self._config_dir / f"{self._secrets.namespace}.sqlite3"

    @property
    def _database_files(self) -> tuple[AsyncPath, AsyncPath, AsyncPath]:
        """Return the database file and SQLite write-ahead-log sidecars."""
        database_path = self._database_path
        return database_path, AsyncPath(f"{database_path}-wal"), AsyncPath(f"{database_path}-shm")

    async def _database_key_reference(self) -> SecretReference:
        """Return this store's distinct platform-secret reference."""
        return await database_key_reference(self._config_dir, self._secrets.namespace)

    def _tortoise_config(self) -> dict[str, Any]:
        key = self._database_key
        if key is None:
            raise AccountStoreError("Account store database key is unavailable")
        return {
            "use_tz": True,
            "timezone": "UTC",
            "connections": {
                "default": {
                    "engine": "tortoise_sqlcipher.sqlite_sqlcipher",
                    "credentials": {
                        "file_path": str(self._database_path),
                        "encryption_key": key,
                    },
                }
            },
            "apps": {
                "accounts": {
                    "models": ["auth_guide.accounts.models"],
                    "migrations": "auth_guide.accounts.migrations",
                }
            },
        }
