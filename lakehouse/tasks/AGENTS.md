# lakehouse.tasks

## Purpose
The job's command line: parses the arguments, builds the `TaskContext` and runs one task. It discovers every package under `sources/` and `datamarts/` and merges what each exports into the `TASKS` registry and the `DECLARED` schema of every table; nothing names a source or mart. It is the only place that reads command-line arguments or environment variables, and the only one that uses `dbutils`, except that a source's task code reads its own API key from its secret scope (root AGENTS.md, DECISIONS #67). It holds no business logic.

## Public entry
`__init__.py` exports:
- `main(argv=None) -> int`: the `stockout-radar-task` command. `--task`, `--env` are required; `--catalog` defaults to `catalog_for(env)`; `--run-id`, `--as-of-date` are optional. `--landing-root`, `--checkpoint-root` and `--no-autoloader` are for local tests only. Returns 0; a failed task raises.
- `TASKS`: `dict[str, Callable[[TaskContext], int]]` of job task names, every `TASKS` entry of every package plus its `CHECK_TASKS` bound to the merged `DECLARED` and `CONTRACT` (today `dq_checks`). Task functions raise on any failure.
- `DECLARED`: `dict[str, dict[str, str]]`, the columns of every table the pipeline creates, keyed `schema.table`: `quality.ops_declared()`, `ops.pipeline_runs` (from `runtime.CREATE_RUNS`), then per package the tables of its `sql/*.sql` and `notebooks/*.ipynb` (`quality.declared_from_package`) with its own `DECLARED` on top, and the same for `conformed/` and for every `jobs/<name>/` folder (`quality.declared_from_job_folder`).
- `DECLARED_BY`: `dict[str, str]`, the owner of each table of `DECLARED` (`sources.m5`, `conformed`, `jobs.<name>`, `the platform`).
- `discover_packages(parents=("sources", "datamarts")) -> list[ModuleType]`: the imported packages, sorted by name within each parent, skipping names that start with `_`. Tests use it to put every source and mart together (`tests/pipeline_parts.py`).
- `discover(parents, sql_folders, base) -> Discovered`: the merge itself (`tasks`, `declared`, `contract`), for tests with a throwaway package. A package exports `TASKS`, `CHECK_TASKS` (functions that also take `declared=` and `contract=`), `DECLARED`, `CONTRACT`, all optional. Order: sources, then marts, then `conformed/`, then `jobs/` folders (names starting with `_` skipped). A task, table or contract key defined twice raises `ValueError` naming both packages.

## Depends on
`lakehouse.config`, `lakehouse.quality`, `lakehouse.runtime`, and the `__init__.py` of every package found under `sources/` and `datamarts/`, imported by discovery (the import-linter contracts stop every other module from importing them).

## Must not
- Hold business logic: window arithmetic, schemas, rules and task bodies live in their source or mart.
- Swallow exceptions or return an error code: `python_wheel_task` ignores return values, so a failed task must raise.
- Be imported by any other module.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-29 | `dq_checks` is bound here to the merged declarations and the contract (a `functools.partial`, now made from the package's `CHECK_TASKS`). | Only `tasks` sees every package, and no engine or source may import another, so the drift check gets its input here. |
| 2026-11-30 | Discovery replaces registration: `lakehouse.tasks` imports every package under `sources` and `datamarts` and merges its `TASKS`, `CHECK_TASKS`, `DECLARED` and `CONTRACT`; a duplicate name fails naming both packages. A package whose `sql/` or `notebooks/` folder holds the CREATEs needs no Python for the drift check. | Adding a source or mart no longer edits a shared file (DECISIONS #71). |
