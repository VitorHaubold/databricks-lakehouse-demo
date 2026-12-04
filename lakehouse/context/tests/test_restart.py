from types import SimpleNamespace

import pytest

from lakehouse.context.restart import AppRestartError, restart_app


class FakeApps:
    """The apps API of a Databricks client: an App that takes a few polls to stop and to start.
    `script` lists the (compute, app) states a `get` returns after `start`; the last one repeats."""

    def __init__(self, compute="ACTIVE", start_script=(("STARTING", "UNAVAILABLE"),)):
        self.compute, self.app = compute, "RUNNING"
        self.start_script = list(start_script)
        self.calls: list[str] = []
        self.polls_until_stopped = 0

    def get(self, name):
        if self.compute == "STOPPING":
            self.polls_until_stopped -= 1
            if self.polls_until_stopped <= 0:
                self.compute = "STOPPED"
        elif self.calls and self.calls[-1] == "start" and self.start_script:
            state = self.start_script.pop(0) if len(self.start_script) > 1 else self.start_script[0]
            self.compute, self.app = state
        return SimpleNamespace(
            compute_status=SimpleNamespace(
                state=SimpleNamespace(value=self.compute), message="compute says hello"
            ),
            app_status=SimpleNamespace(
                state=SimpleNamespace(value=self.app), message="app says hello"
            ),
        )

    def stop(self, name):
        self.calls.append("stop")
        self.compute, self.polls_until_stopped = "STOPPING", 2

    def start(self, name):
        assert self.compute == "STOPPED", "an App must be stopped before it is started"
        self.calls.append("start")


def restart(apps, give_up_seconds=600):
    sleeps = []
    client = SimpleNamespace(apps=apps)
    rows = restart_app(client, "mcp-lakehouse-context", give_up_seconds, sleeps.append)
    return rows, sleeps


def test_a_running_app_is_stopped_then_started_and_the_task_waits_until_it_runs():
    apps = FakeApps(
        start_script=[("STARTING", "UNAVAILABLE"), ("ACTIVE", "DEPLOYING"), ("ACTIVE", "RUNNING")]
    )

    rows, sleeps = restart(apps)

    assert apps.calls == ["stop", "start"]
    assert rows == 1
    assert apps.app == "RUNNING" and apps.compute == "ACTIVE"
    assert len(sleeps) == 3  # one poll while it stopped, two while it started


def test_an_app_that_already_stopped_itself_is_only_started():
    apps = FakeApps(compute="STOPPED", start_script=[("ACTIVE", "RUNNING")])

    restart(apps)

    assert apps.calls == ["start"]


def test_an_app_that_never_runs_fails_with_what_it_reported():
    apps = FakeApps(start_script=[("ACTIVE", "DEPLOYING")])

    with pytest.raises(AppRestartError, match=r"not running after 20 seconds.*app says hello"):
        restart(apps, give_up_seconds=20)


def test_an_app_that_crashes_on_start_fails_at_once():
    apps = FakeApps(start_script=[("ACTIVE", "CRASHED")])

    with pytest.raises(AppRestartError, match=r"failed while running: .*CRASHED"):
        restart(apps)


def test_a_compute_error_fails_with_its_message():
    apps = FakeApps(start_script=[("ERROR", "UNAVAILABLE")])

    with pytest.raises(AppRestartError, match="compute ERROR: compute says hello"):
        restart(apps)
