"""Unit tests for the optional bearer token on the HTTP transport
(`NEWSDATA_MCP_AUTH_TOKEN`).

The HTTP tests build a fresh server per test with the same `auth_options()`
the module-level server uses: the SDK's session manager can run only once per
server instance. The test client addresses the server as `localhost:8000`,
because the SDK's DNS-rebinding check answers 421 to Host names other than
localhost, 127.0.0.1 or [::1] with a port.
"""
import os
import subprocess
import sys

import pytest
from mcp.types import LATEST_PROTOCOL_VERSION
from starlette.testclient import TestClient

from newsdata_mcp import server, settings
from newsdata_mcp._mcp import NewsDataMCP, StaticTokenVerifier, auth_options, mcp

TOKEN = "0123456789abcdef0123456789abcdef"

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": LATEST_PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def _client(token):
    verifier, auth = auth_options(token)
    app = NewsDataMCP(name="auth-test", token_verifier=verifier, auth=auth).streamable_http_app()
    return TestClient(app, base_url="http://localhost:8000")


def _initialize(client, **headers):
    return client.post("/mcp", json=INITIALIZE, headers={**MCP_HEADERS, **headers})


def _assert_unauthorized(response):
    assert response.status_code == 401
    challenge = response.headers["www-authenticate"]
    assert challenge.startswith("Bearer ")
    # No OAuth discovery is advertised: the placeholder issuer is never exposed.
    assert "resource_metadata" not in challenge


# --- reading the variable ---------------------------------------------------

@pytest.mark.parametrize("raw", [None, TOKEN, f"  {TOKEN}\n", "a-b_c.d~e+f/g="])
def test_usable_values_have_no_problem(raw):
    assert settings.auth_token_problem(raw) is None


@pytest.mark.parametrize("raw", ["", "   ", "\n"])
def test_blank_value_is_a_problem(raw):
    assert settings.auth_token_problem(raw) == "NEWSDATA_MCP_AUTH_TOKEN is set but empty"


@pytest.mark.parametrize("raw", ["tökén", "two words", "tab\there", "bell\x07"])
def test_non_ascii_or_spaced_value_is_a_problem(raw):
    assert "printable ASCII without spaces" in settings.auth_token_problem(raw)


def test_usable_token_is_stripped_and_unusable_ones_become_none():
    assert settings.usable_auth_token(f" {TOKEN} \n") == TOKEN
    assert settings.usable_auth_token(None) is None
    assert settings.usable_auth_token("   ") is None
    assert settings.usable_auth_token("two words") is None


# --- the verifier ----------------------------------------------------------

async def test_verifier_accepts_only_the_exact_token():
    verifier = StaticTokenVerifier(TOKEN)
    access = await verifier.verify_token(TOKEN)
    assert access is not None
    assert access.client_id == "newsdata-mcp"
    assert access.scopes == []
    assert await verifier.verify_token(TOKEN[:-1]) is None
    assert await verifier.verify_token(TOKEN + "0") is None
    assert await verifier.verify_token(TOKEN.upper()) is None
    assert await verifier.verify_token("") is None


async def test_verifier_rejects_non_ascii_input_without_raising():
    assert await StaticTokenVerifier(TOKEN).verify_token("tökénÿ") is None


def test_verifier_refuses_an_empty_secret():
    with pytest.raises(ValueError):
        StaticTokenVerifier("")


def test_auth_options_without_a_token_turn_auth_off():
    assert auth_options(None) == (None, None)


def test_auth_options_with_a_token():
    verifier, auth = auth_options(TOKEN)
    assert isinstance(verifier, StaticTokenVerifier)
    assert auth is not None
    assert auth.resource_server_url is None


def test_module_server_follows_the_environment():
    """The module-level server has auth exactly when a usable token is set."""
    assert (mcp.settings.auth is None) == (settings.MCP_AUTH_TOKEN is None)


