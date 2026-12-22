"""Opaque account access-token generation and verification."""

import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256

from tortoise.transactions import in_transaction

from auth_guide.accounts.database_time import browser_session_unexpired
from auth_guide.accounts.models import AccountTokenRecord, SessionRecord


@dataclass(frozen=True)
class NewAccountToken:
    """A raw token available only while its issuing operation completes."""

    raw_value: str
    verifier: str


async def generate_account_token() -> NewAccountToken:
    """Generate one opaque 256-bit account token and its stored verifier."""
    raw_value = f"agt_{secrets.token_urlsafe(32)}"
    return NewAccountToken(raw_value=raw_value, verifier=hash_account_token(raw_value))


async def verify_account_token(raw_value: str, verifier: str) -> bool:
    """Compare a presented raw token with its persisted verifier."""
    return secrets.compare_digest(hash_account_token(raw_value), verifier)


async def resolve_account_token(raw_value: str) -> AccountTokenRecord | None:
    """Resolve a presented bearer to its active account token, if any."""
    if not raw_value.startswith("agt_"):
        return None
    token = await AccountTokenRecord.all().select_related("account").get_or_none(verifier=hash_account_token(raw_value))
    if token is None or not token.account.is_active:
        return None
    if token.session_bound:
        async with in_transaction() as connection:
            session = (
                await SessionRecord.filter(account_token_id=token.id, account_id=token.account.id, revoked=False)
                .using_db(connection)
                .first()
            )
            if session is None:
                return None
            if session.browser_api_token is not None:
                if not await browser_session_unexpired(connection, str(session.id)):
                    return None
            elif session.access_expires_at <= datetime.now(timezone.utc):
                return None
        token.scopes = list(token.account.grants)
    return token


def hash_account_token(raw_value: str) -> str:
    """Return the SHA-256 verifier for a raw account token."""
    return sha256(raw_value.encode("utf-8")).hexdigest()
