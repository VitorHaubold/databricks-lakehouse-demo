import json
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path

from lakehouse.quality import Declared, declared_from_job_folder, normalize_type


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


def discover_job_folders() -> list[tuple[str, str]]:
    """`(owner, path)` of every folder under `jobs/`, sorted; names starting with `_` or `.` and
    `__pycache__` are skipped."""
    folders = [
        entry
        for root in import_module("jobs").__path__
        for entry in Path(root).iterdir()
        if entry.is_dir() and not entry.name.startswith(("_", ".")) and entry.name != "__pycache__"
    ]
    return [(f"jobs.{entry.name}", str(entry)) for entry in sorted(folders, key=lambda e: e.name)]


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


def discover(base: Declared | None = None) -> Discovered:
    """Merge what every job folder under `jobs/` declares; a duplicate fails loudly.

    The CREATEs of its `*.sql` and `*.ipynb` steps are declared, owned as `jobs.<name>`, and an
    optional `contract.json` lists what a consumer relies on. `base` is the platform's own
    declarations.
    """
    result = Discovered(declared=dict(base or {}))
    owners = {"table": dict.fromkeys(result.declared, "the platform"), "contract": {}}
    for name, folder in discover_job_folders():
        _merge(
            result.declared, owners["table"], declared_from_job_folder(name, folder), name, "table"
        )
        _merge(result.contract, owners["contract"], _contract(folder), name, "table")
    result.declared_by = dict(owners["table"])
    return result
