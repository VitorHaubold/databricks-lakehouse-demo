# lakehouse.tasks

## Purpose
The wheel's command line, and what ties the jobs together. It runs `dq_checks`, the last task of the orchestrator, `context_graph` (the one task of the job `<project>_context`, which writes the job graph; the body lives in `lakehouse.context`) and `restart_context_app` (the one task of the nightly job that restarts the context App; the body lives in `lakehouse.context`). `dq_checks`: it fails the run on a failed quality rule of this run, a table whose columns differ from what the jobs declare (schema drift) or a table or view that breaks a consumer contract. It also finds every job folder under `--jobs-dir` by itself and merges what each declares; nothing names a job. It is the only place that reads command-line arguments or environment variables. It holds no business logic: a job's own checks are a step of that job (for example the `09_gold_checks` step of a mart in the jobs repo).

## Public entry
`__init__.py` exports:
- `main(argv=None) -> int`: the `lakehouse-task` command. `--task`, `--env` and `--domain` are required. `--jobs-dir` (the folder holding the job folders; in the bundle `${workspace.file_path}/jobs`) is required by `dq_checks` and `context_graph` only (without it they exit 2). `--app-name` (required by `restart_context_app`, which exits 2 without it) is the App it stops and starts. The task's `Names` is `ops_names(env, domain)` (`<env>_ops.<domain>`); there is no `--catalog`. `--run-id` is optional. An unknown `--task` exits 2. Returns 0; a failed task records a `failed` row in `ops.pipeline_runs` and raises.
- `build_tasks(jobs_dir, app_name=None) -> dict[str, Callable[[TaskContext], int]]`: the wheel tasks, built per call, nothing at import time. `restart_context_app` is there when `app_name` is given: it stops and starts the App with a `WorkspaceClient()` (the identity the job runs as, which must manage the App; `databricks-sdk` comes with the Databricks runtime) and records its run in `ops.pipeline_runs`. With a `jobs_dir` there are also `dq_checks`, which discovers the declarations under `jobs_dir` when it runs, and `context_graph`, over the job files under `jobs_dir` and the wheel's version (`lakehouse-platform`). A `jobs_dir` with no job folder fails either task with `ValueError("no job folders under ...")`.
- `dq_checks(ctx, declared, contract, resolve) -> int`: the check itself, for tests with explicit declarations; `resolve` turns a table id into its full name (the command passes `lakehouse.config.resolve` with the environment and domain); returns the number of rule results of this run.
- `discover(jobs_dir, base=None) -> Discovered`: the merge of what every job folder under `jobs_dir` declares (`declared`: columns per table id, such as `silver.items` or `gold.<job>.t`; `contract`; `declared_by`: the owner, `jobs.<name>` or `the platform`). Each job folder may hold a `contract.json` (table or view id to its columns and types, what the app reads); a key that is not a table id raises `ValueError`. A table or contract key defined twice raises `ValueError` naming both jobs; no job folder raises `ValueError`.
- `platform_declared()`: the platform's own tables (`quality.ops_declared()` and `ops.pipeline_runs`), the `base` of `discover`.

## Depends on
`lakehouse.config`, `lakehouse.context` (the task), `lakehouse.quality`, `lakehouse.runtime`, `lakehouse.validate` (`read_job_files`), and the folders under `--jobs-dir`, read from disk (the import-linter contracts stop every other module from importing this one).

## Must not
- Hold business logic: window arithmetic, schemas, rules and task bodies live in their job.
- Swallow exceptions or return an error code: `python_wheel_task` ignores return values, so a failed task must raise.
- Be imported by any other module.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-12-02 | `restart_context_app` is a wheel task here, and `--jobs-dir` is required only by the tasks that read job folders (DECISIONS #90). | The restart job is created by Terraform, which has no job folders to point at; the body lives with the App in `lakehouse.context`. |
| 2026-12-02 | The jobs live in the jobs repo; this module's tests and the Spark tests use the hand-made folders in `tests/fixtures/jobs/` (DECISIONS #89). | No job folder is left in this repo to discover. |
| 2026-11-29 | `dq_checks` is bound here to the merged declarations and the contract (a `functools.partial`, now made from the package's `CHECK_TASKS`). | Only `tasks` sees every package, and no engine or source may import another, so the drift check gets its input here. |
| 2026-11-30 | Discovery replaces registration: `lakehouse.tasks` imports every package under `sources` and `datamarts` and merges its `TASKS`, `CHECK_TASKS`, `DECLARED` and `CONTRACT`; a duplicate name fails naming both packages. A package whose `sql/` or `notebooks/` folder holds the CREATEs needs no Python for the drift check. | Adding a source or mart no longer edits a shared file (DECISIONS #71). |
| 2026-12-01 | `context_graph` is a wheel task here, reading the job files of the installed `jobs` package; `--jobs-dir` follows when the jobs leave the wheel (DECISIONS #84). | The graph is built from what the staging deploy just shipped. |
| 2026-12-01 | A mart became a job folder under `jobs/`. `dq_checks` moved here from the mart, minus the stale-gold and row-count checks (step `09_gold_checks` of the job); discovery lost packages, `TASKS` and `CHECK_TASKS`; `contract.json` is read from the job folder (DECISIONS #82). | Nothing else is left in `datamarts/`, so discovery reads only job folders. |
| 2026-12-01 | The jobs folder is a path, not an installed package: `--jobs-dir` is required, `DECLARED`, `DECLARED_BY` and `TASKS` are gone (tests call `discover`), and an empty folder fails loudly (DECISIONS #86). | The jobs leave the wheel and, later, the repo; a wrong path must not check nothing. |
