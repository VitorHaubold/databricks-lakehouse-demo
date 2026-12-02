# lakehouse.generate

## Purpose
Writes the bundle's job files from the job folders of the jobs repo (`databricks-lakehouse-demo-jobs`; this repo holds no job folder): `resources/jobs/<name>.job.yml` for every `jobs/<name>/` folder, the orchestrator `resources/stockout_radar_pipeline.job.yml` (one chain: the jobs in `run_after` order, then `dq_checks`) and `resources/stockout_radar_context.job.yml` (the one task `context_graph`). Both wheel tasks get `--jobs-dir ${workspace.file_path}/jobs`. It checks the folders with `lakehouse.validate` first. It needs no Spark, so a laptop, CI and the notebook `jobs/_generate` of the jobs repo run it. A job folder holds numbered steps (`NN_<what>.ipynb` or `.sql`, run in number order), a `settings.yml`, and optionally a `README.md` and a `contract.json`; dotfiles and subfolders are ignored; folders starting with `_` are not jobs.

## Public entry
`__init__.py` exports:
- `write_all(jobs_root, out_root) -> list[Path]`: reads `jobs_root/jobs`, writes under `out_root/resources/`, drops stale `*.job.yml` files and returns the paths written. Raises `ValueError` naming every violation, an unknown `run_after` table, a cycle or a job name that is taken.
- `main(argv=None) -> int`: the command `stockout-generate`, run in the jobs repo. `--jobs-root` (default `.`), `--out-root` (default: the same). Prints each file written; returns 1 and prints the error when the folders break a rule.

## Depends on
`lakehouse.quality` (`declared_from_job_folder`, to find which job creates the table a `run_after` names) and `lakehouse.validate` (the rules, `read_job_files`, `step_names`, `task_key`). `pyyaml`.

## Must not
- Import `lakehouse.tasks`, `lakehouse.runtime`, `lakehouse.context` or `pyspark`, read environment variables or the network.
- Hold a rule about a job folder: those live in `lakehouse.validate`.
- Be hand-edited output: the files it writes carry a header saying so, and the jobs repo's CI fails when the committed ones are stale.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-12-02 | This repo no longer holds job folders or committed `resources/`; its tests build tiny job folders in a temporary folder (DECISIONS #89). | The jobs moved to the jobs repo. |
| 2026-12-01 | The generator moved from `scripts/` into the wheel, and takes the folder as a path (DECISIONS #86). | The jobs leave the platform repo; a platform release must hold the generator. `run_after` is resolved from the job folders themselves, so no Spark is needed. |
| 2026-12-02 | A `platform.yml` (`version: X.Y.Z`) at the jobs root makes every generated job install that platform release's wheel (DECISIONS #88). | The jobs repo builds no wheel; one pin picks the platform. |
| 2026-12-01 | A `run_after` table must be created by a job; a platform table (`ops.*`) is not accepted. | Finding platform tables needs Spark through `lakehouse.quality`, and no job has used one. |
