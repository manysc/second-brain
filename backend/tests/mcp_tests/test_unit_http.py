"""Unit tests for `--http`: its config and the shared-token check on the real MCP app (no database)."""
import pytest
from starlette.testclient import TestClient

from app.presentation.mcp.config import (
    ConfigError,
    HttpConfig,
    load_config,
    load_http_config,
)
from app.presentation.mcp.server import create_server

TOKEN = "t" * 32
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}},
}
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


def test_http_config_requires_a_long_token_and_defaults_to_this_machine():
    with pytest.raises(ConfigError, match="BRAIN_MCP_HTTP_TOKEN"):
        load_http_config({"BRAIN_MCP_HTTP_TOKEN": "short"})
    cfg = load_http_config({"BRAIN_MCP_HTTP_TOKEN": TOKEN})
    assert (cfg.host, cfg.port) == ("127.0.0.1", 8765)
    assert TOKEN not in repr(cfg)


def test_http_app_rejects_a_wrong_token_and_serves_the_shared_one():
    http = HttpConfig(host="127.0.0.1", port=8765, token=TOKEN)
    app = create_server(load_config({}), http).streamable_http_app(host=http.host)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        wrong = {**MCP_HEADERS, "Authorization": "Bearer " + "x" * 32}
        assert client.post("/mcp", json=INITIALIZE, headers=wrong).status_code == 401
        ok = client.post("/mcp", json=INITIALIZE, headers={**MCP_HEADERS, "Authorization": f"Bearer {TOKEN}"})
        assert ok.status_code == 200
        assert "brain-assistant" in ok.text
