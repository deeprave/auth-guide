"""Behaviour tests for password-to-session login."""

from datetime import datetime, timedelta, timezone
from functools import partial
from typing import cast

import httpx
import pytest
from tortoise import Tortoise

from auth_guide.accounts import AccountRecord, AccountStore
from auth_guide.accounts.models import SessionRecord
from auth_guide.browser_csrf import issue_csrf_token
from auth_guide.management_api import create_management_application as _create_management_application

create_management_application = partial(_create_management_application, csrf_signing_key="test-key")

TEST_CREDENTIAL = "correct password"
STORE_CREDENTIAL = "a sufficiently long password"
WRONG_CREDENTIAL = "wrong"
SHORT_CREDENTIAL = "short"

PASSWORD_HASH = "$argon2id$v=19$m=65536,t=3,p=4$MDEyMzQ1Njc4OWFiY2RlZg$PjSoTrIgSEYn0GfJ1m5dwCJmQtOaMjFFTIwHP6GJwrs"


class PasswordStore:
    async def verify_password(self, account: AccountRecord | None, password: str) -> bool:
        return account is not None and account.is_active and password == TEST_CREDENTIAL


async def browser_login(client: httpx.AsyncClient, **kwargs) -> httpx.Response:
    """Submit credentials through the browser's CSRF-protected login flow."""
    client.cookies.pop("__Host-session", None)
    await client.get("/rest/v1/session")
    csrf = client.cookies.get("__Host-csrf")
    assert csrf
    return await client.post("/rest/v1/session/login", headers={"X-CSRF-Token": csrf}, **kwargs)


@pytest.fixture
async def database():
    await Tortoise.init(db_url="sqlite://:memory:", modules={"accounts": ["auth_guide.accounts.models"]})
    await Tortoise.generate_schemas()
    try:
        yield
    finally:
        await Tortoise.close_connections()


@pytest.mark.anyio
async def test_missing_session_csrf_cookie_requires_and_allows_new_login(database):
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(
        email="active@example.com", password_hash=PASSWORD_HASH, grants=[], email_verified=True
    )
    sessions = SessionService()
    old = await sessions.create_browser(account)
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), session_service=sessions)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        client.cookies.set("__Host-session", old.access_token, domain="example.com", path="/")
        status = await client.get("/rest/v1/session")
        assert status.json() == {"authenticated": False}
        csrf = client.cookies.get("__Host-csrf")
        assert csrf
        response = await client.post(
            "/rest/v1/session/login",
            json={"email": account.email, "password": TEST_CREDENTIAL},
            headers={"X-CSRF-Token": csrf},
        )
        assert response.status_code == 200
        assert (await client.get("/rest/v1/session")).json()["authenticated"] is True
        assert client.cookies.get("__Host-session") != old.access_token


