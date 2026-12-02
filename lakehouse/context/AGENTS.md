# lakehouse.context

## Purpose
The graph of the job folders: which jobs exist, which steps they have, which tables they own, write and read, which table each job waits for, and which rules check which step. The graph is built from the job files, never by hand, and written to three Delta tables in `ops` by the task `context_graph`. Coding agents read the tables through an MCP server (`server.py`, below). The graph never knows the content of a table; the server's live tools read it from the warehouse.

## Public entry
Two entries, so the graph code runs where Spark is not installed:
- `__init__.py` (pure Python, no `pyspark`):
  - `Node(id, kind, name, attrs)`, `Edge(src, dst, kind)`, `Graph(nodes, edges)`: frozen dataclasses. Node kinds: `job`, `step`, `table`, `volume`, `rule`; ids are `job:m5`, `step:m5/02_bronze`, `table:silver.items`, `volume:landing.m5`, `rule:notebook.linear`. Edge kinds: `OWNS` (job to table or volume), `RUNS_AFTER` (job to a `run_after` table), `HAS_STEP`, `READS` and `WRITES` (step to table), `APPLIES_TO` (rule to the steps of its type: the rules of `notebook_step` to notebooks, `sql_step` to SQL steps).
  - `build_graph(files) -> Graph`: `files` is the output of `lakehouse.validate.read_job_files`. Table nodes of a job carry `owner` and `columns` (JSON of column to type). `WRITES` and `OWNS` come from the CREATE parsing of `lakehouse.quality`; `READS` from a scan of the steps (`FROM`/`JOIN` in SQL and in `spark.sql` text, `spark.table(...)` and `spark.read.table(...)`), so a table a step names in a loop is missed. A job with nothing to declare is still a node. Files that do not parse give a smaller graph, not an error: `lakehouse.validate` reports them.
  - `merge(base, overlay) -> Graph`: the overlay's jobs replace the same jobs of the base whole; other jobs and their reads stay.
- `lakehouse.context.task` (imports `pyspark`; only `lakehouse.tasks` imports it): `context_graph(ctx, files, version) -> int` rewrites `ops.context_nodes`, `ops.context_edges` and `ops.context_rules` (overwrite, not append) and returns the rows written. `context_rules` holds one row per rule of `lakehouse.validate.RULES` (`id`, `topic`, `text`, `fix`) and one row `id = 'min_version'`, `topic = 'platform'`, `text = <version>`. When `system.access.table_lineage` is readable, it adds a `READS` edge from the step that writes a table to each table of the catalog that fed it in the last 30 days; when it is not, the task logs a warning and goes on.

- `lakehouse.context.server` (needs the `context` extra: `mcp` and `databricks-sdk`; no `pyspark`): `build_server(query, jobs_dir, version=None) -> MCPServer` and `main(argv=None) -> int`, the command `stockout-context` (`--transport stdio|http`, `--profile`, `--warehouse-id`, defaulting to `DATABRICKS_CONFIG_PROFILE` and `DATABRICKS_WAREHOUSE_ID`). `query` is a function `sql -> list of row dicts` (None without a login); `jobs_dir` is the working copy's `jobs/` folder, merged over the graph read from `staging_supply_chain.ops.context_*`, so a job only on disk shows up. Tools (each answers in under 2,000 characters): `start_here`, `get_rules(topic)`, `lineage(name)`, `job_info(name)`, `scaffold_job(name, kind)` (`source` or `gold`; the files pass `validate`), `validate(files)`, and the three that need SQL, `describe_table(name, env)`, `job_status(name, env)` and `explain_failure(run_id, env)` (`env` is dev, staging or prod). Without a login the server starts, the SQL tools answer one line telling to run `databricks auth login`, and the rest work from the rules and the working copy. On start, with a login, it raises `VersionTooOld` (exit 1 from `main`) when `context_rules.min_version` is newer than the installed wheel.
- Files behind the server: `warehouse.py` (`connect(profile, warehouse_id)` returns the `query` function through the Databricks SDK statement API; `NoLogin`, `QueryError`), `live.py` (the SQL answers and the graph rows; every name in SQL is checked with a `fullmatch` pattern first), `answers.py` (answers from the rules and the graph), `scaffold.py`, `text.py` (the length limit). Tests call the tools through the server (`call_tool`) with a fake `query` for the Databricks API.

## Depends on
`lakehouse.config` (the schemas), `lakehouse.quality` (CREATE parsing, ops table DDL), `lakehouse.validate` (the rules, step names), `lakehouse.runtime` (`task.py` only: `TaskContext`, `tracked`). Outside the repo, `server.py` and `warehouse.py` use `mcp` and `databricks-sdk` (the `context` extra).

## Must not
- Import `pyspark` (directly or through `lakehouse.runtime`) from anything but `task.py`: an import-linter contract forbids it, and a test imports the server with `pyspark` blocked.
- Import `lakehouse.tasks`. `graph.py`, `answers.py` and `live.py` read no environment variables and open no files; only `server.py` (`main`) reads the options, the environment and the working copy's `jobs/`.
- Build SQL from a name that was not matched against its pattern, or let a tool answer pass 2,000 characters.
- Fail the task because lineage cannot be read.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-12-01 | A job folder with `landing_volume: true` has an `OWNS` edge to its `volume:landing.<name>`; rules of the `settings`, `quality`, `incremental_silver` and `ownership` topics are nodes without edges. | A job with nothing declared stays a node with no edges; the rules about a whole folder would otherwise touch every job. |
| 2026-12-01 | The server reads staging as the engineer, with `jobs_dir` merged over it; `merge` keeps a base table node's facts when the overlay only reads that table. | Staging is what passed CI and engineers already read it; the working copy shows jobs before they merge. |
| 2026-12-01 | `job_status` finds runs by `task_name LIKE` the job name or one of its table names. | `ops.pipeline_runs` has no job column; task names such as `silver_weather_daily` contain the table name. |
| 2026-12-01 | Lineage adds `READS` edges from the step that writes the target table, because lineage knows tables, not steps. | Keeps the edge kinds of the design. |
