import socket
import threading
import time

import pytest
import uvicorn


@pytest.fixture
def serve():
    """Serve an MCPServer over streamable HTTP on a free local port; returns its /mcp URL.

    HTTP is outside the repo, so the tests talk to a real local server instead of mocking it.
    """
    started: list[uvicorn.Server] = []

    def start(server) -> str:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        config = uvicorn.Config(
            server.streamable_http_app(host="127.0.0.1"),
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
        http = uvicorn.Server(config)
        threading.Thread(target=http.run, daemon=True).start()
        deadline = time.monotonic() + 10
        while not http.started and time.monotonic() < deadline:
            time.sleep(0.02)
        assert http.started, "the local MCP server did not start"
        started.append(http)
        return f"http://127.0.0.1:{port}/mcp"

    yield start
    for http in started:
        http.should_exit = True
