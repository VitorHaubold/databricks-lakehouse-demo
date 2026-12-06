# lakehouse.generate

## Purpose
Writes the bundle's files from a jobs repo: `resources/jobs/<name>.job.yml` for every `jobs/<name>/` folder, the orchestrator `resources/<project>_pipeline.job.yml` (the jobs in `run_after` order, then `dq_checks`), `resources/<project>_context.job.yml` (the task `context_graph`), and the house: `resources/house.yml` (schemas and volumes of staging and prod, with `prevent_destroy` and no grants) and `resources/dev_house.sql` (the same for dev, run once by an engineer). It validates the folders with `lakehouse.validate` first and needs no Spark. A job folder holds numbered steps (`NN_<what>.ipynb` or `.sql`), a `settings.yml`, and optionally a `README.md` and a `contract.json`; folders starting with `_` are not jobs.

## Public entry
`__init__.py` exports:
- `write_all(jobs_root, out_root) -> list[Path]`: reads `jobs_root/platform.yml` and `jobs_root/jobs`, writes under `out_root/resources/`, drops stale `*.job.yml` files and returns the paths written. `ValueError` names every violation: an unknown `run_after` table, a cycle, a taken job name.
- `read_settings(jobs_root) -> PlatformSettings`: `platform.yml` (`version`, `domain`, `project`, `warehouse_groups`, optional `app_marts`). An unknown key, a wrong value or a missing file raises `ValueError`.
- `main(argv=None) -> int`: the command `lakehouse-generate` (`--jobs-root`, default `.`; `--out-root`, default the same); returns 1 when the folders break a rule.

Generated jobs get the parameters `as_of_date`, `run_id`, `env`, `domain` and the namespaces of their kind (`lakehouse.config.bundle_namespaces`), as widgets for notebooks and `:name` parameters for SQL. A `run_after` table becomes a table trigger on its full name. Wheel tasks get `--env ${var.env} --domain ${var.domain}` and `--jobs-dir ${workspace.file_path}/jobs`.

## Depends on
`lakehouse.config` (every catalog and namespace name), `lakehouse.quality` (`declared_from_job_folder`), `lakehouse.validate` (`read_job_files`, `step_names`, `task_key`). `pyyaml`.

## Must not
- Import `lakehouse.tasks`, `lakehouse.runtime`, `lakehouse.context` or `pyspark`, read environment variables or the network.
- Hold a rule about a job folder (those live in `lakehouse.validate`) or spell a catalog or namespace name (`lakehouse.config` builds them).
- Be hand-edited output: generated files carry a header saying so, and the jobs repo's CI fails when the committed ones are stale.
- Accept a `run_after` table that no job creates.

## Decisions
- The generator lives in the wheel and takes the jobs folder as a path — a platform release must hold it, and `run_after` is resolved from the job folders, so no Spark is needed.
- A `platform.yml` `version: X.Y.Z` makes every generated job install that platform release's wheel — the jobs repo builds no wheel; one pin picks the platform.
- A `run_after` table must be created by a job; a platform table (`ops.*`) is not accepted — finding platform tables needs Spark through `lakehouse.quality`.
- Schemas and volumes are generated without grants, and dev gets a SQL file instead — they deploy with the jobs that use them, and grants set in the UI survive a deploy.

## Testing
`uv run pytest lakehouse/generate -q`. Tests build tiny job folders in a temporary folder.
