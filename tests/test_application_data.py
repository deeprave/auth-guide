import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest
from tortoise import Tortoise

from auth_guide import management_api as management_api_module
from auth_guide.accounts import AccountTokenRecord, generate_account_token
from auth_guide.accounts import application_data as application_data_module
from auth_guide.accounts.application_data import DataValidationError, read_application_data
from auth_guide.accounts.models import AccountRecord, SessionRecord
from auth_guide.accounts.sessions import SessionService
from auth_guide.browser_csrf import issue_csrf_token
from auth_guide.management_api import create_management_application

PASSWORD_HASH = "$argon2id$v=19$m=65536,t=3,p=4$MDEyMzQ1Njc4OWFiY2RlZg$PjSoTrIgSEYn0GfJ1m5dwCJmQtOaMjFFTIwHP6GJwrs"

DOCUMENT = {
    "theme": "dark",
    "preferences": {"format": "compact", "methods": ["one", "two"], "note": None},
    "other": {"nested": None},
}


@pytest.mark.anyio
async def test_whole_and_selected_reads_preserve_json_and_distinct_nulls():
    record = AccountRecord(data=DOCUMENT | {"verification": None})

    assert await read_application_data(record) == DOCUMENT | {"verification": None}
    selected = await read_application_data(record, "theme,preferences.format,preferences.missing,missing")
    assert selected == {
        "theme": "dark",
        "preferences": {"format": "compact", "missing": None},
        "missing": None,
    }
    assert await read_application_data(record, "verification") == {"verification": None}
    assert await read_application_data(record, "verification.missing") == {"verification": {"missing": None}}


@pytest.mark.anyio
async def test_projection_supports_arrays_overlaps_and_prefix_wins():
    record = AccountRecord(data=DOCUMENT)

    assert await read_application_data(record, "preferences.methods,theme,missing.leaf") == {
        "preferences": {"methods": ["one", "two"]},
        "theme": "dark",
        "missing": {"leaf": None},
    }
    assert await read_application_data(record, "preferences,preferences.format") == {
        "preferences": DOCUMENT["preferences"]
    }
    assert await read_application_data(record, "other.nested") == {"other": {"nested": None}}


@pytest.mark.anyio
async def test_read_does_not_include_provider_record_fields_or_mutate_source():
    record = AccountRecord(
        email="member@example.com",
        password_hash="provider-secret",
        data={"theme": "dark", "preferences": {"format": "compact"}},
    )

    selected = await read_application_data(record, "preferences.format")

    assert selected == {"preferences": {"format": "compact"}}
    assert "password_hash" not in selected and "email" not in selected
    assert record.data["preferences"] == {"format": "compact"}


@pytest.mark.anyio
async def test_invalid_fields_are_rejected_without_echoing_data():
    record = AccountRecord(data={"private": "stored-secret"})
    for fields in ("", ".", "theme.", ".theme", "theme..format", "theme,,format"):
        try:
            await read_application_data(record, fields)
        except DataValidationError as error:
            assert error.code == "invalid_fields"
            assert "stored-secret" not in str(error)
        else:
            raise AssertionError("invalid field selection was accepted")


@pytest.fixture
async def application_database():
    await Tortoise.init(db_url="sqlite://:memory:", modules={"accounts": ["auth_guide.accounts.models"]})
    await Tortoise.generate_schemas()
    try:
        yield
    finally:
        await Tortoise.close_connections()


async def create_data_account(email: str = "owner@example.com", **data):
    account = await AccountRecord.create(id=uuid4(), email=email, grants=[], password_hash=PASSWORD_HASH, data=data)
    issued = await generate_account_token()
    token = await AccountTokenRecord.create(account=account, label="personal", verifier=issued.verifier, scopes=[])
    return account, token, issued.raw_value


@pytest.mark.anyio
@pytest.mark.parametrize("chunked", [False, True])
async def test_request_body_limit_rejects_oversized_data_before_mutation(application_database, chunked):
    account, _, bearer = await create_data_account(retained=True)
    app = create_management_application(csrf_signing_key="test-key", request_body_limit_bytes=32)
    headers = {"Authorization": f"Bearer {bearer}", "Content-Type": "application/json"}

    async def chunks():
        yield b'{"value":"'
        yield b"x" * 32
        yield b'"}'

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        content = chunks() if chunked else b'{"value":"' + b"x" * 32 + b'"}'
        response = await client.put("/api/v1/accounts/me/data", content=content, headers=headers)
        assert response.status_code == 413
        assert (await AccountRecord.get(id=account.id)).data == {"retained": True}
        assert (
            await client.put("/api/v1/accounts/me/data", content=b'{"ok":true}', headers=headers)
        ).status_code == 204


@pytest.mark.anyio
async def test_default_request_body_limit_is_100000_bytes():
    app = create_management_application()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        assert (await client.post("/api/v1/no-such-route", content=b"x" * 100_000)).status_code == 404
        assert (await client.post("/api/v1/no-such-route", content=b"x" * 100_001)).status_code == 413