@pytest.mark.anyio
async def test_invalid_credentials_are_rejected_generically(database):
    await AccountRecord.create(email="active@example.com", password_hash=PASSWORD_HASH, grants=[], email_verified=True)
    await AccountRecord.create(
        email="inactive@example.com",
        password_hash=PASSWORD_HASH,
        grants=[],
        email_verified=True,
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        outcomes = [
            await browser_login(client, json={"email": email, "password": password})
            for email, password in [
                ("active@example.com", WRONG_CREDENTIAL),
                ("missing@example.com", TEST_CREDENTIAL),
                ("inactive@example.com", TEST_CREDENTIAL),
            ]
        ]
    assert [response.status_code for response in outcomes] == [401, 401, 401]
    assert outcomes[0].json() == outcomes[1].json() == outcomes[2].json()
    assert await SessionRecord.all().count() == 0


@pytest.mark.anyio
@pytest.mark.parametrize("must_change", [True, False])
async def test_valid_login_returns_session_and_password_change_flag(database, must_change):
    from auth_guide.accounts.models import Grant
    from auth_guide.accounts.tokens import resolve_account_token

    await AccountRecord.create(
        email="active@example.com",
        password_hash=PASSWORD_HASH,
        grants=[Grant.ACCOUNTS_READ],
        email_verified=True,
        must_change_password=must_change,
    )
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await browser_login(client, json={"email": "active@example.com", "password": TEST_CREDENTIAL})
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        result = response.json()
        assert result["must_change_password"] is must_change
        session = await SessionRecord.get(account__email="active@example.com")
        assert session.browser_api_token
        token = await resolve_account_token(session.browser_api_token)
        assert token is not None and token.scopes == [Grant.ACCOUNTS_READ]
        inspected = await client.get("/rest/v1/session")
        assert inspected.status_code == 200 and inspected.json()["authenticated"] is True
        assert "access_token" not in result and "refresh_token" not in result


@pytest.mark.anyio
async def test_browser_login_requires_bound_csrf_and_keeps_api_bearer_server_side(database, caplog):
    await AccountRecord.create(email="active@example.com", password_hash=PASSWORD_HASH, grants=[], email_verified=True)
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        payload = {"email": "active@example.com", "password": TEST_CREDENTIAL}
        rejected = await client.post("/rest/v1/session/login", json=payload)
        assert rejected.status_code == 403
        assert rejected.headers["cache-control"] == "no-store"
        inspection = await client.get("/rest/v1/session")
        assert inspection.json() == {"authenticated": False}
        issued_cookies = inspection.headers.get_list("set-cookie")
        binding_cookie = next(value.lower() for value in issued_cookies if value.startswith("__Host-login="))
        assert all(value in binding_cookie for value in ("secure", "httponly", "samesite=lax", "path=/"))
        assert all("domain=" not in value.lower() for value in issued_cookies)
        preflight = await client.options(
            "/rest/v1/session/login",
            headers={"Origin": "https://other.example", "Access-Control-Request-Method": "POST"},
        )
        assert "access-control-allow-origin" not in preflight.headers
        csrf = client.cookies.get("__Host-csrf")
        assert csrf
        login = await client.post("/rest/v1/session/login", json=payload, headers={"X-CSRF-Token": csrf})
        assert login.status_code == 200
        assert login.json() == {"must_change_password": False}
        assert client.cookies.get("__Host-session")
        session = await SessionRecord.get(account__email="active@example.com")
        assert session.browser_api_token and session.browser_api_token not in login.text
        assert session.browser_api_token not in caplog.text
        assert TEST_CREDENTIAL not in caplog.text
        session_cookie_value = client.cookies.get("__Host-session")
        csrf_cookie_value = client.cookies.get("__Host-csrf")
        assert session_cookie_value and session_cookie_value not in caplog.text
        assert csrf_cookie_value and csrf_cookie_value not in caplog.text
        assert session.refresh_verifier is None
        cookies = login.headers.get_list("set-cookie")
        session_cookie = next(value.lower() for value in cookies if value.startswith("__Host-session="))
        csrf_cookie = next(value.lower() for value in cookies if value.startswith("__Host-csrf="))
        assert all(value in session_cookie for value in ("secure", "httponly", "samesite=lax", "path=/"))
        assert "secure" in csrf_cookie and "httponly" not in csrf_cookie and "samesite=lax" in csrf_cookie


@pytest.mark.anyio
async def test_csrf_tokens_cannot_be_reused_with_another_browser_binding(database):
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()))
    transport = httpx.ASGITransport(app=app)
    async with (
        httpx.AsyncClient(transport=transport, base_url="https://example.com") as first,
        httpx.AsyncClient(transport=transport, base_url="https://example.com") as second,
    ):
        await first.get("/rest/v1/session")
        await second.get("/rest/v1/session")
        first_csrf = first.cookies.get("__Host-csrf")
        assert first_csrf
        second.cookies.set("__Host-csrf", first_csrf, domain="example.com", path="/")
        response = await second.post(
            "/rest/v1/session/login",
            json={"email": "member@example.com", "password": TEST_CREDENTIAL},
            headers={"X-CSRF-Token": first_csrf},
        )
        assert response.status_code == 403
        assert await SessionRecord.all().count() == 0


@pytest.mark.anyio
async def test_browser_session_status_and_logout_require_session_bound_csrf(database):
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.tokens import resolve_account_token

    await AccountRecord.create(email="active@example.com", password_hash=PASSWORD_HASH, grants=[], email_verified=True)
    sessions = SessionService()
    app = create_management_application(
        account_store=cast(AccountStore, PasswordStore()), session_service=sessions, csrf_signing_key="test-key"
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        await client.get("/rest/v1/session")
        prelogin_csrf = client.cookies.get("__Host-csrf")
        assert prelogin_csrf
        login = await client.post(
            "/rest/v1/session/login",
            json={"email": "active@example.com", "password": TEST_CREDENTIAL},
            headers={"X-CSRF-Token": prelogin_csrf},
        )
        assert login.status_code == 200
        session = await SessionRecord.get(account__email="active@example.com")
        bearer = session.browser_api_token
        assert bearer
        status = await client.get("/rest/v1/session")
        assert status.json()["authenticated"] is True
        assert status.json()["account_id"] == str(session.account_id)
        assert bearer not in status.text
        assert status.headers["cache-control"] == "no-store"
        account = await client.get("/rest/v1/accounts/me")
        assert account.status_code == 200
        assert account.headers["cache-control"] == "no-store"
        token_request = {"label": "independent", "scopes": []}
        rejected = await client.post("/rest/v1/tokens", json=token_request)
        assert rejected.status_code == 403
        assert rejected.headers["cache-control"] == "no-store"
        session_csrf = client.cookies.get("__Host-csrf")
        assert session_csrf
        minted = await client.post("/rest/v1/tokens", json=token_request, headers={"X-CSRF-Token": session_csrf})
        assert minted.status_code == 201
        assert minted.headers["cache-control"] == "no-store"
        assert minted.json()["token"].startswith("agt_") and minted.json()["token"] != bearer
        assert (
            await client.post("/rest/v1/session/logout", headers={"X-CSRF-Token": prelogin_csrf})
        ).status_code == 403
        csrf = client.cookies.get("__Host-csrf")
        assert csrf
        logged_out = await client.post("/rest/v1/session/logout", headers={"X-CSRF-Token": csrf})
        assert logged_out.status_code == 204 and not logged_out.content
        assert await resolve_account_token(bearer) is None
        assert (await client.get("/rest/v1/session")).json() == {"authenticated": False}


@pytest.mark.anyio
@pytest.mark.parametrize("browser_path", ["/rest/v1/session", "/rest/v1/raised-error"])
async def test_unhandled_browser_error_is_not_cached(database, monkeypatch, browser_path):
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(email="active@example.com", password_hash=PASSWORD_HASH, grants=[])
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    app = create_management_application(session_service=sessions)

    async def fail_notifications(_session):
        raise RuntimeError("private storage details")

    async def fail_route():
        raise RuntimeError("private storage details")

    monkeypatch.setattr(sessions, "list_notifications", fail_notifications)
    app.add_api_route("/api/v1/raised-error", fail_route, methods=["GET"])
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="https://example.com") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
        response = await client.get(browser_path)
    assert response.status_code == 500
    assert response.headers["cache-control"] == "no-store"
    assert "private storage details" not in response.text


