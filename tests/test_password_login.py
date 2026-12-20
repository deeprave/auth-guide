"""Behaviour tests for password-to-session login."""

from datetime import datetime, timedelta, timezone
from typing import cast

import httpx
import pytest
from tortoise import Tortoise

from auth_guide.accounts import AccountRecord, AccountStore
from auth_guide.accounts.models import SessionRecord
from auth_guide.management_api import create_management_application

TEST_CREDENTIAL = "correct password"
STORE_CREDENTIAL = "a sufficiently long password"
WRONG_CREDENTIAL = "wrong"
SHORT_CREDENTIAL = "short"

PASSWORD_HASH = "$argon2id$v=19$m=65536,t=3,p=4$MDEyMzQ1Njc4OWFiY2RlZg$PjSoTrIgSEYn0GfJ1m5dwCJmQtOaMjFFTIwHP6GJwrs"


class PasswordStore:
    async def verify_password(self, account: AccountRecord | None, password: str) -> bool:
        return account is not None and account.is_active and password == TEST_CREDENTIAL


@pytest.fixture
async def database():
    await Tortoise.init(db_url="sqlite://:memory:", modules={"accounts": ["auth_guide.accounts.models"]})
    await Tortoise.generate_schemas()
    try:
        yield
    finally:
        await Tortoise.close_connections()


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
            await client.post("/api/v1/sessions/login", json={"email": email, "password": password})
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
        response = await client.post(
            "/api/v1/sessions/login", json={"email": "active@example.com", "password": TEST_CREDENTIAL}
        )
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        result = response.json()
        assert result["must_change_password"] is must_change
        assert result["access_expires_at"] and result["refresh_expires_at"]
        token = await resolve_account_token(result["account_token"])
        assert token is not None and token.scopes == [Grant.ACCOUNTS_READ]
        inspected = await client.get(
            "/api/v1/sessions/me", headers={"Authorization": f"Bearer {result['access_token']}"}
        )
        assert inspected.status_code == 200
        rotated = await client.post("/api/v1/sessions/refresh", json={"refresh_token": result["refresh_token"]})
        assert rotated.status_code == 200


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
            return await client.post(
                "/api/v1/sessions/login", json={"email": email, "password": password, "verification_code": code}
            )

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
        response = await client.post(
            "/api/v1/sessions/login",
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
            return await client.post("/api/v1/sessions/login", json={"email": account.email, "password": password})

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
        response = await client.post(
            "/api/v1/sessions/login", json={"email": account.email, "password": TEST_CREDENTIAL}
        )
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
    original = service.create

    async def change_email_then_create(current, **kwargs):
        changed = await AccountRecord.get(id=current.id)
        changed.email = "new@example.com"
        await changed.save(update_fields=["email"])
        return await original(current, **kwargs)

    monkeypatch.setattr(service, "create", change_email_then_create)
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()), session_service=service)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await client.post(
            "/api/v1/sessions/login", json={"email": account.email, "password": TEST_CREDENTIAL}
        )
    assert response.status_code == 401
    assert await SessionRecord.all().count() == 0


@pytest.mark.anyio
async def test_invalid_request_never_echoes_password_or_code(database):
    app = create_management_application(account_store=cast(AccountStore, PasswordStore()))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await client.post(
            "/api/v1/sessions/login",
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
                bad = await client.post(
                    "/api/v1/sessions/login", json={"email": account.email, "password": WRONG_CREDENTIAL}
                )
                good = await client.post(
                    "/api/v1/sessions/login", json={"email": account.email, "password": STORE_CREDENTIAL}
                )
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
        response = await client.post(
            "/api/v1/sessions/login", json={"email": account.email, "password": TEST_CREDENTIAL}
        )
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
        original_create = sessions.create

        async def delete_then_create(current, **kwargs):
            await current.delete()
            return await original_create(current, **kwargs)

        monkeypatch.setattr(sessions, "create", delete_then_create)
    app = create_management_application(
        account_store=cast(AccountStore, PasswordStore()), verification_service=verification, session_service=sessions
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await client.post("/api/v1/sessions/login", json=payload)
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

    class RecoveryStore:
        async def recover_password(self, code, password, sessions):
            return await AccountRecord.get(email="member@example.com")

    await AccountRecord.create(email="member@example.com", password_hash=PASSWORD_HASH, grants=[])
    app = create_management_application(
        account_store=cast(AccountStore, RecoveryStore()),
        verification_service=EmailVerificationService(Delivery(), None),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await asyncio.wait_for(
            client.post("/api/v1/password-recovery/complete", json={"code": "valid", "password": STORE_CREDENTIAL}), 0.2
        )
        assert response.status_code == 200
        assert "notification" not in response.json()
        await asyncio.wait_for(started.wait(), 1)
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
        login = await client.post("/api/v1/sessions/login", json={"email": account.email, "password": TEST_CREDENTIAL})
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
            client.post("/api/v1/sessions/login", json={"email": account.email, "password": TEST_CREDENTIAL}), 0.2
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
        wrong = await client.post("/api/v1/sessions/login", json={"email": account.email, "password": WRONG_CREDENTIAL})
        assert wrong.status_code == 401
        release.set()
        assert (await recovery).status_code == 202
        await app.state.delivery_dispatcher.aclose()
    assert (await EmailVerificationRecord.get(account_id=account.id)).purpose == "password_recovery"
