# Governance v2 and the generic platform release: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** finish platform 3.0.0 (generic names, branch `v3-generic-platform`) together with governance v2:
- the jobs repo's bundle declares its house;
- the platform repo holds the deploy credentials and runs every deploy;
- people's permissions move to the UI;
- the context App is retired.

**Architecture:**
- **Platform Terraform splits in two:** a per-domain `domain` stack (catalogs, identities, scopes, grants to identities, the landing mirror) and one `shared` stack (the warehouse and its full permission list). Both read the registered jobs repos' `platform.yml`.
- **The jobs repo's bundle gains generated schema and volume resources** for staging and prod, with no grants.
- **Deploys:** the platform repo's `domain-deploy.yml` and `domain-release.yml`, started from the jobs repo by `workflow_dispatch`. They first check the jobs repo's files without credentials, then deploy with credentials only the platform repo holds.

**Tech Stack:** Python 3.12 (uv), Databricks CLI 1.28 bundles, Terraform 1.17 with Databricks provider 1.145 and AWS 6.74, GitHub Actions, `gh`.

**Spec:** `docs/superpowers/specs/2026-12-04-governance-v2-design.md`, plus `docs/superpowers/specs/2026-12-04-generic-platform-design.md` (its Tasks 1–4 are done on this branch, at `468e64e`). This plan replaces Tasks 5–7 of `docs/superpowers/plans/2026-12-04-generic-platform.md`.

## Measured facts this plan rests on (2026-12-04, CLI 1.28.0)

Probe notes: `/tmp/claude-1000/s/824234518842/scratchpad/bundle-probe/REPORT.md` and `bundle-probe2/REPORT.md`.

| Probe | Result | Consequence |
|---|---|---|
| Workload identity federation | Free Edition has no account APIs (LIMITATIONS_LOG, 2026-11-28) | The platform repo holds the secrets and runs the deploys |
| Bundle `grants` on schemas and volumes | Authoritative: a grant added by SQL is removed on the next deploy | The bundle declares schemas and volumes with **no** `grants`; identity grants live in the `domain` stack |
| Schema and volume with no `grants` key | SQL grants survive redeploys, in development and production mode | People's grants are safe |
| Bundle job `permissions` | Authoritative | Job permission lists are code (D13) |
| `bundle deployment bind`, production mode | Adopts existing schemas and volumes; ids, creation times, owner and data unchanged; later deploys print a harmless "Updated schemas.x" | Today's objects are adopted, not recreated |
| Owner | The deployer owns what a bundle creates; `bind` keeps the existing owner | Existing objects get a one-time `OWNER TO` |
| Non-interactive deploy with a destructive change | Refused, rc=1 ("requires destructive actions, current console does not support prompting") | CI never passes `--auto-approve` to `deploy` |
| `lifecycle.prevent_destroy: true` | Accepted by the CLI (effect not separately proven) | Set on every generated schema and volume |
| Development mode | Prefixes schema names; top-level `experimental.skip_name_prefix_for_schema` stops it | Dev schemas still stay out of the bundle: each engineer's bundle would claim the shared dev schemas |
| `depends_on` a condition task without `outcome` | Rejected by the API (`bundle validate` passes) | Always give an outcome |
| `run_if: NONE_FAILED` after an excluded task | A task whose dependencies are all excluded is excluded, and the run still ends `SUCCESS`. A task that depends on `[fetch step, should_fetch outcome "false"]` with `NONE_FAILED` runs whether or not the fetch ran | This is the dependant rule (Task 2) |
| Real state key | `databricks/platform.tfstate` | New keys go under `databricks/` |
| A run started by a service principal | `creator_user_name` is the principal's application id (staging pipeline run checked: `7cd663d6-…` = `sp_stockout_radar_staging`), `trigger` `ONE_TIME`, `job_parameters` listed | `staging_passed` compares against the staging robot's application id |

## Global Constraints

- **Settings:** domain `supply_chain`, project `stockout_radar`. Derived names stay byte for byte:
  - catalogs `<env>_supply_chain`; scopes `supply_chain_<env>`;
  - principals `sp_stockout_radar_{staging,prod,app}`;
  - jobs `stockout_radar_pipeline` and `stockout_radar_context`;
  - AWS `stockout-radar-*`.
- **New names** (spec, approved): principal `sp_<project>_mirror`; job `<project>_landing_mirror`; platform-repo GitHub environments `<domain>-staging` and `<domain>-prod`; jobs-repo environment `dispatch`.
- **No recreate:** no catalog, schema, table, volume, service principal or AWS resource is recreated.
- **No revokes, except the intended ones:**
  - the robots' `MANAGE` on their catalogs (D7);
  - the context App, its permissions, catalog grant and restart job (staging);
  - the CI's AWS role and policy (Task 13).
- **No domain words** in platform code (the acceptance grep). Settings come from `platform.yml`, `.env` and GitHub variables.
- **Engineers:**
  - only the platform repo's environments hold Databricks secrets;
  - no jobs-repo code runs while credentials exist, except notebooks and SQL run as jobs (by design);
  - staging and prod job permissions give groups at most `CAN_VIEW`.
- **Grants:**
  - identity grants are `databricks_grant` (one principal, its whole set on one object);
  - no `resource "databricks_grants"` remains;
  - warehouse and job permission lists are code, groups included (D13).
- **Releases:** a prod release needs a staging run of `<project>_pipeline` that ended `SUCCESS`, was started by the staging robot, and has job parameter `commit` equal to the released sha. The release deploys that sha. A prod deploy runs nothing; `deploy` never gets `--auto-approve`.
- **Repo rules (`AGENTS.md`):**
  - files ≤300 lines, no `noqa`;
  - tests through public entries, mocking only HTTP, Databricks and the clock;
  - DECISIONS rows;
  - Conventional Commits with no AI attribution; never `--no-verify`.
- **Who does what:**
  - Agents: `fmt`, `validate`, `plan`, dev deploys, branch pushes, PR merges with CI green. No state commands.
  - Vitor: applies, GitHub settings and tokens, state copies, SQL ownership changes.
