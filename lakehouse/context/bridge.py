"""`lakehouse-context --bridge <url>`: a stdio MCP server on the laptop that forwards `tools/list`
and `tools/call` to the context App's `/mcp` over streamable HTTP.

Each forwarded request opens its own short session with `Authorization: Bearer <token>`, where
the token comes from the engineer's Databricks CLI login. A new session each time means an App
that restarted overnight needs no reconnect, and the token is read for every request, so one that
is about to expire is renewed. The token is never logged, and it is only ever sent to a Databricks
Apps host over https (or to a loopback address, for tests).
"""

import asyncio
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit

from databricks.sdk.core import Config
from mcp import ClientSession, MCPError, stdio_server, types
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
from mcp.server.lowlevel import Server

APPS_DOMAIN = ".databricksapps.com"
LOOPBACK = ("127.0.0.1", "localhost", "::1")
INTERNAL_ERROR = -32603
NO_LOGIN = "Run `databricks auth login` (and set DATABRICKS_CONFIG_PROFILE to that profile)."

Token = Callable[[], str]


def endpoint(url: str) -> str:
    """The `/mcp` URL of the App at `url`. Raises `ValueError` for a URL that is not an https
    Databricks Apps address, because the Databricks token goes there (a loopback address may use
    http)."""
    parts = urlsplit(url.strip())
    host = parts.hostname or ""
    secure = parts.scheme == "https" and host.endswith(APPS_DOMAIN)
    if not (secure or (parts.scheme == "http" and host in LOOPBACK)):
        raise ValueError(
            f"{url!r} is not the URL of a Databricks App: expected https://<app>{APPS_DOMAIN}"
        )
    path = parts.path.rstrip("/")
    return parts._replace(path=path if path.endswith("/mcp") else f"{path}/mcp").geturl()


def cli_token(profile: str | None) -> Token:
    """A function that returns the access token of the Databricks login `profile` (None: the
    default login). The SDK runs `databricks auth token` and keeps the token until shortly before
    it expires, so every call returns one that is valid."""
    config: list[Config] = []

    def token() -> str:
        if not config:
            config.append(Config(profile=profile) if profile else Config())
        header = config[0].authenticate().get("Authorization", "")
        if not header.startswith("Bearer "):
            raise PermissionError(f"The Databricks login gave no token. {NO_LOGIN}")
        return header.removeprefix("Bearer ")

    return token


@asynccontextmanager
async def _remote(url: str, token: Token) -> AsyncIterator[ClientSession]:
    """A session with the App; every request it sends carries a fresh token."""

    def sign(request: Any) -> Any:
        request.headers["Authorization"] = f"Bearer {token()}"
        return request

    async with (
        create_mcp_http_client(auth=sign) as http,
        streamable_http_client(url, http_client=http) as streams,
        ClientSession(streams[0], streams[1]) as session,
    ):
        await session.initialize()
        yield session


def _reason(error: BaseException) -> str:
    """One line that says why the App could not be reached; never the token."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    text = " ".join(str(error).split())[:200] or type(error).__name__
    return f"The context App did not answer ({type(error).__name__}: {text}). {NO_LOGIN}"


def build_bridge(url: str, token: Token) -> Server:
    """The stdio-facing server: `tools/list` and `tools/call` go to the App at `url`, and a
    failure to reach it comes back as an error the agent can read."""
    target = endpoint(url)

    async def list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        try:
            async with _remote(target, token) as session:
                return await session.list_tools()
        except Exception as error:
            raise MCPError(INTERNAL_ERROR, _reason(error)) from error

    async def call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        try:
            async with _remote(target, token) as session:
                return await session.call_tool(params.name, params.arguments or {})
        except Exception as error:
            text = types.TextContent(type="text", text=_reason(error))
            return types.CallToolResult(content=[text], is_error=True)

    return Server(
        "lakehouse-context",
        instructions="Call start_here first.",
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


async def _serve(server: Server) -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main(url: str, profile: str | None) -> int:
    """Serve the bridge on stdin and stdout until the client closes them."""
    try:
        server = build_bridge(url, cli_token(profile))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    asyncio.run(_serve(server))
    return 0
