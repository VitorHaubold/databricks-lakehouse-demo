# lakehouse.context

## Purpose
The graph of the job folders (jobs, steps, tables, volumes, rules and their edges), built from the job files and never by hand, the task `context_graph` that writes it to three Delta tables in `ops`, and the MCP server `lakehouse-context` that serves rules and graph to coding agents. The server runs locally over stdio only. The graph never knows a table's content; the server's live tools read it from the warehouse.

## Public entry
Three entries, so the graph code runs where Spark is not installed:
- `__init__.py` (pure Python): `Node`, `Edge`, `Graph` (frozen dataclasses), `build_graph(files) -> Graph` (`files` is the output of `lakehouse.validate.read_job_files`) and `merge(base, overlay)` (the overlay's jobs replace the same jobs of the base). Node kinds: `job`, `step`, `table`, `volume`, `rule`; table ids are `silver.t`, `conformed.t`, `ops.t`, `bronze.<job>.t`, `gold.<job>.t`. Edge kinds: `OWNS`, `RUNS_AFTER`, `HAS_STEP`, `READS`, `WRITES`, `APPLIES_TO`. `READS` comes from a scan of the steps, so a table a step names in a loop is missed. Files that do not parse give a smaller graph, not an error.
- `lakehouse.context.task` (imports `pyspark`; only `lakehouse.tasks` imports it): `context_graph(ctx, files, version) -> int` overwrites `ops.context_nodes`, `ops.context_edges` and `ops.context_rules` (one row per rule of `lakehouse.validate.RULES`, plus `min_version`). When `system.access.table_lineage` is readable it adds `READS` edges; otherwise it logs a warning and goes on.
- `lakehouse.context.server` (needs the `context` extra: `mcp`, `databricks-sdk`): `build_server(...)` and `main(argv=None)`, the command `lakehouse-context` (`--domain` or `LAKEHOUSE_DOMAIN` required, `--profile`, `--warehouse-id`; any other option exits 2). Tools, each answering in under 2,000 characters: `start_here`, `get_rules`, `lineage`, `job_info`, `scaffold_job`, `validate`, and the SQL tools `describe_table`, `job_status`, `explain_failure`. The graph is read from `staging_ops.<domain>.context_*` with the working copy's `jobs/` merged over it. Without a login the SQL tools say to run `databricks auth login` and the rest keep working. With a login, `main` exits 1 (`VersionTooOld`) when `context_rules.min_version` is newer than the installed wheel.

## Depends on
`lakehouse.config`, `lakehouse.quality`, `lakehouse.validate`, `lakehouse.runtime` (`task.py` only). Outside the repo, the server uses `mcp` and `databricks-sdk`.

## Must not
- Import `pyspark` from anything but `task.py` (import-linter forbids it).
- Import `lakehouse.tasks`. Only `server.py` (`main`) reads options, the environment and the working copy's `jobs/`.
- Build SQL from a name that was not matched against its pattern, or let an answer pass 2,000 characters.
- Run remotely: the server is local and stdio only.
- Fail the task because lineage cannot be read.

## Decisions
- A job's `OWNS` edge points to its `volume:landing.<name>` (every `source` job has one); rules of the `settings`, `quality`, `incremental_silver` and `ownership` topics are nodes without edges — rules about a whole folder would otherwise touch every job.
- The server reads staging as the engineer, with the working copy's `jobs/` merged over it; `merge` keeps a base table node's facts when the overlay only reads that table — staging is what passed CI, and the working copy shows jobs before they merge.
- `job_status` finds runs by `task_name LIKE` the job name or one of its table names — `ops.pipeline_runs` has no job column.
- Lineage adds `READS` edges from the step that writes the target table — lineage knows tables, not steps.
- Table nodes are named by table id and the task resolves every one with `lakehouse.config.resolve`, raising instead of skipping — a silent skip hid ids that did not resolve.
- The server is stdio only, one per engineer's laptop — a shared service would cost a service principal, a job and a restart for little.

## Testing
`uv run pytest lakehouse/context -q`. Tests call the tools through the server (`call_tool`) with a fake `query` function.
