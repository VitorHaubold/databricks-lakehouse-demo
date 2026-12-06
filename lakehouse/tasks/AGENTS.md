# lakehouse.tasks

## Purpose
The wheel's command line (`lakehouse-task`) and the glue between modules. It runs `dq_checks` (the last task of the orchestrator) and `context_graph` (the task of the job `<project>_context`; its body lives in `lakehouse.context`). `dq_checks` fails the run on a failed quality rule of this run, a table whose columns differ from what the jobs declare (schema drift), or a table or view that breaks a consumer contract. It finds every job folder under `--jobs-dir` by itself and merges what each declares; nothing names a job. It is the only module that reads command-line arguments or environment variables, and it holds no business logic.

## Public entry
`__init__.py` exports:
- `main(argv=None) -> int`: `--task`, `--env` and `--domain` are required; `--jobs-dir` is required by `dq_checks` and `context_graph` (without it they exit 2); `--run-id` is optional. An unknown `--task` exits 2. A failed task records a `failed` row in `ops.pipeline_runs` and raises.
- `build_tasks(jobs_dir)`: the task functions, built per call; a `jobs_dir` with no job folder fails with `ValueError`.
- `dq_checks(ctx, declared, contract, resolve) -> int`: the check itself, for tests with explicit declarations.
- `discover(jobs_dir, base=None) -> Discovered`: the merge of what every job folder declares (`declared` columns per table id, `contract`, `declared_by`). A job folder may hold a `contract.json` (table or view id to its columns and types). A table or contract key defined twice raises `ValueError` naming both jobs.
- `platform_declared()`: the platform's own tables, the `base` of `discover`.

## Depends on
`lakehouse.config`, `lakehouse.context`, `lakehouse.quality`, `lakehouse.runtime`, `lakehouse.validate`, and the job folders under `--jobs-dir`, read from disk (never imported).

## Must not
- Hold business logic: window arithmetic, schemas, rules and task bodies live in their job.
- Swallow exceptions or return an error code: a failed task must raise.
- Be imported by any other module (import-linter enforces it).

## Decisions
- Discovery replaces registration: `dq_checks` reads the CREATE statements and `contract.json` of every job folder — adding a job edits no shared file.
- `dq_checks` is bound here to the merged declarations and the contract — only `tasks` sees every module, so the drift check gets its input here.
- `--jobs-dir` is a required path and an empty folder fails loudly — a wrong path must not check nothing.
- The tests use the hand-made folders in `tests/fixtures/jobs/` — no job folder lives in this repo.

## Testing
`uv run pytest lakehouse/tasks -q`. Tests use the hand-made folders in `tests/fixtures/jobs/`.
