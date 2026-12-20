"""Behaviour tests for provider session lifecycle."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from tortoise import Tortoise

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
async def test_session_record_preserves_account_and_verifiers():
    from auth_guide.accounts.models import SessionRecord

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    now = datetime.now(timezone.utc)
    session = await SessionRecord.create(
        id=uuid4(),
        account=account,
        access_verifier="a" * 64,
        refresh_verifier="b" * 64,
        access_expires_at=now + timedelta(hours=24),
        refresh_expires_at=now + timedelta(hours=36),
    )
    stored = await SessionRecord.get(id=session.id).select_related("account")
    assert stored.account.id == account.id
    assert stored.access_verifier == "a" * 64
    assert stored.refresh_verifier == "b" * 64
    assert not hasattr(stored, "access_token")


@pytest.mark.anyio
async def test_internal_issuance_links_distinct_credentials_to_account():
    from auth_guide.accounts.models import AccountTokenRecord, Grant, SessionRecord
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(
        id=uuid4(), email="member@example.com", grants=[Grant.ACCOUNTS_READ], password_hash=PASSWORD_HASH
    )
    issued = await SessionService().create(account)
    session = await SessionRecord.get(id=issued.session_id).select_related("account_token")
    assert len({issued.access_token, issued.refresh_token, issued.account_token}) == 3
    assert session.account_id == account.id
    assert session.account_token is not None
    assert session.account_token.session_bound
    assert session.account_token.scopes == [Grant.ACCOUNTS_READ]
    assert issued.access_token not in str(session.access_verifier)
    assert issued.refresh_token not in str(session.refresh_verifier)
    assert issued.account_token not in (await AccountTokenRecord.get(id=session.account_token_id)).verifier


@pytest.mark.anyio
async def test_issuance_rejects_inactive_accounts_and_rolls_back_failure(monkeypatch):
    from auth_guide.accounts.models import AccountTokenRecord, SessionRecord
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    account.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await account.save(update_fields=["expires_at"])
    with pytest.raises(ValueError):
        await SessionService().create(account)
    account.expires_at = None
    await account.save(update_fields=["expires_at"])

    async def fail(*args, **kwargs):
        raise RuntimeError("storage failed")

    monkeypatch.setattr(SessionRecord, "create", fail)
    with pytest.raises(RuntimeError):
        await SessionService().create(account)
    assert await AccountTokenRecord.all().count() == 0


@pytest.mark.anyio
async def test_session_bound_account_token_fails_closed():
    from auth_guide.accounts.models import SessionRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    issued = await SessionService().create(account)
    assert await resolve_account_token(issued.account_token) is not None
    session = await SessionRecord.get(id=issued.session_id)
    session.access_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await session.save(update_fields=["access_expires_at"])
    assert await resolve_account_token(issued.account_token) is None
    await session.delete()
    assert await resolve_account_token(issued.account_token) is None


@pytest.mark.anyio
async def test_access_token_resolves_only_live_session():
    from auth_guide.accounts.models import SessionRecord
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    issued = await service.create(account)
    resolved = await service.resolve_access(issued.access_token)
    assert resolved is not None and resolved.id == issued.session_id
    assert await service.resolve_access(issued.refresh_token) is None
    session = await SessionRecord.get(id=issued.session_id)
    session.revoked = True
    await session.save(update_fields=["revoked"])
    assert await service.resolve_access(issued.access_token) is None


@pytest.mark.anyio
async def test_refresh_rotates_and_reuse_revokes_entire_session():
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    first = await service.create(account)
    second = await service.refresh(first.refresh_token)
    assert second is not None and second.session_id == first.session_id
    assert await resolve_account_token(first.account_token) is None
    assert await resolve_account_token(second.account_token) is not None
    assert await service.refresh(first.refresh_token) is None
    assert await service.resolve_access(second.access_token) is None
    assert await resolve_account_token(second.account_token) is None
    assert await service.refresh(second.refresh_token) is None


@pytest.mark.anyio
async def test_concurrent_refresh_reuse_revokes_successor():
    import asyncio

    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    first = await service.create(account)
    results = await asyncio.gather(service.refresh(first.refresh_token), service.refresh(first.refresh_token))
    successes = [result for result in results if result is not None]
    assert len(successes) == 1
    assert await service.resolve_access(successes[0].access_token) is None


@pytest.mark.anyio
async def test_expired_refresh_is_rejected():
    from auth_guide.accounts.models import SessionRecord
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    first = await service.create(account)
    session = await SessionRecord.get(id=first.session_id)
    session.refresh_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await session.save(update_fields=["refresh_expires_at"])
    assert await service.refresh(first.refresh_token) is None


@pytest.mark.anyio
async def test_refresh_failure_rolls_back_previous_credentials(monkeypatch):
    from auth_guide.accounts.models import AccountTokenRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    first = await service.create(account)

    async def fail(*args, **kwargs):
        raise RuntimeError("storage failed")

    with monkeypatch.context() as patch:
        patch.setattr(AccountTokenRecord, "create", fail)
        with pytest.raises(RuntimeError):
            await service.refresh(first.refresh_token)
    assert await resolve_account_token(first.account_token) is not None
    assert await service.refresh(first.refresh_token) is not None


@pytest.mark.anyio
async def test_session_http_inspection_refresh_and_logout():
    import httpx

    from auth_guide.accounts.sessions import SessionService
    from auth_guide.management_api import create_management_application

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    first = await SessionService().create(account)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_management_application()), base_url="https://example.test"
    ) as client:
        inspected = await client.get("/api/v1/sessions/me", headers={"Authorization": f"Bearer {first.access_token}"})
        assert inspected.status_code == 200
        assert inspected.json()["account_id"] == str(account.id)
        assert (
            await client.get("/api/v1/sessions/me", headers={"Authorization": f"Bearer {first.refresh_token}"})
        ).status_code == 401
        rotated = await client.post("/api/v1/sessions/refresh", json={"refresh_token": first.refresh_token})
        assert rotated.status_code == 200
        assert rotated.headers["cache-control"] == "no-store"
        second = rotated.json()
        assert (
            await client.delete("/api/v1/sessions/me", headers={"Authorization": f"Bearer {second['access_token']}"})
        ).status_code == 204
        assert (
            await client.post("/api/v1/sessions/refresh", json={"refresh_token": second["refresh_token"]})
        ).status_code == 401
        assert (
            await client.get("/api/v1/accounts/me", headers={"Authorization": f"Bearer {second['account_token']}"})
        ).status_code == 401
        assert (await client.post("/api/v1/sessions")).status_code in (404, 405)


@pytest.mark.anyio
async def test_cleanup_retains_refreshable_sessions_and_removes_expired():
    from auth_guide.accounts.models import AccountTokenRecord, SessionRecord
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    refreshable = await service.create(account)
    expired = await service.create(account)
    one = await SessionRecord.get(id=refreshable.session_id)
    one.access_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await one.save(update_fields=["access_expires_at"])
    two = await SessionRecord.get(id=expired.session_id)
    expired_token_id = two.account_token_id
    two.refresh_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    two.access_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await two.save(update_fields=["refresh_expires_at", "access_expires_at"])
    await service.cleanup()
    assert await SessionRecord.filter(id=refreshable.session_id).exists()
    assert not await SessionRecord.filter(id=expired.session_id).exists()
    assert not await AccountTokenRecord.filter(id=expired_token_id).exists()


@pytest.mark.anyio
async def test_cleanup_worker_retries_and_stops_cleanly(monkeypatch):
    import asyncio

    from auth_guide.accounts.sessions import SessionService

    service = SessionService()
    calls = 0
    complete = asyncio.Event()

    async def cleanup():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("sensitive details")
        complete.set()

    monkeypatch.setattr(service, "cleanup", cleanup)
    task = asyncio.create_task(service.run_cleanup(0.001))
    try:
        await asyncio.wait_for(complete.wait(), 1)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert calls >= 2


@pytest.mark.anyio
async def test_session_permissions_follow_current_account_grants():
    import httpx

    from auth_guide.accounts.models import Grant
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.management_api import create_management_application

    account = await AccountRecord.create(
        id=uuid4(),
        email="member@example.com",
        grants=[Grant.ACCOUNTS_READ, Grant.ACCOUNTS_MANAGE],
        password_hash=PASSWORD_HASH,
    )
    issued = await SessionService().create(account)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_management_application()), base_url="https://example.test"
    ) as client:
        headers = {"Authorization": f"Bearer {issued.access_token}"}
        response = await client.get("/api/v1/sessions/me", headers=headers)
        assert set(response.json()["grants"]) == {Grant.ACCOUNTS_READ, Grant.ACCOUNTS_MANAGE}
        account.grants = []
        await account.save(update_fields=["grants"])
        response = await client.get("/api/v1/sessions/me", headers=headers)
        assert response.json()["grants"] == []
        denied = await client.get("/api/v1/accounts", headers={"Authorization": f"Bearer {issued.account_token}"})
        assert denied.status_code == 403
        account.grants = [Grant.ACCOUNTS_READ]
        await account.save(update_fields=["grants"])
        response = await client.get("/api/v1/sessions/me", headers=headers)
        assert response.json()["grants"] == [Grant.ACCOUNTS_READ]
        allowed = await client.get("/api/v1/accounts", headers={"Authorization": f"Bearer {issued.account_token}"})
        assert allowed.status_code == 200
        assert [item["id"] for item in allowed.json()] == [str(account.id)]
        rotated = await SessionService().refresh(issued.refresh_token)
        assert rotated is not None
        from auth_guide.accounts.tokens import resolve_account_token

        token = await resolve_account_token(rotated.account_token)
        assert token is not None and token.scopes == [Grant.ACCOUNTS_READ]


@pytest.mark.anyio
async def test_cleanup_preserves_access_when_shorter_refresh_has_expired():
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService(access_lifetime=timedelta(hours=24), refresh_lifetime=timedelta(microseconds=1))
    issued = await service.create(account)
    await service.cleanup()
    assert await resolve_account_token(issued.account_token) is not None
    assert await service.refresh(issued.refresh_token) is None


@pytest.mark.anyio
async def test_session_replay_does_not_revoke_independent_account_token():
    from auth_guide.accounts.models import AccountTokenRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import generate_account_token, resolve_account_token

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    independent = await generate_account_token()
    await AccountTokenRecord.create(
        id=uuid4(), account=account, label="personal", verifier=independent.verifier, scopes=[]
    )
    service = SessionService()
    first = await service.create(account)
    assert await service.refresh(first.refresh_token) is not None
    assert await service.refresh(first.refresh_token) is None
    assert await resolve_account_token(independent.raw_value) is not None


@pytest.mark.anyio
async def test_raw_credentials_do_not_appear_in_storage_or_failure_logs(caplog):
    from auth_guide.accounts.models import AccountTokenRecord, SessionRecord
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    issued = await service.create(account)
    session = await SessionRecord.get(id=issued.session_id)
    token = await AccountTokenRecord.get(id=session.account_token_id)
    await service.refresh(issued.access_token)
    stored = repr((session.__dict__, token.__dict__))
    for raw in (issued.access_token, issued.refresh_token, issued.account_token):
        assert raw not in stored
        assert raw not in caplog.text


@pytest.mark.anyio
async def test_invalid_refresh_request_does_not_echo_credentials():
    import httpx

    from auth_guide.management_api import create_management_application

    secret = "agr_sensitive_refresh_credential"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_management_application()), base_url="https://example.test"
    ) as client:
        response = await client.post("/api/v1/sessions/refresh", json={"refresh_token": [secret]})
        assert response.status_code == 401
        assert response.json() == {"detail": "Session is invalid"}
        assert secret not in response.text
        combined = await client.post("/api/v1/sessions/refresh", json={"refresh_token": [secret], "extra": True})
        assert combined.status_code == 401
        assert combined.json() == {"detail": "Session is invalid"}
        assert secret not in combined.text
        missing = await client.post("/api/v1/sessions/refresh", json={})
        assert missing.status_code == 422
        extra = await client.post("/api/v1/sessions/refresh", json={"refresh_token": "agr_value", "extra": True})
        assert extra.status_code == 422


@pytest.mark.anyio
async def test_account_expiry_rejects_existing_session_credentials():
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    issued = await service.create(account)
    account.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await account.save(update_fields=["expires_at"])
    assert await service.resolve_access(issued.access_token) is None
    assert await resolve_account_token(issued.account_token) is None
    assert await service.refresh(issued.refresh_token) is None


@pytest.mark.anyio
async def test_cleanup_removes_replay_history_with_expired_session():
    from auth_guide.accounts.models import SessionRecord, UsedRefreshRecord
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(id=uuid4(), email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    issued = await service.create(account)
    assert await service.refresh(issued.refresh_token) is not None
    assert await UsedRefreshRecord.filter(session_id=issued.session_id).exists()
    session = await SessionRecord.get(id=issued.session_id)
    session.access_expires_at = session.refresh_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await session.save(update_fields=["access_expires_at", "refresh_expires_at"])
    await service.cleanup()
    assert not await UsedRefreshRecord.filter(session_id=issued.session_id).exists()


@pytest.mark.anyio
async def test_token_listing_uses_current_grants_for_session_tokens_only():
    import httpx

    from auth_guide.accounts.models import AccountTokenRecord, Grant
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import generate_account_token
    from auth_guide.management_api import create_management_application

    account = await AccountRecord.create(
        id=uuid4(), email="member@example.com", grants=[Grant.ACCOUNTS_READ], password_hash=PASSWORD_HASH
    )
    issued = await SessionService().create(account)
    independent = await generate_account_token()
    await AccountTokenRecord.create(
        id=uuid4(), account=account, label="personal", verifier=independent.verifier, scopes=[Grant.ACCOUNTS_READ]
    )
    account.grants = [Grant.TOKENS_MANAGE]
    await account.save(update_fields=["grants"])
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_management_application()), base_url="https://example.test"
    ) as client:
        response = await client.get("/api/v1/tokens", headers={"Authorization": f"Bearer {issued.account_token}"})
    assert response.status_code == 200
    tokens = {token["label"]: token["scopes"] for token in response.json()}
    assert tokens["session"] == [Grant.TOKENS_MANAGE]
    assert tokens["personal"] == [Grant.ACCOUNTS_READ]


@pytest.mark.anyio
async def test_account_api_exposes_verification_but_does_not_accept_it():
    import httpx

    from auth_guide.accounts.models import AccountTokenRecord, Grant
    from auth_guide.accounts.tokens import generate_account_token
    from auth_guide.management_api import create_management_application

    account = await AccountRecord.create(
        id=uuid4(), email="admin@example.com", grants=[Grant.GUIDE_ADMIN], password_hash=PASSWORD_HASH
    )
    token = await generate_account_token()
    await AccountTokenRecord.create(account=account, label="personal", verifier=token.verifier, scopes=[])
    headers = {"Authorization": f"Bearer {token.raw_value}"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_management_application()), base_url="https://example.test"
    ) as client:
        response = await client.get("/api/v1/accounts/me", headers=headers)
        assert response.status_code == 200 and response.json()["email_verified"] is True
        rejected = await client.patch("/api/v1/accounts/me", headers=headers, json={"email_verified": False})
        assert rejected.status_code == 422
        updated = await client.patch("/api/v1/accounts/me", headers=headers, json={"email": "new@example.com"})
        assert updated.status_code == 200 and updated.json()["email_verified"] is False


@pytest.mark.anyio
async def test_revoke_all_sessions_preserves_independent_tokens():
    from auth_guide.accounts.models import AccountTokenRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import generate_account_token, resolve_account_token

    account = await AccountRecord.create(email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    first = await service.create(account)
    second = await service.create(account)
    independent = await generate_account_token()
    await AccountTokenRecord.create(account=account, label="personal", verifier=independent.verifier, scopes=[])
    await service.revoke_all(account)
    assert await service.resolve_access(first.access_token) is None
    assert await service.refresh(first.refresh_token) is None
    assert await resolve_account_token(second.account_token) is None
    assert await service.refresh(second.refresh_token) is None
    assert await resolve_account_token(independent.raw_value) is not None


@pytest.mark.anyio
async def test_revoke_all_preserves_only_session_for_presented_account_token():
    from auth_guide.accounts.models import AccountTokenRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    account = await AccountRecord.create(email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    other = await AccountRecord.create(email="other@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    current, stale, foreign = await service.create(account), await service.create(account), await service.create(other)
    token = await resolve_account_token(current.account_token)
    assert token is not None
    await service.revoke_all(account, preserve_token_id=token.id)
    assert await service.resolve_access(current.access_token) is not None
    assert await service.resolve_access(stale.access_token) is None
    assert await service.resolve_access(foreign.access_token) is not None
    assert await AccountTokenRecord.filter(id=token.id).exists()


@pytest.mark.anyio
async def test_preserved_session_notifications_are_handed_off_once():
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    account = await AccountRecord.create(email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    current = await service.create(account)
    token = await resolve_account_token(current.account_token)
    assert token is not None
    await service.revoke_all(account, preserve_token_id=token.id, notify_preserved=True)
    session = await service.resolve_access(current.access_token)
    assert session is not None
    assert await service.take_notifications(session) == [{"type": "password_changed"}]
    assert await service.take_notifications(session) == []
    await service.revoke(session)
    new_session = await service.create(account)
    new_record = await service.resolve_access(new_session.access_token)
    assert new_record is not None
    assert await service.take_notifications(new_record) == []


@pytest.mark.anyio
@pytest.mark.parametrize("method", ["logout", "account", "replay"])
async def test_revocation_deletes_session_notifications(method):
    from auth_guide.accounts.models import SessionNotificationRecord
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    issued = await service.create(account)
    session = await service.resolve_access(issued.access_token)
    assert session is not None
    await SessionNotificationRecord.create(session=session, kind="password_changed")
    if method == "logout":
        await service.revoke(session)
    elif method == "account":
        await service.revoke_all(account)
    else:
        assert await service.refresh(issued.refresh_token) is not None
        assert await service.refresh(issued.refresh_token) is None
    assert await SessionNotificationRecord.filter(session_id=session.id).count() == 0
