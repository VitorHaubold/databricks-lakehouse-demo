from importlib import import_module

from lakehouse.quality.ddl import (
    Declared,
    declared_from_job_folder,
    declared_from_steps,
    normalize_type,
    parse_create_tables,
)
from lakehouse.quality.reconcile import ReconResult

# The names that need pyspark load on first use, so a laptop without Spark can import the pure
# parts above (`lakehouse.validate`, `lakehouse.context` and its server).
_SPARK_NAMES = {
    "Rule": "rules",
    "RuleResult": "rules",
    "split": "rules",
    "check": "check",
    "check_schemas": "drift",
    "schema_messages": "drift",
    "ensure_ops_tables": "ops_tables",
    "ops_declared": "ops_tables",
    "record": "ops_tables",
    "record_reconciliation": "ops_tables",
}

__all__ = [
    "Declared",
    "ReconResult",
    "Rule",
    "RuleResult",
    "check",
    "check_schemas",
    "declared_from_job_folder",
    "declared_from_steps",
    "ensure_ops_tables",
    "normalize_type",
    "ops_declared",
    "parse_create_tables",
    "record",
    "record_reconciliation",
    "schema_messages",
    "split",
]


def __getattr__(name: str):
    if name in _SPARK_NAMES:
        value = getattr(import_module(f"lakehouse.quality.{_SPARK_NAMES[name]}"), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
