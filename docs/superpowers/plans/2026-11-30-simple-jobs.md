# Simple Jobs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A data engineer adds an ETL by writing numbered notebooks and SQL files plus a 2–4 line `settings.yml` in `jobs/<name>/`. The platform does the rest:
- it generates the job;
- it creates the storage;
- it checks the tables;
- it promotes the job to staging and prod.

**Architecture:**
- **Generator:** a script (`scripts/jobs.py`, also run from a `jobs/_generate` notebook) turns each `jobs/*/` folder into a bundle job file. It also appends the new-style jobs to the existing generated orchestrator, which becomes the staging validation run.
- **Discovery:** it learns to read `CREATE` statements in `jobs/*/`, and the wheel carries `jobs/` so `dq_checks` sees them.
- **Terraform:** it gains a `gold` base schema and landing volumes from `settings.yml`.
- **CI:** it applies the project stack on merge and on tag, and pull request runs lose access to environment secrets.

**Tech Stack:**
- Python 3.12 with uv; PyYAML (new dev dependency);
- Databricks Asset Bundles (CLI 1.28);
- Terraform 1.17 with the Databricks provider;
- GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-11-30-simple-jobs-design.md`. Read it first.

## Global Constraints

- **Repo rules (AGENTS.md):** agents never run `terraform apply/destroy/import/state`, never push, never read `.env`. Commits use Conventional Commits with Vitor as the only author and no Co-Authored-By trailers. `make check` must pass before every commit, and hooks are never skipped.
- **Every apply or GitHub setting is printed for Vitor** to run, never run by the agent.
- **Old-style jobs must keep working, unchanged:** `sources/`, `conformed/`, `datamarts/`, `lakehouse/` engines.
- **Plan checks before merge:** `make tf-plan-project ENV=dev|staging|prod` shows only the changes a task names, and the plan guard passes.
- **Job folder name:** lowercase identifier `^[a-z][a-z0-9_]*$`. A name starting with `_` is not a job.
- **Step file name:** `^\d{2}_[a-z0-9_]+\.(ipynb|sql)$`, run in number order. Duplicate numbers are an error.
- **`settings.yml` keys:**
  - `description` (string, required);
  - `schedule` (Quartz cron string) or `run_after` (list of `schema.table`), never both;
  - `landing_volume` (bool, default false).

  Any other key is an error.
- **Notebook parameters:** widgets `catalog` and `env`. SQL steps get `:catalog`.
- **Schedules and triggers** are paused unless the target is `prod`.
- **`gold` is a base schema**, next to `landing`, `bronze`, `silver`, `conformed` and `ops`. In prod, analysts read it all; the app gets nothing on it yet.

## Review Focus

1. **A step file that doesn't match the name pattern:** for example `ingest.ipynb`, or two `02_` files. The generator must stop and name the file and the rule, never silently skip it. → Task 3 test `test_bad_step_names_are_named_in_the_error`.
2. **`run_after` naming a table no job or old-style package declares,** or a dependency cycle. The generator must stop and name the table or the cycle. → Task 3 tests `test_run_after_unknown_table_fails`, `test_run_after_cycle_fails`.
3. **A notebook that creates a table through a variable not set from `f"{catalog}.<schema>.<table>"`.** Discovery must fail naming the notebook and the variable, never treat the table as undeclared. → Task 2 test `test_create_through_unresolved_variable_fails`.
4. **A job folder whose name collides with an existing job key** (`source_m5`, `conformed_dimensions`, `mart_stockout_risk`, `stockout_radar_pipeline`) or with another folder. The generator must stop. → Task 3 test `test_job_name_collision_fails`.
5. **A notebook committed from the UI** with Databricks cell metadata and `# MAGIC` lines, or a `.py` source-format notebook. Discovery reads `.ipynb` code cells only, and the generator rejects `.py` steps with "save it as Jupyter (.ipynb)". → Task 2 test `test_databricks_ipynb_metadata_is_read`, Task 3 test `test_source_format_notebook_is_rejected`.

