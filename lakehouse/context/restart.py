"""Restart the context App: stop it, wait until it is stopped, start it, wait until it runs.

On Free Edition an App stops 24 hours after each start, so a scheduled job (the wheel task
`restart_context_app`, daily at 04:00 UTC) starts it again before that. A restart takes about two
minutes.
"""

import time
from collections.abc import Callable
from typing import Any

POLL_SECONDS = 5
GIVE_UP_SECONDS = 600


class AppRestartError(RuntimeError):
    """The App did not stop, start or run again; the message says what it reported."""


def _state(status: Any) -> str:
    state = getattr(status, "state", None)
    return str(getattr(state, "value", state))


def _message(app: Any) -> str:
    parts = [
        f"compute {_state(app.compute_status)}: {getattr(app.compute_status, 'message', '')}",
        f"app {_state(app.app_status)}: {getattr(app.app_status, 'message', '')}",
    ]
    return "; ".join(parts)


def _wait(
    client: Any, name: str, done: Callable[[Any], bool], what: str, give_up: int, sleep: Callable
) -> None:
    """Poll the App until `done(app)`; fail on an error state or after `give_up` seconds."""
    waited = 0
    while True:
        app = client.apps.get(name)
        if done(app):
            return
        compute, application = _state(app.compute_status), _state(app.app_status)
        if compute == "ERROR" or (compute == "ACTIVE" and application == "CRASHED"):
            raise AppRestartError(f"App {name} failed while {what}: {_message(app)}")
        if waited >= give_up:
            raise AppRestartError(
                f"App {name} was not {what} after {give_up} seconds: {_message(app)}"
            )
        sleep(POLL_SECONDS)
        waited += POLL_SECONDS


def restart_app(
    client: Any,
    name: str,
    give_up_seconds: int = GIVE_UP_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Stop the App `name` (not when it is already stopped), start its last deployment and wait
    until it is `RUNNING`. `client` is a Databricks `WorkspaceClient`. Raises `AppRestartError`
    when the App reports an error or does not get there in `give_up_seconds`; returns 1."""
    app = client.apps.get(name)
    if _state(app.compute_status) not in ("STOPPED", "STOPPING"):
        client.apps.stop(name)
    _wait(
        client,
        name,
        lambda a: _state(a.compute_status) == "STOPPED",
        "stopped",
        give_up_seconds,
        sleep,
    )
    client.apps.start(name)
    _wait(
        client,
        name,
        lambda a: _state(a.compute_status) == "ACTIVE" and _state(a.app_status) == "RUNNING",
        "running",
        give_up_seconds,
        sleep,
    )
    return 1
