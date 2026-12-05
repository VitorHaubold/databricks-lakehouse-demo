import json
import stat
from pathlib import Path

import pytest
import sp_secrets
from sp_secrets import create_secret, main, set_env_values

ENV_EXAMPLE = Path(__file__).parents[2] / ".env.example"
SECRET = "dose1234secretvalue5678"
APP_IDS = {
    "sp_stockout_radar_app": ("11", "app-uuid-app"),
    "sp_stockout_radar_staging": ("22", "app-uuid-staging"),
    "sp_stockout_radar_prod": ("33", "app-uuid-prod"),
}


@pytest.fixture(autouse=True)
def project(monkeypatch):
    monkeypatch.setenv("TF_VAR_project", "stockout_radar")
    monkeypatch.setenv("TF_VAR_domain", "sample_retail")


class FakeCli:
    """Stands in for the databricks and gh CLIs; records every call as (argv, stdin)."""

    def __init__(self, known=APP_IDS):
        self.calls: list[tuple[list[str], str | None]] = []
        self.known = known

    def __call__(self, argv: list[str], stdin: str | None = None) -> str:
        self.calls.append((argv, stdin))
        if argv[:2] == ["databricks", "service-principals"]:
            name = argv[argv.index("--filter") + 1].removeprefix("displayName eq ")
            if name not in self.known:
                return "[]"
            sp_id, app_id = self.known[name]
            return json.dumps([{"id": sp_id, "applicationId": app_id, "displayName": name}])
        if argv[:2] == ["databricks", "service-principal-secrets-proxy"]:
            return json.dumps({"id": "s1", "secret": SECRET, "status": "ACTIVE"})
        return ""


def test_set_env_values_replaces_and_keeps_comments(tmp_path):
    original = ENV_EXAMPLE.read_text()
    env = tmp_path / ".env"
    env.write_text(original)

    set_env_values(
        env, {"DATABRICKS_APP_CLIENT_ID": "abc-123", "DATABRICKS_APP_CLIENT_SECRET": SECRET}
    )

    before, after = original.splitlines(), env.read_text().splitlines()
    assert len(before) == len(after)
    changed = [(b, a) for b, a in zip(before, after, strict=True) if b != a]
    assert len(changed) == 2
    ids, secrets = changed
    assert ids[1].startswith("DATABRICKS_APP_CLIENT_ID=abc-123 ")
    assert ids[1].endswith("# written by: make sp-secrets")
    assert secrets[1].startswith(f"DATABRICKS_APP_CLIENT_SECRET={SECRET}")
    assert secrets[1].endswith("# written by: make sp-secrets")
    assert stat.S_IMODE(env.stat().st_mode) == 0o600


def test_set_env_values_appends_missing_keys(tmp_path):
    env = tmp_path / ".env"
    env.write_text("A=1\n# note\nB=2  # keep")

    set_env_values(env, {"B": "9", "C": "3"})

    assert env.read_text() == "A=1\n# note\nB=9  # keep\nC=3\n"


@pytest.mark.parametrize("value", ["a b", 'a"b', "a'b", "a#b", "a\nb", "a\tb"])
def test_set_env_values_rejects_unsafe_values(tmp_path, value):
    env = tmp_path / ".env"
    env.write_text("A=1\n")

    with pytest.raises(ValueError, match="A"):
        set_env_values(env, {"A": value})

    assert env.read_text() == "A=1\n"


def test_create_secret_parses_cli_json():
    cli = FakeCli()

    result = create_secret("sp_stockout_radar_app", cli)

    assert result == ("app-uuid-app", SECRET)
    assert [argv for argv, _ in cli.calls] == [
        [
            "databricks",
            "service-principals",
            "list",
            "--filter",
            "displayName eq sp_stockout_radar_app",
            "-o",
            "json",
        ],
        [
            "databricks",
            "service-principal-secrets-proxy",
            "create",
            "11",
            "--lifetime",
            "7776000s",
            "-o",
            "json",
        ],
    ]


def test_create_secret_fails_when_sp_missing():
    with pytest.raises(RuntimeError, match=r"sp_stockout_radar_app.*make tf-domain"):
        create_secret("sp_stockout_radar_app", FakeCli(known={}))


