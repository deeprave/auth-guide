"""Account email verification issuance and confirmation."""

import asyncio
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from hashlib import sha256
from itertools import count
from typing import Literal, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID, uuid4

from tortoise.transactions import in_transaction

from auth_guide.accounts.models import AccountRecord, EmailVerificationRecord
from auth_guide.email_delivery import EmailDeliveryError
from auth_guide.email_templates import EmailRenderer


class Delivery(Protocol):
    @property
    def sender(self) -> str: ...

    async def send(self, message: EmailMessage, recipients: list[str]) -> None: ...


class EmailRendering(Protocol):
    async def render(
        self, kind: str, sender: str, recipient: str, *, name: str = "", url: str = ""
    ) -> EmailMessage: ...


class InactiveVerificationAccountError(Exception):
    """Verification cannot be issued to an inactive account."""


@dataclass(frozen=True, slots=True, repr=False)
class PreparedVerification:
    recipient: str
    name: str
    url: str
    purpose: Literal["email_verification", "password_recovery"]


class EmailVerificationService:
    """Issue one-time email verification links for trusted internal callers."""

    def __init__(
        self,
        delivery: Delivery | None,
        public_url: str | None,
        recovery_url: str | None = None,
        renderer: EmailRendering | None = None,
    ):
        self.delivery = delivery
        self.public_url = public_url
        self.recovery_url = recovery_url
        self.renderer = renderer
        self._requests = count()
        self._latest_issued: dict[UUID, int] = {}
        self._issuance_lock = asyncio.Lock()

    def reserve_request(self) -> int:
        """Assign an order before asynchronous request processing starts."""
        return next(self._requests)

    async def prepare_issue(
        self,
        account: AccountRecord,
        *,
        purpose: Literal["email_verification", "password_recovery"] = "email_verification",
        request_order: int | None = None,
    ) -> PreparedVerification | None:
        """Replace the outstanding code in request order, before email hand-off."""
        order = self.reserve_request() if request_order is None else request_order
        nonce = secrets.token_urlsafe(32)
        verifier = sha256(nonce.encode("utf-8")).hexdigest()
        async with self._issuance_lock:
            if order < self._latest_issued.get(account.id, -1):
                return None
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
                    expires_at=datetime.now(timezone.utc) + timedelta(minutes=60),
                    using_db=connection,
                )
            self._latest_issued[current.id] = order
        target_url = self.public_url if purpose == "email_verification" else self.recovery_url
        if self.delivery is None or target_url is None:
            raise EmailDeliveryError("Email verification delivery is unavailable")
        parts = urlsplit(target_url)
        query = urlencode([*parse_qsl(parts.query, keep_blank_values=True), ("nonce", nonce)])
        link = urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))
        return PreparedVerification(current.email, current.full_name or "", link, purpose)

    async def send_prepared(self, prepared: PreparedVerification) -> None:
        if self.delivery is None:
            raise EmailDeliveryError("Email verification delivery is unavailable")
        kind = "verification" if prepared.purpose == "email_verification" else "recovery"
        if self.renderer is None:
            async with EmailRenderer() as renderer:
                message = await renderer.render(
                    kind, self.delivery.sender, prepared.recipient, name=prepared.name, url=prepared.url
                )
        else:
            message = await self.renderer.render(
                kind, self.delivery.sender, prepared.recipient, name=prepared.name, url=prepared.url
            )
        await self.delivery.send(message, [prepared.recipient])

    async def issue(
        self,
        account: AccountRecord,
        *,
        purpose: Literal["email_verification", "password_recovery"] = "email_verification",
        request_order: int | None = None,
    ) -> None:
        prepared = await self.prepare_issue(account, purpose=purpose, request_order=request_order)
        if prepared is not None:
            await self.send_prepared(prepared)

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