- **Compute quota:** the jobs repo changes go in one PR, so one staging run.

## Review Focus

1. **A UI grant lost on deploy.** Task 2 asserts the house YAML has no `grants`; Task 3's static check and guard refuse `grants` on schemas and volumes; Task 4's test refuses `resource "databricks_grants"`.
2. **Another domain's credentials.** A jobs repo that edits its `platform.yml` domain gets refused. Task 7 maps repo to domain from `DOMAIN_REPOS` and fails on a mismatch (tested).
3. **A forged or stale staging pass.** Task 7's `staging_passed` requires the result, the creator and the commit (tested). The release deploys the sha that `verify` checked, not the tag (tested by the workflow passing the sha as an output).
4. **Jobs-repo code running with credentials.** Task 3's static check runs in a job with no environment, before `bundle validate`. It refuses top-level `python`, any `experimental` key except `skip_name_prefix_for_schema`, `scripts` and `artifacts` (tested).
5. **A staging run that skips its work and still passes.** Task 2's dependant rule; Task 14 runs m5 with `fetch=false` in dev and asserts that `bronze` ran.

---

### Task 1: Retire the context App and the remote MCP modes (platform)

**Files:**
- Delete: `lakehouse/context/bridge.py`, `calls.py`, `restart.py`, `lakehouse/context/tests/test_bridge.py`, `test_app.py`, `test_restart.py`, `tests/spark/test_restart_task.py`.
- Modify:
  - `lakehouse/context/server.py` (stdio only);
  - `lakehouse/tasks/cli.py` (no `restart_context_app`, no `--app-name`);
  - `lakehouse/quality/ops_tables.py` (drop the `context_calls` declaration);
  - `pyproject.toml` (drop deps only the HTTP and bridge modes used, if deptry says so);
  - the `context` and `tasks` `AGENTS.md`, and the root `AGENTS.md` module-map row for `lakehouse.context` ("over stdio, run by each engineer with their own login").

**Interfaces:**
- Produces: `lakehouse-context --domain <d>` over stdio only; `lakehouse-task --task {dq_checks,context_graph}`; `build_tasks(jobs_dir: Path | None) -> dict[str, Callable[[TaskContext], int]]`.

- [ ] **Step 1: write the failing tests:**
  - `test_server_has_no_remote_modes`: `main(["--domain","acme","--bridge","https://x"])` and `main(["--domain","acme","--transport","http"])` exit 2;
  - `test_tasks_reject_restart`: `--task restart_context_app` exits 2;
  - `test_ops_tables_have_no_call_log`.
- [ ] **Step 2: run** `uv run pytest lakehouse/context lakehouse/tasks lakehouse/quality -q`. Expected: the three FAIL.
- [ ] **Step 3: delete the files; remove the options, the recorder and the declaration.**
- [ ] **Step 4: run** `make check` and `make test-spark` (Java 17). Expected: PASS, and `git grep -n "bridge\|context_calls\|restart_context_app" -- lakehouse` empty.
- [ ] **Step 5: commit** `refactor(context): serve agents over stdio only and retire the context App code`.

### Task 2: The generator writes the house, the fetch condition and the commit parameter (platform)

**Files:**
- Create: `lakehouse/generate/settings.py` (≤80 lines), `house.py` (≤150), `fetch.py` (≤120); tests `lakehouse/generate/tests/test_house.py` and `test_fetch.py`.
- Modify:
  - `lakehouse/generate/jobs.py` (uses `settings.py`, calls `fetch.py`; stays ≤300 lines);
  - `orchestrator.py`;
  - `lakehouse/generate/AGENTS.md`;
  - `lakehouse/validate` (`settings.yml` key `fetch_steps` allowed; each entry must be a task key of that job);
  - `docs/DECISIONS.md` (one row: house file and fetch steps).

**Interfaces:**
- Produces:
  - `read_settings(jobs_root: Path) -> PlatformSettings`, a frozen dataclass with fields `version: str | None`, `domain: str`, `project: str`, `marts: list[str]`, `app_marts: list[str] | None` (from `app: {marts: [...]}`) and `warehouse_groups: dict[str, str]`. It raises `ValueError` naming the key for a missing `domain`, `project` or `marts`, for an `app.marts` entry not in `marts`, or for a `warehouse_groups` level outside `CAN_USE`, `CAN_MONITOR` and `CAN_MANAGE`.
  - `render_house(settings: PlatformSettings, landing_jobs: list[str]) -> str` writes `resources/house.yml` with `targets.staging.resources` and `targets.prod.resources`:
    - `schemas`: `landing`, `bronze`, `silver`, `conformed`, `gold`, `ops` and one per mart, keyed `schema_<name>`, with `catalog_name: ${var.catalog}`, today's comments from `infra/databricks/project/schemas.tf`, `properties: {layer: …}` if the CLI accepts it (else leave it out and say so in the commit), and `lifecycle: {prevent_destroy: true}`;
    - `volumes`: `landing.<job>` for each job with `landing_volume: true`, plus `ops.checkpoints`, keyed `volume_<schema>_<name>`, `MANAGED`, today's comments from `volumes.tf`, with the same `lifecycle`.

    No `grants` anywhere; no `dev` target.
  - The orchestrator's job parameters gain `commit` (default `""`).
  - `fetch_steps: [<task key>, ...]` in a job's `settings.yml`. For that job the generator adds:
    - a job parameter `fetch: ${var.fetch}`;
    - a `condition_task` with key `should_fetch` (`{{job.parameters.fetch}} == "true"`);
    - each fetch step depends on `should_fetch` with outcome `"true"`;
    - each direct dependant of a fetch step depends on the fetch step **and** on `should_fetch` with outcome `"false"`, with `run_if: NONE_FAILED`.

    `write_all` also writes `house.yml`. The jobs repo's `databricks.yml` declares variable `fetch` (default `"true"`, staging `"false"`), documented in `lakehouse/generate/AGENTS.md`.