def test_request_body_limit_configuration(tmp_path):
    from auth_guide.cli.config import resolve_configuration

    config = tmp_path / "provider.toml"
    assert resolve_configuration(config).request_body_limit_bytes == 100_000
    config.write_text("request_body_limit_bytes = 321\n")
    assert resolve_configuration(config).request_body_limit_bytes == 321
    config.write_text("request_body_limit_bytes = 0\n")
    with pytest.raises(ValueError, match="request_body_limit_bytes"):
        resolve_configuration(config)


@pytest.mark.anyio
@pytest.mark.parametrize("content", [b"", b"{", b"\xff"])
async def test_malformed_patch_and_put_have_distinct_error_codes(application_database, content):
    account, _, bearer = await create_data_account(retained=True)
    app = create_management_application(csrf_signing_key="test-key")
    headers = {"Authorization": f"Bearer {bearer}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        for method, code in (("PATCH", "invalid_patch"), ("PUT", "invalid_data")):
            response = await client.request(method, "/api/v1/accounts/me/data", content=content, headers=headers)
            assert response.status_code == 422
            assert response.json() == {"detail": {"code": code}}
        assert (await AccountRecord.get(id=account.id)).data == {"retained": True}


@pytest.mark.anyio
@pytest.mark.parametrize("owner", ["managed", "session"])
async def test_malformed_patch_reports_invalid_patch_for_managed_and_session_data(application_database, owner):
    account, _, _ = await create_data_account(retained=True)
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        if owner == "session":
            csrf = issue_csrf_token("test-key", issued.access_token, "session")
            client.cookies.set("__Host-session", issued.access_token)
            client.cookies.set("__Host-csrf", csrf)
            route, headers = "/rest/v1/session/data", {"X-CSRF-Token": csrf}
        else:
            account.grants = ["accounts:manage"]
            await account.save(update_fields=["grants"])
            issued_token = await generate_account_token()
            await AccountTokenRecord.create(
                account=account, label="admin", verifier=issued_token.verifier, scopes=account.grants
            )
            target, _, _ = await create_data_account("target@example.com", retained=True)
            route = f"/api/v1/accounts/{target.id}/data"
            headers = {"Authorization": f"Bearer {issued_token.raw_value}"}
        response = await client.patch(route, content=b"{", headers=headers)
        assert response.status_code == 422
        assert response.json() == {"detail": {"code": "invalid_patch"}}
        if owner == "session":
            assert (await SessionRecord.get(id=issued.session_id)).data == {}
        else:
            assert (await AccountRecord.get(id=target.id)).data == {"retained": True}


@pytest.mark.anyio
@pytest.mark.parametrize("invalidity", ["expired", "revoked"])
@pytest.mark.parametrize("route", ["/rest/v1/session/data", "/rest/v1/accounts/me/data"])
async def test_invalid_session_takes_precedence_over_invalid_csrf_header(application_database, invalidity, route):
    account, _, _ = await create_data_account()
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    if invalidity == "expired":
        await SessionRecord.filter(id=issued.session_id).update(
            access_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)
        )
    else:
        await SessionRecord.filter(id=issued.session_id).update(revoked=True)
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
        response = await client.put(route, json={})
        assert response.status_code == 401
        assert "__Host-session=" in response.headers["set-cookie"]
        assert "max-age=0" in response.headers["set-cookie"].lower()


