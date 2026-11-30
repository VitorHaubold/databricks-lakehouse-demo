import pkgutil
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import partial
from importlib import import_module
from pathlib import Path
from types import ModuleType

from lakehouse.quality import Declared, declared_from_job_folder, declared_from_package
from lakehouse.runtime import TaskContext

PARENTS = ("sources", "datamarts")
SQL_FOLDERS = ("conformed",)

Task = Callable[[TaskContext], int]


@dataclass
class Discovered:
    tasks: dict[str, Task] = field(default_factory=dict)
    declared: Declared = field(default_factory=dict)
    contract: Declared = field(default_factory=dict)
    declared_by: dict[str, str] = field(default_factory=dict)  # `schema.table` -> owner


def discover_packages(parents: Iterable[str] = PARENTS) -> list[ModuleType]:
    """Every package under `sources` and `datamarts`, imported, in sorted order per parent.

    Names starting with `_` are skipped. Import errors are raised, never hidden.
    """
    found = []
    for parent in parents:
        for info in sorted(
            pkgutil.iter_modules(import_module(parent).__path__), key=lambda info: info.name
        ):
            if info.ispkg and not info.name.startswith("_"):
                found.append(import_module(f"{parent}.{info.name}"))
    return found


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


def discover(
    parents: Iterable[str] = PARENTS,
    sql_folders: Iterable[str] = SQL_FOLDERS,
    base: Declared | None = None,
) -> Discovered:
    """Merge what every source, mart and SQL folder declares; a duplicate fails loudly.

    A package may export `TASKS` (name -> function of a `TaskContext`), `CHECK_TASKS` (the same,
    for functions that also take `declared=` and `contract=`), `DECLARED` and `CONTRACT`; each is
    optional. Its `sql/` and `notebooks/` folders are read for CREATE statements first, and its
    own `DECLARED` goes on top of them. Each folder under `jobs/` is a job: the CREATEs of its
    `*.sql` and `*.ipynb` steps are declared, owned as `jobs.<name>`. `base` is the platform's own
    declarations.
    """
    result = Discovered(declared=dict(base or {}))
    owners = {"table": dict.fromkeys(result.declared, "the platform"), "task": {}, "contract": {}}
    checks: dict[str, Callable[..., int]] = {}
    packages = [(module.__name__, module) for module in discover_packages(parents)]
    packages += [(name, None) for name in sql_folders]
    for name, module in packages:
        own = declared_from_package(name)
        own.update(getattr(module, "DECLARED", {}))
        _merge(result.declared, owners["table"], own, name, "table")
        _merge(result.tasks, owners["task"], getattr(module, "TASKS", {}), name, "task")
        _merge(checks, owners["task"], getattr(module, "CHECK_TASKS", {}), name, "task")
        _merge(result.contract, owners["contract"], getattr(module, "CONTRACT", {}), name, "table")
    for name, folder in discover_job_folders():
        own = declared_from_job_folder(name, folder)
        _merge(result.declared, owners["table"], own, name, "table")
    result.declared_by = dict(owners["table"])
    for task, function in checks.items():
        result.tasks[task] = partial(function, declared=result.declared, contract=result.contract)
    return result
