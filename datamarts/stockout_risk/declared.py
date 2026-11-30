import json
from importlib import resources

from datamarts.stockout_risk.tables import TABLES
from lakehouse.quality import Declared, declared_from_specs, normalize_type

PACKAGE = "datamarts.stockout_risk"


def _contract() -> Declared:
    """The columns and types the app reads, per table or view (`contract.json`)."""
    raw = json.loads(resources.files(PACKAGE).joinpath("contract.json").read_text())
    return {
        name: {col: normalize_type(kind) for col, kind in cols.items()}
        for name, cols in raw.items()
    }


# The columns `dq_checks` expects in the silver tables this mart creates from Python specs. The
# tables of its `sql/` and `notebooks/` folders are read from those files by `lakehouse.tasks`
# (views are not listed: they are re-created on every run). `CONTRACT` is what the app reads.
DECLARED: Declared = declared_from_specs("silver", TABLES)
CONTRACT: Declared = _contract()