---

### Task 1: Probes (no code)

**Files:** none committed. Probe scripts live in the scratchpad and are deleted after the run.

Run each probe in dev and record the outcome:

- [ ] **Step 1: Table update trigger.** Deploy a throwaway bundle (scratch dir, target `dev`) with a one-task notebook job whose `trigger.table_update` watches a small dev table, for example `dev_supply_chain.ops.pipeline_runs`, with `condition: ANY_UPDATED`. Record whether deploy accepts it and which `condition` format the CLI 1.28 schema validates. If the trigger fires within a minute after inserting a row into a scratch table, record the run ID. Then `databricks bundle destroy` the throwaway bundle.
- [ ] **Step 2: Workspace file write from a serverless notebook.** A submitted notebook run writes `/Workspace/Users/<me>/scratch/probe.txt` with `open(..., "w")`. Record whether it works, then delete the folder.
- [ ] **Step 3: PyYAML on serverless.** The same run executes `import yaml; print(yaml.__version__)`. Record the result.
- [ ] **Step 4: `MANAGE` and `CREATE_SCHEMA` privileges.** Run `SHOW GRANTS ON CATALOG dev_supply_chain` and `DESCRIBE` the privilege list (read-only), and check the provider docs, to see whether `MANAGE` exists as a catalog privilege on this metastore. Grant nothing.
- [ ] **Step 5: Service principal access rule sets.** Make one read-only call, through the workspace client, to the access-control rule-set API for the staging service principal (`AccountClient` is not available, so use the workspace-level `access_control` endpoints of the Databricks SDK). Record whether Free Edition answers, or which error it returns.
- [ ] **Step 6: Report to Vitor.**
  - **Steps 1–5:** the outcome of each, as one line.
  - **If Step 1 fails:** Task 3 implements the spec's fallback. `run_after` jobs become tasks in the generated orchestrator chain only, and prod runs them through the orchestrator.
  - **If Step 5 fails:** the "nobody acts as a service principal" rule is documented in GOVERNANCE.md instead of enforced. Say so to Vitor.

### Task 2: Discovery reads `jobs/`

**Files:**
- Modify:
  - `lakehouse/quality/ddl.py`: add `declared_from_job_folder(package: str, folder: str) -> Declared`, reading `*.sql` and `*.ipynb` steps at the folder root;
  - `lakehouse/quality/__init__.py`: export it;
  - `lakehouse/tasks/discovery.py`: iterate `resources.files("jobs")` subfolders, skipping `_*`, merged with the owner name `jobs.<name>`, and build `DECLARED_BY`;
  - `lakehouse/tasks/cli.py`: export `DECLARED_BY`;
  - `lakehouse/tasks/__init__.py`;
  - `tests/spark/conftest.py`: `SQL_FOLDERS` adds `REPO.glob("jobs/*")`.
- Test:
  - `lakehouse/quality/tests/test_ddl.py`
  - `lakehouse/tasks/tests/test_discovery.py`

**Interfaces:**
- Produces:
  - `declared_from_job_folder(package: str, folder: str) -> Declared`
  - `lakehouse.tasks.DECLARED_BY: dict[str, str]`
- Notebook rule:
  - every assignment `<var> = f"{catalog}.<schema>.<table>"` is collected;
  - every `CREATE TABLE IF NOT EXISTS {<var>} (` is resolved through them;
  - a `CREATE ... {<var>}` with an unresolved `<var>` raises `ValueError(f"{notebook}: {var} is not set as f\"{{catalog}}.<schema>.<table>\"")`.

  The old `target` rule keeps working, because it's a special case.

