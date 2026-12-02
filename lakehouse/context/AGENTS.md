# lakehouse.context

## Purpose
The graph of the job folders: which jobs exist, which steps they have, which tables they own, write and read, which table each job waits for, and which rules check which step. The graph is built from the job files, never by hand, and written to three Delta tables in `ops` by the task `context_graph`. Coding agents read the tables (a later task adds the server). It knows nothing about the content of a table.

## Public entry
Two entries, so the graph code runs where Spark is not installed:
- `__init__.py` (pure Python, no `pyspark`):
  - `Node(id, kind, name, attrs)`, `Edge(src, dst, kind)`, `Graph(nodes, edges)`: frozen dataclasses. Node kinds: `job`, `step`, `table`, `volume`, `rule`; ids are `job:m5`, `step:m5/02_bronze`, `table:silver.items`, `volume:landing.m5`, `rule:notebook.linear`. Edge kinds: `OWNS` (job to table or volume), `RUNS_AFTER` (job to a `run_after` table), `HAS_STEP`, `READS` and `WRITES` (step to table), `APPLIES_TO` (rule to the steps of its type: the rules of `notebook_step` to notebooks, `sql_step` to SQL steps).
  - `build_graph(files) -> Graph`: `files` is the output of `lakehouse.validate.read_job_files`. Table nodes of a job carry `owner` and `columns` (JSON of column to type). `WRITES` and `OWNS` come from the CREATE parsing of `lakehouse.quality`; `READS` from a scan of the steps (`FROM`/`JOIN` in SQL and in `spark.sql` text, `spark.table(...)` and `spark.read.table(...)`), so a table a step names in a loop is missed. A job with nothing to declare is still a node. Files that do not parse give a smaller graph, not an error: `lakehouse.validate` reports them.
  - `merge(base, overlay) -> Graph`: the overlay's jobs replace the same jobs of the base whole; other jobs and their reads stay.
- `lakehouse.context.task` (imports `pyspark`; only `lakehouse.tasks` imports it): `context_graph(ctx, files, version) -> int` rewrites `ops.context_nodes`, `ops.context_edges` and `ops.context_rules` (overwrite, not append) and returns the rows written. `context_rules` holds one row per rule of `lakehouse.validate.RULES` (`id`, `topic`, `text`, `fix`) and one row `id = 'min_version'`, `topic = 'platform'`, `text = <version>`. When `system.access.table_lineage` is readable, it adds a `READS` edge from the step that writes a table to each table of the catalog that fed it in the last 30 days; when it is not, the task logs a warning and goes on.

## Depends on
`lakehouse.config` (the schemas), `lakehouse.quality` (CREATE parsing, ops table DDL), `lakehouse.validate` (the rules, step names), `lakehouse.runtime` (`task.py` only: `TaskContext`, `tracked`).

## Must not
- Import `pyspark` or `lakehouse.runtime` from `graph.py` or `__init__.py`: an import-linter contract forbids a direct `pyspark` import in `graph.py`.
- Import `lakehouse.tasks`, read environment variables, or open files: callers pass the file texts in.
- Fail the task because lineage cannot be read.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-12-01 | A job folder with `landing_volume: true` has an `OWNS` edge to its `volume:landing.<name>`; rules of the `settings`, `quality`, `incremental_silver` and `ownership` topics are nodes without edges. | A job with nothing declared stays a node with no edges; the rules about a whole folder would otherwise touch every job. |
| 2026-12-01 | Lineage adds `READS` edges from the step that writes the target table, because lineage knows tables, not steps. | Keeps the edge kinds of the design. |