@pytest.mark.anyio
async def test_browser_openapi_describes_authenticated_and_unauthenticated_sessions():
    app = create_management_application(csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        schema = (await client.get("/rest/openapi.json")).json()
        response = schema["paths"]["/rest/v1/session"]["get"]["responses"]["200"]["content"]["application/json"][
            "schema"
        ]
        variants = response["oneOf"]
        authenticated = next(item for item in variants if item["properties"]["authenticated"]["const"] is True)
        unauthenticated = next(item for item in variants if item["properties"]["authenticated"]["const"] is False)
        assert set(authenticated["required"]) == {
            "authenticated",
            "account_id",
            "grants",
            "notifications",
            "access_expires_at",
            "data",
        }
        assert unauthenticated["required"] == ["authenticated"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method", "route", "payload"),
    [
        ("PUT", "/rest/v1/session/data", {}),
        ("PATCH", "/rest/v1/session/data", []),
        ("POST", "/rest/v1/session/logout", None),
        ("POST", "/rest/v1/session/notifications/acknowledge", {"ids": []}),
        ("PUT", "/rest/v1/accounts/me/data", {}),
    ],
)
async def test_invalid_csrf_header_does_not_renew_browser_session(application_database, method, route, payload):
    account, _, _ = await create_data_account()
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    expiry = datetime.now(timezone.utc) + timedelta(seconds=10)
    await SessionRecord.filter(id=issued.session_id).update(access_expires_at=expiry)
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
        response = await client.request(method, route, json=payload)
        assert response.status_code == 403
        assert (await SessionRecord.get(id=issued.session_id)).access_expires_at == expiry


@pytest.mark.anyio
@pytest.mark.parametrize("route", ["/rest/v1/session/data", "/rest/v1/accounts/me/data", "/rest/v1/session/logout"])
async def test_session_without_csrf_cookie_is_unauthenticated_and_not_renewed(application_database, route):
    account, _, _ = await create_data_account()
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    expiry = datetime.now(timezone.utc) + timedelta(seconds=10)
    await SessionRecord.filter(id=issued.session_id).update(access_expires_at=expiry)
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        client.cookies.set("__Host-session", issued.access_token)
        response = await client.post(route) if route.endswith("logout") else await client.get(route)
        assert response.status_code == 401
        assert (await SessionRecord.get(id=issued.session_id)).access_expires_at == expiry


@pytest.mark.anyio
async def test_session_inspection_without_csrf_cookie_starts_login_without_renewing(application_database):
    account, _, _ = await create_data_account()
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    expiry = datetime.now(timezone.utc) + timedelta(seconds=10)
    await SessionRecord.filter(id=issued.session_id).update(access_expires_at=expiry)
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        client.cookies.set("__Host-session", issued.access_token)
        response = await client.get("/rest/v1/session")
        assert response.json() == {"authenticated": False}
        assert "__Host-login" in response.cookies
        assert "__Host-csrf" in response.cookies
        assert (await SessionRecord.get(id=issued.session_id)).access_expires_at == expiry
        client.cookies.set("__Host-session", issued.access_token)
        assert (await client.get("/rest/v1/session/data")).status_code == 401
        assert (await SessionRecord.get(id=issued.session_id)).access_expires_at == expiry


@pytest.mark.anyio
async def test_authenticated_csrf_recovery_route_does_not_exist(application_database):
    account, _, _ = await create_data_account()
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
        assert (await client.get("/rest/v1/session/csrf")).status_code == 404
        schema = (await client.get("/rest/openapi.json")).json()
        assert "/rest/v1/session/csrf" not in schema["paths"]


@pytest.mark.anyio
@pytest.mark.parametrize("grant", ["guide:admin", "accounts:manage"])
async def test_managed_account_data_operations_require_matching_authority(application_database, grant):
    admin, _, _ = await create_data_account("admin@example.com", own=True)
    admin.grants = [grant]
    await admin.save(update_fields=["grants"])
    issued = await generate_account_token()
    await AccountTokenRecord.create(account=admin, label="admin", verifier=issued.verifier, scopes=[grant])
    target, _, _ = await create_data_account("target@example.com", preference="old")
    app = create_management_application(csrf_signing_key="test-key")
    headers = {"Authorization": f"Bearer {issued.raw_value}"}
    route = f"/api/v1/accounts/{target.id}/data"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        assert (await client.get(route, headers=headers)).json() == {"preference": "old"}
        assert (await client.put(route, json={"changed": 1}, headers=headers)).status_code == 204
        assert (
            await client.patch(route, json=[{"op": "add", "path": "/more", "value": 2}], headers=headers)
        ).status_code == 204
        assert (await client.get(route, headers=headers)).json() == {"changed": 1, "more": 2}
        assert (await AccountRecord.get(id=admin.id)).data == {"own": True}


@pytest.mark.anyio
@pytest.mark.parametrize("when", ["before_read", "before_update"])
@pytest.mark.parametrize("outcome", ["deleted", "expired"])
async def test_managed_patch_target_removed_during_write_returns_404(application_database, monkeypatch, when, outcome):
    actor, _, _ = await create_data_account("actor@example.com")
    actor.grants = ["accounts:manage"]
    await actor.save(update_fields=["grants"])
    issued = await generate_account_token()
    await AccountTokenRecord.create(account=actor, label="admin", verifier=issued.verifier, scopes=actor.grants)
    target, _, _ = await create_data_account("target@example.com", retained=True)

    async def remove_target():
        if outcome == "deleted":
            await target.delete()
        else:
            await AccountRecord.filter(id=target.id).update(expires_at=datetime.now(timezone.utc) - timedelta(days=1))

    if when == "before_read":
        original = management_api_module.patch_application_data

        async def remove_before_read(record, operations, *, token_id):
            await remove_target()
            await original(record, operations, token_id=token_id)

        monkeypatch.setattr(management_api_module, "patch_application_data", remove_before_read)
    else:
        original_validate = application_data_module.validate_application_data

        async def remove_before_update(value):
            await remove_target()
            return await original_validate(value)

        monkeypatch.setattr(application_data_module, "validate_application_data", remove_before_update)
    app = create_management_application(csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        response = await client.patch(
            f"/api/v1/accounts/{target.id}/data",
            json=[{"op": "add", "path": "/updated", "value": True}],
            headers={"Authorization": f"Bearer {issued.raw_value}"},
        )
        assert response.status_code == 404


@pytest.mark.anyio
async def test_managed_account_data_denies_before_target_lookup_but_allows_self(application_database):
    owner, _, bearer = await create_data_account()
    target, _, _ = await create_data_account("target@example.com", private=True)
    app = create_management_application(csrf_signing_key="test-key")
    headers = {"Authorization": f"Bearer {bearer}"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        for target_id in (target.id, uuid4()):
            route = f"/api/v1/accounts/{target_id}/data"
            assert (await client.get(route, headers=headers)).status_code == 403
            assert (await client.put(route, json={}, headers=headers)).status_code == 403
            assert (await client.patch(route, json=[], headers=headers)).status_code == 403
        own = f"/api/v1/accounts/{owner.id}/data"
        assert (await client.put(own, json={"mine": True}, headers=headers)).status_code == 204
        assert (await client.get(own, headers=headers)).json() == {"mine": True}


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("account_grants", "token_scopes"),
    [(["guide:admin"], []), ([], ["guide:admin"]), (["guide:admin"], ["accounts:manage"])],
)
async def test_managed_data_requires_same_grant_on_account_and_token(
    application_database, account_grants, token_scopes
):
    actor, _, _ = await create_data_account("actor@example.com")
    actor.grants = account_grants
    await actor.save(update_fields=["grants"])
    issued = await generate_account_token()
    await AccountTokenRecord.create(account=actor, label="test", verifier=issued.verifier, scopes=token_scopes)
    target, _, _ = await create_data_account("target@example.com")
    app = create_management_application(csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        assert (
            await client.get(
                f"/api/v1/accounts/{target.id}/data", headers={"Authorization": f"Bearer {issued.raw_value}"}
            )
        ).status_code == 403


@pytest.mark.anyio
async def test_browser_can_access_managed_data_with_session_authority(application_database):
    actor, _, _ = await create_data_account("actor@example.com")
    actor.grants = ["accounts:manage"]
    await actor.save(update_fields=["grants"])
    target, _, _ = await create_data_account("target@example.com", marker="before")
    sessions = SessionService()
    issued = await sessions.create_browser(actor)
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    csrf = issue_csrf_token("test-key", issued.access_token, "session")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", csrf)
        route = f"/rest/v1/accounts/{target.id}/data"
        assert (await client.get(route)).json() == {"marker": "before"}
        assert (await client.put(route, json={"marker": "after"}, headers={"X-CSRF-Token": csrf})).status_code == 204
        assert (await client.get(route)).json() == {"marker": "after"}


@pytest.mark.anyio
async def test_managed_write_rechecks_grants_after_request_authentication(application_database, monkeypatch):
    actor, _, _ = await create_data_account("actor@example.com")
    actor.grants = ["accounts:manage"]
    await actor.save(update_fields=["grants"])
    issued = await generate_account_token()
    await AccountTokenRecord.create(account=actor, label="test", verifier=issued.verifier, scopes=["accounts:manage"])
    target, _, _ = await create_data_account("target@example.com", retained=True)
    app = create_management_application(csrf_signing_key="test-key")
    entered, release = asyncio.Event(), asyncio.Event()
    original_validate = application_data_module.validate_application_data

    async def hold(value):
        entered.set()
        await release.wait()
        return await original_validate(value)

    monkeypatch.setattr(application_data_module, "validate_application_data", hold)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        pending = asyncio.create_task(
            client.patch(
                f"/api/v1/accounts/{target.id}/data",
                json=[{"op": "add", "path": "/lost", "value": True}],
                headers={"Authorization": f"Bearer {issued.raw_value}"},
            )
        )
        await asyncio.wait_for(entered.wait(), timeout=1)
        actor.grants = []
        await actor.save(update_fields=["grants"])
        release.set()
        assert (await pending).status_code == 403
        assert (await AccountRecord.get(id=target.id)).data == {"retained": True}


@pytest.mark.anyio
async def test_account_data_uses_core_bearer_and_session_data_uses_rest_cookie(application_database):
    account, _, bearer = await create_data_account(preferences={"theme": "dark", "format": "compact"}, internal=False)
    other, _, _ = await create_data_account("other@example.com", marker="other-account")
    sessions = SessionService()
    current = await sessions.create_browser(account)
    alternate = await sessions.create_browser(other)
    await SessionRecord.filter(id=current.session_id).update(data={"window": {"tab": "current"}, "counter": 1})
    await SessionRecord.filter(id=alternate.session_id).update(data={"window": {"tab": "alternate"}})
    application = create_management_application(session_service=sessions, csrf_signing_key="test-key")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        account_response = await client.get(
            "/api/v1/accounts/me/data",
            params={"fields": "preferences.theme,missing"},
            headers={"Authorization": f"Bearer {bearer}"},
        )
        assert account_response.status_code == 200
        assert account_response.json() == {"preferences": {"theme": "dark"}, "missing": None}
        assert account_response.request.url.path != "/rest/v1/session/data"

        client.cookies.set("__Host-session", current.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", current.access_token, "session"))
        current_response = await client.get("/rest/v1/session/data")
        assert current_response.status_code == 200
        assert current_response.json() == {"window": {"tab": "current"}, "counter": 1}
        assert (await client.get("/rest/v1/session")).json()["data"] == {"window": {"tab": "current"}, "counter": 1}
        forwarded_account = await client.get("/rest/v1/accounts/me/data")
        assert forwarded_account.status_code == 200
        assert forwarded_account.json()["preferences"]["format"] == "compact"

        client.cookies.delete("__Host-session")
        client.cookies.set("__Host-session", alternate.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", alternate.access_token, "session"))
        assert (await client.get("/rest/v1/session/data")).json() == {"window": {"tab": "alternate"}}

        client.cookies.delete("__Host-session")
        client.cookies.set("__Host-session", current.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", current.access_token, "session"))
        await SessionRecord.filter(id=current.session_id).update(
            access_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)
        )
        assert (await client.get("/rest/v1/session/data")).status_code == 401
        assert (await client.get("/api/v1/session/data")).status_code == 404
        assert (
            await client.get("/rest/v1/session/data", headers={"Authorization": f"Bearer {bearer}"})
        ).status_code == 401


@pytest.mark.anyio
async def test_data_reads_require_identity_and_return_safe_selector_errors(application_database):
    _, _, bearer = await create_data_account(stored="private-value")
    application = create_management_application(csrf_signing_key="test-key")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        assert (await client.get("/api/v1/accounts/me/data")).status_code == 401
        assert (await client.get("/rest/v1/session/data")).status_code == 401
        response = await client.get(
            "/api/v1/accounts/me/data",
            params={"fields": "bad..path"},
            headers={"Authorization": f"Bearer {bearer}"},
        )
        assert response.status_code == 422
        assert response.json() == {"detail": {"code": "invalid_fields"}}
        assert "private-value" not in response.text


@pytest.mark.anyio
async def test_put_replaces_complete_objects_for_both_identity_types(application_database):
    account, _, bearer = await create_data_account(obsolete="account-old")
    services = SessionService()
    issued = await services.create_browser(account)
    await SessionRecord.filter(id=issued.session_id).update(data={"obsolete": "session-old"})
    application = create_management_application(session_service=services, csrf_signing_key="test-key")
    replacement = {"preferences": {"theme": "light", "choices": [None, True, 2.5]}, "stored": None}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        account_response = await client.put(
            "/api/v1/accounts/me/data", json=replacement, headers={"Authorization": f"Bearer {bearer}"}
        )
        assert account_response.status_code == 204 and account_response.content == b""
        assert (
            await client.get("/api/v1/accounts/me/data", headers={"Authorization": f"Bearer {bearer}"})
        ).json() == replacement

        csrf = issue_csrf_token("test-key", issued.access_token, "session")
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", csrf)
        session_response = await client.put(
            "/rest/v1/session/data", json={"temporary": ["active", None]}, headers={"X-CSRF-Token": csrf}
        )
        assert session_response.status_code == 204 and session_response.content == b""
        assert (await client.get("/rest/v1/session/data")).json() == {"temporary": ["active", None]}


@pytest.mark.anyio
async def test_browser_account_data_mutations_forward_with_csrf_and_no_store(application_database):
    account, _, _ = await create_data_account(old=True)
    services = SessionService()
    issued = await services.create_browser(account)
    application = create_management_application(session_service=services, csrf_signing_key="test-key")
    csrf = issue_csrf_token("test-key", issued.access_token, "session")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", csrf)
        route = "/rest/v1/accounts/me/data"
        assert (await client.put(route, json={"new": 1})).status_code == 403
        replaced = await client.put(route, json={"new": 1}, headers={"X-CSRF-Token": csrf})
        patched = await client.patch(
            route, json=[{"op": "add", "path": "/other", "value": 2}], headers={"X-CSRF-Token": csrf}
        )
        current = await client.get(route)
        assert replaced.status_code == patched.status_code == 204
        assert current.json() == {"new": 1, "other": 2}
        assert all(response.headers["cache-control"] == "no-store" for response in (replaced, patched, current))


@pytest.mark.anyio
async def test_invalid_put_data_does_not_change_the_stored_object(application_database):
    account, _, bearer = await create_data_account(stored="private-value")
    services = SessionService()
    issued = await services.create_browser(account)
    await SessionRecord.filter(id=issued.session_id).update(data={"stored": "session-private"})
    application = create_management_application(session_service=services, csrf_signing_key="test-key")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
        unprotected = await client.put("/rest/v1/session/data", json={"replacement": True})
        assert unprotected.status_code == 403
        assert (await SessionRecord.get(id=issued.session_id)).data == {"stored": "session-private"}

        for body in (["not-object"], {"nested": {"bad.key": True}}, {"arrays": [{"bad,key": 1}]}):
            response = await client.put(
                "/api/v1/accounts/me/data", json=body, headers={"Authorization": f"Bearer {bearer}"}
            )
            assert response.status_code == 422
            assert response.json() == {"detail": {"code": "invalid_data"}}
            assert "private-value" not in response.text
            current = await client.get("/api/v1/accounts/me/data", headers={"Authorization": f"Bearer {bearer}"})
            assert current.json() == {"stored": "private-value"}


@pytest.mark.anyio
async def test_patch_applies_standard_operations_to_both_objects(application_database):
    account, _, bearer = await create_data_account(
        profile={"name": "Ada", "format": "full"}, values=[1, 2], nullable=None, **{"a/b": "/example"}
    )
    services = SessionService()
    issued = await services.create_browser(account)
    await SessionRecord.filter(id=issued.session_id).update(data={"count": 1, "~field": "escaped"})
    application = create_management_application(session_service=services, csrf_signing_key="test-key")
    patch = [
        {"op": "add", "path": "/profile/email", "value": "owner@example.com"},
        {"op": "replace", "path": "/profile/name", "value": "Grace"},
        {"op": "test", "path": "/values/1", "value": 2},
        {"op": "copy", "from": "/profile/format", "path": "/profile/copied"},
        {"op": "move", "from": "/a~1b", "path": "/slash-key"},
        {"op": "remove", "path": "/nullable"},
    ]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        response = await client.patch(
            "/api/v1/accounts/me/data",
            json=patch,
            headers={"Authorization": f"Bearer {bearer}", "Content-Type": "application/json-patch+json"},
        )
        assert response.status_code == 204 and response.content == b""
        current = await client.get("/api/v1/accounts/me/data", headers={"Authorization": f"Bearer {bearer}"})
        assert current.json() == {
            "profile": {"name": "Grace", "format": "full", "email": "owner@example.com", "copied": "full"},
            "values": [1, 2],
            "slash-key": "/example",
        }

        csrf = issue_csrf_token("test-key", issued.access_token, "session")
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", csrf)
        response = await client.patch(
            "/rest/v1/session/data",
            json=[{"op": "replace", "path": "/count", "value": 2}],
            headers={"X-CSRF-Token": csrf},
        )
        assert response.status_code == 204
        assert (await client.get("/rest/v1/session/data")).json() == {"count": 2, "~field": "escaped"}


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("patch", "code"),
    [
        (
            [{"op": "add", "path": "/new", "value": 1}, {"op": "test", "path": "/stored", "value": "wrong"}],
            "invalid_patch",
        ),
        ([{"op": "replace", "path": "/missing", "value": 1}], "invalid_patch"),
        ([{"op": "add", "path": "/new", "value": 1}, {"op": "add", "path": "/x~2", "value": 2}], "invalid_patch"),
        ([{"op": "copy", "from": "/x~2", "path": "/new"}], "invalid_patch"),
        ([{"op": "add", "path": "/nested.invalid", "value": True}], "invalid_data"),
        ({}, "invalid_patch"),
    ],
)
async def test_failed_patch_is_atomic_and_secret_safe(application_database, patch, code):
    account, _, bearer = await create_data_account(stored="stored-secret", nested={"value": None})
    application = create_management_application(csrf_signing_key="test-key")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        response = await client.patch(
            "/api/v1/accounts/me/data", json=patch, headers={"Authorization": f"Bearer {bearer}"}
        )
        assert response.status_code == 422
        assert response.json() == {"detail": {"code": code}}
        assert "stored-secret" not in response.text
        current = await client.get("/api/v1/accounts/me/data", headers={"Authorization": f"Bearer {bearer}"})
        assert current.json() == {"stored": "stored-secret", "nested": {"value": None}}


@pytest.mark.anyio
@pytest.mark.parametrize("owner", ["account", "session"])
@pytest.mark.parametrize("method", ["PUT", "PATCH"])
@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e999"])
async def test_nonfinite_data_is_rejected_without_modification(application_database, owner, method, number):
    account, _, bearer = await create_data_account(stored="private")
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    await SessionRecord.filter(id=issued.session_id).update(data={"stored": "private"})
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    csrf = issue_csrf_token("test-key", issued.access_token, "session")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        route, headers = "/api/v1/accounts/me/data", {"Authorization": f"Bearer {bearer}"}
        if owner == "session":
            client.cookies.set("__Host-session", issued.access_token)
            client.cookies.set("__Host-csrf", csrf)
            route, headers = "/rest/v1/session/data", {"X-CSRF-Token": csrf}
        body = (
            ('{"nested":[{"value":' + number + "}]}")
            if method == "PUT"
            else ('[{"op":"add","path":"/nested","value":[' + number + "]}]")
        )
        response = await client.request(method, route, content=body, headers=headers)
        assert response.status_code == 422
        assert "private" not in response.text
        assert (await client.get(route, headers=headers)).json() == {"stored": "private"}


@pytest.mark.anyio
@pytest.mark.parametrize("owner", ["account", "session"])
async def test_get_selects_slash_bearing_keys_literally(application_database, owner):
    data = {"/theme": "dark", "nested": {"/format": "compact"}}
    account, _, bearer = await create_data_account()
    await AccountRecord.filter(id=account.id).update(data=data)
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    await SessionRecord.filter(id=issued.session_id).update(data=data)
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        route, headers = "/api/v1/accounts/me/data", {"Authorization": f"Bearer {bearer}"}
        if owner == "session":
            client.cookies.set("__Host-session", issued.access_token)
            client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
            route, headers = "/rest/v1/session/data", {}
        response = await client.get(route, params={"fields": "/theme,nested./format"}, headers=headers)
        assert response.status_code == 200
        assert response.json() == data
        assert (await client.get(route, params={"fields": "nested..format"}, headers=headers)).status_code == 422


@pytest.mark.anyio
@pytest.mark.parametrize("owner", ["account", "session"])
async def test_overlapping_patches_to_different_fields_compose(application_database, monkeypatch, owner):
    account, _, bearer = await create_data_account()
    services = SessionService()
    issued = await services.create_browser(account)
    application = create_management_application(session_service=services, csrf_signing_key="test-key")
    original_validate = application_data_module.validate_application_data
    entered, release = asyncio.Event(), asyncio.Event()
    pending = 0

    async def coordinated_validation(value):
        nonlocal pending
        result = await original_validate(value)
        pending += 1
        if pending == 2:
            entered.set()
        await release.wait()
        return result

    monkeypatch.setattr(application_data_module, "validate_application_data", coordinated_validation)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        headers = {"Authorization": f"Bearer {bearer}"}
        route = "/api/v1/accounts/me/data"
        if owner == "session":
            route = "/rest/v1/session/data"
            csrf = issue_csrf_token("test-key", issued.access_token, "session")
            client.cookies.set("__Host-session", issued.access_token)
            client.cookies.set("__Host-csrf", csrf)
            headers = {"X-CSRF-Token": csrf}
        first = asyncio.create_task(
            client.patch(route, json=[{"op": "add", "path": "/first", "value": 1}], headers=headers)
        )
        second = asyncio.create_task(
            client.patch(route, json=[{"op": "add", "path": "/second", "value": 2}], headers=headers)
        )
        await asyncio.wait_for(entered.wait(), timeout=1)
        release.set()
        responses = await asyncio.gather(first, second)
        assert {response.status_code for response in responses} == {204}
        assert (await client.get(route, headers=headers)).json() == {"first": 1, "second": 2}


@pytest.mark.anyio
async def test_patch_tests_the_value_current_at_commit(application_database, monkeypatch):
    account, _, bearer = await create_data_account(version="original")
    application = create_management_application(csrf_signing_key="test-key")
    original_validate = application_data_module.validate_application_data
    entered, release = asyncio.Event(), asyncio.Event()

    async def hold_patch(value):
        if "patched" in value:
            entered.set()
            await release.wait()
        return await original_validate(value)

    monkeypatch.setattr(application_data_module, "validate_application_data", hold_patch)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        headers = {"Authorization": f"Bearer {bearer}"}
        patch_task = asyncio.create_task(
            client.patch(
                "/api/v1/accounts/me/data",
                json=[
                    {"op": "test", "path": "/version", "value": "original"},
                    {"op": "add", "path": "/patched", "value": True},
                ],
                headers=headers,
            )
        )
        await asyncio.wait_for(entered.wait(), timeout=1)
        put_response = await client.put("/api/v1/accounts/me/data", json={"version": "replacement"}, headers=headers)
        release.set()
        patch_response = await patch_task
        assert put_response.status_code == 204
        assert patch_response.status_code == 422
        assert patch_response.json()["detail"]["code"] == "invalid_patch"
        current = await client.get("/api/v1/accounts/me/data", headers=headers)
        assert current.json() == {"version": "replacement"}


@pytest.mark.anyio
async def test_delayed_patch_applies_to_replacement_without_restoring_removed_data(application_database, monkeypatch):
    _, _, bearer = await create_data_account(obsolete=True)
    application = create_management_application(csrf_signing_key="test-key")
    original_validate = application_data_module.validate_application_data
    entered, release = asyncio.Event(), asyncio.Event()

    async def hold_patch(value):
        if value.get("patched") and not entered.is_set():
            entered.set()
            await release.wait()
        return await original_validate(value)

    monkeypatch.setattr(application_data_module, "validate_application_data", hold_patch)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        headers = {"Authorization": f"Bearer {bearer}"}
        patch = asyncio.create_task(
            client.patch(
                "/api/v1/accounts/me/data", json=[{"op": "add", "path": "/patched", "value": True}], headers=headers
            )
        )
        await asyncio.wait_for(entered.wait(), timeout=1)
        replacement = await client.put("/api/v1/accounts/me/data", json={"fresh": True}, headers=headers)
        release.set()
        assert replacement.status_code == 204
        assert (await patch).status_code == 204
        assert (await client.get("/api/v1/accounts/me/data", headers=headers)).json() == {
            "fresh": True,
            "patched": True,
        }
        assert (await client.put("/api/v1/accounts/me/data", json={"last": True}, headers=headers)).status_code == 204
        assert (await client.get("/api/v1/accounts/me/data", headers=headers)).json() == {"last": True}


@pytest.mark.anyio
async def test_inflight_session_patch_cannot_restore_data_after_logout(application_database, monkeypatch):
    account, _, _ = await create_data_account()
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    application = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    original_validate = application_data_module.validate_application_data
    entered, release = asyncio.Event(), asyncio.Event()

    async def hold_patch(value):
        entered.set()
        await release.wait()
        return await original_validate(value)

    monkeypatch.setattr(application_data_module, "validate_application_data", hold_patch)
    csrf = issue_csrf_token("test-key", issued.access_token, "session")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", csrf)
        patch = asyncio.create_task(
            client.patch(
                "/rest/v1/session/data",
                json=[{"op": "add", "path": "/private", "value": True}],
                headers={"X-CSRF-Token": csrf},
            )
        )
        await asyncio.wait_for(entered.wait(), timeout=1)
        assert (await client.post("/rest/v1/session/logout", headers={"X-CSRF-Token": csrf})).status_code == 204
        release.set()
        assert (await patch).status_code == 401
        assert (await SessionRecord.get(id=issued.session_id)).data == {}


@pytest.mark.anyio
async def test_account_data_survives_logout_and_session_data_is_not_shared(application_database):
    account, _, bearer = await create_data_account(preference="dark")
    sessions = SessionService()
    first = await sessions.create_browser(account)
    second = await sessions.create_browser(account)
    await SessionRecord.filter(id=first.session_id).update(data={"private": "first"})
    application = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    csrf = issue_csrf_token("test-key", first.access_token, "session")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        client.cookies.set("__Host-session", first.access_token)
        client.cookies.set("__Host-csrf", csrf)
        assert (await client.post("/rest/v1/session/logout", headers={"X-CSRF-Token": csrf})).status_code == 204
        assert (await SessionRecord.get(id=first.session_id)).data == {}
        client.cookies.set("__Host-session", second.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", second.access_token, "session"))
        assert (await client.get("/rest/v1/session/data")).json() == {}
        assert (await client.get("/rest/v1/accounts/me/data")).json() == {"preference": "dark"}
        assert (await client.get("/api/v1/accounts/me/data", headers={"Authorization": f"Bearer {bearer}"})).json() == {
            "preference": "dark"
        }
    await account.delete()
    assert not await SessionRecord.filter(id=second.session_id).exists()


@pytest.mark.anyio
async def test_inflight_session_patch_cannot_write_after_expiry(application_database, monkeypatch):
    account, _, _ = await create_data_account()
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    entered, release = asyncio.Event(), asyncio.Event()
    original_validate = application_data_module.validate_application_data

    async def hold(value):
        entered.set()
        await release.wait()
        return await original_validate(value)

    monkeypatch.setattr(application_data_module, "validate_application_data", hold)
    csrf = issue_csrf_token("test-key", issued.access_token, "session")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", csrf)
        patch = asyncio.create_task(
            client.patch(
                "/rest/v1/session/data",
                json=[{"op": "add", "path": "/private", "value": True}],
                headers={"X-CSRF-Token": csrf},
            )
        )
        await asyncio.wait_for(entered.wait(), timeout=1)
        await SessionRecord.filter(id=issued.session_id).update(
            access_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)
        )
        release.set()
        assert (await patch).status_code == 401
        assert (await SessionRecord.get(id=issued.session_id)).data == {}


@pytest.mark.anyio
async def test_inflight_account_patch_cannot_write_after_token_revocation(application_database, monkeypatch):
    account, token, bearer = await create_data_account()
    app = create_management_application(csrf_signing_key="test-key")
    entered, release = asyncio.Event(), asyncio.Event()
    original_validate = application_data_module.validate_application_data

    async def hold(value):
        entered.set()
        await release.wait()
        return await original_validate(value)

    monkeypatch.setattr(application_data_module, "validate_application_data", hold)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        patch = asyncio.create_task(
            client.patch(
                "/api/v1/accounts/me/data",
                json=[{"op": "add", "path": "/private", "value": True}],
                headers={"Authorization": f"Bearer {bearer}"},
            )
        )
        await asyncio.wait_for(entered.wait(), timeout=1)
        await token.delete()
        release.set()
        assert (await patch).status_code == 401
        assert (await AccountRecord.get(id=account.id)).data == {}


@pytest.mark.anyio
async def test_expired_session_data_is_inaccessible_and_cleanup_removes_it(application_database):
    account, _, bearer = await create_data_account(preference="retained")
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    await SessionRecord.filter(id=issued.session_id).update(
        data={"session_marker": "private"}, access_expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)
    )
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", issue_csrf_token("test-key", issued.access_token, "session"))
        response = await client.get("/rest/v1/session/data")
        assert response.status_code == 401
        assert "private" not in response.text
        assert (await client.get("/api/v1/accounts/me/data", headers={"Authorization": f"Bearer {bearer}"})).json() == {
            "preference": "retained"
        }
    await sessions.cleanup()
    assert not await SessionRecord.filter(id=issued.session_id).exists()


@pytest.mark.anyio
async def test_session_data_errors_and_logs_do_not_disclose_credentials_or_values(application_database, caplog):
    account, _, _ = await create_data_account()
    sessions = SessionService()
    issued = await sessions.create_browser(account)
    record = await SessionRecord.get(id=issued.session_id)
    await SessionRecord.filter(id=issued.session_id).update(data={"private": "stored-private-value"})
    csrf = issue_csrf_token("test-key", issued.access_token, "session")
    app = create_management_application(session_service=sessions, csrf_signing_key="test-key")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        client.cookies.set("__Host-session", issued.access_token)
        client.cookies.set("__Host-csrf", csrf)
        response = await client.patch(
            "/rest/v1/session/data",
            json=[{"op": "test", "path": "/private", "value": "wrong"}],
            headers={"X-CSRF-Token": csrf},
        )
        assert response.status_code == 422
        for secret in ("stored-private-value", issued.access_token, record.browser_api_token, csrf):
            assert secret and secret not in response.text and secret not in caplog.text
