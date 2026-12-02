# lakehouse.tasks

## Purpose
The wheel's command line, and what ties the jobs together. It runs `dq_checks`, the last task of the orchestrator, and `context_graph` (the one task of the job `stockout_radar_context`, which writes the job graph; the body lives in `lakehouse.context`). `dq_checks`: it fails the run on a failed quality rule of this run, a table whose columns differ from what the jobs declare (schema drift) or a table or view that breaks a consumer contract. It also finds every job folder under `jobs/` by itself and merges what each declares; nothing names a job. It is the only place that reads command-line arguments or environment variables. It holds no business logic: a job's own checks are a step of that job (for example `jobs/stockout_risk/09_gold_checks.ipynb`).

## Public entry
`__init__.py` exports:
- `main(argv=None) -> int`: the `stockout-radar-task` command. `--task`, `--env` are required; `--catalog` defaults to `catalog_for(env)`; `--run-id` is optional. Returns 0; a failed task records a `failed` row in `ops.pipeline_runs` and raises.
- `TASKS`: `dict[str, Callable[[TaskContext], int]]` of the wheel tasks: `dq_checks`, bound to `DECLARED` and the merged contract, and `context_graph`, bound to the job files of the installed `jobs` package and the wheel's version (`stockout-radar`).
- `dq_checks(ctx, declared, contract) -> int`: the check itself, for tests with explicit declarations; returns the number of rule results of this run.
- `DECLARED`: `dict[str, dict[str, str]]`, the columns of every table the pipeline creates, keyed `schema.table`: `quality.ops_declared()`, `ops.pipeline_runs` (from `runtime.CREATE_RUNS`), then the tables of every `jobs/<name>/` folder (`quality.declared_from_job_folder`).
- `DECLARED_BY`: `dict[str, str]`, the owner of each table of `DECLARED` (`jobs.<name>` or `the platform`).
- `discover(base) -> Discovered`: the merge itself (`declared`, `contract`, `declared_by`), for tests with a throwaway job folder. Each job folder may hold a `contract.json` (table or view to its columns and types, what the app reads). A table or contract key defined twice raises `ValueError` naming both jobs.

## Depends on
`lakehouse.config`, `lakehouse.context` (the task), `lakehouse.quality`, `lakehouse.runtime`, `lakehouse.validate` (`read_job_files`), and the folders under `jobs/`, read from disk (the import-linter contracts stop every other module from importing this one).

## Must not
- Hold business logic: window arithmetic, schemas, rules and task bodies live in their job.
- Swallow exceptions or return an error code: `python_wheel_task` ignores return values, so a failed task must raise.
- Be imported by any other module.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-29 | `dq_checks` is bound here to the merged declarations and the contract (a `functools.partial`, now made from the package's `CHECK_TASKS`). | Only `tasks` sees every package, and no engine or source may import another, so the drift check gets its input here. |
| 2026-11-30 | Discovery replaces registration: `lakehouse.tasks` imports every package under `sources` and `datamarts` and merges its `TASKS`, `CHECK_TASKS`, `DECLARED` and `CONTRACT`; a duplicate name fails naming both packages. A package whose `sql/` or `notebooks/` folder holds the CREATEs needs no Python for the drift check. | Adding a source or mart no longer edits a shared file (DECISIONS #71). |
| 2026-12-01 | `context_graph` is a wheel task here, reading the job files of the installed `jobs` package; `--jobs-dir` follows when the jobs leave the wheel (DECISIONS #84). | The graph is built from what the staging deploy just shipped. |
| 2026-12-01 | The stockout-risk mart became `jobs/stockout_risk/`. `dq_checks` moved here from the mart, minus the stale-gold and row-count checks (step `09_gold_checks` of the job); discovery lost packages, `TASKS` and `CHECK_TASKS`; `contract.json` is read from the job folder (DECISIONS #82). | Nothing else is left in `datamarts/`, so discovery reads only job folders. |
