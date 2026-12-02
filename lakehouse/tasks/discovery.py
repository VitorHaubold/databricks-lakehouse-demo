import json
from dataclasses import dataclass, field
from pathlib import Path

from lakehouse.quality import (
    Declared,
    declared_from_job_folder,
    normalize_type,
    ops_declared,
    parse_create_tables,
)
from lakehouse.runtime import CREATE_RUNS


@dataclass
class Discovered:
    declared: Declared = field(default_factory=dict)
    contract: Declared = field(default_factory=dict)
    declared_by: dict[str, str] = field(default_factory=dict)  # `schema.table` -> owner


def _merge(target: dict, owners: dict, additions: dict, owner: str, kind: str) -> None:
    for key, value in additions.items():
        if key in target:
            raise ValueError(f"The {kind} {key!r} is defined by both {owners[key]} and {owner}")
        target[key] = value
        owners[key] = owner


def discover_job_folders(jobs_dir: Path) -> list[tuple[str, str]]:
    """`(owner, path)` of every folder under `jobs_dir`, sorted; names starting with `_` or `.` and
    `__pycache__` are skipped. Raises `ValueError` when there is none, so a wrong path fails
    loudly instead of checking nothing."""
    folders = [
        entry
        for entry in (jobs_dir.iterdir() if jobs_dir.is_dir() else [])
        if entry.is_dir() and not entry.name.startswith(("_", ".")) and entry.name != "__pycache__"
    ]
    if not folders:
        raise ValueError(f"no job folders under {jobs_dir}")
    return [(f"jobs.{entry.name}", str(entry)) for entry in sorted(folders, key=lambda e: e.name)]


def platform_declared() -> Declared:
    """The columns of the platform's own tables: the `ops` tables and `ops.pipeline_runs`."""
    return {**ops_declared(), **parse_create_tables(CREATE_RUNS.format(table="ops.pipeline_runs"))}


def _contract(folder: str) -> Declared:
    """The columns and types a consumer reads, per table or view, from `contract.json`."""
    path = Path(folder) / "contract.json"
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text())
    return {
        name: {col: normalize_type(kind) for col, kind in cols.items()}
        for name, cols in raw.items()
    }


def discover(jobs_dir: Path, base: Declared | None = None) -> Discovered:
    """Merge what every job folder under `jobs_dir` declares; a duplicate fails loudly.

    The CREATEs of its `*.sql` and `*.ipynb` steps are declared, owned as `jobs.<name>`, and an
    optional `contract.json` lists what a consumer relies on. `base` is the platform's own
    declarations (`platform_declared()`). Raises `ValueError` when `jobs_dir` holds no job folder.
    """
    result = Discovered(declared=dict(base or {}))
    owners = {"table": dict.fromkeys(result.declared, "the platform"), "contract": {}}
    for name, folder in discover_job_folders(jobs_dir):
        _merge(
            result.declared, owners["table"], declared_from_job_folder(name, folder), name, "table"
        )
        _merge(result.contract, owners["contract"], _contract(folder), name, "table")
    result.declared_by = dict(owners["table"])
    return result