- [ ] **Step 1: write the failing tests.**
  - `test_house.py`:
    - `test_house_has_base_schemas_marts_and_volumes` (`domain="acme"`, `marts=["fuel_prices_mart"]`, `landing_jobs=["fuel_prices"]`: 7 schemas plus volumes `landing.fuel_prices` and `ops.checkpoints` under both targets; no `dev`);
    - `test_house_has_no_grants`;
    - `test_house_objects_prevent_destroy`.
  - Settings:
    - `test_app_marts_must_be_marts` (via `read_settings`, message names `app.marts`);
    - `test_warehouse_group_level_checked`.
  - `test_fetch.py`:
    - `test_fetch_step_waits_for_true`;
    - `test_dependant_waits_for_fetch_and_false_branch_none_failed`;
    - `test_unknown_fetch_step_is_a_violation` (through `lakehouse.validate`).
  - `test_orchestrator.py`: `test_pipeline_has_commit_parameter`.
- [ ] **Step 2: run** `uv run pytest lakehouse/generate lakehouse/validate -q`. Expected: the new tests FAIL.
- [ ] **Step 3: implement.**
- [ ] **Step 4: run** `make check`.
  - Then copy the jobs repo to `/tmp/claude-1000/s/824234518842/scratchpad/jobs-v3/` and add the Task 14 `platform.yml` keys, `fetch_steps: [ingest]` for `m5` and `open_meteo`, and the `fetch` variable.
  - Run `uv run lakehouse-generate --jobs-root <copy>`, then in the copy `databricks bundle validate -t staging --var run_as_application_id=<staging robot app id> --var platform_version=3.0.0 --var notification_email=x@example.com -o json`.
  - Expected: valid; `resources.schemas` and `resources.volumes` present; no `grants`.
- [ ] **Step 5: commit** `feat(generate): write the house resources, the fetch condition and the commit parameter`.

### Task 3: The bundle checks (platform)

**Files:**
- Create: `scripts/bundle_guard.py` (≤220 lines), `scripts/tests/test_bundle_guard.py`, hand-made fixtures under `scripts/tests/fixtures/bundle/`.
- Modify: `scripts/AGENTS.md`.

**Interfaces:**
- Produces:
  - `check_files(root: Path) -> list[str]`: the **static** check. It reads `databricks.yml` and every file its `include` globs match, as YAML, without running the CLI. It is an **allow-list**. Top-level keys may only be `bundle` (with only `name`), `include`, `sync` (paths and excludes under `jobs/`), `variables`, `targets`, `resources`, `permissions`, and `experimental` (with only `skip_name_prefix_for_schema`). Under a target, only `mode`, `default`, `variables`, `run_as`, `permissions`, `resources` and `workspace.root_path`. That refuses `workspace.host`, `profile` and `auth_type`, auth fields, `presets`, `bundle.git`, `python`, `scripts` and `artifacts`. Resource types may only be `jobs`, `schemas` and `volumes`, and no `grants` key may appear under `schemas` or `volumes`. Tests: `test_files_rejects_workspace_host`, `test_files_rejects_presets`.
  - `check_bundle(doc: dict, *, domain: str, env: str, robot: str, app: str | None, project: str) -> list[str]`: the check on `bundle validate -o json`. It allows:
    - resource types `jobs`, `schemas` and `volumes` only;
    - every schema and volume `catalog_name == f"{env}_{domain}"`; no `grants` on them;
    - every job's `run_as` is the robot;
    - job `permissions`: the robot, the app with `CAN_MANAGE_RUN` only on `<project>_pipeline` in prod, and groups `f"{domain}_{p}"` for `p` in `engineers`, `analysts` and `viewers`, at most `CAN_VIEW`.
  - CLI:
    - `python scripts/bundle_guard.py files <root>`;
    - `python scripts/bundle_guard.py bundle <validate.json> --domain D --env E --robot ID [--app ID] --project P`.

    Each exits 0, or exits 1 and prints one line per violation.

- [ ] **Step 1: write one failing test per rule:**
  - `test_files_rejects_python`, `test_files_rejects_experimental_scripts`, `test_files_allows_skip_name_prefix`, `test_files_rejects_artifacts`, `test_files_rejects_grants`;
  - `test_bundle_rejects_other_resource_type`, `test_bundle_rejects_other_catalog`, `test_bundle_rejects_foreign_run_as`, `test_bundle_rejects_group_above_view`, `test_bundle_rejects_other_domain_group`, `test_bundle_rejects_user_principal`;
  - `test_bundle_accepts_generated_house`.
- [ ] **Step 2: run** `uv run pytest scripts/tests/test_bundle_guard.py -q`. Expected: FAIL.
- [ ] **Step 3: implement.**
- [ ] **Step 4: run** `make check`; then `files` on the Task 2 scratch copy, and `bundle` on its `validate -o json`. Expected: OK.
  - The jobs repo's `databricks.yml` today gives `supply_chain_engineers` `CAN_VIEW` in staging and prod and `CAN_MANAGE` in dev only. The guard checks staging and prod, so it passes.
- [ ] **Step 5: commit** `feat(scripts): add the bundle checks the deploy rule runs`.

### Task 4: The `domain` stack (platform Terraform)

**Files:**
- Create: `infra/databricks/domain/` (`backend.tf`, key `databricks/domains/<domain>.tfstate` passed by `-backend-config`; `versions.tf`, `variables.tf`, `settings.tf`, `catalogs.tf`, `identities.tf`, `grants.tf`, `secrets.tf`, `mirror.tf`, `migration.tf`, `README.md`).
- Create: `scripts/plan_guard_rules.py` (the per-stack name rules moved out of `plan_guard.py`, which stays ≤300 lines).
- Modify: `scripts/plan_guard.py` (`--stack {aws,bootstrap,domain,shared,project}` picks the rules), `Makefile` (`tf-plan-domain JOBS_ROOT=`, `tf-domain` for Vitor; key from the `platform.yml` domain), `infra/AGENTS.md`.
- Keep `infra/databricks/platform/` until Task 15. Nobody applies it after Task 12 step 2.

