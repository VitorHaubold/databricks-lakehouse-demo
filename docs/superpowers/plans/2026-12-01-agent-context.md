# Agent context layer and jobs repo split: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Any coding agent opened in the jobs repo gets the platform's rules and table graph through an MCP server, and the jobs move into their own repo that deploys staging and prod, with every step reversible.

**Architecture:**
- **Rules as code.** The rules become one validator (`lakehouse.validate`), used by CI, the generator and the agent tool.
- **The graph.** A wheel task builds it from the job folders into three `ops.context_*` tables in staging.
- **The MCP server.** `lakehouse.context` serves the graph and rules over stdio, and in phase 4 over HTTP as a Databricks App.
- **The split.** The current repo becomes the platform: it publishes the wheel on `platform-v*` tags, and its reusable workflows hold the deploy logic. A new repo, `databricks-lakehouse-demo-jobs`, holds `jobs/`, the bundle and thin workflows pinned to a platform version.

**Tech Stack:** Python 3.12 (uv), PySpark 4.2 + Delta 4.4 locally, Databricks Asset Bundles (CLI 1.28), Databricks Apps, the MCP Python SDK (`mcp`), GitHub Actions reusable workflows, Terraform 1.17.

**Spec:** `docs/superpowers/specs/2026-12-01-agent-context-design.md`.

## Global Constraints

- **Cost:** under US$1 a month. Databricks Free Edition, public GitHub repos, no new AWS resource. The only AWS change is the role's trust policy, which Vitor applies.
- **Repo rules:** everything in `AGENTS.md` applies:
  - files of at most 300 lines;
  - no `noqa` to pass a limit;
  - tests through each module's public entry;
  - mock only Databricks, HTTP and the clock;
  - DECISIONS rows for new modules and dependencies;
  - Conventional Commits with no AI attribution;
  - never `--no-verify`.
- **Notebook steps stay linear** (no class, decorator, or `def` except `merge_batch` and `simulate_series`). The validator enforces this from Task 1 on.
- **Reversible:** every task names its rollback. Nothing is deleted from the platform repo until the jobs repo has passed staging *and* a prod release (Task 8).
- **Vitor only:**
  - `terraform apply` (`make tf-aws`);
  - `make sp-secrets`;
  - repository secrets with values;
  - approving the prod release.

  For each, print the exact command for him.
- **Compute quota:** at most one full staging run per merge. Dev runs only where a step says so.
- **Each MCP tool answers in under 2,000 characters.**

## Review Focus

1. **Notebooks the validator could misread.** A notebook with a `%pip` cell, a `%sql` cell or an empty cell must validate without a parse error. Test it in Task 1.
2. **A job with no `run_after` and no tables,** such as a landing-only job, must still appear as a graph node with zero edges. Test it in Task 2.
3. **The server with no Databricks login** must answer `start_here`, `get_rules` and `validate` and say which tools need a login, rather than crash at start. Test it in Task 3.
4. **`dq_checks` in staging after the split** must find every table the job folders declare. A wrong `--jobs-dir` would silently check nothing. Task 4 makes an empty discovery fail loudly, and tests it.
5. **Rolling back after the split** must deploy again from the platform repo with no code change. Task 8 checks it with a dry run of the re-enabled workflow.

---

### Task 0: Probes in dev (no repo change)

Run by the coordinator (not a subagent). Record each result in `prep/probes-agent-context.md`, a gitignored local file. A new Free Edition limit also gets a `docs/LIMITATIONS_LOG.md` row in Task 1's commit.