@pytest.mark.anyio
async def test_browser_storage_failure_does_not_clear_session_cookie(database, monkeypatch):
    from tortoise.exceptions import OperationalError

    from auth_guide.accounts.sessions import SessionService

    sessions = SessionService()

    async def unavailable(credential, *, renew=True):
        raise OperationalError("database unavailable")

    monkeypatch.setattr(sessions, "resolve_browser", unavailable)
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        client.cookies.set("__Host-session", "ags_example")
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", "ags_example", "session"))
        for method, path in [
            ("GET", "/rest/v1/session"),
            ("POST", "/rest/v1/session/logout"),
            ("GET", "/rest/v1/accounts/me"),
        ]:
            response = await client.request(method, path)
            assert response.status_code == 503
            assert "set-cookie" not in response.headers


@pytest.mark.anyio
async def test_browser_login_reports_unavailable_storage(database):
    from tortoise.exceptions import OperationalError

    await AccountRecord.create(email="active@example.com", password_hash=PASSWORD_HASH, grants=[], email_verified=True)

    class UnavailableStore:
        async def verify_password(self, account, password):
            raise OperationalError("database unavailable")

    app = create_management_application(account_store=cast(AccountStore, UnavailableStore()))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        result = await browser_login(client, json={"email": "active@example.com", "password": TEST_CREDENTIAL})
        assert result.status_code == 503
        assert "database unavailable" not in result.text


@pytest.mark.anyio
async def test_unconfirmed_logout_keeps_session_cookie_for_retry(database, monkeypatch):
    from auth_guide.accounts.sessions import SessionService

    await AccountRecord.create(email="active@example.com", password_hash=PASSWORD_HASH, grants=[], email_verified=True)
    sessions = SessionService()
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), session_service=sessions)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        assert (
            await browser_login(client, json={"email": "active@example.com", "password": TEST_CREDENTIAL})
        ).status_code == 200
        credential = client.cookies.get("__Host-session")
        csrf = client.cookies.get("__Host-csrf")
        assert credential and csrf

        async def unavailable(session):
            raise OSError("storage unavailable")

        original_revoke = sessions.revoke
        monkeypatch.setattr(sessions, "revoke", unavailable)
        failed = await client.post("/rest/v1/session/logout", headers={"X-CSRF-Token": csrf})
        assert failed.status_code == 503
        assert "set-cookie" not in failed.headers
        assert client.cookies.get("__Host-session") == credential
        monkeypatch.setattr(sessions, "revoke", original_revoke)
        assert (await client.post("/rest/v1/session/logout", headers={"X-CSRF-Token": csrf})).status_code == 204


@pytest.mark.anyio
async def test_session_status_notification_storage_failure_returns_503(database, monkeypatch):
    from tortoise.exceptions import OperationalError

    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(email="active@example.com", password_hash=PASSWORD_HASH, grants=[])
    sessions = SessionService()
    issued = await sessions.create_browser(account)

    async def unavailable(session):
        raise OperationalError("database unavailable")

    monkeypatch.setattr(sessions, "list_notifications", unavailable)
    app = create_management_application(session_service=sessions)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
        response = await client.get("/rest/v1/session")
        assert response.status_code == 503
        assert "set-cookie" not in response.headers


