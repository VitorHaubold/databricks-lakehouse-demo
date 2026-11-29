"""Write source API keys into the supply_chain_<env> secret scopes without printing them.

Values come from environment variables (`make source-secrets` loads `.env`), go to the `databricks`
CLI on stdin, never in argv, and are never printed. Terraform creates the scopes and their readers
(infra/databricks/platform/secrets.tf) but never sees a value. Re-running overwrites the keys.
"""

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence

Runner = Callable[[list[str], str | None], str]

# Environment variable -> key in every scope. A new source adds its line here and in .env.example.
SECRETS = {"FRED_API_KEY": "fred_api_key"}
ENVIRONMENTS = ("dev", "staging", "prod")


def _run_cli(argv: list[str], stdin: str | None = None) -> str:
    """Run a command, return stdout. On failure raise with stderr only."""
    done = subprocess.run(argv, input=stdin, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"{argv[0]} failed: {done.stderr.strip()}")
    return done.stdout


def _environments(text: str) -> list[str]:
    envs = text.split(",")
    if any(env not in ENVIRONMENTS for env in envs) or len(set(envs)) != len(envs):
        raise ValueError(f"--envs must be a comma list of {', '.join(ENVIRONMENTS)} (got '{text}')")
    return envs


def main(
    argv: Sequence[str] | None = None,
    *,
    run: Runner = _run_cli,
    environ: Mapping[str, str] = os.environ,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--envs", default=",".join(ENVIRONMENTS), help="comma list of scopes")
    args = parser.parse_args(argv)
    try:
        envs = _environments(args.envs)
        missing = [name for name in SECRETS if not environ.get(name)]
        if missing:
            raise ValueError(f"set {', '.join(missing)} in .env first")
        for env in envs:
            for variable, key in SECRETS.items():
                scope = f"supply_chain_{env}"
                run(["databricks", "secrets", "put-secret", scope, key], environ[variable])
                print(f"wrote {scope}/{key}")
    except (RuntimeError, ValueError) as error:
        # Messages hold names or CLI stderr; never a value.
        print(f"put_secrets: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