- [ ] **Step 1: Write the failing tests.**
  - `test_any_variable_name_declares_its_table`: `silver = f"{catalog}.silver.t"` plus `spark.sql(f"CREATE TABLE IF NOT EXISTS {silver} (a INT)")` gives `{"silver.t": {"a": "int"}}`.
  - `test_create_through_unresolved_variable_fails`
  - `test_databricks_ipynb_metadata_is_read`: a cell with `metadata["application/vnd.databricks.v1+cell"]` and `source` as one string, not a list.
  - `test_a_job_folder_is_discovered_and_owns_its_tables`: in a temporary `jobs/zz_job/` with a SQL step, `DECLARED_BY["silver.zz"] == "jobs.zz_job"`.
  - `test_a_table_declared_by_a_job_and_a_package_fails`: the duplicate names both owners.
- [ ] **Step 2: Run them to check they fail.** Run `uv run pytest lakehouse -q`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the checks.** Run `make check`, then `JAVA_HOME=$HOME/.local/opt/jdk17 make test-spark` (in the background). Expected: all pass, and the counts are reported.
- [ ] **Step 5: Commit.** `feat(tasks): discover tables created in jobs/ folders`

### Task 3: The generator (`scripts/jobs.py`) and the `_generate` notebook

**Files:**
- Create: `scripts/jobs.py`
- Create: `jobs/_generate.ipynb`
- Create: `jobs/__init__.py` (empty; lets the wheel carry `jobs/`)
- Create: `scripts/tests/test_jobs.py`
- Create: `resources/jobs/.gitkeep`
- Modify:
  - `scripts/orchestrator.py`: append the new-style jobs after the marts, in `jobs.ordered()` order, before `dq_checks`;
  - `scripts/tests/test_orchestrator.py`;
  - `databricks.yml`:
    - `include` adds `resources/jobs/*.yml`;
    - `sync.paths` adds `jobs`;
    - a new variable `schedule_pause_status`, default `PAUSED`, set to `UNPAUSED` in the `prod` target;
  - `pyproject.toml`: `pyyaml` in the `dev` group; `module-name` adds `"jobs"`;
  - `uv.lock`;
  - `Makefile`: `make jobs` runs `uv run python scripts/jobs.py`, and `make orchestrator` becomes an alias for it;
  - `docs/DECISIONS.md`: row 74, PyYAML as a dev dependency for reading `settings.yml`;
  - `.github/CODEOWNERS` and `tests/test_codeowners.py`: one `/jobs/` line names the job owners' team. Per-job lines are optional, so an engineer edits no CODEOWNERS line. The per-folder requirement stays for `sources/` and `datamarts/` until they're converted.

**Interfaces:**
- Produces, in `scripts/jobs.py`:
  - `@dataclass(frozen=True) class Job: name: str; description: str; schedule: str | None; run_after: tuple[str, ...]; landing_volume: bool; steps: tuple[str, ...]`
  - `def load(repo_root: Path) -> list[Job]`: every `jobs/*/settings.yml`, validated (Global Constraints), sorted by name. Raises `ValueError` naming the folder and file.
  - `def ordered(jobs: list[Job], declared_by: dict[str, str]) -> list[Job]`: a topological order on `run_after`. `declared_by` maps `schema.table` to the job or package that declares it. Ties are broken by name. Raises `ValueError` on an unknown table or a cycle, naming them.
  - `def render_job(job: Job) -> str`: the bundle YAML for `resources/jobs/<name>.job.yml`, deterministic.
  - `def write_all(repo_root: Path) -> list[Path]`: writes every job file and the orchestrator, removes stale `resources/jobs/*.job.yml`, and returns the paths written.
  - `def main() -> int`
- Consumes, from Task 2: `lakehouse.tasks.DECLARED_BY: dict[str, str]`, the declared table to its owner, for `ordered`.
- Rendered job shape:
  - job key = folder name;
  - parameters `as_of_date` and `run_id` as in `sources/m5/job.yml`;
  - one task per step: `task_key` = the step name without `NN_` and extension;
  - each task depends on the previous one;
  - notebook steps: `notebook_task.notebook_path: ../../jobs/<name>/<file>`, with `base_parameters` `catalog: ${var.catalog}` and `env: ${var.env}`;
  - SQL steps: `sql_task.file.path` with the warehouse and `catalog`;
  - every task: `timeout_seconds: 900`, `max_retries: 1`;
  - `schedule`: `quartz_cron_expression`, `timezone_id: UTC`, `pause_status: ${var.schedule_pause_status}`;
  - `run_after`: `trigger.table_update` with `table_names: ["${var.catalog}.<schema>.<table>", ...]`, the `condition` value from Task 1, and `pause_status: ${var.schedule_pause_status}`.

