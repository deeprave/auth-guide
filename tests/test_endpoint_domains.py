"""Observable endpoint-domain and compatibility contracts."""

from unittest.mock import MagicMock

import httpx
import pytest

from auth_guide.accounts import AccountStore
from auth_guide.management_api import create_management_application


@pytest.mark.anyio
async def test_obsolete_provider_session_routes_are_not_exposed() -> None:
    application = create_management_application()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        for route in ("/api/v1/sessions/login", "/api/v1/sessions/refresh"):
            assert (await client.post(route, json={})).status_code == 404
        assert (await client.get("/api/v1/sessions/me")).status_code == 404
        assert (await client.delete("/api/v1/sessions/me")).status_code == 404
        schema = (await client.get("/api/openapi.json")).json()
    assert "/api/v1/sessions/login" not in schema["paths"]
    assert "/api/v1/sessions/refresh" not in schema["paths"]
    assert "/api/v1/sessions/me" not in schema["paths"]


@pytest.mark.anyio
async def test_existing_operations_move_into_distinct_domains() -> None:
    """Every existing operation has its new location and only Guide retains its old route."""
    provider = {
        ("POST", "/authenticate"),
        ("POST", "/password-recovery"),
        ("POST", "/password-recovery/complete"),
        ("GET", "/accounts/me"),
        ("GET", "/accounts/me/data"),
        ("PUT", "/accounts/me/data"),
        ("PATCH", "/accounts/me/data"),
        ("GET", "/accounts/{account_id}/data"),
        ("PUT", "/accounts/{account_id}/data"),
        ("PATCH", "/accounts/{account_id}/data"),
        ("PATCH", "/accounts/me"),
        ("POST", "/accounts/me/password"),
        ("POST", "/accounts/me/close"),
        ("GET", "/accounts"),
        ("PATCH", "/accounts"),
        ("POST", "/accounts/password"),
        ("DELETE", "/accounts"),
        ("POST", "/accounts/signup"),
        ("GET", "/accounts/{account_id}"),
        ("POST", "/accounts"),
        ("PATCH", "/accounts/{account_id}"),
        ("POST", "/accounts/{account_id}/password"),
        ("DELETE", "/accounts/{account_id}"),
        ("GET", "/tokens"),
        ("POST", "/tokens"),
        ("PATCH", "/tokens/{token_id}"),
        ("DELETE", "/tokens/{token_id}"),
    }
    browser = {
        ("GET", "/email-verification/confirm"),
        ("GET", "/password-recovery/confirm"),
        ("GET", "/session"),
        ("GET", "/session/data"),
        ("PUT", "/session/data"),
        ("PATCH", "/session/data"),
        ("POST", "/session/login"),
        ("POST", "/session/logout"),
        ("POST", "/session/notifications/acknowledge"),
    }
    application = create_management_application()
    actual = {
        (method.upper(), path) for path, operations in application.openapi()["paths"].items() for method in operations
    }
    expected = {(method, f"/api/v1{suffix}") for method, suffix in provider}
    expected |= {(method, f"/rest/v1{suffix}") for method, suffix in browser}
    expected.add(("POST", "/v1/authenticate"))
    assert actual == expected

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        assert (await client.post("/v1/authenticate")).status_code == 401
        assert (await client.get("/v1/sessions/me")).status_code == 404
        assert (await client.get("/v1/email-verification/confirm")).status_code == 404
        assert (await client.get("/api/v1/accounts/me")).status_code == 401
        assert (await client.get("/rest/v1/email-verification/confirm")).status_code == 503


@pytest.mark.anyio
async def test_supplied_prefixes_and_version_control_endpoint_routes() -> None:
    application = create_management_application(api_prefix="/provider", browser_prefix="/browser", api_version="v9")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        assert (await client.get("/provider/v9/accounts/me")).status_code == 401
        assert (await client.get("/browser/v9/email-verification/confirm")).status_code == 503
        assert (await client.get("/api/v1/accounts/me")).status_code == 404
        assert (await client.post("/v1/authenticate")).status_code == 401


