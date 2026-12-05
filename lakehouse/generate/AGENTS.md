# lakehouse.generate

## Purpose
Writes the bundle's files from the jobs repo (`databricks-lakehouse-demo-jobs`; this repo holds no job folder): `resources/jobs/<name>.job.yml` for every `jobs/<name>/` folder, the orchestrator `resources/<project>_pipeline.job.yml` (one chain: the jobs in `run_after` order, then `dq_checks`), `resources/<project>_context.job.yml` (the one task `context_graph`), and the house: `resources/house.yml` (the schemas and volumes of staging and prod) and `resources/dev_house.sql` (the same for dev, run once by an engineer). Both wheel tasks get `--env ${var.env} --domain ${var.domain}` and `--jobs-dir ${workspace.file_path}/jobs`. It checks the folders with `lakehouse.validate` first. It needs no Spark, so a laptop, CI and the notebook `jobs/_generate` of the jobs repo run it. A job folder holds numbered steps (`NN_<what>.ipynb` or `.sql`, run in number order), a `settings.yml`, and optionally a `README.md` and a `contract.json`; dotfiles and subfolders are ignored; folders starting with `_` are not jobs.

## Public entry
`__init__.py` exports:
- `write_all(jobs_root, out_root) -> list[Path]`: reads `jobs_root/platform.yml` and `jobs_root/jobs`, writes under `out_root/resources/`, drops stale `*.job.yml` files under `resources/jobs/` (the house files are rewritten, never dropped) and returns the paths written. Raises `ValueError` naming every violation, an unknown `run_after` table, a cycle, a job name that is taken, an `app.marts` entry that is not a `mart` job, or a mart named after the domain.
- `read_settings(jobs_root) -> PlatformSettings`: `platform.yml`. `PlatformSettings(version, domain, project, app_marts, warehouse_groups)` is frozen: `version` (`X.Y.Z`, optional: every job then installs that platform release's wheel), `domain` and `project` (lowercase identifiers, required), `app_marts` (`app: {marts: [...]}`, optional, None without an app), `warehouse_groups` (`engineers`, `analysts` or `viewers` to `CAN_USE`, `CAN_MONITOR` or `CAN_MANAGE`; default empty). An unknown key, a missing or wrong value or a missing file raises `ValueError` naming it.
- `main(argv=None) -> int`: the command `lakehouse-generate`, run in the jobs repo. `--jobs-root` (default `.`), `--out-root` (default: the same). Prints each file written; returns 1 and prints the error when the folders break a rule.

What the files hold:
- A job: job parameters `as_of_date`, `run_id`, `env` (`${var.env}`), `domain` (`${var.domain}`) and the namespaces of its kind (`lakehouse.config.bundle_namespaces`: `${var.env}_silver.${var.domain}`, `${var.env}_bronze.<job>` and so on). Notebook tasks get them as widgets; SQL tasks pass each as a `:name` parameter. A `run_after` table becomes a table trigger on its full name in bundle form (`lakehouse.config.bundle_resolve`).
- The orchestrator: job parameters `as_of_date`, `run_id` and `commit` (default empty).
- `house.yml`: `targets.staging.resources` and `targets.prod.resources`, `schemas` (`bronze.<source job>`, `silver.<domain>`, `gold.<domain>`, `gold.<mart job>`, `ops.<domain>`, commented with the job's description) and `volumes` (`landing` in each source schema, `checkpoints` in `ops.<domain>`), each with `lifecycle: {prevent_destroy: true}`. No `grants` (people's grants live in the UI) and no dev target. Catalogs come from `lakehouse.config.catalog`.
- `dev_house.sql`: the same schemas and volumes in the `dev_*` catalogs, as `CREATE SCHEMA IF NOT EXISTS` and `CREATE VOLUME IF NOT EXISTS` with comments.

## Depends on
`lakehouse.config` (every catalog and namespace name: `bundle_namespaces`, `bundle_resolve`, `catalog`), `lakehouse.quality` (`declared_from_job_folder`, to find which job creates the table a `run_after` names) and `lakehouse.validate` (the rules, `read_job_files`, `step_names`, `task_key`). `pyyaml`.

## Must not
- Import `lakehouse.tasks`, `lakehouse.runtime`, `lakehouse.context` or `pyspark`, read environment variables or the network.
- Hold a rule about a job folder: those live in `lakehouse.validate`.
- Spell a catalog or namespace name: `lakehouse.config` builds them.
- Be hand-edited output: the files it writes carry a header saying so, and the jobs repo's CI fails when the committed ones are stale.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-12-02 | This repo no longer holds job folders or committed `resources/`; its tests build tiny job folders in a temporary folder (DECISIONS #89). | The jobs moved to the jobs repo. |
| 2026-12-01 | The generator moved from `scripts/` into the wheel, and takes the folder as a path (DECISIONS #86). | The jobs leave the platform repo; a platform release must hold the generator. `run_after` is resolved from the job folders themselves, so no Spark is needed. |
| 2026-12-02 | A `platform.yml` (`version: X.Y.Z`) at the jobs root makes every generated job install that platform release's wheel (DECISIONS #88). | The jobs repo builds no wheel; one pin picks the platform. |
| 2026-12-01 | A `run_after` table must be created by a job; a platform table (`ops.*`) is not accepted. | Finding platform tables needs Spark through `lakehouse.quality`, and no job has used one. |
| 2026-12-05 | Platform v3: the generator takes every name from `lakehouse.config` (a new edge), reads `platform.yml` in one place (`read_settings`), passes each job the namespaces of its kind, and writes the house (`house.yml` for staging and prod, `dev_house.sql` for dev); `write_all` moved to `cli.py` (DECISIONS #95). | One naming core (ruling R1); schemas and volumes deploy with the jobs that use them, without grants so UI grants survive a deploy. |