@pytest.mark.anyio
async def test_stale_browser_cookie_is_cleared_on_protected_request(database):
    app = create_management_application(csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        client.cookies.set("__Host-session", "ags_stale")
        response = await client.get("/rest/v1/accounts/me")
        assert response.status_code == 401
        assert "__Host-session=" in response.headers["set-cookie"]
        assert "Max-Age=0" in response.headers["set-cookie"]


@pytest.mark.anyio
async def test_expired_prelogin_csrf_is_rejected_before_credentials(database, monkeypatch):
    import auth_guide.browser_csrf as browser_csrf

    class NeverVerify:
        async def verify_password(self, account, password):
            pytest.fail("Expired CSRF must be rejected before checking credentials")

    with monkeypatch.context() as patch:
        patch.setattr(browser_csrf.time, "time", lambda: 1000)
        expired = browser_csrf.issue_csrf_token("test-key", "binding", "login")
    app = create_management_application(account_store=cast(AccountStore, NeverVerify()), csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        client.cookies.set("__Host-login", "binding")
        client.cookies.set("__Host-csrf", expired)
        response = await client.post(
            "/rest/v1/session/login",
            json={"email": "active@example.com", "password": TEST_CREDENTIAL},
            headers={"X-CSRF-Token": expired},
        )
    assert response.status_code == 403
    assert response.json() == {"detail": "CSRF token expired"}


@pytest.mark.anyio
async def test_login_verifies_code_only_after_password_and_rejects_replay(database):
    from hashlib import sha256

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.verification import EmailVerificationService

    account = await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    other = await AccountRecord.create(
        email="other@example.com", password_hash=PASSWORD_HASH, grants=[], email_verified=True
    )
    await EmailVerificationRecord.create(
        account=account,
        email=account.email,
        verifier=sha256(b"code").hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    app = create_management_application(
        account_store=cast(AccountStore, PasswordStore()), verification_service=EmailVerificationService(None, None)
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:

        async def login(email, password, code):
            return await browser_login(client, json={"email": email, "password": password, "verification_code": code})

        assert (await login(account.email, WRONG_CREDENTIAL, "code")).status_code == 401
        assert (await login(other.email, TEST_CREDENTIAL, "code")).status_code == 401
        assert (await login(account.email, TEST_CREDENTIAL, "bad")).status_code == 401
        assert await SessionRecord.all().count() == 0
        assert (await login(account.email, TEST_CREDENTIAL, "code")).status_code == 200
        assert (await AccountRecord.get(id=account.id)).email_verified
        assert (await login(account.email, TEST_CREDENTIAL, "code")).status_code == 401
        assert await SessionRecord.all().count() == 1


@pytest.mark.anyio
async def test_expired_code_does_not_allow_login(database):
    from hashlib import sha256

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.verification import EmailVerificationService

    account = await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    await EmailVerificationRecord.create(
        account=account,
        email=account.email,
        verifier=sha256(b"expired").hexdigest(),
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )
    app = create_management_application(
        account_store=cast(AccountStore, PasswordStore()), verification_service=EmailVerificationService(None, None)
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await browser_login(
            client,
            json={"email": account.email, "password": TEST_CREDENTIAL, "verification_code": "expired"},
        )
    assert response.status_code == 401
    assert not (await AccountRecord.get(id=account.id)).email_verified
    assert await SessionRecord.all().count() == 0


@pytest.mark.anyio
async def test_unverified_login_sends_replacement_only_after_valid_password(database):
    from urllib.parse import parse_qs, urlsplit

    from auth_guide.accounts.verification import EmailVerificationService

    class Delivery:
        sender = "provider@example.com"
        messages = []

        async def send(self, message, recipients):
            self.messages.append(message)

    account = await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    delivery = Delivery()
    service = EmailVerificationService(delivery, "https://example.com/verify")
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), verification_service=service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:

        async def login(password):
            return await browser_login(client, json={"email": account.email, "password": password})

        assert (await login(WRONG_CREDENTIAL)).status_code == 401
        assert not delivery.messages
        first = await login(TEST_CREDENTIAL)
        assert first.json() == {"status": "verification_requested"}
        await app.state.delivery_dispatcher.aclose()
        first_url = next(
            x
            for x in delivery.messages[-1].get_body(preferencelist=("plain",)).get_content().splitlines()
            if x.startswith("https://")
        )
        old_code = parse_qs(urlsplit(first_url).query)["nonce"][0]
        second = await login(TEST_CREDENTIAL)
        assert second.json() == {"status": "verification_requested"}
        await app.state.delivery_dispatcher.aclose()
        assert len(delivery.messages) == 2
        assert await SessionRecord.all().count() == 0
        assert not await service.confirm(account, old_code)


@pytest.mark.anyio
async def test_verification_delivery_failure_is_not_reported_as_sent(database):
    from auth_guide.accounts.verification import EmailVerificationService
    from auth_guide.email_delivery import EmailDeliveryError

    class FailedDelivery:
        sender = "provider@example.com"

        async def send(self, message, recipients):
            raise EmailDeliveryError("secret internal details")

    account = await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    service = EmailVerificationService(FailedDelivery(), "https://example.com/verify")
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), verification_service=service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await browser_login(client, json={"email": account.email, "password": TEST_CREDENTIAL})
    assert response.status_code == 202
    assert response.json() == {"status": "verification_requested"}
    await app.state.delivery_dispatcher.aclose()
    assert "secret internal details" not in response.text
    assert await SessionRecord.all().count() == 0


@pytest.mark.anyio
async def test_email_changed_during_login_cannot_issue_session(database, monkeypatch):
    from auth_guide.accounts.sessions import SessionService

    account = await AccountRecord.create(
        email="member@example.com", password_hash=PASSWORD_HASH, grants=[], email_verified=True
    )
    service = SessionService()
    original = service.create_browser

    async def change_email_then_create(current, **kwargs):
        changed = await AccountRecord.get(id=current.id)
        changed.email = "new@example.com"
        await changed.save(update_fields=["email"])
        return await original(current, **kwargs)

    monkeypatch.setattr(service, "create_browser", change_email_then_create)
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), session_service=service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await browser_login(client, json={"email": account.email, "password": TEST_CREDENTIAL})
    assert response.status_code == 401
    assert await SessionRecord.all().count() == 0


@pytest.mark.anyio
async def test_invalid_request_never_echoes_password_or_code(database):
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await browser_login(
            client,
            json={"email": 123, "password": ["secret-password"], "verification_code": ["secret-code"]},
        )
    assert response.status_code == 422
    assert "secret-password" not in response.text
    assert "secret-code" not in response.text


@pytest.mark.anyio
async def test_login_uses_real_account_password_verification(tmp_path):
    from auth_guide.accounts import Grant
    from auth_guide.secrets import PlatformSecretProvider

    class Keyring:
        def __init__(self):
            self.values = {}

        def get_password(self, service_name, username):
            return self.values.get((service_name, username))

        def set_password(self, service_name, username, password):
            self.values[service_name, username] = password

        def delete_password(self, service_name, username):
            del self.values[service_name, username]

    async with PlatformSecretProvider("login-test", Keyring()) as secrets:
        store = AccountStore(tmp_path, secrets)
        await store.initialise()
        try:
            account = AccountRecord(email="admin@example.com", grants=[Grant.GUIDE_ADMIN])
            await store.create_account(account, STORE_CREDENTIAL)
            app = create_management_application(account_store=store)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="https://example.com"
            ) as client:
                bad = await browser_login(client, json={"email": account.email, "password": WRONG_CREDENTIAL})
                good = await browser_login(client, json={"email": account.email, "password": STORE_CREDENTIAL})
            assert bad.status_code == 401
            assert good.status_code == 200
            assert good.json()["must_change_password"] is True
        finally:
            await store.aclose()


@pytest.mark.anyio
async def test_account_expiring_before_issue_does_not_generate_link(database, monkeypatch):
    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.verification import EmailVerificationService

    class Delivery:
        sender = "provider@example.com"
        messages = []

        async def send(self, message, recipients):
            self.messages.append(message)

    account = await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    delivery = Delivery()
    service = EmailVerificationService(delivery, "https://example.com/verify")
    original = service.prepare_issue

    async def expire_then_issue(current, **kwargs):
        current.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await current.save(update_fields=["expires_at"])
        return await original(current, **kwargs)

    monkeypatch.setattr(service, "prepare_issue", expire_then_issue)
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), verification_service=service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await browser_login(client, json={"email": account.email, "password": TEST_CREDENTIAL})
    assert response.status_code == 401
    assert not delivery.messages
    assert await EmailVerificationRecord.all().count() == 0


