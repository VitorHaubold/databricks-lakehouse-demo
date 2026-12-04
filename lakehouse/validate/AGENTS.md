# lakehouse.validate

## Purpose
The rules every job folder must follow, as checks. Each rule has a stable id, a short text and a fix hint, so the text an engineer or an agent reads is the text of the check that runs. It reads file texts only: no Spark session, no network, no job parameters.

## Public entry
`__init__.py` exports:
- `validate(files) -> list[Violation]`: `files` maps repo paths (`jobs/fuel_prices/02_bronze.ipynb`) to their text. Only files directly inside a `jobs/<name>/` folder count; `_*` folders, dotfiles and subfolders are skipped. The result is sorted by path and line; empty means the jobs follow the rules.
- `Violation(rule_id, path, line, message, fix)`: frozen dataclass; `line` is the line in the file, or in the cell for a notebook (the message names the cell), or None.
- `Rule(id, topic, text, fix)`, `RULES`, `TOPICS` and `rules(topic=None) -> list[Rule]`: the registry. Topics: `notebook_step`, `sql_step`, `settings` (the whole job folder: name, step file names, `settings.yml`), `quality`, `incremental_silver`, `ownership`.
- `read_job_files(jobs_dir) -> dict[str, str]`: the files directly inside each job folder, keyed `jobs/<name>/<file>` (relative to the parent of `jobs_dir`).
- `step_names(names) -> tuple[str, ...]` and `task_key(step) -> str`: the step files among some names in number order, and the task name of a step; the generator uses them.
- `main(argv=None) -> int`: the command `lakehouse-validate --domain <d> <jobs_dir>`; prints `path:line [rule_id] message (fix)` per violation and returns 1 when there are any.

Rules (the id is what a message shows):
- `notebook.linear`: no class, decorator or helper function in a notebook (`merge_batch` and `simulate_series` are allowed). `notebook.parse`: a notebook that is not Jupyter or has a cell that is not Python.
- `step.name`, `step.number`, `step.task`, `step.none`, `step.ipynb`: step file names. `job.name`: the folder name.
- `settings.missing`, `settings.format`, `settings.keys`, `settings.description`, `settings.trigger`, `settings.schedule`, `settings.run_after`, `settings.landing_volume`: `settings.yml`.
- `catalog.hard_coded`: no `dev_<domain>.`-style catalog in a step (the domain is the one given to `validate`). `table.create_catalog`: every CREATE names the table from `{catalog}` and can be read by `lakehouse.quality`.
- `ownership.one_owner`: one job creates each table.

## Depends on
`lakehouse.quality` (the CREATE parsing, `declared_from_steps`). `pyyaml` for `settings.yml`.

## Must not
- Import `lakehouse.tasks`, `lakehouse.runtime` or `pyspark` itself, read environment variables, files outside `read_job_files`, or the network.
- Hold a rule in two places: a check that the generator or discovery enforces lives here, and they call it.
- Take a limit from a check config, or add a rule without a text and a fix a data engineer can follow.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-12-01 | `validate` takes `{path: text}`, not paths. | The same call works for a laptop folder, a CI checkout and, later, an agent's working copy sent over MCP. |
| 2026-12-01 | A notebook cell that starts with `%sql`, `%md`, `%sh`, `%scala` or `%r` is skipped by the Python parse; other `%` and `!` lines are blanked. | Magic cells must never make a valid notebook fail to parse. |
| 2026-12-01 | An empty job folder is not a job (git does not track it), so `validate` of files cannot report it. | A file dict has no empty folders. |