def test_module_server_requires_the_token_when_the_variable_is_set():
    """The served instance, not only `auth_options()`, is wired to the token.
    Run in a fresh interpreter: settings are read once, at import."""
    code = (
        "from starlette.testclient import TestClient\n"
        "from newsdata_mcp._mcp import mcp\n"
        "client = TestClient(mcp.streamable_http_app(), base_url='http://localhost:8000')\n"
        "print(client.get('/mcp').status_code)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "NEWSDATA_MCP_AUTH_TOKEN": TOKEN},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "401"


# --- the HTTP endpoint -----------------------------------------------------

def test_no_token_configured_leaves_the_endpoint_open_as_before():
    with _client(None) as client:
        response = _initialize(client)
    assert response.status_code == 200
    assert '"serverInfo"' in response.text


def test_right_token_is_accepted():
    with _client(TOKEN) as client:
        response = _initialize(client, Authorization=f"Bearer {TOKEN}")
    assert response.status_code == 200
    assert '"serverInfo"' in response.text


@pytest.mark.parametrize(
    "authorization",
    [
        None,
        f"Bearer {TOKEN[:-1]}",
        "Bearer ",
        f"Basic {TOKEN}",
        TOKEN,
        f"Bearer  {TOKEN}",
        # Raw UTF-8 bytes, as a client would send them (httpx refuses non-ASCII str).
        "Bearer tökén".encode(),
    ],
)
def test_missing_or_wrong_token_gets_401(authorization):
    headers = {} if authorization is None else {"Authorization": authorization}
    with _client(TOKEN) as client:
        response = _initialize(client, **headers)
    _assert_unauthorized(response)


@pytest.mark.parametrize("method", ["GET", "DELETE"])
def test_other_methods_need_the_token_too(method):
    with _client(TOKEN) as client:
        response = client.request(method, "/mcp", headers=MCP_HEADERS)
    _assert_unauthorized(response)


def test_trailing_slash_path_needs_the_token_too():
    with _client(TOKEN) as client:
        response = client.post("/mcp/", json=INITIALIZE, headers=MCP_HEADERS)
    _assert_unauthorized(response)


def test_host_check_still_applies_with_a_valid_token():
    with _client(TOKEN) as client:
        response = _initialize(client, Authorization=f"Bearer {TOKEN}", Host="attacker.example:8000")
    assert response.status_code == 421


@pytest.mark.parametrize("path", ["/.well-known/oauth-protected-resource", "/.well-known/oauth-authorization-server"])
def test_no_oauth_discovery_routes_are_served(path):
    with _client(TOKEN) as client:
        response = client.get(path)
    assert response.status_code == 404


# --- the CLI ---------------------------------------------------------------

@pytest.mark.parametrize("raw", ["", "   ", "two words"])
def test_http_server_refuses_to_start_with_an_unusable_token(monkeypatch, raw):
    monkeypatch.setattr(server, "MCP_AUTH_TOKEN_RAW", raw)
    monkeypatch.setattr("sys.argv", ["newsdata-mcp", "--transport", "streamable-http"])
    started = []
    monkeypatch.setattr(server.mcp, "run", lambda **kwargs: started.append(kwargs))
    with pytest.raises(SystemExit) as exit_info:
        server.main()
    assert "refusing to start the HTTP server" in str(exit_info.value.code)
    assert started == []


def test_stdio_ignores_the_http_token(monkeypatch):
    monkeypatch.setattr(server, "MCP_AUTH_TOKEN_RAW", "")
    monkeypatch.setattr("sys.argv", ["newsdata-mcp"])
    started = []
    monkeypatch.setattr(server.mcp, "run", lambda **kwargs: started.append(kwargs))
    server.main()
    assert started == [{"transport": "stdio"}]


@pytest.mark.parametrize("raw", [None, TOKEN])
def test_http_server_starts_when_unset_or_usable(monkeypatch, raw):
    monkeypatch.setattr(server, "MCP_AUTH_TOKEN_RAW", raw)
    monkeypatch.setattr("sys.argv", ["newsdata-mcp", "--transport", "streamable-http", "--port", "8765"])
    monkeypatch.setattr(server.mcp.settings, "port", server.mcp.settings.port)
    monkeypatch.setattr(server.mcp.settings, "host", server.mcp.settings.host)
    started = []
    monkeypatch.setattr(server.mcp, "run", lambda **kwargs: started.append(kwargs))
    server.main()
    assert started == [{"transport": "streamable-http"}]
    assert server.mcp.settings.port == 8765
