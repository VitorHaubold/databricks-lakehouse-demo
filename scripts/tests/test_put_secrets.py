import pytest
from put_secrets import main

KEY = "fred-key-value"


class FakeCli:
    def __init__(self, fail_on: str | None = None):
        self.calls: list[tuple[list[str], str | None]] = []
        self.fail_on = fail_on

    def __call__(self, argv: list[str], stdin: str | None = None) -> str:
        self.calls.append((argv, stdin))
        if self.fail_on and self.fail_on in argv:
            raise RuntimeError("databricks failed: RESOURCE_DOES_NOT_EXIST")
        return ""


def test_writes_the_key_to_every_scope_on_stdin(capsys):
    cli = FakeCli()
    assert main([], run=cli, environ={"FRED_API_KEY": KEY}) == 0
    assert cli.calls == [
        (["databricks", "secrets", "put-secret", f"supply_chain_{env}", "fred_api_key"], KEY)
        for env in ("dev", "staging", "prod")
    ]
    out = capsys.readouterr()
    assert "wrote supply_chain_prod/fred_api_key" in out.out
    assert KEY not in out.out + out.err


def test_only_the_listed_environments():
    cli = FakeCli()
    assert main(["--envs", "dev"], run=cli, environ={"FRED_API_KEY": KEY}) == 0
    assert [argv[3] for argv, _ in cli.calls] == ["supply_chain_dev"]


def test_missing_variable_writes_nothing(capsys):
    cli = FakeCli()
    assert main([], run=cli, environ={"FRED_API_KEY": ""}) == 1
    assert cli.calls == []
    assert "FRED_API_KEY" in capsys.readouterr().err


@pytest.mark.parametrize("envs", ["qa", "dev,", "dev,prod,prod"])
def test_unknown_or_repeated_environment_fails(envs):
    cli = FakeCli()
    assert main(["--envs", envs], run=cli, environ={"FRED_API_KEY": KEY}) == 1
    assert cli.calls == []


def test_cli_failure_never_prints_the_value(capsys):
    cli = FakeCli(fail_on="supply_chain_staging")
    assert main([], run=cli, environ={"FRED_API_KEY": KEY}) == 1
    err = capsys.readouterr().err
    assert "RESOURCE_DOES_NOT_EXIST" in err
    assert KEY not in err
