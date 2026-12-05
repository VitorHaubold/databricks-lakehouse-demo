"""Create the twelve layer catalogs with SQL, so Terraform can adopt them.

Free Edition's catalogs API can't create a catalog on Default Storage, but SQL can
(docs/LIMITATIONS_LOG.md). Run through `make catalogs` before `make tf-shared`; the shared
stack imports the catalogs `<env>_<layer>` and manages them from then on.
"""

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence

ENVIRONMENTS = ("dev", "staging", "prod")
LAYERS = ("bronze", "silver", "gold", "ops")
# The same text as the shared stack's catalogs.tf, so the import changes nothing.
COMMENT = (
    "{title} layer, {env} environment. Shared by every domain; managed by infra/databricks/shared."
)

Runner = Callable[[list[str]], str]


def _run_cli(argv: list[str]) -> str:
    result = subprocess.run(argv, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"{argv[0]} failed: {result.stderr.strip()}")
    return result.stdout


def statement(env: str, layer: str) -> str:
    """The SQL that creates the catalog `<env>_<layer>`, if it doesn't exist yet."""
    comment = COMMENT.format(title=layer.capitalize(), env=env)
    return f"CREATE CATALOG IF NOT EXISTS {env}_{layer} COMMENT '{comment}'"


def create_catalog(env: str, layer: str, warehouse_id: str, run: Runner = _run_cli) -> str:
    """Run the statement on the warehouse; return its final state."""
    body = {
        "warehouse_id": warehouse_id,
        "statement": statement(env, layer),
        "wait_timeout": "50s",
    }
    output = run(
        ["databricks", "api", "post", "/api/2.0/sql/statements", "--json", json.dumps(body)]
    )
    status = json.loads(output).get("status", {})
    if status.get("state") != "SUCCEEDED":
        error = status.get("error", {}).get("message", "no error message")
        raise RuntimeError(f"{env}_{layer}: {status.get('state')}: {error}")
    return status["state"]


def main(argv: Sequence[str] | None = None, *, run: Runner = _run_cli) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.parse_args(argv)
    warehouse_id = os.environ.get("DATABRICKS_WAREHOUSE_ID", "")
    if not warehouse_id:
        print("DATABRICKS_WAREHOUSE_ID is empty; load .env first", file=sys.stderr)
        return 1
    try:
        for env in ENVIRONMENTS:
            for layer in LAYERS:
                state = create_catalog(env, layer, warehouse_id, run)
                print(f"{env}_{layer}: {state}")
    except RuntimeError as error:
        print(f"create_catalogs: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