- [ ] **P1: An App can serve MCP.** In the scratchpad, write a 15-line FastMCP server with one `ping` tool, streamable HTTP on `0.0.0.0:$DATABRICKS_APP_PORT`, plus `app.yaml` and `requirements.txt` (`mcp`). Then run `databricks apps create mcp-probe` and `databricks apps deploy mcp-probe --source-code-path /Workspace/Users/<me>/mcp-probe` after `databricks sync`. Pass: `databricks apps get mcp-probe` shows `RUNNING`.
- [ ] **P2: A CLI token can call it.** `TOKEN=$(databricks auth token -p "$DATABRICKS_CONFIG_PROFILE" | jq -r .access_token)`, then `curl -s -X POST "$APP_URL/mcp" -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"0"}}}'`. Never echo `$TOKEN`. Pass: a JSON-RPC result.
- [ ] **P3: User authorization.** Add `user_api_scopes: [sql]` to the app config and redeploy. Pass: the deploy is accepted and the app receives the `x-forwarded-access-token` header (have `ping` return whether it's present, never its value).
- [ ] **P4: Quota.** Note the app's compute state, and whether `system.billing.usage` is readable: `SELECT 1 FROM system.billing.usage LIMIT 1`. If it isn't, record "unknown" and plan to watch the daily quota page.
- [ ] **P5: A wheel installed from a URL.**
  - Build the wheel (`uv build --wheel`).
  - Publish it as a prerelease `probe-wheel` on the platform repo: `gh release create probe-wheel dist/*.whl --prerelease --title probe`.
  - Run a one-task dev job whose environment has that asset URL as its dependency and whose notebook does `import lakehouse; print(lakehouse.__file__)`.
  - Pass: the run ends `SUCCESS`.
- [ ] **P6: Lineage.** `SELECT * FROM system.access.table_lineage LIMIT 1` in dev. Pass or not; either way, record it.
- [ ] **Cleanup (rollback):** `databricks apps delete mcp-probe`, `gh release delete probe-wheel --cleanup-tag --yes`, delete the probe job and the workspace folder.
- [ ] **Gate:**
  - P1 to P3 failing means phase 4 is dropped.
  - P5 failing switches Task 6 to the design's fallback (the bundle uploads the wheel as a local artifact).
  - P6 failing means the graph uses parsed edges only.

  Report to Vitor in two lines.

### Probe results (Task 0 ran on 2026-12-01)

| Probe | Result | Effect on the plan |
|---|---|---|
| P1 App serves MCP | Pass | Task 9 stays. The MCP SDK is 2.x: `from mcp.server.mcpserver import MCPServer, Context`; `run(transport="streamable-http", host="0.0.0.0", port=...)`; tools read `ctx.headers`. Tasks 3 and 9 use this API (not `FastMCP`) |
| P2 CLI token calls it | Pass | The bridge forwards `Authorization: Bearer <CLI token>`; the proxy adds `x-forwarded-email` |
| P3 Act as the user | Partial: the `sql` user scope is accepted, but the forwarded token gets 403 for a bearer caller | Task 9: the App queries as its own service principal (read on staging, granted in the project stack). The call log takes the user from `x-forwarded-email`. Retry user authorization after a one-time browser consent |
| P4 Quota | `system.billing.usage` is readable | Task 9 Step 3 also checks for an `APPS` usage line the day after |
| P5 Wheel from a release URL | Pass | Task 6 uses the URL dependency; the fallback isn't needed |
| P6 Lineage | Readable | Task 2: `READS` edges come from `system.access.table_lineage` (latest per table) when the task has access, and from step parsing otherwise |

### Task 1: `lakehouse.validate`: the rules as code

**Files:**
- Create: `lakehouse/validate/__init__.py`, `rules.py` (the registry), `notebooks.py`, `folders.py`, `AGENTS.md`, `CLAUDE.md` (`@AGENTS.md`), `tests/test_validate.py`
- Modify: `scripts/generate_jobs.py` (its settings and step checks call `validate`), `pyproject.toml` (import-linter contract), `AGENTS.md` (module map row), `docs/DECISIONS.md`, `docs/ADDING_A_JOB.md` (rule ids next to rules)
- Delete: `tests/test_job_notebook_style.py`
- Create: `tests/test_jobs_follow_the_rules.py`

**Interfaces:**
- Produces:
  - `Rule(id: str, topic: str, text: str, fix: str)`, a frozen dataclass;
  - `Violation(rule_id: str, path: str, line: int | None, message: str, fix: str)`;
  - `RULES: tuple[Rule, ...]`;
  - `TOPICS: tuple[str, ...] = ("notebook_step", "sql_step", "settings", "quality", "incremental_silver", "ownership")`;
  - `rules(topic: str | None = None) -> list[Rule]`;
  - `validate(files: dict[str, str]) -> list[Violation]`, where keys are repo paths like `jobs/m5/02_bronze.ipynb`;
  - `read_job_files(jobs_dir: Path) -> dict[str, str]`, which reads `jobs/*/*` except subfolders, dotfiles and `_*` folders, with keys relative to the parent of `jobs_dir`;
  - `main(argv: list[str] | None = None) -> int`, the script `stockout-validate <jobs_dir>`. It prints each violation as `path:line [rule_id] message (fix)` and exits 1 when there are any.
- Depends on: `lakehouse.quality` (CREATE parsing for the ownership rule). It never imports `lakehouse.tasks`.

- [ ] **Step 1: Write the failing tests** in `lakehouse/validate/tests/test_validate.py`, with hand-made file dicts, one test per rule:
  - `test_linear_notebook_passes`;
  - `test_helper_function_is_reported_with_cell_and_line`: a `def clean()` in cell 2 gives `rule_id == "notebook.linear"` and `"cell 2"` in the message;
  - `test_merge_batch_and_simulate_series_are_allowed`;
  - `test_magic_and_empty_cells_do_not_break_parsing`: cells `%pip install x`, `%sql SELECT 1` and `""` give `[]`;
  - `test_step_name_must_be_numbered`: `jobs/x/bronze.sql` gives `"step.name"`;
  - `test_source_format_notebook_is_rejected`: `jobs/x/01_a.py` gives `"step.ipynb"`;
  - `test_unknown_settings_key`: `owner: me` gives `"settings.keys"`, with the allowed keys in `fix`;
  - `test_hard_coded_catalog`: `"dev_supply_chain.silver.x"` in a notebook gives `"catalog.hard_coded"`;
  - `test_create_without_catalog_variable` gives `"table.create_catalog"`;
  - `test_two_jobs_create_the_same_table` gives `"ownership.one_owner"` naming both folders;
  - `test_rules_by_topic`: `rules("settings")` holds only settings rules, and every `Violation.rule_id` in these tests is in `RULES`.
- [ ] **Step 2: Run them and see them fail:** `uv run pytest lakehouse/validate -q` gives `ModuleNotFoundError`.
- [ ] **Step 3: Implement.**
  - Move the AST walk from `tests/test_job_notebook_style.py` into `notebooks.py`.
  - Move the regexes `NAME`, `STEP` and `KEYS`, and the `_settings` checks, from `scripts/generate_jobs.py` into `folders.py`. The generator then imports them from `lakehouse.validate`, and raises `ValueError` with the joined violations when `validate` returns any for the folders it loads.
  - Add an import-linter contract: `lakehouse.validate` may not import `lakehouse.tasks`, `lakehouse.runtime` or `pyspark`.
- [ ] **Step 4: Replace the style test.** `tests/test_jobs_follow_the_rules.py` holds one test: `validate(read_job_files(REPO / "jobs")) == []`, with the violations printed on failure.
- [ ] **Step 5: Run** `uv run pytest lakehouse/validate scripts/tests tests/test_jobs_follow_the_rules.py -q`, then `make check`. Expected: all pass, with the generator tests unchanged.
- [ ] **Step 6: Commit:**
  - `AGENTS.md`: the module map row `lakehouse.validate | The rules every job folder must follow, as checks with ids and texts | lakehouse.quality | exists`;
  - `docs/DECISIONS.md`: row 83;
  - commit message `feat(lakehouse): add the validate module with the job rules as checks`.
- **Rollback:** `git revert` the commit. Nothing is deployed, since the wheel task list is unchanged.

### Task 2: The graph and the `context_graph` task

**Files:**
- Create: `lakehouse/context/__init__.py`, `graph.py`, `AGENTS.md`, `CLAUDE.md`, `tests/test_graph.py`
- Modify: `lakehouse/quality/ops_tables.py` (the DDL of `ops.context_nodes`, `ops.context_edges`, `ops.context_rules`), `lakehouse/tasks/cli.py` (task `context_graph`), `scripts/orchestrator.py` (a second job, `stockout_radar_context`, with one wheel task `context_graph`; no schedule), `.github/workflows/deploy.yml` (after the pipeline run: `databricks bundle run -t staging stockout_radar_context`), `pyproject.toml`, `AGENTS.md`, `docs/DECISIONS.md`, `docs/NAMING.md` (the three table names, approved in the design)

**Interfaces:**
- Produces:
  - `Node(id: str, kind: str, name: str, attrs: dict[str, str])`, where `kind` is one of `job`, `step`, `table`, `volume`, `rule`, and ids look like `job:m5`, `step:m5/02_bronze`, `table:silver.items`;
  - `Edge(src: str, dst: str, kind: str)`, where `kind` is one of `OWNS`, `RUNS_AFTER`, `HAS_STEP`, `READS`, `WRITES`, `APPLIES_TO`;
  - `Graph(nodes: list[Node], edges: list[Edge])`;
  - `build_graph(files: dict[str, str]) -> Graph`, which is pure, uses `read_job_files` output, and reuses discovery's CREATE parsing for `WRITES`/`OWNS` and a best-effort `FROM|JOIN {catalog}.s.t` / `spark.table(f"{catalog}.s.t")` scan for `READS`;
  - `merge(base: Graph, overlay: Graph) -> Graph`, where overlay nodes and edges replace base ones with the same job;
  - `context_graph(ctx: TaskContext, files: dict[str, str], version: str) -> int`, which overwrites the three tables, with `context_rules` holding `RULES` plus one row `min_version`.
- Consumes: `validate.read_job_files`, `validate.RULES`.

- [ ] **Step 1: Failing tests** (`lakehouse/context/tests/test_graph.py`, pure Python):
  - `test_job_owns_the_tables_its_steps_create`;
  - `test_run_after_becomes_an_edge_to_the_table`;
  - `test_sql_step_reads_are_parsed`;
  - `test_landing_only_job_is_a_node_without_edges`;
  - `test_merge_replaces_one_job_and_keeps_the_others`.
- [ ] **Step 2: A failing Spark test** (`tests/spark/test_context_graph.py`, marked `spark`): run `context_graph` on the fixture catalog. Assert the three tables exist with the declared columns, and that `min_version` equals the version passed. Run it twice and assert the same row counts (overwrite, not append).
- [ ] **Step 3: Implement** to pass both. The task reads the job files from the wheel's `jobs` package path for now; Task 4 switches it to `--jobs-dir`.
- [ ] **Step 4: Run** `uv run pytest lakehouse/context -q`, `make test-spark`, `make jobs`, then `make check`. `make jobs` must regenerate the orchestrator file with the new job.
- [ ] **Step 5: Dev proof**, one run: `make deploy ENV=dev && databricks bundle run -t dev stockout_radar_context`. Then `SELECT kind, count(*) FROM dev_supply_chain.ops.context_nodes GROUP BY kind` must show `job` 4 and `table` 20 or more.
- [ ] **Step 6: Commit** `feat(lakehouse): build the job graph into ops.context tables`. Open a pull request, merge when CI is green, and watch staging: the new job runs after the pipeline, and `dq_checks` passes with the three new tables declared.
- **Rollback:** revert the commit. The three tables stay but are unused. Dropping them is Vitor's (`DROP TABLE` statements printed for him).

### Task 3: The MCP server (local mode)

**Files:**
- Create: `lakehouse/context/server.py` (tools), `lakehouse/context/warehouse.py` (SQL through the Databricks SDK statement API), `lakehouse/context/tests/test_server.py`, `.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json`
- Modify: `pyproject.toml` (the optional extra `context = ["mcp>=…", "databricks-sdk>=0.171.0"]`, the script `stockout-context = "lakehouse.context:main"`, deptry config for the extra), `README.md` ("Agents: connect the context server"), `docs/DECISIONS.md` (the `mcp` dependency), `lakehouse/context/AGENTS.md`

**Interfaces:**
- Produces:
  - `main(argv: list[str] | None = None) -> int` with `--transport stdio|http` (default `stdio`), `--profile` and `--warehouse-id`, which default to `DATABRICKS_CONFIG_PROFILE` and `DATABRICKS_WAREHOUSE_ID`, else the workspace's only warehouse;
  - `build_server(query: Callable[[str], list[dict]] | None, jobs_dir: Path | None) -> MCPServer`, where `query` is `None` when there is no login;
  - the tools named in the spec, section 3.3, with these signatures:
    - `start_here() -> str`;
    - `get_rules(topic: str) -> str`;
    - `describe_table(name: str, env: str = "staging") -> str`;
    - `lineage(name: str) -> str`;
    - `job_info(name: str) -> str`;
    - `scaffold_job(name: str, kind: str) -> dict[str, str]`, where `kind` is `source` (landing, bronze and silver notebooks plus a docs SQL step, as in `jobs/open_meteo/`) or `gold` (SQL steps only, as in `jobs/conformed_dimensions/`);
    - `validate(files: dict[str, str]) -> str`;
    - `job_status(name: str, env: str = "staging") -> str`;
    - `explain_failure(run_id: str, env: str = "staging") -> str`.
- Consumes: `validate.validate`, `validate.rules`, `context.graph.build_graph` and `merge` (the local overlay when `jobs/` exists in the working directory).

- [ ] **Step 1: Failing tests.** Use the server's tools directly, with a fake `query` that returns canned rows (it stands in for the Databricks API, which is allowed):
  - `test_start_here_lists_every_tool_and_topic`;
  - `test_get_rules_returns_rule_ids`;
  - `test_describe_table_includes_owner_and_columns`;
  - `test_lineage_includes_a_job_from_the_working_copy` (the overlay);
  - `test_validate_reports_rule_text_and_fix`;
  - `test_scaffold_job_output_validates_clean`, where `validate(scaffold_job("fuel_prices", "source")) == []`;
  - `test_without_login_data_tools_say_how_to_log_in` (Review Focus 3);
  - `test_older_than_min_version_refuses_to_start`;
  - `test_every_tool_answer_is_under_2000_characters`.
- [ ] **Step 2: Implement** with `MCPServer` (MCP SDK 2.x). Each tool's answer is plain text or JSON with no SQL echo. Every table name becomes a Unity Catalog name `"{env}_supply_chain.{schema}.{table}"`, validated against `^[a-z_]+\.[a-z_]+$` before any SQL is built.
- [ ] **Step 3: Config files** in the platform repo (for now), each running `uv run --extra context stockout-context`.
- [ ] **Step 4: Run** `uv run pytest lakehouse/context -q` and `make check`. Then the real check: start Claude Code in the repo, approve the server, ask "who owns silver.items and what reads it?", and confirm the answer comes from `who_owns`/`lineage` calls.
- [ ] **Step 5: Commit** `feat(lakehouse): add the context MCP server for coding agents`, with the README section and the DECISIONS row. Open a pull request, merge when CI is green, and watch staging.
- **Rollback:** revert. The config files go with it.

### Task 4: Discovery, `dq_checks` and the generator take a jobs path

**Files:**
- Create: `lakehouse/generate/__init__.py`, `jobs.py` (from `scripts/generate_jobs.py`), `orchestrator.py` (from `scripts/orchestrator.py`), `AGENTS.md`, `CLAUDE.md`; move `scripts/tests/test_generate_jobs.py` and `test_orchestrator.py` into `lakehouse/generate/tests/`
- Modify: `lakehouse/tasks/discovery.py` (`discover(jobs_dir: Path, base=...)`, which fails with `ValueError("no job folders under …")` when empty, per Review Focus 4), `lakehouse/tasks/cli.py` (a required `--jobs-dir`; `DECLARED` and `TASKS` built per call, not at import), the orchestrator's DQ task and `context_graph` task (pass `--jobs-dir ${workspace.file_path}/jobs`), `databricks.yml` (sync keeps `jobs`), `pyproject.toml` (`module-name = ["lakehouse"]`, script `stockout-generate = "lakehouse.generate:main"`), `jobs/_generate.ipynb` (imports `lakehouse.generate`), the Makefile (`jobs:` runs `uv run stockout-generate`), `tests/pipeline_parts.py`, the docs that name `scripts/generate_jobs.py`
- Delete: `scripts/generate_jobs.py`, `scripts/orchestrator.py`, `jobs/__init__.py`

**Interfaces:**
- Produces:
  - `discover(jobs_dir: Path, base: Declared | None = None) -> Discovered`;
  - `lakehouse.generate.write_all(jobs_root: Path, out_root: Path) -> list[Path]`, which reads `jobs_root/jobs` and writes `out_root/resources/...`;
  - `lakehouse.generate.main(argv) -> int` with `--jobs-root` (default `.`).
- The generated YAML is byte-identical except for the new `--jobs-dir` parameters.

- [ ] **Step 1: Failing tests:**
  - `test_discover_fails_on_an_empty_jobs_dir`;
  - `test_discover_reads_a_given_folder`, with a tmp folder holding one SQL step;
  - `test_cli_requires_jobs_dir`.
- [ ] **Step 2: Implement.** Move the files with `git mv` so history follows.
- [ ] **Step 3: Run** `make check`, `make jobs` (the diff is only the added parameters), and `make test-spark`.
- [ ] **Step 4: Dev proof**, one pipeline run: `make deploy ENV=dev && make run ENV=dev`. Then `dq_checks` must end `SUCCESS`, and `ops.dq_results` for that run must hold the same rule count as the latest staging run (12).
- [ ] **Step 5: Commit** `refactor(lakehouse): take the jobs folder as a path and move the generator into the wheel`. Open a pull request, merge when CI is green, and watch staging: `SUCCESS`, `dq_checks` passed.
- **Rollback:** revert. The wheel then contains `jobs` again.

### Task 5: The platform release and reusable workflows

**Files:**
- Create: `.github/workflows/platform-release.yml` (on `platform-v*` tags), `.github/workflows/jobs-ci.yml`, `jobs-deploy.yml`, `jobs-release.yml` (`on: workflow_call`)
- Modify: `infra/databricks/project/volumes.tf` and `variables.tf` (the variable `jobs_root`, defaulting to the repo root, used by the `fileset`), `scripts/plan_guard.py` only if paths change, `docs/GOVERNANCE.md`

**Interfaces:**
- `platform-release.yml`:
  - fails unless the tag equals `platform-v` plus the `pyproject.toml` version;
  - runs `make check`;
  - `uv build --wheel`;
  - `gh release create "$TAG" dist/*.whl` (uses `GITHUB_TOKEN` with `contents: write`; no new secret).
- The reusable workflows take the input `platform_version: string` and `secrets: inherit`:
  - **The checkouts:** the caller repo goes at the root, and the platform at `platform-v${platform_version}` into `.platform/`.
  - **`jobs-ci`:**
    - validate (`stockout-validate jobs/`, a thin CLI over `lakehouse.validate`, added here);
    - `stockout-generate` plus `git diff --exit-code resources/`;
    - the caller's `tests/` (Spark);
    - needs no secrets.
  - **`jobs-deploy`:** today's `deploy.yml` steps, with Terraform run from `.platform/infra/databricks/project` with `-var jobs_root=$GITHUB_WORKSPACE`. The guard is `.platform/scripts/plan_guard.py`. Then the bundle deploy from the caller root, the pipeline run, and `stockout_radar_context`.
  - **`jobs-release`:** today's `release.yml` steps, the same way.

- [ ] **Step 1:** Add `jobs_root` to Terraform. `make tf-check`, and `make tf-plan-project ENV=staging` must show `No changes`.
- [ ] **Step 2:** Write the four workflows. Lint them with `actionlint`, or `gh workflow view` after push.
- [ ] **Step 3:** Commit `ci: publish the platform wheel and add reusable jobs workflows`. Open a pull request and merge when CI is green. The existing deploy is unchanged and still runs.
- [ ] **Step 4:** Tag `platform-v2.0.0` (bump `pyproject.toml` to `2.0.0` in that PR). Check that the release has the wheel asset: `gh release view platform-v2.0.0`.
- **Rollback:** delete the release and tag (`gh release delete platform-v2.0.0 --cleanup-tag --yes`) and revert. Nothing calls the reusable workflows yet.

### Task 6: Create the jobs repo

**Files (new repo `VitorHaubold/databricks-lakehouse-demo-jobs`, public):**
- `jobs/` with history (`git subtree split --prefix=jobs -b jobs-history` in the platform repo, pushed as the new repo's base, then moved under `jobs/` in one commit)
- `databricks.yml` (from the platform, plus the variable `platform_version: 2.0.0`, and an environment dependency on the release asset URL, or the Task 0 fallback)
- `resources/` (generated)
- `tests/`: the notebook tests `test_m5_*`, `test_open_meteo_job`, `test_notebooks`, `test_gold*`, `test_simulation_task`, `test_pipeline`, with `conftest.py`, `notebooks.py`, `pipeline_parts.py` and `m5_mini.py` copied
- `pyproject.toml`: tests only; it depends on the platform wheel URL with the `context` extra in the dev group
- `.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json`: `uvx --from <wheel URL>[context] stockout-context`
- `AGENTS.md`: three lines (call `start_here` first, never edit `resources/`, run `validate` before committing); `CLAUDE.md`: `@AGENTS.md`
- `CODEOWNERS`
- `README.md`: one page, linking the platform repo
- `.github/workflows/ci.yml`, `deploy.yml`, `release.yml`: each about 10 lines, calling the platform's reusable workflows `@platform-v2.0.0`

- [ ] **Step 1:** Build the repo locally under the scratchpad. Run `uv sync`, the tests with `uv run pytest -m spark`, and `stockout-validate jobs/` (expected: clean), plus `stockout-generate` and `git diff --exit-code` (expected: no diff).
- [ ] **Step 2:** `gh repo create VitorHaubold/databricks-lakehouse-demo-jobs --public --source <dir> --push`. Add a ruleset on `main` requiring the `ci` checks. Create the environments `staging` (deploys only from `main`) and `prod` (deploys only from `v*` tags, with Vitor as required reviewer), using the same `gh api` calls as the README's section 8.
- [ ] **Step 3: For Vitor (print exact commands):**
  - in `infra/aws/main`, the role trusts *both* repos' `staging` and `prod` environments: a list variable `github_repositories`, changed in a platform PR first, then `make tf-aws`;
  - `make sp-secrets TARGETS=github` with the jobs repo as the target (the script takes the repo from `TF_VAR_github_repository`, so the command sets it inline);
  - the repository secrets, through the README's `printf … | gh secret set -R <jobs repo>` lines.
- [ ] **Step 4:** Open a pull request in the jobs repo with a no-op change. `ci` must pass.
- **Rollback:** archive or delete the jobs repo (`gh repo delete` is Vitor's). The platform repo still deploys unchanged.

### Task 7: The first deploys from the jobs repo

- [ ] **Step 1:** Before anything else, snapshot the row counts of every table in `staging_supply_chain` and `prod_supply_chain`: `SELECT table_schema, table_name` from `information_schema.tables`, then a count per table. Store them in `prep/split-baseline.csv`.
- [ ] **Step 2:** Pause the platform repo's `deploy.yml` and `release.yml`: change their `on:` to `workflow_dispatch` only, and don't delete them. Commit `ci: pause the platform deploys while the jobs repo takes over`. From here on, a platform merge deploys nothing.
- [ ] **Step 3:** Merge the jobs repo's first pull request. `deploy` must end `SUCCESS` (Terraform `No changes`, bundle deploy, pipeline run, context graph). Compare row counts against the baseline: they're equal, or grow only by the run's new rows in the tables that keep history.
- [ ] **Step 4:** Tag `v2.0.0` in the jobs repo and ask Vitor to approve the prod release. Then `release` must succeed, and prod's Terraform plan shows `No changes`.
- **Rollback:**
  - Set the platform repo's `deploy.yml` and `release.yml` triggers back (revert Step 2's commit).
  - Run the platform's `release.yml` by hand with tag `v1.0.0` to redeploy prod from the old repo.
  - The AWS role still trusts both repos.

### Task 8: Cut over, then clean up

- [ ] **Step 1: Rollback dry run (Review Focus 5).** In a scratch branch of the platform repo, revert Step 2 of Task 7, and run `databricks bundle validate -t staging` locally with the platform checkout. It must validate. Delete the branch.
- [ ] **Step 2:** Tag the platform repo `pre-split` on the current `main`.
- [ ] **Step 3:** In one platform PR:
  - delete `jobs/`, the moved tests, `databricks.yml`, `resources/`, and the paused `deploy.yml` and `release.yml`;
  - update the README (the platform's role, a link to the jobs repo, the agent section), `AGENTS.md`, `docs/DESIGN.md`, `docs/ADDING_A_JOB.md` (it now points to the jobs repo), `docs/GOVERNANCE.md`, `CODEOWNERS` and `tests/test_codeowners.py`;
  - `make check` must pass.

  Merge when CI is green.
- [ ] **Step 4:** Once the jobs repo has passed two staging runs and one prod release, print for Vitor the AWS trust change that removes the platform repo (`make tf-aws`).
- **Rollback:** `git revert` the cleanup PR, or check out `pre-split`. Then do Task 7's rollback.

### Task 9 decisions (2026-12-02, after the split)

Vitor chose to build the App, although P3 was only partial. These decisions override the file list below:
- **Terraform manages the App.** In `infra/databricks/project`, for staging only, it manages:
  - the App `mcp-stockout-context` (`databricks_app`, with a `sql_warehouse` resource and `CAN_USE`);
  - `CAN_USE` on the App for `supply_chain_engineers`;
  - the App service principal's grants: read on staging, `MODIFY` on `ops.context_calls`;
  - the restart job, `stockout_radar_context_app_restart`: a wheel task `restart_context_app` scheduled daily at 04:00 UTC, installing the wheel from the release URL via a new Terraform variable, `platform_version`.

  CI applies all of it as the staging service principal. Nothing here is for Vitor to apply.
- **The App queries as its own service principal**, because P3 found no user-scoped SQL. The call log records the user from `x-forwarded-email`.
- **App code:** the reusable `jobs-deploy` workflow writes `app.yaml` and `requirements.txt` (the pinned wheel URL with the `context` extra) and runs `databricks apps deploy` after the bundle deploy.
- **The bridge:** `stockout-context --bridge <app url>` is the laptop client. Local mode stays the fallback.

### Task 9: The App and its daily restart (only if P1–P3 passed)

**Files:**
- Platform: `lakehouse/context/app.py` (the HTTP entry, which logs each call to `ops.context_calls`: who, tool, rule ids failed, timestamp), `lakehouse/context/bridge.py` (`stockout-context --bridge <url>`: stdio to HTTP with the CLI token, refreshed before expiry), DDL for `ops.context_calls`
- The generator: write `resources/platform.yml` into the jobs repo with the App resource (`mcp-stockout-context`, `user_api_scopes: [sql]` if P3 passed) and the job `context_app_restart` (`schedule: 0 0 4 * * ?` UTC, `UNPAUSED` in staging only, with one notebook task that calls `WorkspaceClient().apps.stop` then `.start`)
- The jobs repo: bump `platform_version`; the MCP config files switch to `--bridge <staging app URL>`

- [ ] **Step 1: Failing tests:**
  - `test_app_logs_each_call_without_arguments_values` (logs the tool name and rule ids only);
  - `test_bridge_forwards_initialize_and_tools_list`, with a fake HTTP server (HTTP is outside the repo, so faking it is allowed).
- [ ] **Step 2:** Implement and release `platform-v2.1.0`. Bump the pin in the jobs repo. Staging deploys the App. Check that `databricks apps get mcp-stockout-context` shows `RUNNING`, and that Claude Code with the bridge answers `start_here`.
- [ ] **Step 3:** The next morning, check the restart job ran and the App is `RUNNING`.
- **Rollback:** revert the jobs repo's pin bump, which removes the App and the restart job on the next deploy, and set the MCP configs back to local mode.
