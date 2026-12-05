"""Create OAuth secrets for the project's service principals and store them without printing them.

`env` writes the app principal's ID and secret into `.env`; `github` sets the staging and prod
principals' ID and secret as secrets of the platform repo's GitHub environments
`<domain>-staging` and `<domain>-prod` (the repo whose workflows deploy the domain). Secrets travel
through the `databricks` and `gh` CLIs only: values go to `gh` on stdin, never in argv, and
nothing secret is printed.
Run through `make sp-secrets` (each run creates a new 90-day secret; old ones expire on their own).
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

from lakehouse.generate import read_settings

Runner = Callable[[list[str], str | None], str]

LIFETIME = "7776000s"  # 90 days
PROJECT_VARIABLE = "TF_VAR_project"
DOMAIN_VARIABLE = "TF_VAR_domain"
CI_STAGES = ("staging", "prod")
REPO_VARIABLE = "TF_VAR_github_repository"
UNSAFE_VALUE = re.compile(r"[\s\"'#]")


def _run_cli(argv: list[str], stdin: str | None = None) -> str:
    """Run a command, return stdout. On failure raise with stderr only (stdout may be a secret)."""
    done = subprocess.run(argv, input=stdin, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"{argv[0]} failed: {done.stderr.strip()}")
    return done.stdout


def set_env_values(path: Path, values: dict[str, str]) -> None:
    """Set KEY=value lines in a dotenv file, keeping comments and other lines; write it as 0600."""
    for key, value in values.items():
        if UNSAFE_VALUE.search(value):
            raise ValueError(
                f"value for {key} has whitespace, a quote or '#'; refusing to write it"
            )
    lines = path.read_bytes().decode().splitlines(keepends=True) if path.exists() else []
    for key, value in values.items():
        pattern = re.compile(rf"^{re.escape(key)}=(.*?)(\s+#.*?)?(\r?\n)?$")
        for i, line in enumerate(lines):
            match = pattern.match(line)
            if match:
                lines[i] = _replace_value(key, value, match)
                break
        else:
            if lines and not lines[-1].endswith("\n"):
                lines[-1] += "\n"
            lines.append(f"{key}={value}\n")
    _write_private(path, "".join(lines))


def _replace_value(key: str, value: str, match: re.Match[str]) -> str:
    new = f"{key}={value}"
    comment, newline = match.group(2), match.group(3) or ""
    if comment:
        comment_column = match.start(2) + len(comment) - len(comment.lstrip())
        new += " " * max(1, comment_column - len(new)) + comment.lstrip()
    return new + newline


def _write_private(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", newline="") as handle:
            handle.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def create_secret(display_name: str, run: Runner = _run_cli) -> tuple[str, str]:
    """Create a 90-day OAuth secret for the named service principal: (application_id, secret)."""
    found = json.loads(
        run(
            [
                "databricks",
                "service-principals",
                "list",
                "--filter",
                f"displayName eq {display_name}",
                "-o",
                "json",
            ],
            None,
        )
        or "[]"
    )
    if len(found) != 1:
        raise RuntimeError(
            f"expected one service principal named {display_name}, found {len(found)}; "
            "run make tf-domain first"
        )
    created = run(
        [
            "databricks",
            "service-principal-secrets-proxy",
            "create",
            found[0]["id"],
            "--lifetime",
            LIFETIME,
            "-o",
            "json",
        ],
        None,
    )
    return found[0]["applicationId"], json.loads(created)["secret"]


def _set_github_secret(name: str, value: str, environment: str, repo: str, run: Runner) -> None:
    run(["gh", "secret", "set", name, "--env", environment, "--repo", repo], value)
    print(f"set {name} in GitHub environment {environment}")


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", default="env,github", help="comma list of: env, github")
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument(
        "--repo",
        default=os.environ.get(REPO_VARIABLE),
        help="the platform repo, <owner>/<name>; holds the environments <domain>-staging and -prod",
    )
    parser.add_argument(
        "--jobs-root", type=Path, help="a jobs repo: its platform.yml gives domain and project"
    )
    parser.add_argument(
        "--domain", default=os.environ.get(DOMAIN_VARIABLE), help="the domain (github target)"
    )
    parser.add_argument(
        "--project",
        default=os.environ.get(PROJECT_VARIABLE),
        help="project name in snake_case; the service principals are sp_<project>_<name>",
    )
    args = parser.parse_args(argv)
    args.targets = {t.strip() for t in args.targets.split(",") if t.strip()}
    return args


def _check(args: argparse.Namespace) -> None:
    if not args.targets or args.targets - {"env", "github"}:
        raise RuntimeError("--targets must be a list of env, github")
    if args.jobs_root:
        settings = read_settings(args.jobs_root)
        args.domain, args.project = settings.domain, settings.project
    if not args.project:
        raise RuntimeError(f"pass --jobs-root or --project, or set {PROJECT_VARIABLE}")
    if "github" in args.targets and not args.repo:
        raise RuntimeError(
            "github target needs --repo or TF_VAR_github_repository (<owner>/<repo>)"
        )
    if "github" in args.targets and not args.domain:
        raise RuntimeError(f"github target needs --jobs-root, --domain or {DOMAIN_VARIABLE}")


def _write_env(args: argparse.Namespace, run: Runner) -> None:
    client_id, secret = create_secret(f"sp_{args.project}_app", run)
    set_env_values(
        args.env_file,
        {"DATABRICKS_APP_CLIENT_ID": client_id, "DATABRICKS_APP_CLIENT_SECRET": secret},
    )
    for key in ("DATABRICKS_APP_CLIENT_ID", "DATABRICKS_APP_CLIENT_SECRET"):
        print(f"wrote {key} to {args.env_file}")


def _write_github(args: argparse.Namespace, run: Runner) -> None:
    for stage in CI_STAGES:
        client_id, secret = create_secret(f"sp_{args.project}_{stage}", run)
        environment = f"{args.domain}-{stage}"
        _set_github_secret("DATABRICKS_CLIENT_ID", client_id, environment, args.repo, run)
        _set_github_secret("DATABRICKS_CLIENT_SECRET", secret, environment, args.repo, run)


def main(argv: Sequence[str] | None = None, *, run: Runner = _run_cli) -> int:
    args = _parse(argv)
    try:
        _check(args)
        if "env" in args.targets:
            _write_env(args, run)
        if "github" in args.targets:
            _write_github(args, run)
    except (RuntimeError, ValueError, KeyError, json.JSONDecodeError) as error:
        # Messages hold names, CLI stderr or JSON positions; never a CLI stdout.
        print(f"sp_secrets: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