- [ ] **Step 1: Write the failing tests** in `scripts/tests/test_jobs.py`. They build temporary repos with a helper `make_job(root, name, settings: str, steps: list[str])`.
  - `test_a_job_folder_becomes_one_task_per_step_in_order`: steps `01_ingest_x.ipynb`, `02_silver_x.sql` give tasks `ingest_x`, then `silver_x` depending on `ingest_x`, with the notebook path `../../jobs/x/01_ingest_x.ipynb`.
  - `test_schedule_and_run_after_render`: the cron gives `quartz_cron_expression`; `run_after: [silver.a]` gives `table_names: ["${var.catalog}.silver.a"]`.
  - `test_bad_step_names_are_named_in_the_error`: `ingest.ipynb` and two `02_` files raise `ValueError` matching the file name.
  - `test_source_format_notebook_is_rejected`: `01_x.py` raises, with "save it as Jupyter (.ipynb)".
  - `test_settings_errors`: a missing `description`, both `schedule` and `run_after`, or an unknown key each raise, naming `settings.yml`.
  - `test_run_after_unknown_table_fails`
  - `test_run_after_cycle_fails`
  - `test_job_name_collision_fails`: a folder named `source_m5` raises.
  - `test_render_is_deterministic`: two renders are equal byte for byte.
  - `test_committed_job_files_are_up_to_date`: for every job in the repo, the committed `resources/jobs/<name>.job.yml` equals `render_job`. The failure message prints the content, plus "run `make jobs`, or Run all in jobs/_generate".
- [ ] **Step 2: Run them to check they fail.** Run `uv run pytest scripts/tests/test_jobs.py -q`. Expected: fails on the import of `jobs`.
- [ ] **Step 3: Implement `scripts/jobs.py`**, with `yaml.safe_load` for settings and string templates for output, like `orchestrator.py`. Extend `orchestrator.render` to append `run_job_task` entries for `ordered(...)` jobs after the marts.
- [ ] **Step 4: Create `jobs/_generate.ipynb`.**
  - Code cells only:
    - `%pip install pyyaml` (if Task 1 Step 3 found it missing);
    - `import sys, os; sys.path.insert(0, os.path.dirname(os.getcwd()))`;
    - `from scripts.jobs import write_all`;
    - `print(write_all(Path(os.getcwd()).parent))`.
  - A first comment cell says: "Run all after adding, renaming or removing a step or a job. Then Commit & Push the changed files under resources/."
  - If Task 1 Step 2 showed that workspace writes fail, it prints the rendered files instead, for the engineer to paste, and says so.
- [ ] **Step 5: Run the tests and the checks.** Run `uv run pytest scripts/tests -q`, then `make check`, then `make jobs`. Then `git diff --exit-code resources/stockout_radar_pipeline.job.yml`. Expected: pass, and no change, because there are no jobs yet.
- [ ] **Step 6: Validate the bundle.** Run `databricks bundle validate -t dev --var notification_email=x@example.com`. Expected: `Validation OK!`.
- [ ] **Step 7: Commit.** `feat(scripts): generate bundle jobs from jobs/ folders`

### Task 4: Storage from `settings.yml`, and the `gold` schema

