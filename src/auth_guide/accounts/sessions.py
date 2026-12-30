"""Internal, account-bound session issuance and lifecycle."""

import asyncio
import logging
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import UUID, uuid4

from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from auth_guide.accounts.database_time import browser_expiry, browser_session_unexpired
from auth_guide.accounts.models import (
    AccountRecord,
    AccountTokenRecord,
    SessionNotificationRecord,
    SessionRecord,
    UsedRefreshRecord,
)
from auth_guide.accounts.tokens import generate_account_token


def _verifier(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


def _credential(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(32)


@dataclass(frozen=True, slots=True)
class SessionCredentials:
    session_id: UUID
    access_token: str
    refresh_token: str
    account_token: str
    access_expires_at: datetime
    refresh_expires_at: datetime


@dataclass(frozen=True, slots=True)
class BrowserSessionCredentials:
    session_id: UUID
    access_token: str = field(repr=False)
    account_token: str = field(repr=False)
    access_expires_at: datetime


class SessionService:
    """Manage sessions for already authenticated accounts."""

    def __init__(
        self,
        access_lifetime: timedelta = timedelta(hours=24),
        refresh_lifetime: timedelta = timedelta(hours=36),
        browser_idle_lifetime: timedelta = timedelta(minutes=30),
    ):
        if access_lifetime <= timedelta(0) or refresh_lifetime <= timedelta(0) or browser_idle_lifetime <= timedelta(0):
            raise ValueError("Session lifetimes must be positive")
        self.access_lifetime = access_lifetime
        self.refresh_lifetime = refresh_lifetime
        self.browser_idle_lifetime = browser_idle_lifetime

    async def create(self, account: AccountRecord, *, authenticated_login: bool = False) -> SessionCredentials:
        authenticated_account = account
        access, refresh = _credential("ags_"), _credential("agr_")
        token = await generate_account_token()
        now = datetime.now(timezone.utc)
        async with in_transaction() as connection:
            account = await AccountRecord.including_inactive().using_db(connection).get(id=authenticated_account.id)
            if not account.is_active or (
                authenticated_login
                and (
                    not account.email_verified
                    or account.email != authenticated_account.email
                    or account.password_hash != authenticated_account.password_hash
                )
            ):
                raise ValueError("Account is no longer eligible")
            account_token = await AccountTokenRecord.create(
                id=uuid4(),
                account=account,
                label="session",
                session_bound=True,
                verifier=token.verifier,
                scopes=list(account.grants),
                using_db=connection,
            )
            session = await SessionRecord.create(
                id=uuid4(),
                account=account,
                account_token=account_token,
                access_verifier=_verifier(access),
                refresh_verifier=_verifier(refresh),
                access_expires_at=now + self.access_lifetime,
                refresh_expires_at=now + self.refresh_lifetime,
                using_db=connection,
            )
        return SessionCredentials(
            session.id, access, refresh, token.raw_value, session.access_expires_at, now + self.refresh_lifetime
        )

    async def create_browser(
        self, account: AccountRecord, *, authenticated_login: bool = False
    ) -> BrowserSessionCredentials:
        authenticated_account = account
        access = _credential("ags_")
        token = await generate_account_token()
        async with in_transaction() as connection:
            account = await AccountRecord.including_inactive().using_db(connection).get(id=authenticated_account.id)
            if not account.is_active or (
                authenticated_login
                and (
                    not account.email_verified
                    or account.email != authenticated_account.email
                    or account.password_hash != authenticated_account.password_hash
                )
            ):
                raise ValueError("Account is no longer eligible")
            account_token = await AccountTokenRecord.create(
                id=uuid4(),
                account=account,
                label="session",
                session_bound=True,
                verifier=token.verifier,
                scopes=list(account.grants),
                using_db=connection,
            )
            session = await SessionRecord.create(
                id=uuid4(),
                account=account,
                account_token=account_token,
                access_verifier=_verifier(access),
                browser_api_token=token.raw_value,
                access_expires_at=await browser_expiry(connection, self.browser_idle_lifetime),
                using_db=connection,
            )
        return BrowserSessionCredentials(session.id, access, token.raw_value, session.access_expires_at)

    async def resolve_browser(self, credential: str, *, renew: bool = True) -> SessionRecord | None:
        """Resolve an active browser session, optionally renewing its expiry."""
        if not credential.startswith("ags_"):
            return None
        async with in_transaction() as connection:
            session = (
                await SessionRecord.filter(access_verifier=_verifier(credential), revoked=False)
                .using_db(connection)
                .select_related("account", "account_token")
                .first()
            )
            if (
                session is None
                or session.browser_api_token is None
                or session.account_token is None
                or not session.account.is_active
            ):
                return None
            if not renew:
                return session if await browser_session_unexpired(connection, str(session.id)) else None
            changed, _ = await connection.execute_query(
                "UPDATE sessions SET access_expires_at = "
                "strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now', printf('%+.6f seconds', ?)) "
                "WHERE id = ? AND revoked = 0 AND account_token_id = ? "
                "AND browser_api_token IS NOT NULL AND julianday(access_expires_at) > julianday('now')",
                [self.browser_idle_lifetime.total_seconds(), str(session.id), str(session.account_token_id)],
            )
            if not changed:
                return None
            await session.refresh_from_db(using_db=connection, fields=["access_expires_at"])
            return session

    async def resolve_access(self, credential: str) -> SessionRecord | None:
        if not credential.startswith("ags_"):
            return None
        session = (
            await SessionRecord.filter(access_verifier=_verifier(credential), revoked=False)
            .select_related("account", "account_token")
            .first()
        )
        if (
            session is None
            or session.account_token is None
            or session.access_expires_at <= datetime.now(timezone.utc)
            or not session.account.is_active
        ):
            return None
        return session

    async def refresh(self, credential: str) -> SessionCredentials | None:
        if not credential.startswith("agr_"):
            return None
        verifier = _verifier(credential)
        now = datetime.now(timezone.utc)
        result = None
        async with in_transaction() as connection:
            used = await UsedRefreshRecord.filter(verifier=verifier).using_db(connection).first()
            if used is not None:
                session = await SessionRecord.filter(id=used.session_id).using_db(connection).first()
                if session is not None:
                    session.revoked = True
                    session.data = {}
                    await session.save(using_db=connection, update_fields=["revoked", "data"])
                    await SessionNotificationRecord.filter(session_id=session.id).using_db(connection).delete()
                    if session.account_token_id:
                        await AccountTokenRecord.filter(id=session.account_token_id).using_db(connection).delete()
            else:
                session = (
                    await SessionRecord.filter(refresh_verifier=verifier, revoked=False)
                    .using_db(connection)
                    .select_related("account", "account_token")
                    .first()
                )
                if (
                    session is not None
                    and session.refresh_expires_at is not None
                    and session.refresh_expires_at > now
                    and session.account.is_active
                    and session.account_token is not None
                ):
                    access, refresh = _credential("ags_"), _credential("agr_")
                    token = await generate_account_token()
                    old_token = session.account_token
                    await UsedRefreshRecord.create(id=uuid4(), session=session, verifier=verifier, using_db=connection)
                    new_token = await AccountTokenRecord.create(
                        id=uuid4(),
                        account=session.account,
                        label="session",
                        session_bound=True,
                        verifier=token.verifier,
                        scopes=list(session.account.grants),
                        using_db=connection,
                    )
                    session.access_verifier = _verifier(access)
                    session.refresh_verifier = _verifier(refresh)
                    session.access_expires_at = now + self.access_lifetime
                    session.refresh_expires_at = now + self.refresh_lifetime
                    session.account_token_id = new_token.id
                    await session.save(
                        using_db=connection,
                        update_fields=[
                            "access_verifier",
                            "refresh_verifier",
                            "access_expires_at",
                            "refresh_expires_at",
                            "account_token_id",
                        ],
                    )
                    await old_token.delete(using_db=connection)
                    result = SessionCredentials(
                        session.id,
                        access,
                        refresh,
                        token.raw_value,
                        session.access_expires_at,
                        now + self.refresh_lifetime,
                    )
        return result

    async def revoke(self, session: SessionRecord) -> None:
        async with in_transaction() as connection:
            current = await SessionRecord.filter(id=session.id).using_db(connection).first()
            if current is None:
                return
            current.revoked = True
            current.browser_api_token = None
            current.data = {}
            await current.save(using_db=connection, update_fields=["revoked", "browser_api_token", "data"])
            await SessionNotificationRecord.filter(session_id=current.id).using_db(connection).delete()
            if current.account_token_id:
                await AccountTokenRecord.filter(id=current.account_token_id).using_db(connection).delete()

    async def revoke_all(
        self,
        account: AccountRecord,
        *,
        connection: BaseDBAsyncClient | None = None,
        preserve_token_id: UUID | None = None,
        notify_preserved: bool = False,
    ) -> None:
        """Revoke an account's sessions and their linked account tokens."""
        if connection is None:
            async with in_transaction() as transaction:
                await self.revoke_all(
                    account,
                    connection=transaction,
                    preserve_token_id=preserve_token_id,
                    notify_preserved=notify_preserved,
                )
            return
        sessions = await SessionRecord.filter(account_id=account.id).using_db(connection)
        for session in sessions:
            if preserve_token_id is not None and session.account_token_id == preserve_token_id and not session.revoked:
                if notify_preserved:
                    await SessionNotificationRecord.create(
                        session=session, kind="password_changed", using_db=connection
                    )
                continue
            session.revoked = True
            session.browser_api_token = None
            session.data = {}
            await session.save(using_db=connection, update_fields=["revoked", "browser_api_token", "data"])
            await SessionNotificationRecord.filter(session_id=session.id).using_db(connection).delete()
            if session.account_token_id:
                await AccountTokenRecord.filter(id=session.account_token_id).using_db(connection).delete()

    async def list_notifications(self, session: SessionRecord) -> list[dict[str, str]]:
        """List pending notifications without consuming them."""
        async with in_transaction() as connection:
            current = await SessionRecord.filter(id=session.id, revoked=False).using_db(connection).first()
            if current is None:
                return []
            records = (
                await SessionNotificationRecord.filter(session_id=current.id)
                .using_db(connection)
                .order_by("created_at")
            )
            return [{"id": str(record.id), "type": record.kind} for record in records]

    async def acknowledge_notifications(self, session: SessionRecord, notification_ids: list[UUID]) -> None:
        """Delete only acknowledged notifications owned by the live session."""
        async with in_transaction() as connection:
            current = await SessionRecord.filter(id=session.id, revoked=False).using_db(connection).first()
            if current is not None:
                await (
                    SessionNotificationRecord.filter(session_id=current.id, id__in=notification_ids)
                    .using_db(connection)
                    .delete()
                )

    async def cleanup(self) -> None:
        now = datetime.now(timezone.utc)
        async with in_transaction() as connection:
            browser_expired = await connection.execute_query_dict(
                "SELECT id FROM sessions WHERE browser_api_token IS NOT NULL "
                "AND julianday(access_expires_at) <= julianday('now')"
            )
            expired = await SessionRecord.filter(
                Q(revoked=True)
                | (Q(refresh_expires_at__lte=now) & Q(access_expires_at__lte=now))
                | Q(id__in=[row["id"] for row in browser_expired])
            ).using_db(connection)
            for session in expired:
                if session.account_token_id:
                    await AccountTokenRecord.filter(id=session.account_token_id).using_db(connection).delete()
                await session.delete(using_db=connection)

    async def run_cleanup(self, interval_seconds: float = 900) -> None:
        while True:
            try:
                await self.cleanup()
            except Exception:
                logging.getLogger(__name__).error("Session cleanup failed; will retry")
            await asyncio.sleep(interval_seconds)
