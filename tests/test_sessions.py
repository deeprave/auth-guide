"""Behaviour tests for provider session lifecycle."""

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from tortoise import Tortoise

from auth_guide.accounts.models import AccountRecord
from auth_guide.browser_csrf import issue_csrf_token

PASSWORD_HASH = "$argon2id$v=19$m=65536,t=3,p=4$MDEyMzQ1Njc4OWFiY2RlZg$PjSoTrIgSEYn0GfJ1m5dwCJmQtOaMjFFTIwHP6GJwrs"


async def set_database_clock(now: datetime) -> None:
    """Override SQLite's clock functions for deterministic session tests."""
    connection = Tortoise.get_connection("default")
    sqlite_connection = connection._connection
    assert sqlite_connection is not None

    def format_time(pattern, source, modifier):
        seconds = float(modifier.split()[0])
        return (now + timedelta(seconds=seconds)).isoformat(timespec="milliseconds")

    def date_number(value):
        return (now if value == "now" else datetime.fromisoformat(value)).timestamp()

    await sqlite_connection.create_function("strftime", -1, format_time)
    await sqlite_connection.create_function("julianday", 1, date_number)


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
async def test_browser_expiry_uses_database_clock_not_python_clock(monkeypatch):
    import auth_guide.accounts.sessions as session_module
    import auth_guide.accounts.tokens as token_module
    from auth_guide.accounts.models import SessionRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    class DistantFuture(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2200, 1, 1, tzinfo=tz or timezone.utc)

    account = await AccountRecord.create(
        id=uuid4(), email="database-clock@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    await set_database_clock(datetime(2020, 1, 1, tzinfo=timezone.utc))
    monkeypatch.setattr(session_module, "datetime", DistantFuture)
    monkeypatch.setattr(token_module, "datetime", DistantFuture)
    service = SessionService()
    issued = await service.create_browser(account)
    assert issued.access_expires_at == datetime(2020, 1, 1, 0, 30, tzinfo=timezone.utc)
    assert await service.resolve_browser(issued.access_token) is not None
    assert await resolve_account_token(issued.account_token) is not None
    await service.cleanup()
    assert await SessionRecord.filter(id=issued.session_id).exists()
    await SessionRecord.filter(id=issued.session_id).update(access_expires_at=datetime(2000, 1, 1, tzinfo=timezone.utc))
    assert await service.resolve_browser(issued.access_token) is None
    assert await resolve_account_token(issued.account_token) is None
    await service.cleanup()
    assert not await SessionRecord.filter(id=issued.session_id).exists()


@pytest.mark.anyio
async def test_delayed_browser_check_uses_database_time(monkeypatch):
    import asyncio
    from contextlib import asynccontextmanager

    import auth_guide.accounts.sessions as session_module
    from auth_guide.accounts.models import SessionRecord
    from auth_guide.accounts.sessions import SessionService

    class DistantPast(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(1900, 1, 1, tzinfo=tz or timezone.utc)

    account = await AccountRecord.create(
        id=uuid4(), email="delayed@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    service = SessionService()
    await set_database_clock(datetime(2020, 1, 1, tzinfo=timezone.utc))
    issued = await service.create_browser(account)
    await SessionRecord.filter(id=issued.session_id).update(access_expires_at=datetime(2000, 1, 1, tzinfo=timezone.utc))
    entered, resume = asyncio.Event(), asyncio.Event()
    original_transaction = session_module.in_transaction

    @asynccontextmanager
    async def delayed_transaction():
        entered.set()
        await resume.wait()
        async with original_transaction() as connection:
            yield connection

    monkeypatch.setattr(session_module, "datetime", DistantPast)
    monkeypatch.setattr(session_module, "in_transaction", delayed_transaction)
    pending = asyncio.create_task(service.resolve_browser(issued.access_token))
    await entered.wait()
    resume.set()
    assert await pending is None


@pytest.mark.anyio
async def test_browser_session_persists_bearer_without_refresh_credential():
    from auth_guide.accounts.models import SessionRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    account = await AccountRecord.create(
        id=uuid4(), email="browser@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    issued = await SessionService().create_browser(account)
    stored = await SessionRecord.get(id=issued.session_id)
    assert stored.account_id == account.id
    assert stored.browser_api_token == issued.account_token
    assert stored.refresh_verifier is None
    assert stored.refresh_expires_at is None
    assert await resolve_account_token(stored.browser_api_token) is not None
    assert issued.access_token != issued.account_token


@pytest.mark.anyio
async def test_cleanup_removes_idle_browser_session_and_its_bearer():
    from auth_guide.accounts.models import SessionRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    account = await AccountRecord.create(
        id=uuid4(), email="browser@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    service = SessionService()
    issued = await service.create_browser(account)
    await SessionRecord.filter(id=issued.session_id).update(
        access_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)
    )
    await service.cleanup()
    assert not await SessionRecord.filter(id=issued.session_id).exists()
    assert await resolve_account_token(issued.account_token) is None


@pytest.mark.anyio
async def test_browser_use_renews_idle_expiry_without_rotating_bearer():
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(
        id=uuid4(), email="browser@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    service = SessionService(browser_idle_lifetime=timedelta(minutes=45))
    issued = await service.create_browser(account)
    resolved = await service.resolve_browser(issued.access_token)
    assert resolved is not None
    assert resolved.browser_api_token == issued.account_token
    assert resolved.access_expires_at >= issued.access_expires_at
    assert await service.refresh(issued.access_token) is None


@pytest.mark.anyio
async def test_browser_use_cannot_revive_expired_or_revoked_sessions():
    from auth_guide.accounts.models import SessionRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    account = await AccountRecord.create(
        id=uuid4(), email="browser@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    service = SessionService()
    expired = await service.create_browser(account)
    await SessionRecord.filter(id=expired.session_id).update(
        access_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)
    )
    assert await service.resolve_browser(expired.access_token) is None
    active = await service.create_browser(account)
    session = await SessionRecord.get(id=active.session_id)
    await service.revoke(session)
    assert await service.resolve_browser(active.access_token) is None
    assert await resolve_account_token(active.account_token) is None
    assert (await SessionRecord.get(id=active.session_id)).browser_api_token is None


@pytest.mark.anyio
async def test_concurrent_browser_use_and_logout_cannot_restore_session():
    import asyncio

    from auth_guide.accounts.models import SessionRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    account = await AccountRecord.create(
        id=uuid4(), email="browser@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    service = SessionService()
    issued = await service.create_browser(account)
    session = await SessionRecord.get(id=issued.session_id)
    await asyncio.gather(service.resolve_browser(issued.access_token), service.revoke(session))
    assert await service.resolve_browser(issued.access_token) is None
    assert await resolve_account_token(issued.account_token) is None


@pytest.mark.anyio
async def test_concurrent_browser_requests_cannot_renew_an_expired_session():
    import asyncio

    import httpx

    from auth_guide.accounts.models import SessionRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token
    from auth_guide.management_api import create_management_application

    account = await AccountRecord.create(
        id=uuid4(), email="browser@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    await SessionRecord.filter(id=issued.session_id).update(access_expires_at=datetime(2000, 1, 1, tzinfo=timezone.utc))
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        client.cookies.set("__Host-session", issued.access_token)
        responses = await asyncio.gather(client.get("/rest/v1/accounts/me"), client.get("/rest/v1/accounts/me"))
    assert [response.status_code for response in responses] == [401, 401]
    assert await resolve_account_token(issued.account_token) is None


@pytest.mark.anyio
async def test_browser_idle_period_is_configurable(tmp_path):
    from anyio import Path as AsyncPath

    from auth_guide.cli.config import resolve_configuration

    config_file = tmp_path / "config.toml"
    await AsyncPath(config_file).write_text("browser_session_idle_seconds = 2700\n")
    assert resolve_configuration(config_file, environ={}).browser_session_idle_seconds == 2700


@pytest.mark.anyio
async def test_browser_forwarding_uses_its_session_bearer_and_provider_authorisation():
    import httpx

    from auth_guide.accounts.models import Grant
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.management_api import create_management_application

    account = await AccountRecord.create(
        id=uuid4(), email="browser@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        missing = await client.get("/rest/v1/accounts/me")
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
        own = await client.get("/rest/v1/accounts/me", headers={"Authorization": "Bearer attacker-selected"})
        denied = await client.get("/rest/v1/accounts")
    assert missing.status_code == 401
    assert own.status_code == 200 and own.json()["id"] == str(account.id)
    assert denied.status_code == 403
    assert Grant.ACCOUNTS_READ not in account.grants
    assert issued.account_token not in own.text


@pytest.mark.anyio
async def test_browser_forwarding_preserves_query_and_mutation_with_alternate_namespace():
    import httpx

    from auth_guide.accounts.sessions import SessionService
    from auth_guide.browser_csrf import issue_csrf_token
    from auth_guide.management_api import create_management_application

    account = await AccountRecord.create(
        id=uuid4(), email="browser+test@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    app = create_management_application(
        session_service=sessions,
        csrf_signing_key="test-key",
        api_prefix="/provider",
        browser_prefix="/browser",
        api_version="v9",
    )
    csrf = issue_csrf_token("test-key", issued.access_token, "session")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", csrf)
        selected = await client.get("/browser/v9/accounts", params={"email": account.email})
        updated = await client.patch(
            "/browser/v9/accounts/me", json={"full_name": "Browser User"}, headers={"X-CSRF-Token": csrf}
        )
        invalid = await client.patch(
            "/browser/v9/accounts/me", json={"email": "invalid"}, headers={"X-CSRF-Token": csrf}
        )
        old_login = await client.post("/browser/v9/sessions/login", json={}, headers={"X-CSRF-Token": csrf})
        old_refresh = await client.post("/browser/v9/sessions/refresh", json={}, headers={"X-CSRF-Token": csrf})
    assert selected.status_code == 200 and selected.json()["id"] == str(account.id)
    assert updated.status_code == 200 and updated.json()["full_name"] == "Browser User"
    assert (await AccountRecord.get(id=account.id)).full_name == "Browser User"
    assert invalid.status_code == 422
    assert old_login.status_code == old_refresh.status_code == 404


@pytest.mark.anyio
async def test_browser_forwarding_preserves_encoded_path_and_raw_query_boundaries():
    import httpx
    from fastapi import Request

    from auth_guide.accounts.sessions import SessionService
    from auth_guide.management_api import create_management_application

    account = await AccountRecord.create(
        id=uuid4(), email="browser@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")

    @app.get("/api/v1/probe/{value:path}")
    async def forwarded_components(request: Request):
        return {
            "raw_path": request.scope["raw_path"].decode("ascii"),
            "query": request.scope["query_string"].decode("ascii"),
            "authorised": request.headers.get("authorization") == f"Bearer {issued.account_token}",
        }

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
        response = await client.get("/rest/v1/probe/encoded%3F/query%23fragment%25literal?kept=one%3Ftwo")
        dot_segment = await client.get("/rest/v1/probe/%2E%2E/ignored")
    assert response.status_code == 200
    assert response.json() == {
        "raw_path": "/api/v1/probe/encoded%3F/query%23fragment%25literal",
        "query": "kept=one%3Ftwo",
        "authorised": True,
    }
    assert dot_segment.status_code == 404


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("api_prefix", "browser_prefix", "version", "encoded_prefix"),
    [
        ("/api", "/rest", "v1", "/%72est/v1"),
        ("/api", "/rest", "v1", "/rest%2Fv1"),
        ("/provider", "/browser", "v9", "/%62rowser/v9"),
    ],
)
async def test_browser_forwarding_handles_encoded_prefix(api_prefix, browser_prefix, version, encoded_prefix):
    import httpx
    from fastapi import Request

    from auth_guide.accounts.sessions import SessionService
    from auth_guide.management_api import create_management_application

    account = await AccountRecord.create(
        id=uuid4(), email="encoded-prefix@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    app = create_management_application(
        session_service=sessions,
        api_prefix=api_prefix,
        browser_prefix=browser_prefix,
        api_version=version,
        csrf_signing_key="test-key",
    )

    @app.get(f"{api_prefix}/{version}/probe/{{value:path}}")
    async def encoded_prefix_components(request: Request):
        return {
            "raw_path": request.scope["raw_path"].decode("ascii"),
            "query": request.scope["query_string"].decode("ascii"),
        }

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
        response = await client.get(f"{encoded_prefix}/probe/encoded%3F%23%25?kept=one%3Ftwo")
    assert response.status_code == 200
    assert response.json() == {"raw_path": f"{api_prefix}/{version}/probe/encoded%3F%23%25", "query": "kept=one%3Ftwo"}


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("api_prefix", "browser_prefix", "version"), [("/api", "/rest", "v1"), ("/provider", "/browser", "v9")]
)
async def test_browser_redirects_keep_public_origin_and_external_destinations(api_prefix, browser_prefix, version):
    import httpx
    from fastapi.responses import RedirectResponse

    from auth_guide.accounts.sessions import SessionService
    from auth_guide.management_api import create_management_application

    account = await AccountRecord.create(
        id=uuid4(), email="redirect@example.com", grants=[], password_hash=PASSWORD_HASH
    )
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    app = create_management_application(
        session_service=sessions,
        api_prefix=api_prefix,
        browser_prefix=browser_prefix,
        api_version=version,
        csrf_signing_key="test-key",
    )

    @app.get(f"{api_prefix}/{version}/external-redirect")
    async def external_redirect():
        return RedirectResponse("https://outside.example/destination?x=1")

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://public.example") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
        local = await client.get(f"{browser_prefix}/{version}/accounts/", params={"email": "user+test@example.com"})
        external = await client.get(f"{browser_prefix}/{version}/external-redirect")
    assert local.status_code == 307
    assert local.headers["location"] == f"{browser_prefix}/{version}/accounts?email=user%2Btest%40example.com"
    assert external.status_code == 307
    assert external.headers["location"] == "https://outside.example/destination?x=1"


@pytest.mark.anyio
async def test_browser_schema_keeps_public_handoffs_and_describes_forwarded_operations():
    import httpx

    from auth_guide.management_api import create_management_application

    app = create_management_application(api_prefix="/provider", browser_prefix="/browser", api_version="v9")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        schema = (await client.get("/browser/openapi.json")).json()
        handoff = await client.get("/browser/v9/email-verification/confirm")
    assert handoff.status_code == 503
    assert "/browser/v9/email-verification/confirm" in schema["paths"]
    assert "/browser/v9/accounts/me" in schema["paths"]
    assert schema["paths"]["/browser/v9/accounts/me"]["get"]["security"] == [{"BrowserSession": []}]
    assert schema["paths"]["/browser/v9/session/login"]["post"]["security"] == [{"BrowserCSRF": []}]
    assert schema["paths"]["/browser/v9/session/logout"]["post"]["security"] == [
        {"BrowserSession": [], "BrowserCSRF": []}
    ]
    assert schema["paths"]["/browser/v9/session/notifications/acknowledge"]["post"]["security"] == [
        {"BrowserSession": [], "BrowserCSRF": []}
    ]
    assert "/provider/v9/accounts/me" not in schema["paths"]
    assert "/browser/v9/sessions/me" not in schema["paths"]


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
    issued = await SessionService().create_browser(account)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_management_application(csrf_signing_key="test-key")),
        base_url="https://example.test",
    ) as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
        response = await client.get("/rest/v1/session")
        assert set(response.json()["grants"]) == {Grant.ACCOUNTS_READ, Grant.ACCOUNTS_MANAGE}
        account.grants = []
        await account.save(update_fields=["grants"])
        response = await client.get("/rest/v1/session")
        assert response.json()["grants"] == []
        denied = await client.get("/api/v1/accounts", headers={"Authorization": f"Bearer {issued.account_token}"})
        assert denied.status_code == 403
        account.grants = [Grant.ACCOUNTS_READ]
        await account.save(update_fields=["grants"])
        response = await client.get("/rest/v1/session")
        assert response.json()["grants"] == [Grant.ACCOUNTS_READ]
        allowed = await client.get("/api/v1/accounts", headers={"Authorization": f"Bearer {issued.account_token}"})
        assert allowed.status_code == 200
        assert [item["id"] for item in allowed.json()] == [str(account.id)]
        from auth_guide.accounts.tokens import resolve_account_token

        token = await resolve_account_token(issued.account_token)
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
async def test_preserved_session_notifications_require_acknowledgement():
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
    notifications = await service.list_notifications(session)
    assert len(notifications) == 1 and notifications[0]["type"] == "password_changed"
    assert await service.list_notifications(session) == notifications
    await service.acknowledge_notifications(session, [UUID(notifications[0]["id"])])
    assert await service.list_notifications(session) == []
    await service.revoke(session)
    new_session = await service.create(account)
    new_record = await service.resolve_access(new_session.access_token)
    assert new_record is not None
    assert await service.list_notifications(new_record) == []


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


@pytest.mark.anyio
@pytest.mark.parametrize("method", ["logout", "account", "replay"])
async def test_ending_a_session_discards_only_its_application_data(method):
    from auth_guide.accounts.models import SessionRecord
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(email="member@example.com", grants=[], password_hash=PASSWORD_HASH)
    other = await AccountRecord.create(email="other@example.com", grants=[], password_hash=PASSWORD_HASH)
    service = SessionService()
    issued = await service.create(account)
    unrelated = await service.create(other)
    await AccountRecord.filter(id=account.id).update(data={"theme": "dark"})
    await SessionRecord.filter(id=issued.session_id).update(data={"temporary": {"attempt": 1}})
    await SessionRecord.filter(id=unrelated.session_id).update(data={"temporary": {"attempt": 2}})
    session = await service.resolve_access(issued.access_token)
    assert session is not None

    if method == "logout":
        await service.revoke(session)
    elif method == "account":
        await service.revoke_all(account)
    else:
        assert await service.refresh(issued.refresh_token) is not None
        assert await service.refresh(issued.refresh_token) is None

    ended = await SessionRecord.get(id=issued.session_id)
    surviving = await SessionRecord.get(id=unrelated.session_id)
    await account.refresh_from_db()
    assert ended.data == {}
    assert surviving.data == {"temporary": {"attempt": 2}}
    assert account.data == {"theme": "dark"}