@pytest.mark.anyio
@pytest.mark.parametrize("stage", ["issue", "confirm", "session"])
async def test_account_deleted_during_login_returns_generic_failure(database, monkeypatch, stage):
    from hashlib import sha256

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.sessions import SessionService
    from auth_guide.accounts.verification import EmailVerificationService

    account = await AccountRecord.create(
        email="member@example.com", password_hash=PASSWORD_HASH, grants=[], email_verified=stage == "session"
    )
    verification = EmailVerificationService(None, "https://example.com/verify")
    sessions = SessionService()
    payload = {"email": account.email, "password": TEST_CREDENTIAL}
    if stage == "confirm":
        await EmailVerificationRecord.create(
            account=account,
            email=account.email,
            verifier=sha256(b"code").hexdigest(),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        payload["verification_code"] = "code"
        original = verification.confirm

        async def confirm_then_delete(current, code):
            result = await original(current, code)
            await current.delete()
            return result

        monkeypatch.setattr(verification, "confirm", confirm_then_delete)
    elif stage == "issue":
        original_issue = verification.prepare_issue

        async def delete_then_issue(current, **kwargs):
            await current.delete()
            return await original_issue(current, **kwargs)

        monkeypatch.setattr(verification, "prepare_issue", delete_then_issue)
    else:
        original_create = sessions.create_browser

        async def delete_then_create(current, **kwargs):
            await current.delete()
            return await original_create(current, **kwargs)

        monkeypatch.setattr(sessions, "create_browser", delete_then_create)
    app = create_management_application(
        account_store=cast(AccountStore, PasswordStore()), verification_service=verification, session_service=sessions
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await browser_login(client, json=payload)
    assert response.status_code == 401
    assert response.json() == {"detail": "Login is invalid"}
    assert await SessionRecord.all().count() == 0


@pytest.mark.anyio
async def test_self_service_change_requires_current_password_and_hides_invalid_input(database):
    from auth_guide.accounts.models import AccountTokenRecord
    from auth_guide.accounts.tokens import generate_account_token

    class ChangeStore:
        async def change_password(self, account, current_password, password, sessions, *, preserve_token_id=None):
            return current_password == TEST_CREDENTIAL

    account = await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    token = await generate_account_token()
    await AccountTokenRecord.create(account=account, label="personal", verifier=token.verifier, scopes=[])
    app = create_management_application(account_store=cast(AccountStore, ChangeStore()))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        headers = {"Authorization": f"Bearer {token.raw_value}"}
        missing = await client.post(
            "/api/v1/accounts/me/password", headers=headers, json={"password": STORE_CREDENTIAL}
        )
        wrong = await client.post(
            "/api/v1/accounts/me/password",
            headers=headers,
            json={"password": STORE_CREDENTIAL, "current_password": WRONG_CREDENTIAL},
        )
        bad = await client.post(
            "/api/v1/accounts/me/password",
            headers=headers,
            json={"password": SHORT_CREDENTIAL, "current_password": TEST_CREDENTIAL},
        )
        ok = await client.post(
            "/api/v1/accounts/me/password",
            headers=headers,
            json={"password": STORE_CREDENTIAL, "current_password": TEST_CREDENTIAL},
        )
    assert missing.status_code == 422
    assert wrong.status_code == 401
    assert bad.status_code == 422 and "short" not in bad.text and TEST_CREDENTIAL not in bad.text
    assert ok.status_code == 200


@pytest.mark.anyio
async def test_admin_reset_allows_own_account_without_current_password(database):
    from auth_guide.accounts import Grant
    from auth_guide.accounts.models import AccountTokenRecord
    from auth_guide.accounts.tokens import generate_account_token

    class ResetStore:
        async def reset_password(self, account, password, *, sessions, preserve_token_id=None):
            account.must_change_password = True
            await account.save(update_fields=["must_change_password"])

    account = await AccountRecord.create(
        email="admin@example.com", password_hash=PASSWORD_HASH, grants=[Grant.ACCOUNTS_MANAGE]
    )
    token = await generate_account_token()
    await AccountTokenRecord.create(
        account=account, label="admin", verifier=token.verifier, scopes=[Grant.ACCOUNTS_MANAGE]
    )
    app = create_management_application(account_store=cast(AccountStore, ResetStore()))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        result = await client.post(
            f"/api/v1/accounts/{account.id}/password",
            headers={"Authorization": f"Bearer {token.raw_value}"},
            json={"password": STORE_CREDENTIAL},
        )
    assert result.status_code == 200
    assert result.json()["must_change_password"] is True


@pytest.mark.anyio
async def test_recovery_requests_hide_account_existence_and_delivery_failure(database):
    from auth_guide.accounts.verification import EmailVerificationService
    from auth_guide.email_delivery import EmailDeliveryError

    class Delivery:
        sender = "provider@example.com"

        calls = []

        async def send(self, message, recipients):
            self.calls.append(recipients)
            raise EmailDeliveryError("private details")

    await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    delivery = Delivery()
    service = EmailVerificationService(delivery, "https://example.com/verify", "https://example.com/recover")
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), verification_service=service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        known = await client.post("/api/v1/password-recovery", json={"email": "member@example.com"})
        missing = await client.post("/api/v1/password-recovery", json={"email": "missing@example.com"})
        invalid = await client.post("/api/v1/password-recovery", json={"email": "invalid"})
    await app.state.delivery_dispatcher.aclose()
    assert delivery.calls == [["member@example.com"]]
    assert known.status_code == missing.status_code == invalid.status_code == 202
    assert known.json() == missing.json() == invalid.json() == {"status": "accepted"}
    assert "private details" not in known.text


@pytest.mark.anyio
async def test_recovery_link_get_transfers_code_without_consuming(database):
    from hashlib import sha256

    from auth_guide.accounts.models import EmailVerificationRecord

    account = await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    await EmailVerificationRecord.create(
        account=account,
        email=account.email,
        verifier=sha256(b"code").hexdigest(),
        purpose="password_recovery",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    app = create_management_application(reset_url="https://example.com/reset")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://example.com", follow_redirects=False
    ) as client:
        response = await client.get("/rest/v1/password-recovery/confirm", params={"nonce": "code"})
    assert response.status_code == 303
    assert response.headers["location"] == "https://example.com/reset"
    assert "recovery_code=code" in response.headers["set-cookie"]
    assert "Secure" in response.headers["set-cookie"]
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert await EmailVerificationRecord.filter(account_id=account.id).exists()
    assert not (await AccountRecord.get(id=account.id)).email_verified


@pytest.mark.anyio
async def test_recovery_completion_accepts_code_without_session_and_hides_secrets(database):
    class RecoveryStore:
        async def recover_password(self, code, password, sessions):
            return await AccountRecord.get(email="member@example.com") if code == "valid" else None

    await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    app = create_management_application(account_store=cast(AccountStore, RecoveryStore()))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        bad = await client.post(
            "/api/v1/password-recovery/complete", json={"code": "bad", "password": STORE_CREDENTIAL}
        )
        invalid = await client.post(
            "/api/v1/password-recovery/complete", json={"code": "private-code", "password": SHORT_CREDENTIAL}
        )
        ok = await client.post(
            "/api/v1/password-recovery/complete", json={"code": "valid", "password": STORE_CREDENTIAL}
        )
    assert bad.status_code == 401
    assert invalid.status_code == 422 and "private-code" not in invalid.text and "short" not in invalid.text
    assert ok.status_code == 200
    assert "access_token" not in ok.json()
    assert await SessionRecord.all().count() == 0


@pytest.mark.anyio
@pytest.mark.parametrize("fail", [False, True])
async def test_recovery_reports_notification_outcome_without_undoing_password(database, fail):
    from auth_guide.accounts.verification import EmailVerificationService
    from auth_guide.email_delivery import EmailDeliveryError

    class Delivery:
        sender = "provider@example.com"

        async def send(self, message, recipients):
            if fail:
                raise EmailDeliveryError("private failure")
            assert recipients == ["member@example.com"]
            assert STORE_CREDENTIAL not in message.as_string()

    class RecoveryStore:
        async def recover_password(self, code, password, sessions):
            return await AccountRecord.get(email="member@example.com")

    await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    service = EmailVerificationService(Delivery(), "https://example.com/verify")
    app = create_management_application(account_store=cast(AccountStore, RecoveryStore()), verification_service=service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await client.post(
            "/api/v1/password-recovery/complete", json={"code": "valid", "password": STORE_CREDENTIAL}
        )
    assert response.status_code == 200
    assert "notification" not in response.json()
    await app.state.delivery_dispatcher.aclose()
    assert "private failure" not in response.text


@pytest.mark.anyio
@pytest.mark.parametrize("kind", ["self", "admin"])
@pytest.mark.parametrize("fail", [False, True])
async def test_password_change_routes_report_notification(kind, fail, database):
    from auth_guide.accounts import Grant
    from auth_guide.accounts.models import AccountTokenRecord
    from auth_guide.accounts.tokens import generate_account_token
    from auth_guide.accounts.verification import EmailVerificationService
    from auth_guide.email_delivery import EmailDeliveryError

    class Delivery:
        sender = "provider@example.com"

        async def send(self, message, recipients):
            if fail:
                raise EmailDeliveryError("private failure")
            assert recipients == ["admin@example.com"]
            assert STORE_CREDENTIAL not in message.as_string()

    class ChangeStore:
        async def change_password(self, account, current_password, password, sessions, *, preserve_token_id=None):
            return True

        async def reset_password(self, account, password, *, sessions, preserve_token_id=None):
            account.must_change_password = True
            await account.save(update_fields=["must_change_password"])

    account = await AccountRecord.create(
        email="admin@example.com", password_hash=PASSWORD_HASH, grants=[Grant.ACCOUNTS_MANAGE]
    )
    token = await generate_account_token()
    await AccountTokenRecord.create(
        account=account, label="admin", verifier=token.verifier, scopes=[Grant.ACCOUNTS_MANAGE]
    )
    app = create_management_application(
        account_store=cast(AccountStore, ChangeStore()), verification_service=EmailVerificationService(Delivery(), None)
    )
    url = "/api/v1/accounts/me/password" if kind == "self" else f"/api/v1/accounts/{account.id}/password"
    payload = {"password": STORE_CREDENTIAL}
    if kind == "self":
        payload["current_password"] = TEST_CREDENTIAL
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await client.post(url, headers={"Authorization": f"Bearer {token.raw_value}"}, json=payload)
    assert response.status_code == 200
    assert "notification" not in response.json()
    await app.state.delivery_dispatcher.aclose()
    assert "private failure" not in response.text


@pytest.mark.anyio
async def test_password_api_identifies_current_session_token(database):
    from auth_guide.accounts.sessions import SessionService

    recorded = []

    class ChangeStore:
        async def change_password(self, account, current_password, password, sessions, *, preserve_token_id=None):
            recorded.append(preserve_token_id)
            return True

    account = await AccountRecord.create(
        email="member@example.com", password_hash=PASSWORD_HASH, grants=[], email_verified=True
    )
    sessions = SessionService()
    issued = await sessions.create(account)
    session = await sessions.resolve_access(issued.access_token)
    app = create_management_application(account_store=cast(AccountStore, ChangeStore()), session_service=sessions)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await client.post(
            "/api/v1/accounts/me/password",
            headers={"Authorization": f"Bearer {issued.account_token}"},
            json={"current_password": TEST_CREDENTIAL, "password": STORE_CREDENTIAL},
        )
    assert response.status_code == 200
    assert session is not None
    assert recorded == [session.account_token_id]


@pytest.mark.anyio
async def test_recovery_request_does_not_wait_for_smtp(database):
    import asyncio

    from auth_guide.accounts.verification import EmailVerificationService

    started, release = asyncio.Event(), asyncio.Event()

    class Delivery:
        sender = "provider@example.com"

        async def send(self, message, recipients):
            started.set()
            await release.wait()

    await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    service = EmailVerificationService(Delivery(), "https://example.com/verify", "https://example.com/recover")
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), verification_service=service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await asyncio.wait_for(
            client.post("/api/v1/password-recovery", json={"email": "member@example.com"}), 0.2
        )
        assert response.status_code == 202
        await asyncio.wait_for(started.wait(), 1)
        release.set()
        await app.state.delivery_dispatcher.aclose()


@pytest.mark.anyio
async def test_password_notification_does_not_delay_success(database):
    import asyncio

    from auth_guide.accounts.verification import EmailVerificationService

    started, release = asyncio.Event(), asyncio.Event()

    class Delivery:
        sender = "provider@example.com"

        async def send(self, message, recipients):
            started.set()
            await release.wait()

    account = await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])

    class RecoveryStore:
        async def recover_password(self, code, password, sessions):
            return account

    app = create_management_application(
        account_store=cast(AccountStore, RecoveryStore()),
        verification_service=EmailVerificationService(Delivery(), None),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await client.post(
            "/api/v1/password-recovery/complete", json={"code": "valid", "password": STORE_CREDENTIAL}
        )
        assert response.status_code == 200
        assert "notification" not in response.json()
        await started.wait()
        release.set()
        await app.state.delivery_dispatcher.aclose()


@pytest.mark.anyio
async def test_later_verification_request_wins_over_delayed_recovery(database, monkeypatch):
    import asyncio

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.verification import EmailVerificationService

    class Delivery:
        sender = "provider@example.com"

        async def send(self, message, recipients):
            pass

    account = await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    service = EmailVerificationService(Delivery(), "https://example.com/verify", "https://example.com/recover")
    original = service.prepare_issue
    started, release = asyncio.Event(), asyncio.Event()

    async def delay_recovery(current, **kwargs):
        if kwargs.get("purpose") == "password_recovery":
            started.set()
            await release.wait()
        return await original(current, **kwargs)

    monkeypatch.setattr(service, "prepare_issue", delay_recovery)
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), verification_service=service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        recovery = asyncio.create_task(client.post("/api/v1/password-recovery", json={"email": account.email}))
        await asyncio.wait_for(started.wait(), 1)
        login = await browser_login(client, json={"email": account.email, "password": TEST_CREDENTIAL})
        assert login.status_code == 202
        release.set()
        assert (await recovery).status_code == 202
        await app.state.delivery_dispatcher.aclose()
    record = await EmailVerificationRecord.get(account_id=account.id)
    assert record.purpose == "email_verification"