**Files:**
- Modify:
  - `infra/databricks/project/schemas.tf`: `base_schemas` adds `gold = { layer = "gold", comment = "Gold tables of every job: facts and aggregates for consumers" }`;
  - `infra/databricks/project/volumes.tf`: `job_volumes` from `fileset(local.repo_root, "jobs/*/settings.yml")`, where `yamldecode(...).landing_volume == true`, skipping `_*`, with the comment from `description`, merged into `local.volumes`;
  - `infra/databricks/project/grants.tf`: in prod, `consumers.gold = local.analysts_read`;
  - `lakehouse/config/constants.py`: `BASE_SCHEMAS` adds `"gold"`;
  - `scripts/plan_guard.py`:
    - `BASE_SCHEMAS` adds `"gold"`;
    - `_folder_violation` allows a landing volume whose name is a `sources/*` folder or a `jobs/*` folder with `landing_volume: true`;
  - `scripts/tests/test_plan_guard.py`;
  - `docs/NAMING.md`:
    - the integration and gold schema rows;
    - a "Job folder" row: `jobs/<name>/`, steps `NN_<what>.ipynb|sql`, `settings.yml`.
- Test: `scripts/tests/test_plan_guard.py`
  - `test_job_landing_volume_passes`
  - `test_job_without_landing_volume_flag_fails`
  - `test_gold_schema_passes`

- [ ] **Step 1: Write the failing plan guard tests.** Use a temporary repo root with `jobs/zz/settings.yml`. Run `uv run pytest scripts/tests/test_plan_guard.py -q`. Expected: the new tests fail.
- [ ] **Step 2: Implement the guard and the Terraform changes.** Then run `make tf-check`. Expected: every stack is valid.
- [ ] **Step 3: Check the derived maps without a backend.** Use `terraform console -var env=prod` in a throwaway copy without `backend.tf`, as in commit `74abce6`. Expected:
  - `local.schemas` keys = the current six plus `gold`;
  - `local.volumes` = the current three (no `jobs/` folder exists yet).
- [ ] **Step 4: The coordinator runs the real plans:** `make tf-plan-project ENV=dev|staging|prod`. Expected:
  - dev: `1 to add` (the `gold` schema);
  - staging: `2 to add` (`gold`, plus its grants);
  - prod: `2 to add` (`gold`, plus grants that include analysts read);
  - the plan guard passes.

  Print the apply commands for Vitor. Task 5 makes CI do this from then on.
- [ ] **Step 5: Commit.** `feat(infra): add the gold schema and landing volumes from jobs settings`

### Task 5: CI applies the project stack, and isolates the secrets

**Files:**
- Modify:
  - `infra/aws/main/oidc.tf`:
    - the trust drops the `:pull_request` subject;
    - the state policy adds `s3:PutObject` on `arn:aws:s3:::${var.state_bucket}/databricks/project/*.tfstate`;
  - `infra/databricks/platform/catalogs.tf`: the staging and prod service principals get `CREATE_SCHEMA` and `MANAGE` (if Task 1 Step 4 confirmed it) on their own catalog only;
  - `.github/workflows/ci.yml`: remove the `tf-plan` and `bundle` jobs;
  - `.github/workflows/deploy.yml`: before the bundle deploy, add these steps for `infra/databricks/project` with the staging state key: AWS OIDC, `terraform init`, `plan -out`, `show -json`, `scripts/plan_guard.py`, `apply plan.out`. Then `databricks bundle validate`;
  - `.github/workflows/release.yml`: the same for prod, after the "on main and passed staging" check;
  - `docs/GOVERNANCE.md`: the Promotion and Known limits sections, and the service principal rule (enforced, or documented per Task 1 Step 5);
  - `docs/RUNBOOK.md`: "Infrastructure changes are applied by CI".
- Interfaces: none in code. `deploy.yml` keeps running `stockout_radar_pipeline`, which now includes the new-style jobs (Task 3).

- [ ] **Step 1: Write the infra and workflow changes.** Run `make tf-check`, then `actionlint` if it's installed. Otherwise, review the workflow YAML by eye against the current jobs.
- [ ] **Step 2: Run the plans.** The coordinator runs `make tf-plan-aws` and `make tf-plan-platform`. Expected:
  - `aws/main`: the role's trust policy and state policy change in place;
  - platform: grants on the staging and prod catalogs change in place, with nothing replaced;
  - the plan guard passes. If the guard refuses the OIDC provider (create-only), apply once without the guard, as on 2026-11-30.
