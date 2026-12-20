"""Behaviour tests for the synchronous management CLI client."""

import httpx

import auth_guide.cli.client as client_module
from auth_guide.cli.client import ManagementAPIClient, ManagementClientConfiguration


def test_management_client_returns_a_response_without_an_event_loop(monkeypatch) -> None:
    """A CLI command can complete one request without creating an async runtime."""

    class StubClient:
        """Record a synchronous request and return a prepared response."""

        def __init__(self, **_: object) -> None:
            pass

        def __enter__(self) -> "StubClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def request(self, method: str, path: str, **_: object) -> httpx.Response:
            assert (method, path) == ("GET", "/api/v1/accounts")
            return httpx.Response(200, json={"accounts": []})

    monkeypatch.setattr(client_module.httpx, "Client", StubClient)

    client = ManagementAPIClient(ManagementClientConfiguration("https://provider.example"))

    assert client.request("GET", "/api/v1/accounts") == {"accounts": []}