@pytest.mark.anyio
@pytest.mark.parametrize(("api_prefix", "version"), [("/api", "v1"), ("/provider", "v9")])
async def test_invalid_credentials_are_redacted_for_composed_routes(api_prefix: str, version: str) -> None:
    """Changing routing inputs must not bypass sensitive validation handling."""
    application = create_management_application(
        account_store=MagicMock(spec=AccountStore), api_prefix=api_prefix, api_version=version
    )
    marker = "sensitive-validation-marker"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        recovery = await client.post(f"{api_prefix}/{version}/password-recovery/complete", json={"code": marker})
    assert recovery.status_code == 422 and recovery.json() == {"detail": "Invalid recovery request"}
    assert marker not in recovery.text


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("api_prefix", "browser_prefix", "version"), [("/api", "/rest", "v1"), ("/provider", "/browser", "v9")]
)
async def test_schemas_describe_only_their_domain_and_guide_exception(
    api_prefix: str, browser_prefix: str, version: str
) -> None:
    application = create_management_application(
        api_prefix=api_prefix, browser_prefix=browser_prefix, api_version=version
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="https://example.test"
    ) as client:
        api = await client.get(f"{api_prefix}/openapi.json")
        browser = await client.get(f"{browser_prefix}/openapi.json")
        assert (await client.get("/openapi.json")).status_code == 404
        assert (await client.get("/docs")).status_code == 404
    assert api.status_code == browser.status_code == 200
    api_paths = api.json()["paths"]
    browser_paths = browser.json()["paths"]
    assert f"{api_prefix}/{version}/accounts/me" in api_paths
    assert "/v1/authenticate" in api_paths
    assert all(path.startswith(f"{api_prefix}/{version}/") or path == "/v1/authenticate" for path in api_paths)
    assert f"{browser_prefix}/{version}/email-verification/confirm" in browser_paths
    assert f"{browser_prefix}/{version}/password-recovery/confirm" in browser_paths
    assert all(path.startswith(f"{browser_prefix}/{version}/") for path in browser_paths)
    assert api_paths[f"{api_prefix}/{version}/accounts/me"]["get"]["security"]
    assert not browser_paths[f"{browser_prefix}/{version}/email-verification/confirm"]["get"].get("security")
    account_data = f"{api_prefix}/{version}/accounts/me/data"
    browser_account_data = f"{browser_prefix}/{version}/accounts/me/data"
    managed_data = f"{api_prefix}/{version}/accounts/{{account_id}}/data"
    browser_managed_data = f"{browser_prefix}/{version}/accounts/{{account_id}}/data"
    session_data = f"{browser_prefix}/{version}/session/data"
    status_schema = browser_paths[f"{browser_prefix}/{version}/session"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    authenticated = next(
        variant for variant in status_schema["oneOf"] if variant["properties"]["authenticated"]["const"]
    )
    assert authenticated["properties"]["data"]["type"] == "object"
    assert f"{api_prefix}/{version}/session/data" not in api_paths
    for method in ("get", "put", "patch"):
        assert api_paths[account_data][method]["security"]
        assert api_paths[managed_data][method]["security"]
        expected = {"BrowserSession": []}
        if method != "get":
            expected["BrowserCSRF"] = []
            assert api_paths[account_data][method]["requestBody"]
            assert browser_paths[session_data][method]["requestBody"]
        assert browser_paths[browser_account_data][method]["security"] == [expected]
        assert browser_paths[browser_managed_data][method]["security"] == [expected]
        assert browser_paths[session_data][method]["security"] == [expected]


def test_public_handoff_url_validation_uses_supplied_browser_namespace(tmp_path) -> None:
    from auth_guide.cli.config import resolve_configuration
    from auth_guide.endpoint_paths import EndpointPaths

    config = tmp_path / "config.toml"
    config.write_text(
        'verification_public_url = "https://provider.example/browser/v9/email-verification/confirm"\n'
        'login_url = "https://provider.example/login"\n'
        'recovery_public_url = "https://provider.example/browser/v9/password-recovery/confirm"\n'
        'reset_url = "https://provider.example/reset"\n'
    )
    paths = EndpointPaths("/provider", "/browser", "v9")
    resolved = resolve_configuration(config, endpoint_paths=paths)
    assert resolved.verification_public_url == "https://provider.example/browser/v9/email-verification/confirm"
    assert resolved.recovery_public_url == "https://provider.example/browser/v9/password-recovery/confirm"
    assert resolved.endpoint_paths == paths