- [ ] **Step 3: Print the admin commands** for Vitor, in order:
  1. `make tf-aws`;
  2. `make tf-platform`;
  3. the GitHub settings:
     - `gh api -X PUT repos/VitorHaubold/databricks-lakehouse-demo/environments/staging` with `deployment_branch_policy` for custom branches, then a branch policy `main`;
     - the same for `prod`, with tag policy `v*`.
- [ ] **Step 4: Prove it.** After Vitor merges and applies, the first `deploy.yml` run shows `plan guard: OK` and `No changes` (or the expected change), then deploys and runs green. A test PR shows no `tf-plan` or `bundle` job and no environment secrets.
- [ ] **Step 5: Commit.** `ci: apply the project stack on deploy and release`

### Task 6: Documentation and the fuel-prices walkthrough

**Files:**
- Rename and rewrite: `docs/ADDING_A_SOURCE.md` becomes `docs/ADDING_A_JOB.md`, covering:
  - folder layout;
  - `settings.yml`;
  - Run all on `_generate`;
  - the three rules;
  - credentials;
  - dev freedom;
  - promotion;
  - "existing jobs, until converted" at the end.
- Modify:
  - `AGENTS.md`: layout (`jobs/`, `resources/jobs/`), the commands (`make jobs`);
  - `README.md`: the docs list and the layout table;
  - `docs/DECISIONS.md`: row 75 (simple jobs, linking the spec) and row 76 (CI applies the project stack; plans only on `main`);
  - the worked example in `docs/ADDING_A_JOB.md`: Vitor's flow in the new style. His notebook becomes steps `01_` to `04_`, plus a `settings.yml` with `landing_volume: true` and `schedule`. Then: Run all on `_generate`, Commit & Push, PR, merge, the staging run, the tag.
- Test: `make check`, which covers links through the CODEOWNERS and test suites.

- [ ] **Step 1: Write the docs.** Every path and command they name must exist; check each with `ls` or `grep`.
- [ ] **Step 2: Run the checks.** Run `make check`. Expected: pass.
- [ ] **Step 3: Commit.** `docs: guide for adding a job with notebooks and sql`

### Acceptance (Vitor, after Tasks 1–6 are merged and released)

Vitor builds `jobs/fuel_prices/` in the workspace UI, following the worked example in `docs/ADDING_A_JOB.md`:
1. a dev run, `SUCCESS`;
2. PR, then merge;
3. the staging deploy applies the `landing.fuel_prices` volume by itself, and the staging run is `SUCCESS`;
4. tag, then a prod run, `SUCCESS`, with `gold.fuel_prices_monthly` filled in prod.

He writes no file other than his notebooks, SQL and `settings.yml`, plus the generated files that `_generate` writes for him.

### Then, to v1.0.0 (one plan per conversion, written when its turn comes)

These come after the acceptance above. They are part of v1, per Vitor on 2026-11-30.

1. **Convert `sources/open_meteo`** into `jobs/open_meteo/`.
2. **Convert `sources/m5`** into `jobs/m5/`, including `ingest_m5`, the weekly replay and reconciliation.
3. **Convert `conformed/`** into `jobs/conformed_dimensions/`.
4. **Convert `datamarts/stockout_risk`** into `jobs/stockout_risk/`, including the simulation, the forecast and the contract.
5. **Delete the old structure:** `sources/`, `conformed/`, `datamarts/`, the bronze and silver engines in `lakehouse/`, the old orchestrator chain, and the old-style sections of the guide. Then tag `v1.0.0`.

Each conversion must keep the same tables, columns and row counts in staging, and the drift check proves it. Where shared Python logic (the simulation, the M5 subset) needs a home outside notebooks, its plan says where and asks Vitor first.
