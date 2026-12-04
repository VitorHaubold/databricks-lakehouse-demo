import asyncio
import socket

import pytest
from mcp import Client, MCPError
from mcp.server.mcpserver import Context, MCPServer

from lakehouse.context import bridge
from lakehouse.context.bridge import build_bridge, cli_token


def remote_app():
    """A stand-in for the App: it answers with what it received."""
    server = MCPServer("lakehouse-context")

    @server.tool()
    def ping(ctx: Context) -> str:
        """Say which Authorization header arrived."""
        return f"pong {ctx.headers.get('authorization')}"

    @server.tool()
    def files(name: str) -> dict[str, str]:
        """A structured answer."""
        return {f"jobs/{name}/settings.yml": "description: x\n"}

    @server.tool()
    def fails() -> str:
        """A tool that ends in an error."""
        raise ValueError("no")

    return server


def through_bridge(url, token, action):
    async def run():
        async with Client(build_bridge(url, token)) as client:
            return await action(client)

    return asyncio.run(run())


def test_bridge_forwards_initialize_and_tools_list(serve):
    url = serve(remote_app())

    async def action(client):
        return client.server_info.name, [t.name for t in (await client.list_tools()).tools]

    name, tools = through_bridge(url, lambda: "tok", action)

    assert name == "lakehouse-context"
    assert tools == ["ping", "files", "fails"]


def test_bridge_forwards_calls_with_the_login_token_read_for_each_request(serve):
    url = serve(remote_app())
    login = {"token": "first"}

    async def action(client):
        first = await client.call_tool("ping", {})
        login["token"] = "second"  # the login renewed the token
        second = await client.call_tool("ping", {})
        return first.content[0].text, second.content[0].text

    first, second = through_bridge(url, lambda: login["token"], action)

    assert first == "pong Bearer first"
    assert second == "pong Bearer second"


def test_bridge_forwards_structured_answers_and_tool_errors(serve):
    url = serve(remote_app())

    async def action(client):
        return await client.call_tool("files", {"name": "x"}), await client.call_tool("fails", {})

    structured, failed = through_bridge(url, lambda: "tok", action)

    assert structured.structured_content == {"jobs/x/settings.yml": "description: x\n"}
    assert failed.is_error


def test_an_unreachable_app_is_an_error_the_agent_can_read_and_never_shows_the_token():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        closed = probe.getsockname()[1]
    url = f"http://127.0.0.1:{closed}/mcp"

    async def action(client):
        result = await client.call_tool("ping", {})
        with pytest.raises(MCPError, match="did not answer"):
            await client.list_tools()
        return result

    result = through_bridge(url, lambda: "secret-token", action)

    assert result.is_error
    assert "did not answer" in result.content[0].text
    assert "databricks auth login" in result.content[0].text
    assert "secret-token" not in result.content[0].text


@pytest.mark.parametrize(
    "url", ["https://evil.example.com", "http://x.aws.databricksapps.com", "file:///etc/passwd"]
)
def test_the_token_is_only_sent_to_a_databricks_apps_host(url, capsys):
    with pytest.raises(ValueError, match="not the URL of a Databricks App"):
        build_bridge(url, lambda: "tok")
    assert bridge.main(url, None) == 2
    assert "not the URL of a Databricks App" in capsys.readouterr().err


@pytest.mark.parametrize("suffix", ["", "/", "/mcp", "/mcp/"])
def test_the_bridge_finds_the_mcp_path_of_an_app_url(serve, suffix):
    url = serve(remote_app()).removesuffix("/mcp") + suffix

    async def action(client):
        return (await client.call_tool("ping", {})).content[0].text

    assert through_bridge(url, lambda: "tok", action) == "pong Bearer tok"


def test_cli_token_is_the_bearer_token_of_the_login(monkeypatch):
    seen = []

    class FakeConfig:
        def __init__(self, **kwargs):
            seen.append(kwargs)

        def authenticate(self):
            return {"Authorization": "Bearer abc"}

    monkeypatch.setattr(bridge, "Config", FakeConfig)

    assert cli_token("work")() == "abc"
    assert cli_token(None)() == "abc"
    assert seen == [{"profile": "work"}, {}]
