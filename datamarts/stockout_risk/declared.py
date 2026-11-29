import json
import re
from importlib import resources

from datamarts.stockout_risk.tables import TABLES
from lakehouse.quality import (
    Declared,
    declared_from_specs,
    declared_from_sql_dir,
    normalize_type,
    parse_create_tables,
)

PACKAGE = "datamarts.stockout_risk"
_TARGET = re.compile(r'target\s*=\s*f"\{catalog\}\.(\w+)\.(\w+)"')


def _notebook_tables() -> Declared:
    """Tables the notebooks create: their `CREATE TABLE IF NOT EXISTS {target}` statement."""
    declared: Declared = {}
    for path in resources.files(PACKAGE).joinpath("notebooks").iterdir():
        if not path.name.endswith(".ipynb"):
            continue
        cells = json.loads(path.read_text())["cells"]
        code = "\n".join("".join(c["source"]) for c in cells if c["cell_type"] == "code")
        schema, table = _TARGET.search(code).groups()
        declared.update(parse_create_tables(code.replace("{target}", f"{schema}.{table}")))
    return declared


def _contract() -> Declared:
    """The columns and types the app reads, per table or view (`contract.json`)."""
    raw = json.loads(resources.files(PACKAGE).joinpath("contract.json").read_text())
    return {
        name: {col: normalize_type(kind) for col, kind in cols.items()}
        for name, cols in raw.items()
    }


# The columns `dq_checks` expects in the tables this mart creates (views are not listed: they
# are re-created on every run) and the consumer contract it asserts.
DECLARED: Declared = {
    **declared_from_sql_dir(PACKAGE),
    **_notebook_tables(),
    **declared_from_specs("silver", TABLES),
}
CONTRACT: Declared = _contract()