**Interfaces:**
- Consumes: `var.jobs_root`; `local.settings = yamldecode(file("${var.jobs_root}/platform.yml"))`. Read optional keys with `try(local.settings.app, null)`. A missing `domain`, `project`, `marts` or `version` fails through a `check`/`precondition` with the key named.
- Produces:
  - **The same addresses as today** (so the copied state matches):
    - `databricks_catalog.env["dev"|"staging"|"prod"]` with today's `import` blocks;
    - `databricks_service_principal.staging` and `.prod`;
    - `databricks_service_principal.app` with `count` (0 or 1 from `app`) and `moved { from = databricks_service_principal.app; to = databricks_service_principal.app[0] }`;
    - `databricks_secret_scope.env[...]`.
  - **Secret ACLs:**
    - a new `databricks_secret_acl.robot` (`for_each` staging and prod, `READ`);
    - `moved` blocks `databricks_secret_acl.access["staging"]` → `robot["staging"]` and the same for prod;
    - `removed { from = databricks_secret_acl.access; lifecycle { destroy = false } }`, which then forgets only the engineers' dev ACL;
    - the old `moved { from = databricks_secret_acl.read … }` is dropped.
  - **New:**
    - `databricks_service_principal.mirror` (`sp_<project>_mirror`, `workspace_access = true`);
    - deed: `databricks_grant` for each robot on its own catalog, `USE_CATALOG` and `CREATE_SCHEMA`. This reconciles the robot's whole set on that catalog, so the apply **revokes `MANAGE`** (D7, intended; it shows as a create that changes privileges);
    - app (prod, if declared): `databricks_grant` `USE_CATALOG` on `prod_<d>`, and `USE_SCHEMA` + `SELECT` on each `app.marts` schema and on `ops`;
    - mirror: `databricks_grant` `USE_CATALOG` on `prod_<d>` and on `staging_<d>`; on schema `prod_<d>.landing`, `USE_SCHEMA` + `READ_VOLUME`; on `staging_<d>.landing`, `USE_SCHEMA` + `READ_VOLUME` + `WRITE_VOLUME`;
    - `databricks_job.landing_mirror` (`<project>_landing_mirror`): one serverless wheel task, `entry_point = "lakehouse-task"`, `package_name = "lakehouse_platform"`, parameters `--task landing_mirror --catalog staging_<d> --source prod_<d>.landing --target staging_<d>.landing --env staging --run-id {{job.run_id}}`, `run_as` the mirror, `environment.spec.dependencies` the release wheel URL of `settings.version`, no schedule. `lakehouse-task` needs `--catalog` or `--domain` for every task (`--catalog` is given), and `--jobs-dir` only for `dq_checks` and `context_graph`;
    - `databricks_permissions` on that job: the staging robot `CAN_MANAGE_RUN`.
  - **`migration.tf`:**
    - `removed` (destroy false) for `databricks_grants.catalog`;
    - `removed` (destroy false) for `databricks_sql_endpoint.starter` and `databricks_permissions.warehouse` (they move to `shared`).

- [ ] **Step 1: write the failing tests** in `scripts/tests/test_plan_guard_settings.py`:
  - `test_domain_stack_allows_mirror_name` (`sp_stockout_radar_mirror` passes, `sp_other_mirror` fails);
  - `test_no_grants_plural_resource` (a grep test: no file under `infra/databricks/domain` or `shared` contains `resource "databricks_grants"`).
- [ ] **Step 2: run** `uv run pytest scripts/tests -q`. Expected: FAIL.
- [ ] **Step 3: write the stack and the guard split;** run `make tf-check`.
- [ ] **Step 4: plan.** Precondition: Task 12 steps 1–2 done early, so the state is copied and the old workflows are disabled. Run `make tf-plan-domain JOBS_ROOT=/tmp/claude-1000/s/824234518842/scratchpad/jobs-v3`.
  - Expected:
    - no change to catalogs, staging/prod/app principals or scopes;
    - moves for `app[0]` and the robot ACLs;
    - forgets for the catalog grants, the dev ACL and the warehouse resources;
    - creates for the mirror principal, the deed (privilege change: `MANAGE` dropped), the app grants (same privileges as today: no change in Databricks), the mirror grants, the mirror job and its permissions;
    - no delete.
  - Paste the summary into the commit body.
- [ ] **Step 5: commit** `feat(infra): add the per-domain stack with identity-only grants and the landing mirror`.

### Task 5: The `shared` stack (platform Terraform)

