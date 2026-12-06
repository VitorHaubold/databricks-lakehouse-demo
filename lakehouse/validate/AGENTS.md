# lakehouse.validate

## Purpose
The rules every job folder must follow, as checks. Each rule has a stable id, a short text and a fix hint, so the text an engineer or an agent reads is the text of the check that runs. It reads file texts only: no Spark, no network, no job parameters.

## Public entry
`__init__.py` exports:
- `validate(files) -> list[Violation]`: `files` maps repo paths (`jobs/<name>/02_bronze.ipynb`) to their text. Only files directly inside a `jobs/<name>/` folder count; `_*` folders, dotfiles and subfolders are skipped. The result is sorted by path and line.
- `Violation(rule_id, path, line, message, fix)`; `Rule(id, topic, text, fix)`, `RULES`, `TOPICS` and `rules(topic=None)`. Topics: `notebook_step`, `sql_step`, `settings`, `quality`, `incremental_silver`, `ownership`.
- `read_job_files(jobs_dir)`: the files directly inside each job folder, keyed `jobs/<name>/<file>`.
- `step_names(names)` and `task_key(step)`: the step files in number order and the task name of a step; the generator uses them.
- `main(argv=None) -> int`: the command `lakehouse-validate <jobs_dir>`; prints `path:line [rule_id] message (fix)` and returns 1 when there are violations.

Rule families (the id is what a message shows): `notebook.*` (linear notebook, parseable), `step.*` and `job.name` (file and folder names), `settings.*` (`settings.yml`, `kind` is `source`, `conformed` or `mart`), `catalog.hard_coded` (no layer catalog literal, none built from pieces), `table.param` (every table named through a namespace parameter: `f"{silver}.t"` in a notebook, `IDENTIFIER(:silver || '.t')` or a bare name after `USE IDENTIFIER(:silver)` in SQL; the scan is in `references.py`), `table.kind_param` (a step reads only the parameters of its job's kind) and `ownership.one_owner`.

## Depends on
`lakehouse.config` (`KINDS`, `kind_parameters`, `ENVIRONMENTS`, `LAYERS`), `lakehouse.quality` (CREATE parsing). `pyyaml`.

## Must not
- Import `lakehouse.tasks`, `lakehouse.runtime` or `pyspark`, read environment variables, files outside `read_job_files`, or the network.
- Hold a rule in two places: a check that the generator or discovery enforces lives here, and they call it.
- Take a limit from a check config, or add a rule without a text and a fix a data engineer can follow.

## Decisions
- `validate` takes `{path: text}`, not paths — the same call works for a laptop folder, a CI checkout and an agent's working copy sent over MCP.
- A notebook cell that starts with `%sql`, `%md`, `%sh`, `%scala` or `%r` is skipped by the Python parse, and other `%` and `!` lines are blanked — magic cells must never make a valid notebook fail to parse.
- An empty job folder is not a job, so `validate` of files cannot report it — a file dict has no empty folders.
- Tables are named through namespace parameters and `kind` is required — under layer catalogs a bare `layer.table` resolves in the wrong catalog, and a job must not reach another job's bronze or gold.

## Testing
`uv run pytest lakehouse/validate -q`.