@pytest.mark.anyio
async def test_verification_login_does_not_wait_for_smtp(database):
    import asyncio

    from auth_guide.accounts.verification import EmailVerificationService

    started, release = asyncio.Event(), asyncio.Event()

    class Delivery:
        sender = "provider@example.com"

        async def send(self, message, recipients):
            started.set()
            await release.wait()

    account = await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    service = EmailVerificationService(Delivery(), "https://example.com/verify")
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), verification_service=service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await asyncio.wait_for(
            browser_login(client, json={"email": account.email, "password": TEST_CREDENTIAL}), 0.2
        )
        assert response.status_code == 202
        assert response.json() == {"status": "verification_requested"}
        await asyncio.wait_for(started.wait(), 1)
        release.set()
        await app.state.delivery_dispatcher.aclose()


@pytest.mark.anyio
async def test_wrong_password_does_not_prevent_earlier_recovery_request(database, monkeypatch):
    import asyncio

    from auth_guide.accounts.models import EmailVerificationRecord
    from auth_guide.accounts.verification import EmailVerificationService

    class Delivery:
        sender = "provider@example.com"

        async def send(self, message, recipients):
            pass

    account = await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    service = EmailVerificationService(Delivery(), "https://example.com/verify", "https://example.com/recover")
    original = service.prepare_issue
    started, release = asyncio.Event(), asyncio.Event()

    async def delay_recovery(current, **kwargs):
        started.set()
        await release.wait()
        return await original(current, **kwargs)

    monkeypatch.setattr(service, "prepare_issue", delay_recovery)
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), verification_service=service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        recovery = asyncio.create_task(client.post("/api/v1/password-recovery", json={"email": account.email}))
        await asyncio.wait_for(started.wait(), 1)
        wrong = await browser_login(client, json={"email": account.email, "password": WRONG_CREDENTIAL})
        assert wrong.status_code == 401
        release.set()
        assert (await recovery).status_code == 202
        await app.state.delivery_dispatcher.aclose()
    assert (await EmailVerificationRecord.get(account_id=account.id)).purpose == "password_recovery"