**Files:**
- Create: `infra/databricks/shared/` (`backend.tf` key `databricks/shared.tfstate`; `variables.tf` with `jobs_roots` (list of strings) and `warehouse_id`; `warehouse.tf`, with today's `import` of `databricks_sql_endpoint.starter` and an `import` of `databricks_permissions.warehouse` with id `/sql/warehouses/${var.warehouse_id}`; `README.md`).
- Modify: `Makefile` (`tf-plan-shared JOBS_ROOTS="a b"`, `tf-shared`), `.env.example` and the README table (`JOBS_ROOTS`). `TF_VAR_domain` stays until Task 15; the `tf-plan` macro's `--domain` reads it.

**Interfaces:**
- Consumes: each root's `platform.yml`, and `data "databricks_service_principal"` by display name for each domain's staging, prod and (if declared) app principal. Each domain stack is applied first.
- Produces: `databricks_permissions.warehouse` with, for each domain:
  - the staging robot `CAN_USE` (was `CAN_MANAGE`, which was only needed to attach the App);
  - the prod robot `CAN_USE`;
  - the app `CAN_USE` if declared;
  - `f"{domain}_{suffix}"` at the given level for each `warehouse_groups` entry.

  No group literal in the code.

- [ ] **Step 1: write the failing test** `test_platform_stacks_have_no_domain_words` in `scripts/tests` (the acceptance regex over `infra/databricks/domain` and `infra/databricks/shared`).
- [ ] **Step 2: run it.** Expected: FAIL until the files exist.
- [ ] **Step 3: write the stack.**
- [ ] **Step 4: plan.** Run `make tf-plan-shared JOBS_ROOTS=/tmp/claude-1000/s/824234518842/scratchpad/jobs-v3` (`warehouse_groups: {engineers: CAN_MANAGE}` in the copy).
  - Expected: two imports, and the permission list equal to today's except the staging robot `CAN_MANAGE` → `CAN_USE` and the context App principal gone.
  - Paste the summary.
- [ ] **Step 5: commit** `feat(infra): move the warehouse to a shared stack that reads every registered domain`.

### Task 6: The landing mirror task (platform)

**Files:**
- Create: `lakehouse/tasks/mirror.py` (≤120 lines), `lakehouse/tasks/tests/test_mirror.py`.
- Modify: `lakehouse/tasks/cli.py` (task `landing_mirror` with `--source` and `--target`, each `<catalog>.<schema>`), `lakehouse/tasks/AGENTS.md`.

**Interfaces:**
- Produces: `mirror_landing(w: WorkspaceClient, source: str, target: str) -> int` returns the files copied.
  - It lists the volumes of `source` with `w.volumes.list`. For each, it walks `/Volumes/<source catalog>/<source schema>/<volume>/` with `w.files.list_directory_contents` and copies every file missing at the same relative path under the target's same-named volume (`w.files.download`, then `w.files.upload` with `overwrite=False`). A target volume that doesn't exist is skipped with a warning naming it.
  - It never deletes or overwrites.
  - In the CLI, `landing_mirror` is **not** wrapped in run bookkeeping (`tracked`/`record_run`), because the mirror principal has no `ops` rights. It logs the count and exits 0, or exits 1 on an error.

- [ ] **Step 1: write the failing tests** with a fake `WorkspaceClient`: `test_copies_only_missing_files`, `test_never_overwrites_existing`, `test_skips_missing_target_volume`, `test_cli_landing_mirror_records_no_run`.
- [ ] **Step 2: run** `uv run pytest lakehouse/tasks/tests/test_mirror.py -q`. Expected: FAIL.
- [ ] **Step 3: implement.**
- [ ] **Step 4: dry run in dev.**
  - By SQL: `CREATE SCHEMA dev_supply_chain.zz_mirror_probe`, plus one volume per `dev_supply_chain.landing` volume, same names.
  - Run `mirror_landing(w, "dev_supply_chain.landing", "dev_supply_chain.zz_mirror_probe")` with the dev profile.
  - Expected: the count equals the source's file count; a second run returns 0.
  - Then `DROP SCHEMA dev_supply_chain.zz_mirror_probe CASCADE`.
- [ ] **Step 5: run** `make check`; **commit** `feat(tasks): mirror prod's landing files into staging`.

### Task 7: The deploy rule in the platform repo (platform workflows)

**Files:**
- Create: `.github/workflows/domain-deploy.yml`, `domain-release.yml`, `scripts/deploy_checks.py` (≤200 lines), `scripts/tests/test_deploy_checks.py`.
- Delete: `.github/workflows/jobs-deploy.yml`, `jobs-release.yml`.
- Modify: `jobs-ci.yml` (no App bits; it also runs `bundle_guard.py files`).

**Interfaces:**
- Produces, in `scripts/deploy_checks.py`:
  - `domain_for(repo: str, mapping_json: str) -> str` (raises `ValueError` for an unregistered repo);
  - `check_sha(sha: str) -> str` (raises unless `^[0-9a-f]{40}$`);
  - `adopt_commands(summary: dict, existing: set[str], target: str) -> list[list[str]]`: the `databricks bundle deployment bind <key> <full name> -t <target> --auto-approve` command for each declared schema or volume that exists and has no `id` in `bundle summary -o json`;
  - `staging_passed(runs: list[dict], sha: str, robot: str) -> bool`: true only for a run with `state.result_state == "SUCCESS"`, `creator_user_name == robot` and a job parameter `commit == sha`.
- **Workflow `domain-deploy`** (`workflow_dispatch`, inputs `repo` and `sha`; concurrency per repo):
  - **Job `checks`** (no environment, no secrets):
    1. `check_sha`; `domain_for(repo, vars.DOMAIN_REPOS)`.
    2. `gh api repos/{repo}/compare/{sha}...main`: status `identical` or `ahead`.
    3. Check out `repo@sha`; its `platform.yml` domain equals the mapping.
    4. Install the wheel pinned by its `platform.yml` `version` (release URL).
    5. `lakehouse-validate --domain`; `lakehouse-generate` with `git diff --exit-code`; `bundle_guard.py files`.
    6. Outputs: `domain`, `project`, `version`.
  - **Job `staging`** (`needs: checks`, `environment: <domain>-staging`):
    1. Check out the same sha.
    2. Look up the robot and app ids by display name (`databricks service-principals list`).
    3. `bundle validate -t staging -o json` with `--var run_as_application_id=… --var platform_version=… --var notification_email=${{ secrets.ALERT_EMAIL }} --var fetch=false`, then `bundle_guard.py bundle`.
    4. Run `adopt_commands`.
    5. `bundle deploy -t staging` (no `--auto-approve`).
    6. Find `<project>_landing_mirror` with `databricks jobs list --name`, then `jobs run-now --timeout 30m`.
    7. `bundle run -t staging <project>_pipeline --params commit=<sha>`; require `SUCCESS`.
    8. `bundle run <project>_context`.
    9. Commit status on `repo@sha` with `JOBS_STATUS_TOKEN`.
- **Workflow `domain-release`** (inputs `repo` and `tag`):
  - **Job `checks`:**
    - resolve the tag to its sha (`gh api repos/{repo}/git/ref/tags/{tag}`, peeled);
    - the sha is on `main`;
    - the same checks as deploy;
    - outputs: `sha`.
  - **Job `verify`** (environment `<domain>-staging`):
    - list the staging pipeline's runs (`jobs list-runs --job-id … --completed-only --expand-tasks=false`, with job parameters);
    - `staging_passed(runs, sha, staging robot id)`, or fail.
  - **Job `deploy`** (`needs: verify`, environment `<domain>-prod`, with the reviewer):
    - check out `needs.checks.outputs.sha`;
    - validate, guard and adopt for prod;
    - `bundle deploy -t prod` with `--var run_as_application_id=<prod robot id> --var app_application_id=<app id> --var platform_version=<version> --var notification_email=${{ secrets.ALERT_EMAIL }}` and no `fetch` override (prod keeps the default `"true"`);
    - run nothing.
- **Rollback:** dispatch `domain-deploy` with the old sha, which is still on `main`, then release its tag. This is also the path once a staging run has aged out of Databricks' run history.

- [ ] **Step 1: write the failing tests:**
  - `test_domain_for_unregistered_repo_raises`, `test_domain_for_mapped_repo`;
  - `test_check_sha_rejects_short_and_refs`;
  - `test_adopt_skips_already_bound`, `test_adopt_only_existing_objects`;
  - `test_staging_passed_requires_matching_commit`, `test_staging_passed_rejects_other_creator`, `test_staging_passed_rejects_success_with_failures`.
- [ ] **Step 2: run** `uv run pytest scripts/tests/test_deploy_checks.py -q`. Expected: FAIL.
- [ ] **Step 3: implement the module and the workflows.** Pin actions to commit SHAs, as the existing workflows do.
- [ ] **Step 4: run** actionlint (checksum-verified binary in the scratchpad) and `make check`. Expected: clean.
- [ ] **Step 5: commit** `feat(ci): run every domain deploy from the platform repo`.

### Task 8: Secrets and settings for the platform-run deploys (platform)

**Files:**
- Modify:
  - `scripts/sp_secrets.py`: GitHub targets are the platform repo's `<domain>-staging` and `<domain>-prod`; flag `--jobs-root` reads `domain` and `project`;
  - `scripts/tests/test_sp_secrets.py`, `Makefile`, `.env.example`.
- Create: `docs/RUNBOOK.md` section "Register a domain": the exact `gh` commands, with values as placeholders, for:
  - the two platform environments (prod: required reviewer Vitor; both: deployment branch rule `main`);
  - the environment secrets `DATABRICKS_HOST`, `DATABRICKS_CLIENT_ID`, `DATABRICKS_CLIENT_SECRET` and `ALERT_EMAIL`;
  - the repo variable `DOMAIN_REPOS` (`{"<owner>/<jobs repo>": "<domain>"}`);
  - the platform secret `JOBS_STATUS_TOKEN` (fine-grained: the jobs repo, Commit statuses: write);
  - in the jobs repo, environment `dispatch` (deployment rule: branch `main` and tags `v*`) with secret `PLATFORM_DISPATCH_TOKEN` (fine-grained: the platform repo, Actions: write).

**Interfaces:**
- Produces: `sp_secrets.py --targets github --jobs-root <path>` writes the client id and secret of `sp_<project>_<env>` into `<domain>-<env>` of the platform repo.

- [ ] **Step 1: write the failing test** `test_github_targets_are_domain_environments` (the fake runner records `gh secret set DATABRICKS_CLIENT_ID --env supply_chain-staging --repo <platform repo>`).
- [ ] **Step 2: run it.** Expected: FAIL.
- [ ] **Step 3: implement it and write the RUNBOOK section.**
- [ ] **Step 4: run** `make check`.
- [ ] **Step 5: commit** `feat(scripts): put the deploy secrets in the platform repo's domain environments`.

### Task 9: The `project` stack winds down; dev schemas get their own helper (platform)

**Files:**
- Modify `infra/databricks/project/`. Replace `schemas.tf`, `volumes.tf`, `grants.tf` and `context_app.tf` with `migration.tf`:
  - `removed { … lifecycle { destroy = false } }` for `databricks_schema.this`, `databricks_volume.this` and `databricks_grants.this`;
  - the App's four resources are deleted by removing their blocks. Their addresses are `databricks_app.context[0]`, `databricks_permissions.context_app[0]`, `databricks_grant.context_app_catalog[0]` and `databricks_job.context_app_restart[0]`;
  - keep `legacy.tf`.
- Modify:
  - `Makefile` (`tf-plan-project`: for `ENV=staging`, `GUARD_ARGS` with those four `--allow-delete`);
  - `scripts/plan_guard.py` (drop `--allow-replace`, now unused) and its tests.
- Create: `scripts/dev_house.py` (≤100 lines) with tests, and `make dev-house JOBS_ROOT=` (Vitor or an engineer with dev rights). It reads the generated `resources/house.yml` and runs `CREATE SCHEMA IF NOT EXISTS dev_<d>.<schema> COMMENT …` and `CREATE VOLUME IF NOT EXISTS …` for dev, through the SQL warehouse.

**Interfaces:**
- Produces: `dev_statements(house: dict, catalog: str) -> list[str]`.

- [ ] **Step 1: write the failing tests:** `test_allow_delete_still_exact`, `test_allow_replace_flag_is_gone`, `test_dev_statements_cover_house` (7 schemas plus the volumes, all `IF NOT EXISTS`, catalog `dev_acme`).
- [ ] **Step 2: run them.** Expected: FAIL.
- [ ] **Step 3: implement.**
- [ ] **Step 4: plan dev, staging and prod** (`make tf-plan-project ENV=…` with `JOBS_ROOT` the scratch copy).
  - Expected: dev and prod, forgets only and `0 to destroy`; staging, forgets plus exactly the 4 deletes, guard OK.
  - Paste the summaries.
- [ ] **Step 5: commit** `refactor(infra): hand the project stack's objects to the bundle and retire the context App`.

### Task 10: The 3.0.0 review fixes and the docs (platform)

- `docs/GOVERNANCE.md`: rewrite it around the three layers:
  - the persona matrix from the spec, with the UI steps per persona;
  - audit queries: grant changes per principal in 30 days; `updatePermissions` by a robot outside a deploy; group membership changes;
  - "Check it yourself";
  - the deploy rule (no secrets in the jobs repo; the release verifies staging in Databricks).
- `docs/DESIGN.md`: identities, stacks, CI/CD flow, and the prod data-protection practice (write-audit-publish, idempotent loads, time travel, a deep clone before migrations, reviewed backfills).
- `docs/RUNBOOK.md`:
  - remove the 3.0.0 App-rename section;
  - fix the `TF_VAR_platform_version` note (final review, minor 1);
  - add the handover (Task 12), "Add a mart" (the bundle creates the schema, then the domain stack's app grant after the prod release), "Rollback" (Task 7), and "Dev schemas" (`make dev-house`).
- `docs/LIMITATIONS_LOG.md`: rows for no federation, authoritative bundle grants and job permissions, dev mode schema prefixes (and the skip flag), destructive deploys refused without a console, and condition tasks needing an outcome.
- `docs/DECISIONS.md`: one row per spec decision implemented (D1–D16), dated 2026-12-04; fix row 92's "the generator reads marts" (minor 3).
- `AGENTS.md`: layout (`infra/databricks/domain` and `shared`), commands, the module-map purposes.
- `lakehouse/validate/AGENTS.md`: `validate(files, domain)` (minor 2). The `generate/jobs.py` comment on `marts` (minor 3).
- `docs/superpowers/plans/2026-12-04-generic-platform.md`: one line at the top saying Tasks 5–7 are replaced by this plan.
- `NAMING.md` is Vitor's: the proposal goes to the PR body (add the mirror principal and job, the `<domain>-<env>` and `dispatch` environments, `warehouse_groups`; remove the App names).

- [ ] **Step 1: write the docs.**
- [ ] **Step 2: run** `make check`, then the acceptance grep `git grep -n -iE "stockout|supply_chain|kaggle|\bm5\b|walmart|open_meteo"`, and update `.superpowers/sdd/2026-12-04-generic-platform/grep-hits.md`.
- [ ] **Step 3: commit** `docs: describe governance v2 and fix the 3.0.0 review notes`.

### Task 11: Release platform 3.0.0 (coordinator)

- [ ] **Step 1: run the whole-branch review** (most capable model) over `1215e97..HEAD`, with the spec, this plan and the ledger. One fix wave, then one scoped re-review.
- [ ] **Step 2: push** `v3-generic-platform` and open the PR. The body lists the grep hits, the NAMING proposal and the plan summaries from Tasks 4, 5 and 9.
- [ ] **Step 3: when CI is green,** `gh pr merge <n> --rebase --delete-branch`.
- [ ] **Step 4: tag** `platform-v3.0.0` on the merge commit and push it. Check that `gh release view platform-v3.0.0` lists `lakehouse_platform-3.0.0-py3-none-any.whl`.

### Task 12: Vitor's steps, in order (the coordinator prints each command and the expected result)

Steps 1–2 happen early, before Task 4 step 4. The rest happen after Task 11.

- [ ] **1. Disable the old deploys:** `gh workflow disable deploy.yml -R VitorHaubold/databricks-lakehouse-demo-jobs` and the same for `release.yml`. They call `platform-v2.1.0`, which would re-apply the old project stack.
- [ ] **2. Copy the state:** `aws s3 cp s3://$TF_STATE_BUCKET/databricks/platform.tfstate s3://$TF_STATE_BUCKET/databricks/domains/supply_chain.tfstate`. The old object stays for rollback; nobody applies the old `platform` stack again.
- [ ] **3. Hand the objects to the robots,** before the domain apply revokes `MANAGE`. The RUNBOOK lists the statements (generated from `house.yml`):
  - `ALTER SCHEMA <env>_supply_chain.<schema> OWNER TO \`<robot app id>\``;
  - `ALTER VOLUME … OWNER TO …` for every staging and prod schema and volume;
  - check with `DESCRIBE SCHEMA EXTENDED`.
- [ ] **4.** `make tf-plan-domain JOBS_ROOT=../databricks-lakehouse-demo-jobs` (with the Task 14 branch checked out), then `make tf-domain …`. Matches Task 4's summary.
- [ ] **5.** `make tf-plan-shared JOBS_ROOTS=…`, then `make tf-shared`. Matches Task 5.
- [ ] **6.** `make tf-plan-project ENV=dev` and `ENV=prod`, then apply each (forgets only). Then `ENV=staging` (forgets plus the 4 App deletes).
- [ ] **7. Review the group grants** against the persona matrix (`SHOW GRANTS ON CATALOG` and on each schema); change them in the UI if needed.
- [ ] **8. GitHub,** per RUNBOOK "Register a domain":
  - the platform environments and their secrets (`make sp-secrets TARGETS=github JOBS_ROOT=…`, plus `DATABRICKS_HOST` and `ALERT_EMAIL`);
  - `DOMAIN_REPOS`;
  - `JOBS_STATUS_TOKEN`;
  - the jobs repo's `dispatch` environment and `PLATFORM_DISPATCH_TOKEN`.
- [ ] **9. After Task 14 step 5 passes:** delete the jobs repo's `staging` and `prod` environments (`gh api -X DELETE repos/…/environments/staging`, and the same for prod).

### Task 13: AWS: remove the CI's role (platform Terraform; Vitor applies)

CI runs no Terraform any more.

**Files:**
- Modify:
  - `infra/aws/main/oidc.tf`: remove `aws_iam_role.github_actions` and `aws_iam_role_policy.state_access`; keep the OIDC provider (`count`), which may serve other projects;
  - its trust variables in `variables.tf` and `.env.example`;
  - `Makefile` (the guard args for the two deletes);
  - `docs/GOVERNANCE.md` (Promotion).

- [ ] **Step 1: run** `make tf-plan-aws GUARD_ARGS="--allow-delete aws_iam_role.github_actions --allow-delete aws_iam_role_policy.state_access"`. Expected: `2 to destroy`, nothing else, guard OK.
- [ ] **Step 2: commit** `refactor(infra): remove the CI's AWS role now that deploys run no Terraform`. This commit is part of Task 15's PR.
- [ ] **Step 3: Vitor applies** after Task 15's PR is merged (Task 15 step 4).

### Task 14: The jobs repo moves to 3.0.0 (jobs repo, one PR)

**Files (jobs repo):**
- `platform.yml`: `version: 3.0.0`, `domain: supply_chain`, `project: stockout_radar`, `marts: [stockout_risk]`, `app: {marts: [stockout_risk]}`, `warehouse_groups: {engineers: CAN_MANAGE}`.
- `jobs/m5/settings.yml` and `jobs/open_meteo/settings.yml`: `fetch_steps: [ingest]` (task keys; check against `resources/jobs/*.job.yml`).
- `databricks.yml`: variable `fetch` (default `"true"`; staging `"false"`); `resources/` regenerated, including `house.yml`.
- `pyproject.toml` and `jobs/_generate.ipynb`: the 3.0.0 wheel.
- `.github/workflows/deploy.yml` and `release.yml` become dispatchers:
  - one job with `environment: dispatch`;
  - `gh workflow run domain-deploy.yml -R VitorHaubold/databricks-lakehouse-demo -f repo=${{ github.repository }} -f sha=${{ github.sha }}` (release: `-f tag=${{ github.ref_name }}`), with `GH_TOKEN: ${{ secrets.PLATFORM_DISPATCH_TOKEN }}`.
- `ci.yml`: `jobs-ci.yml@platform-v3.0.0`. `.github/CODEOWNERS`: `.github/`, `platform.yml`, `databricks.yml` → platform team.
- `.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json`: `uvx --from "lakehouse-platform[context] @ <3.0.0 wheel URL>" lakehouse-context --domain supply_chain`, using the user's own `DATABRICKS_CONFIG_PROFILE` and `DATABRICKS_WAREHOUSE_ID`.
- `frontend/` moved in from the platform: the contract test reads `../jobs/stockout_risk/contract.json`; `APP_ENV` replaces `STOCKOUT_RADAR_ENV`; add a `frontend` CI job (Node 24, `npm ci`, `npm run check`).
- `README.md`: the saved domain sections (`.superpowers/sdd/2026-12-04-generic-platform/readme-domain-sections.md` and `design-domain-sections.md`) and the `replay` command. `AGENTS.md`: the new flow.

- [ ] **Step 1: local proof.**
  - `lakehouse-validate --domain supply_chain jobs`;
  - `lakehouse-generate` with no diff;
  - the fast tests and the Spark tests;
  - `cd frontend && npm run check`;
  - `databricks bundle validate -t dev`, and `-t staging` with its variables;
  - `bundle_guard.py files .` and `bundle_guard.py bundle` on staging's JSON: OK.
- [ ] **Step 2: dev runs.**
  - `databricks bundle deploy -t dev`.
  - Run the m5 job in dev with `fetch=false`. Expected: `ingest` excluded, `bronze` and the later tasks `SUCCESS`.
  - Run the context job. Expected: `SUCCESS`; no house resources in dev.
- [ ] **Step 3: baseline.** The row count of every prod table (one SQL query), saved in the PR body.
- [ ] **Step 4: Vitor enables** `deploy.yml` and `release.yml` again (`gh workflow enable`) just before the merge. Then merge with CI green. The push dispatches `domain-deploy`. Expected:
  - `checks` OK;
  - adopt binds every schema and volume;
  - deploy OK with nothing destructive;
  - the mirror copies files;
  - the pipeline `SUCCESS` with `commit=<sha>`;
  - the context job `SUCCESS`;
  - the commit status green.
- [ ] **Step 5: checks by hand:**
  - `SHOW GRANTS ON SCHEMA staging_supply_chain.stockout_risk` still lists the group grants;
  - `SHOW GRANTS ON CATALOG staging_supply_chain` shows the robot without `MANAGE`;
  - a throwaway branch workflow in the jobs repo printing whether `secrets.DATABRICKS_CLIENT_SECRET` is empty prints empty (delete the branch after).
- [ ] **Step 6: release.**
  - Tag `v3.0.0` on the merge commit. `checks` and `verify` pass; Vitor approves `deploy`.
  - Expected: prod deploys and runs nothing; prod row counts equal the baseline; `SHOW GRANTS ON SCHEMA prod_supply_chain.stockout_risk` keeps the group grants.
  - Then tag `v0.0.0-probe` on an earlier `main` commit that never passed staging under 3.0.0. `verify` refuses it. Delete the tag.

### Task 15: The platform drops the app and the leftovers (platform)

- [ ] **Step 1: delete:**
  - `frontend/` and its `ci.yml` job;
  - `.jobs/` from `.gitignore`;
  - the `replay` target and `M5_LANDING` from the `Makefile`;
  - `infra/databricks/project/` and `infra/databricks/platform/` (their state objects stay in S3; a RUNBOOK line says when Vitor may delete them);
  - `TF_VAR_domain` from the `Makefile`, `.env.example` and the README. The guard reads `platform.yml`; the AWS stacks take only `project` (checked: `variable "domain"` exists only in the `platform`, `project` and code-only `account` stacks); the code-only `account` stack is only validated, which needs no values.
- [ ] **Step 2: update** the README, `AGENTS.md`, CODEOWNERS and `tests/test_codeowners.py`; include Task 13's commit.
- [ ] **Step 3: remove** the `frontend` required check from the `main` ruleset (`gh api` PUT; Vitor runs it if the token lacks admin).
- [ ] **Step 4: run** the final acceptance grep and `make check`. Push, open the PR, merge when green, tag `platform-v3.0.1`. Vitor applies Task 13.

## Rollback

- **Before Task 12 step 4:** revert the platform merge; re-enable the jobs repo's old workflows. Nothing in Databricks changed.
- **After the applies:**
  - The old `platform` and `project` states are still in S3 (old objects and earlier versions), but going back means:
    - re-granting `MANAGE` by SQL;
    - copying the old state objects back (Vitor);
    - re-enabling the old workflows, so the next v2.1.0 deploy re-applies the project stack, which then finds its objects in state again.
  - The App would need recreating: the v2.1.0 deploy does that.
- **The jobs repo:** revert its PR. Until Task 12 step 9, its `staging` and `prod` environments still exist with their secrets.