def test_github_target_passes_secrets_on_stdin_only(tmp_path):
    cli = FakeCli()

    code = main(
        [
            "--targets",
            "github",
            "--repo",
            "me/stockout-radar",
            "--env-file",
            str(tmp_path / ".env"),
        ],
        run=cli,
    )

    assert code == 0
    gh = [(argv, stdin) for argv, stdin in cli.calls if argv[0] == "gh"]
    assert len(gh) == 4
    assert all(SECRET not in " ".join(argv) for argv, _ in cli.calls)
    assert gh[0] == (
        [
            "gh",
            "secret",
            "set",
            "DATABRICKS_CLIENT_ID",
            "--env",
            "sample_retail-staging",
            "--repo",
            "me/stockout-radar",
        ],
        "app-uuid-staging",
    )
    assert [(a[3], a[5], s) for a, s in gh] == [
        ("DATABRICKS_CLIENT_ID", "sample_retail-staging", "app-uuid-staging"),
        ("DATABRICKS_CLIENT_SECRET", "sample_retail-staging", SECRET),
        ("DATABRICKS_CLIENT_ID", "sample_retail-prod", "app-uuid-prod"),
        ("DATABRICKS_CLIENT_SECRET", "sample_retail-prod", SECRET),
    ]
    assert not (tmp_path / ".env").exists()


def test_github_target_needs_a_repository(monkeypatch, capsys):
    monkeypatch.delenv("TF_VAR_github_repository", raising=False)
    cli = FakeCli()

    assert main(["--targets", "github"], run=cli) == 1

    assert "TF_VAR_github_repository" in capsys.readouterr().err
    assert cli.calls == []


def test_main_never_prints_secret(tmp_path, capsys):
    env = tmp_path / ".env"
    env.write_text("DATABRICKS_APP_CLIENT_ID=\nDATABRICKS_APP_CLIENT_SECRET=\n")

    code = main(["--targets", "env", "--env-file", str(env)], run=FakeCli())

    out = capsys.readouterr()
    assert code == 0
    assert SECRET not in out.out + out.err
    assert "wrote DATABRICKS_APP_CLIENT_SECRET to" in out.out
    assert f"DATABRICKS_APP_CLIENT_SECRET={SECRET}" in env.read_text()


def test_cli_failure_returns_one_without_leaking_stdout(capsys):
    def failing(argv, stdin=None):
        raise RuntimeError(f"{argv[0]} failed: boom")

    assert main(["--targets", "env", "--env-file", "unused"], run=failing) == 1
    assert "failed: boom" in capsys.readouterr().err


def test_default_runner_reports_stderr_only(tmp_path):
    with pytest.raises(RuntimeError, match="sh failed: oops") as err:
        sp_secrets._run_cli(["sh", "-c", "echo topsecret; echo oops >&2; exit 3"])
    assert "topsecret" not in str(err.value)


def test_project_flag_names_the_service_principals(tmp_path):
    cli = FakeCli(known={"sp_other_app": ("11", "app-uuid-app")})

    code = main(
        ["--targets", "env", "--project", "other", "--env-file", str(tmp_path / ".env")], run=cli
    )

    assert code == 0
    assert "displayName eq sp_other_app" in cli.calls[0][0]


def test_main_needs_a_project(monkeypatch, capsys):
    monkeypatch.delenv("TF_VAR_project", raising=False)

    assert main(["--targets", "env"], run=FakeCli()) == 1

    assert "TF_VAR_project" in capsys.readouterr().err


def test_github_targets_are_domain_environments(tmp_path):
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    (jobs / "platform.yml").write_text("version: 3.0.0\ndomain: other_domain\nproject: other\n")
    known = {
        "sp_other_staging": ("22", "app-uuid-staging"),
        "sp_other_prod": ("33", "app-uuid-prod"),
    }
    cli = FakeCli(known=known)

    code = main(["--targets", "github", "--repo", "me/platform", "--jobs-root", str(jobs)], run=cli)

    assert code == 0
    gh = [argv for argv, _ in cli.calls if argv[0] == "gh"]
    assert {(a[3], a[5], a[7]) for a in gh} == {
        (name, f"other_domain-{env}", "me/platform")
        for name in ("DATABRICKS_CLIENT_ID", "DATABRICKS_CLIENT_SECRET")
        for env in ("staging", "prod")
    }
