"""Create the three environment catalogs with SQL, so Terraform can adopt them.

Free Edition's catalogs API can't create a catalog on Default Storage, but SQL can
(docs/LIMITATIONS_LOG.md). Run through `make catalogs` before `make tf-platform`; the
platform stack imports the catalogs and manages them from then on.
"""

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence

DOMAIN_VARIABLE = "TF_VAR_domain"
ENVIRONMENTS = ("dev", "staging", "prod")
COMMENT = (
    "{title} domain, {env} environment. "
    "Shared by several repos; managed by infra/databricks/platform."
)  # the same text as the platform stack's catalogs.tf

Runner = Callable[[list[str]], str]


def _run_cli(argv: list[str]) -> str:
    result = subprocess.run(argv, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"{argv[0]} failed: {result.stderr.strip()}")
    return result.stdout


def statement(env: str, domain: str) -> str:
    """The SQL that creates one environment's catalog `<env>_<domain>`, if it doesn't exist yet."""
    title = domain[0].upper() + domain[1:].replace("_", " ")
    comment = COMMENT.format(title=title, env=env).replace("'", "''")
    return f"CREATE CATALOG IF NOT EXISTS {env}_{domain} COMMENT '{comment}'"


def create_catalog(env: str, domain: str, warehouse_id: str, run: Runner = _run_cli) -> str:
    """Run the statement on the warehouse; return its final state."""
    body = {
        "warehouse_id": warehouse_id,
        "statement": statement(env, domain),
        "wait_timeout": "50s",
    }
    output = run(
        ["databricks", "api", "post", "/api/2.0/sql/statements", "--json", json.dumps(body)]
    )
    status = json.loads(output).get("status", {})
    if status.get("state") != "SUCCEEDED":
        error = status.get("error", {}).get("message", "no error message")
        raise RuntimeError(f"{env}_{domain}: {status.get('state')}: {error}")
    return status["state"]


def main(argv: Sequence[str] | None = None, *, run: Runner = _run_cli) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--domain",
        default=os.environ.get(DOMAIN_VARIABLE),
        help="data domain in snake_case; the catalogs are <env>_<domain>",
    )
    args = parser.parse_args(argv)
    if not args.domain:
        print("pass --domain or set TF_VAR_domain; load .env first", file=sys.stderr)
        return 1
    warehouse_id = os.environ.get("DATABRICKS_WAREHOUSE_ID", "")
    if not warehouse_id:
        print("DATABRICKS_WAREHOUSE_ID is empty; load .env first", file=sys.stderr)
        return 1
    try:
        for env in ENVIRONMENTS:
            state = create_catalog(env, args.domain, warehouse_id, run)
            print(f"{env}_{args.domain}: {state}")
    except RuntimeError as error:
        print(f"create_catalogs: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
