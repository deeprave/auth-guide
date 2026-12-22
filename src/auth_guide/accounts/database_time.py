"""Database-clock expressions for browser session expiry."""

from datetime import datetime, timedelta

from tortoise.backends.base.client import BaseDBAsyncClient


async def browser_expiry(connection: BaseDBAsyncClient, lifetime: timedelta) -> datetime:
    """Calculate a UTC expiry from the database clock and configured lifetime."""
    rows = await connection.execute_query_dict(
        "SELECT strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now', printf('%+.6f seconds', ?)) AS expiry",
        [lifetime.total_seconds()],
    )
    return datetime.fromisoformat(rows[0]["expiry"])


async def browser_session_unexpired(connection: BaseDBAsyncClient, session_id: str) -> bool:
    """Check a session deadline using the database's current time."""
    rows = await connection.execute_query_dict(
        "SELECT 1 FROM sessions WHERE id = ? AND revoked = 0 AND julianday(access_expires_at) > julianday('now')",
        [session_id],
    )
    return bool(rows)
