"""Account email verification issuance and confirmation."""

import asyncio
import logging
import secrets
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from hashlib import sha256
from typing import Literal, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from tortoise.transactions import in_transaction

from auth_guide.accounts.models import AccountRecord, EmailVerificationRecord
from auth_guide.email_delivery import EmailDeliveryError


class Delivery(Protocol):
    @property
    def sender(self) -> str: ...

    async def send(self, message: EmailMessage, recipients: list[str]) -> None: ...


class InactiveVerificationAccountError(Exception):
    """Verification cannot be issued to an inactive account."""


class EmailVerificationService:
    """Issue one-time email verification links for trusted internal callers."""

    def __init__(self, delivery: Delivery | None, public_url: str | None, recovery_url: str | None = None):
        self.delivery = delivery
        self.public_url = public_url
        self.recovery_url = recovery_url

    async def issue(
        self,
        account: AccountRecord,
        *,
        purpose: Literal["email_verification", "password_recovery"] = "email_verification",
    ) -> None:
        nonce = secrets.token_urlsafe(32)
        verifier = sha256(nonce.encode("utf-8")).hexdigest()
        async with in_transaction() as connection:
            current = await AccountRecord.including_inactive().using_db(connection).get(id=account.id)
            if not current.is_active:
                raise InactiveVerificationAccountError
            await EmailVerificationRecord.filter(account_id=current.id).using_db(connection).delete()
            await EmailVerificationRecord.create(
                id=uuid4(),
                account=current,
                email=current.email,
                verifier=verifier,
                purpose=purpose,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
                using_db=connection,
            )
        target_url = self.public_url if purpose == "email_verification" else self.recovery_url
        if self.delivery is None or target_url is None:
            raise EmailDeliveryError("Email verification delivery is unavailable")
        parts = urlsplit(target_url)
        query = urlencode([*parse_qsl(parts.query, keep_blank_values=True), ("nonce", nonce)])
        link = urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))
        message = EmailMessage()
        message["From"] = self.delivery.sender
        message["To"] = current.email
        action = "verify your email address" if purpose == "email_verification" else "recover your password"
        message["Subject"] = "Verify your email address" if purpose == "email_verification" else "Recover your password"
        message.set_content(f"Follow this link to {action}:\n\n{link}\n")
        await self.delivery.send(message, [current.email])

    async def confirm(self, account: AccountRecord, nonce: str) -> bool:
        """Consume a current nonce belonging to the trusted caller's account."""
        verifier = sha256(nonce.encode("utf-8")).hexdigest()
        async with in_transaction() as connection:
            record = (
                await EmailVerificationRecord.filter(
                    verifier=verifier, account_id=account.id, purpose="email_verification"
                )
                .using_db(connection)
                .first()
            )
            if record is None or record.expires_at <= datetime.now(timezone.utc):
                return False
            current = await AccountRecord.including_inactive().using_db(connection).filter(id=record.account_id).first()
            if current is None or current.email != record.email:
                return False
            current.email_verified = True
            await current.save(using_db=connection, update_fields=["email_verified"])
            await record.delete(using_db=connection)
            return True

    async def cleanup(self) -> None:
        """Remove expired verification records."""
        await EmailVerificationRecord.filter(expires_at__lte=datetime.now(timezone.utc)).delete()

    async def run_cleanup(self, interval_seconds: float = 900) -> None:
        """Run cleanup until the owning provider generation shuts down."""
        while True:
            try:
                await self.cleanup()
            except Exception:
                logging.getLogger(__name__).error("Email verification cleanup failed; will retry")
            await asyncio.sleep(interval_seconds)
