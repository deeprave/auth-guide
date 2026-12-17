"""Internal, account-bound session issuance and lifecycle."""

import asyncio
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import UUID, uuid4

from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.expressions import Q
from tortoise.transactions import in_transaction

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


class SessionService:
    """Manage sessions for already authenticated accounts."""

    def __init__(
        self, access_lifetime: timedelta = timedelta(hours=24), refresh_lifetime: timedelta = timedelta(hours=36)
    ):
        if access_lifetime <= timedelta(0) or refresh_lifetime <= timedelta(0):
            raise ValueError("Session lifetimes must be positive")
        self.access_lifetime = access_lifetime
        self.refresh_lifetime = refresh_lifetime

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
            session.id, access, refresh, token.raw_value, session.access_expires_at, session.refresh_expires_at
        )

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
                    await session.save(using_db=connection, update_fields=["revoked"])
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
                        session.refresh_expires_at,
                    )
        return result

    async def revoke(self, session: SessionRecord) -> None:
        async with in_transaction() as connection:
            current = await SessionRecord.filter(id=session.id).using_db(connection).first()
            if current is None:
                return
            current.revoked = True
            await current.save(using_db=connection, update_fields=["revoked"])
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
            await session.save(using_db=connection, update_fields=["revoked"])
            await SessionNotificationRecord.filter(session_id=session.id).using_db(connection).delete()
            if session.account_token_id:
                await AccountTokenRecord.filter(id=session.account_token_id).using_db(connection).delete()

    async def take_notifications(self, session: SessionRecord) -> list[dict[str, str]]:
        """Hand off pending notifications for the live session once."""
        async with in_transaction() as connection:
            current = await SessionRecord.filter(id=session.id, revoked=False).using_db(connection).first()
            if current is None:
                return []
            records = (
                await SessionNotificationRecord.filter(session_id=current.id)
                .using_db(connection)
                .order_by("created_at")
            )
            result = [{"type": record.kind} for record in records]
            await SessionNotificationRecord.filter(session_id=current.id).using_db(connection).delete()
            return result

    async def cleanup(self) -> None:
        now = datetime.now(timezone.utc)
        async with in_transaction() as connection:
            expired = await SessionRecord.filter(
                Q(revoked=True) | (Q(refresh_expires_at__lte=now) & Q(access_expires_at__lte=now))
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
